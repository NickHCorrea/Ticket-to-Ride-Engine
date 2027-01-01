import sys
import uuid
from pathlib import Path
from typing import Dict, Any, List

import networkx as nx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from loadDestinationDeck import loaddestinationdeckfromfile, destinationdeckdict
from loadMap import loadgraphfromfile
from ttrengine import (
    Board, Player, Game, emptyCardDict, point_table, make_train_deck
)
from pathAgent import PathAgent
from hungryAgent import HungryAgent
from oneStepThinkerAgent import OneStepThinkerAgent
from longRouteJunkieAgent import LongRouteJunkieAgent

app = FastAPI(title="Ticket to Ride Web Engine")

AGENTS_REGISTRY = {
    "hungry": HungryAgent,
    "path": PathAgent,
    "one_step_thinker": OneStepThinkerAgent,
    "long_route_junkie": LongRouteJunkieAgent,
}

# USA 1910 com Longest Route e sem Globetrotter
USA_VARIANTS = [
    3, 2, 3, 1, True, False, False, False, False, False,
    4, 5, 2, 3, 2, 10, 15, 2, False
]


class CreateGameRequest(BaseModel):
    agent_name: str


class MoveRequest(BaseModel):
    move_id: int


class WebGameSession:
    def __init__(self, agent_name: str):
        self.human_idx = 0
        self.ai_idx = 1
        self.agent_name = agent_name
        self.ai_agent = AGENTS_REGISTRY[agent_name]()
        self.history: List[str] = []
        self.pending_human_moves: List[Any] = []

        board = Board(loadgraphfromfile(str(ROOT_DIR / "gameContent/usa.txt")))
        dest_deck_dict = destinationdeckdict(
            dest_list=loaddestinationdeckfromfile(
                str(ROOT_DIR / "gameContent/usa_destinations.txt")
            ),
            board="usa",
        )
        players = [
            Player(hand=emptyCardDict(), number_of_trains=45, points=0)
            for _ in range(2)
        ]

        self.game = Game(
            board=board,
            point_table=point_table(),
            destination_deck=dest_deck_dict,
            train_deck=make_train_deck(number_of_color_cards=12, number_of_wildcards=14),
            players=players,
            current_player=0,
            variants=list(USA_VARIANTS),
        )
        self.game.setup()

        # Fase de setup: IA escolhe seus bilhetes iniciais primeiro (igual ao GameHandler)
        ai_setup_move = self.ai_agent.decide(self.game.copy(), self.ai_idx)
        self.game.make_move(ai_setup_move.function, ai_setup_move.args)
        self.history.append(
            f"IA ({self.agent_name}) escolheu {len(ai_setup_move.args[1])} bilhetes iniciais."
        )

        # Agora aguarda o humano escolher seus bilhetes iniciais
        self.pending_human_moves = self.game.get_possible_moves(self.human_idx)

    def _format_move_log(self, actor: str, move) -> str:
        fn = move.function
        if fn == "chooseDestinationCards":
            return f"{actor} manteve {len(move.args[1])} bilhete(s) de destino."
        if fn == "claimRoute":
            return f"{actor} reivindicou {move.args[0]} ↔ {move.args[1]} ({move.args[2]})."
        if fn == "drawDestinationCards":
            return f"{actor} comprou novos bilhetes de destino."
        if fn == "drawTrainCard":
            card = "baralho fechado" if move.args == "top" else f"carta {move.args}"
            return f"{actor} pegou {card}."
        return f"{actor}: {fn}"

    def _advance_ai_turns(self):
        """Executa todos os passos consecutivos da IA até voltar para o humano."""
        steps = 0
        while (
            not self.game.game_over
            and not self.game.players_choosing_destination_cards
            and self.game.current_player == self.ai_idx
            and steps < 25
        ):
            steps += 1
            ai_move = self.ai_agent.decide(self.game, self.ai_idx)
            if ai_move is None:
                self.history.append("IA não encontrou jogadas válidas.")
                break
            self.game.make_move(ai_move.function, ai_move.args)
            self.history.append(self._format_move_log(f"IA ({self.agent_name})", ai_move))

        if (
            not self.game.game_over
            and (
                self.game.players_choosing_destination_cards
                or self.game.current_player == self.human_idx
            )
        ):
            self.pending_human_moves = self.game.get_possible_moves(self.human_idx)
        else:
            self.pending_human_moves = []

    def apply_human_move(self, move_id: int):
        if self.game.game_over:
            raise ValueError("A partida já terminou.")
        if move_id < 0 or move_id >= len(self.pending_human_moves):
            raise ValueError("Jogada inválida ou expirada.")

        chosen_move = self.pending_human_moves[move_id]
        self.game.make_move(chosen_move.function, chosen_move.args)
        self.history.append(self._format_move_log("Você", chosen_move))

        # Se ainda está no meio do turno humano (ex.: comprou 1ª carta ou comprou destinos)
        if not self.game.game_over and self.game.players_choosing_destination_cards:
            self.pending_human_moves = self.game.get_possible_moves(self.human_idx)
            return

        self._advance_ai_turns()

    def _is_ticket_completed(self, player: Player, dest_card) -> bool:
        c1, c2 = dest_card.destinations[0], dest_card.destinations[1]
        if c1 in player.graph and c2 in player.graph:
            return nx.has_path(player.graph, c1, c2)
        return False

    def _serialize_move(self, idx: int, move) -> Dict[str, Any]:
        fn = move.function
        if fn == "chooseDestinationCards":
            return {
                "id": idx,
                "type": fn,
                "cards": [
                    {"cities": list(d.destinations), "points": d.points}
                    for d in move.args[1]
                ],
            }
        if fn == "claimRoute":
            return {
                "id": idx,
                "type": fn,
                "from": move.args[0],
                "to": move.args[1],
                "color": str(move.args[2]).lower(),
            }
        if fn == "drawTrainCard":
            return {
                "id": idx,
                "type": fn,
                "card": str(move.args).lower(),
            }
        return {"id": idx, "type": fn}

    def to_state_dict(self) -> Dict[str, Any]:
        graph = self.game.board.graph
        routes = []
        seen_pairs = set()

        for u in graph:
            for v in graph[u]:
                pair = tuple(sorted([u, v]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                edges_dict = graph[u][v]
                total_parallel = len(edges_dict)
                for edge_idx, (_, data) in enumerate(edges_dict.items()):
                    routes.append({
                        "u": u,
                        "v": v,
                        "slot": edge_idx,
                        "parallel_count": total_parallel,
                        "color": str(data["color"]).lower(),
                        "weight": data["weight"],
                        "owner": data["owner"],  # -1 livre, 0 humano, 1 IA
                    })

        human = self.game.players[self.human_idx]
        ai = self.game.players[self.ai_idx]

        # Filtra apenas cartas de trem (inteiros), excluindo a chave interna "destination"
        human_hand = {
            k.lower(): v for k, v in human.hand.items() if isinstance(v, int)
        }
        face_up_list = []
        for color, count in self.game.train_cards_face_up.items():
            for _ in range(count):
                face_up_list.append(color.lower())

        winner = None
        if self.game.game_over:
            raw_winner = self.game.winner()
            winner = raw_winner if isinstance(raw_winner, (int, str, list)) else str(raw_winner)

        return {
            "game_over": self.game.game_over,
            "winner": winner,
            "is_setup": self.game.players_choosing_destination_cards,
            "is_last_turn": self.game.last_turn_player != -1,
            "current_player": self.game.current_player,
            "ai_agent": self.agent_name,
            "deck_counts": {
                "train": sum(self.game.train_deck.deck.values()),
                "destination": sum(self.game.destination_deck.deck.values()),
            },
            "face_up_cards": face_up_list,
            "routes": routes,
            "cities": list(graph.nodes()),
            "human": {
                "points": human.points,
                "trains_left": human.number_of_trains,
                "drawing_second_card": human.drawing_train_cards,
                "hand": human_hand,
                "destination_cards": [
                    {
                        "cities": list(d.destinations),
                        "points": d.points,
                        "completed": self._is_ticket_completed(human, d),
                    }
                    for d in human.hand_destination_cards
                ],
            },
            "ai": {
                "points": ai.points,
                "trains_left": ai.number_of_trains,
                "hand_count": sum(v for v in ai.hand.values() if isinstance(v, int)),
                "destination_cards_count": len(ai.hand_destination_cards),
            },
            "possible_moves": [
                self._serialize_move(i, m)
                for i, m in enumerate(self.pending_human_moves)
            ],
            "history": self.history[-20:],
        }


SESSIONS: Dict[str, WebGameSession] = {}


@app.get("/")
def serve_frontend():
    return FileResponse(ROOT_DIR / "frontend" / "index.html")


@app.post("/api/games")
def create_game(req: CreateGameRequest):
    if req.agent_name not in AGENTS_REGISTRY:
        raise HTTPException(status_code=400, detail="Agente inválido.")
    game_id = str(uuid.uuid4())
    session = WebGameSession(req.agent_name)
    SESSIONS[game_id] = session
    return {"game_id": game_id, "state": session.to_state_dict()}


@app.get("/api/games/{game_id}")
def get_game(game_id: str):
    session = SESSIONS.get(game_id)
    if not session:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    return session.to_state_dict()


@app.post("/api/games/{game_id}/move")
def make_move(game_id: str, req: MoveRequest):
    session = SESSIONS.get(game_id)
    if not session:
        raise HTTPException(status_code=404, detail="Partida não encontrada.")
    try:
        session.apply_human_move(req.move_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return session.to_state_dict()