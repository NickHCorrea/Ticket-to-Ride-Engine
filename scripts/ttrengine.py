import copyreg
import itertools
import pickle
import random
import types
from pathlib import Path

import networkx as nx

DEFAULT_USA_VARIANTS = (
    3,
    2,
    3,
    1,
    True,
    False,
    False,
    False,
    False,
    False,
    4,
    5,
    2,
    3,
    2,
    10,
    15,
    2,
    False,
)

TRAIN_COLORS = (
    "RED",
    "ORANGE",
    "BLUE",
    "PINK",
    "WHITE",
    "YELLOW",
    "BLACK",
    "GREEN",
)

COUNTRY_NODES = {
    "FRANCE": ("FRANCEA", "FRANCEB", "FRANCEC", "FRANCED"),
    "ITALIA": ("ITALIAA", "ITALIAB", "ITALIAC", "ITALIAD", "ITALIAE"),
    "OSTERREICH": ("OSTERREICHA", "OSTERREICHB", "OSTERREICHC"),
    "DEUTSCHLAND": (
        "DEUTSCHLANDA",
        "DEUTSCHLANDB",
        "DEUTSCHLANDC",
        "DEUTSCHLANDD",
        "DEUTSCHLANDE",
    ),
}

MANDALA_BONUS = {1: 5, 2: 10, 3: 20, 4: 30}


def _pickle_method(method):
    return getattr, (method.__self__, method.__func__.__name__)


copyreg.pickle(types.MethodType, _pickle_method)


class LogMove:
    def __init__(self, pnum, move, args):
        self.pnum = pnum
        self.move = move
        self.args = []
        if "TrainCard" in move:
            self.args.append(args)
            return

        for arg in args:
            if isinstance(arg, list) and arg and not isinstance(arg[0], str):
                self.args.extend(str(subarg) for subarg in arg)
            else:
                self.args.append(arg)

    def __getstate__(self):
        return self.__dict__

    def __setstate__(self, state):
        self.__dict__.update(state)


class GameHandler:
    def __init__(self, game, agents, filename):
        self.game = game
        self.agents = agents
        self.filename = filename
        self.turn_count = 0
        self.last_player = None
        self.total_move_count = []
        self.first_player = -1
        self.total_relative_edges_left = []

    def play(self, runnum, save=False):
        movelog = []
        for i in range(self.game.number_of_players):
            move = self.agents[i].decide(self.game.copy(), i)
            movelog.append(LogMove(i, move.function, move.args))
            self.game.make_move(move.function, move.args)

        self.first_player = self.game.current_player

        while not self.game.game_over:
            current = self.game.current_player
            if self.last_player != current:
                self.total_move_count.append(len(self.game.get_possible_moves(current)))
                self.last_player = current
                if current == self.first_player:
                    self.total_relative_edges_left.append(
                        numberOfRelativeEdges(self.game.board.graph)
                    )

            move = self.agents[current].decide(self.game, current)
            if move is None:
                with Path("disaster.go").open("wb") as file:
                    pickle.dump(self.game, file)
                return

            movelog.append(LogMove(current, move.function, move.args))
            self.game.make_move(move.function, move.args)
            self.turn_count += 1

        if save:
            base = f"{self.filename}{runnum}"
            with Path(f"{base}.go").open("wb") as game_file:
                pickle.dump(self.game, game_file)
            with Path(f"{base}.ml").open("wb") as log_file:
                pickle.dump(movelog, log_file)


def numberOfRelativeEdges(graph, multi_edges=True):
    total_relative_edges_left = 0
    visited = set()

    for city1, neighbors in graph.adj.items():
        for city2, edges in neighbors.items():
            pair = frozenset((city1, city2))
            if pair in visited:
                continue
            visited.add(pair)

            if multi_edges:
                taken = all(edge["owner"] != -1 for edge in edges.values())
            else:
                taken = any(edge["owner"] != -1 for edge in edges.values())

            if not taken:
                total_relative_edges_left += 1

    return total_relative_edges_left


def make_train_deck(number_of_color_cards, number_of_wildcards):
    return {
        "red": number_of_color_cards,
        "orange": number_of_color_cards,
        "blue": number_of_color_cards,
        "pink": number_of_color_cards,
        "white": number_of_color_cards,
        "yellow": number_of_color_cards,
        "black": number_of_color_cards,
        "green": number_of_color_cards,
        "wild": number_of_wildcards,
    }


def randomCard(cards):
    keys = list(cards.keys())
    weights = list(cards.values())
    return random.choices(keys, weights=weights, k=1)[0]


def emptyCardDict():
    return {
        "red": 0,
        "orange": 0,
        "blue": 0,
        "pink": 0,
        "white": 0,
        "yellow": 0,
        "black": 0,
        "green": 0,
        "wild": 0,
    }


def point_table():
    return {1: 1, 2: 2, 3: 4, 4: 7, 5: 10, 6: 15, 8: 21, 9: 27}


def comparePlayerKey(player):
    return player.points


class DestinationCard:
    def __init__(self, dest1, dest2, points):
        self.destinations = [dest1, dest2]
        self.points = points

    def __str__(self):
        return f"{self.destinations} {self.points}"


class DestinationCountryCard(DestinationCard):
    def __init__(self, dest1, dest2, points, ctype=""):
        super().__init__(dest1, dest2, points)
        self.type = ctype

    def setType(self, ctype):
        self.type = ctype

    def __str__(self):
        return f"{self.destinations} {self.points} {self.type}"


class Player:
    def __init__(self, hand, number_of_trains, points):
        self.hand = hand
        self.hand_destination_cards = []
        self.number_of_trains = number_of_trains
        self.points = points
        self.graph = nx.Graph()
        self.choosing_destination_cards = False
        self.drawing_train_cards = False

    def copy(self):
        hand_copy = {
            key: list(val) if isinstance(val, list) else val
            for key, val in self.hand.items()
        }
        player_copy = Player(hand_copy, self.number_of_trains, self.points)
        player_copy.hand_destination_cards = self.hand_destination_cards[:]
        player_copy.choosing_destination_cards = self.choosing_destination_cards
        player_copy.drawing_train_cards = self.drawing_train_cards
        player_copy.graph = self.graph.copy()
        return player_copy

    def print_destination_cards(self):
        for card in self.hand_destination_cards:
            print(card)


class Move:
    def __init__(self, fref, args):
        self.function = fref
        self.args = args


class CardManager:
    def __init__(self, cardlist):
        self.deck = cardlist
        self.discard_pile = {}

    def __len__(self):
        return len(self.deck)

    def copy(self):
        manager = CardManager(self.deck.copy())
        manager.discard_pile = self.discard_pile.copy()
        return manager

    def draw_card(self):
        if sum(self.deck.values()) == 0:
            self.reshuffle()
        card = randomCard(self.deck)
        self.deck[card] -= 1
        return card

    def discard(self, card):
        if isinstance(card, dict):
            for item, count in card.items():
                if count > 0:
                    self.discard_pile[item] = self.discard_pile.get(item, 0) + count
        elif isinstance(card, list):
            for item in card:
                self.discard_pile[item] = self.discard_pile.get(item, 0) + 1
        else:
            self.discard_pile[card] = self.discard_pile.get(card, 0) + 1

    def reshuffle(self):
        self.deck = self.discard_pile.copy()
        self.discard_pile = {}


class Board:
    def __init__(self, board_graph):
        self.graph = board_graph

    def copy(self):
        return Board(self.graph.copy())

    def get_connection(self, city1, city2, color=None):
        edge = self.graph.get_edge_data(city1, city2)
        if edge is None:
            return None
        if color is None:
            return edge

        target_color = color.upper()
        for option in edge.values():
            if option["color"].upper() == target_color:
                return option

        return None

    def get_free_connection(
        self, city1, city2, color, number_of_players=2, special_variant=False
    ):
        connections = self.get_connection(city1, city2)
        if connections is None:
            return None

        locked = (
            number_of_players < 4 or (number_of_players == 3 and special_variant)
        ) and any(conn["owner"] != -1 for conn in connections.values())
        if locked:
            return None

        target_color = color.upper()
        for conn in connections.values():
            if conn["owner"] == -1 and conn["color"].upper() in {target_color, "GRAY"}:
                return conn

        return None


class Game:
    def __init__(
        self,
        board,
        point_table,
        destination_deck,
        train_deck,
        players,
        current_player,
        variants=None,
    ):
        active_variants = (
            list(DEFAULT_USA_VARIANTS) if variants is None else list(variants)
        )
        self.board = board
        self.point_table = point_table
        self.destination_deck = CardManager(destination_deck)
        self.train_deck = CardManager(train_deck)
        self.train_cards_face_up = emptyCardDict()
        self.number_of_players = len(players)
        self.players = players
        self.current_player = current_player
        self.who_went_first = current_player
        self.players_choosing_destination_cards = False
        self.last_turn_player = -1
        self.moves_reference = {}
        self.game_over = False

        self.destination_deck_draw_rules = active_variants[0:4]
        self.longest_route_variant = active_variants[4]
        self.globetrotter_variant = active_variants[5]
        self.europe_variant = active_variants[6]
        self.switzerland_variant = active_variants[7]
        self.nordic_countries_variant = active_variants[8]
        self.india_variant = active_variants[9]
        self.asia_variant = active_variants[18]

        self.number_of_current_draws = 0
        self.number_of_train_cards_first_turn = active_variants[10]
        self.number_of_face_up_train_cards = active_variants[11]
        self.limit_of_face_up_wild_cards = active_variants[12]
        self.number_of_cards_drawn_on_underground = active_variants[13]
        self.number_of_leftover_trains_to_end_game = active_variants[14]
        self.amount_of_points_longest_route = active_variants[15]
        self.amount_of_points_globetrotter = active_variants[16]
        self.number_of_cards_draw_per_turn = active_variants[17]

    def __getstate__(self):
        return self.__dict__

    def __setstate__(self, state):
        self.__dict__.update(state)

    def set_moves_reference(self):
        self.moves_reference["chooseDestinationCards"] = (
            self.move_choose_destination_cards
        )
        self.moves_reference["claimRoute"] = self.move_claimRoute
        self.moves_reference["drawDestinationCards"] = self.move_drawDestinationCards
        self.moves_reference["drawTrainCard"] = self.move_drawTrainCard

    def copy(self):
        copy_players = [player.copy() for player in self.players]
        variants = [
            *self.destination_deck_draw_rules,
            self.longest_route_variant,
            self.globetrotter_variant,
            self.europe_variant,
            self.switzerland_variant,
            self.nordic_countries_variant,
            self.india_variant,
            self.number_of_train_cards_first_turn,
            self.number_of_face_up_train_cards,
            self.limit_of_face_up_wild_cards,
            self.number_of_cards_drawn_on_underground,
            self.number_of_leftover_trains_to_end_game,
            self.amount_of_points_longest_route,
            self.amount_of_points_globetrotter,
            self.number_of_cards_draw_per_turn,
            self.asia_variant,
        ]
        game_copy = Game(
            self.board.copy(),
            self.point_table,
            {},
            {},
            copy_players,
            self.current_player,
            variants,
        )
        game_copy.set_moves_reference()
        game_copy.destination_deck = self.destination_deck.copy()
        game_copy.train_deck = self.train_deck.copy()
        game_copy.players_choosing_destination_cards = (
            self.players_choosing_destination_cards
        )
        game_copy.last_turn_player = self.last_turn_player
        game_copy.who_went_first = self.who_went_first
        game_copy.game_over = self.game_over
        game_copy.number_of_current_draws = self.number_of_current_draws
        game_copy.train_cards_face_up = self.train_cards_face_up.copy()
        return game_copy

    def setup(self):
        self.set_moves_reference()

        if self.europe_variant:
            for player in self.players:
                dest_hand = player.hand.setdefault("destination", [])
                card = random.choice(self.destination_deck.deck["long_routes"])
                dest_hand.append(card)
                self.destination_deck.deck["long_routes"].remove(card)
            self.destination_deck.deck["long_routes"] = 0

        for player in self.players:
            for _ in range(self.number_of_train_cards_first_turn):
                player.hand[self.draw_card(self.train_deck)] += 1
            dest_hand = player.hand.setdefault("destination", [])
            for _ in range(self.destination_deck_draw_rules[0]):
                dest_hand.append(self.draw_card(self.destination_deck))
            player.choosing_destination_cards = True

        self.current_player = random.randrange(self.number_of_players)
        self.who_went_first = self.current_player
        self.players_choosing_destination_cards = True

        for _ in range(self.number_of_face_up_train_cards):
            self.addFaceUpTrainCard()

    def draw_card(self, deck):
        card = deck.draw_card()
        if deck == self.train_deck and sum(self.train_deck.deck.values()) == 0:
            self.train_deck.reshuffle()
        return card

    def discard_cards(self, player_index, cards):
        for card in cards:
            self.train_deck.discard(card)
            self.players[player_index].hand[card] -= 1

    def addFaceUpTrainCard(self, _resets=0):
        total_available = sum(self.train_deck.deck.values()) + sum(
            self.train_deck.discard_pile.values()
        )
        if total_available <= 0:
            return

        card = self.draw_card(self.train_deck)
        self.train_cards_face_up[card] = self.train_cards_face_up.get(card, 0) + 1

        if (
            sum(self.train_cards_face_up.values()) == self.number_of_face_up_train_cards
            and self.train_cards_face_up.get("wild", 0)
            >= self.limit_of_face_up_wild_cards + 1
            and _resets < 10
        ):
            remaining = sum(self.train_deck.deck.values()) + sum(
                self.train_deck.discard_pile.values()
            )
            if remaining > self.number_of_face_up_train_cards:
                self.train_deck.discard(self.train_cards_face_up)
                self.train_cards_face_up = emptyCardDict()
                for _ in range(self.number_of_face_up_train_cards):
                    self.addFaceUpTrainCard(_resets + 1)

    def next_players_turn(self):
        self.current_player = (self.current_player + 1) % self.number_of_players

    def list_pending_destination_cards(self, player_index):
        return self.players[player_index].hand["destination"]

    def move_choose_destination_cards(self, args):
        self.choose_destination_cards(args[0], args[1])

    def choose_destination_cards(self, player, cards):
        was_initial_setup = self.players_choosing_destination_cards
        min_num_cards = (
            self.destination_deck_draw_rules[1]
            if was_initial_setup
            else self.destination_deck_draw_rules[3]
        )

        if len(cards) < min_num_cards:
            return

        self.players[player].hand["destination"] = []
        self.players[player].hand_destination_cards.extend(cards)
        self.players[player].choosing_destination_cards = False

        if was_initial_setup and not any(
            p.choosing_destination_cards for p in self.players
        ):
            self.players_choosing_destination_cards = False

        if not was_initial_setup:
            self.next_players_turn()

    def checkPlayerHandRequirements(
        self, player_index, number_of_cards, color, ferries, special_nordic_route=False
    ):
        card_count = self.players[player_index].hand
        total_hand_cards = sum(
            count for count in card_count.values() if isinstance(count, int)
        )
        if total_hand_cards < number_of_cards:
            return False

        color = color.lower()
        total = card_count.get(color, 0)

        if not self.switzerland_variant and not self.nordic_countries_variant:
            if color != "wild":
                total += card_count.get("wild", 0)
            if color not in card_count and color != "wild":
                color = "wild"

        if special_nordic_route:
            total += (total_hand_cards - total) // 4

        if ferries > 0 and card_count.get("wild", 0) < ferries:
            return False
        if total < number_of_cards - ferries:
            return False

        cards_to_use = ["wild"] * ferries
        remaining = number_of_cards - ferries

        if remaining > 0 and color in card_count:
            color_used = min(remaining, card_count[color])
            cards_to_use.extend([color] * color_used)
            remaining -= color_used

        if remaining > 0:
            if special_nordic_route:
                self._append_nordic_extra_cards(card_count, cards_to_use, remaining)
            else:
                cards_to_use.extend(["wild"] * remaining)

        return cards_to_use

    @staticmethod
    def _append_nordic_extra_cards(card_count, cards_to_use, remaining):
        extra_needed = 4 * remaining
        start_len = len(cards_to_use)

        if card_count.get("wild", 0) > 0:
            wild_used = min(extra_needed, card_count["wild"])
            cards_to_use.extend(["wild"] * wild_used)

        while len(cards_to_use) - start_len < extra_needed:
            candidates = {
                key: count
                for key, count in card_count.items()
                if isinstance(count, int) and key not in cards_to_use and count > 0
            }
            if not candidates:
                break
            next_color = min(candidates, key=candidates.get)
            still_needed = extra_needed - (len(cards_to_use) - start_len)
            used = min(still_needed, candidates[next_color])
            cards_to_use.extend([next_color] * used)

    def move_claimRoute(self, args):
        return self.claimRoute(args[0], args[1], args[2])

    def _resolve_underground_cards(self, route_color, cards_needed):
        total_available = sum(self.train_deck.deck.values()) + sum(
            self.train_deck.discard_pile.values()
        )
        draw_count = min(self.number_of_cards_drawn_on_underground, total_available)
        extra_weight = 0
        target_color = route_color.lower()

        for _ in range(draw_count):
            card = self.draw_card(self.train_deck)
            if card.lower() in {target_color, "wild"}:
                extra_weight += 1
            self.train_deck.discard(card)

        if sum(self.train_deck.deck.values()) == 0:
            self.train_deck.reshuffle()

        if extra_weight == 0:
            return True

        hand = self.players[self.current_player].hand
        color_in_hand = hand[target_color]
        total_usable = color_in_hand + (hand["wild"] if target_color != "wild" else 0)
        if len(cards_needed) + extra_weight > total_usable:
            return False

        extra_from_color = min(extra_weight, max(0, color_in_hand - len(cards_needed)))
        cards_needed.extend([target_color] * extra_from_color)
        cards_needed.extend(["wild"] * (extra_weight - extra_from_color))
        return True

    def claimRoute(self, city1, city2, color):
        edge = self.board.get_free_connection(
            city1,
            city2,
            color,
            self.number_of_players,
            self.switzerland_variant or self.nordic_countries_variant,
        )
        if edge is None or edge["owner"] != -1:
            return False

        if color.lower() == "wild" and (
            self.switzerland_variant or self.nordic_countries_variant
        ):
            return False

        route_color = edge["color"] if edge["color"] != "GRAY" else color
        special_nordic_route = self.nordic_countries_variant and {
            city1.lower(),
            city2.lower(),
        } == {"murmansk", "lieksa"}

        cards_needed = self.checkPlayerHandRequirements(
            self.current_player,
            edge["weight"],
            route_color,
            edge["ferries"],
            special_nordic_route,
        )
        current_player = self.players[self.current_player]
        if (
            not cards_needed
            or current_player.number_of_trains < edge["weight"] + edge["mountain"]
        ):
            return False

        can_claim = (
            self._resolve_underground_cards(route_color, cards_needed)
            if edge["underground"]
            else True
        )
        if can_claim:
            self.discard_cards(self.current_player, cards_needed)
            current_player.number_of_trains -= edge["weight"]
            edge["owner"] = self.current_player
            current_player.points += self.point_table[edge["weight"]]
            if edge["mountain"] != 0:
                current_player.number_of_trains -= edge["mountain"]
                current_player.points += edge["mountain"] * 2
            current_player.graph.add_edge(city1, city2, weight=edge["weight"])

        if (
            self.last_turn_player == -1
            and current_player.number_of_trains
            <= self.number_of_leftover_trains_to_end_game
        ):
            self.last_turn_player = self.current_player

        self.next_players_turn()
        return True

    def move_drawDestinationCards(self, _args):
        return self.drawDestinationCards()

    def drawDestinationCards(self):
        remaining = sum(self.destination_deck.deck.values())
        if remaining == 0:
            return False

        draw_count = min(self.destination_deck_draw_rules[2], remaining)
        dest_hand = self.players[self.current_player].hand.setdefault("destination", [])
        for _ in range(draw_count):
            dest_hand.append(self.draw_card(self.destination_deck))

        self.players[self.current_player].choosing_destination_cards = True
        return True

    def move_drawTrainCard(self, card):
        return self.drawTrainCard(card)

    def drawTrainCard(self, card):
        if sum(self.train_deck.deck.values()) == 0:
            self.train_deck.reshuffle()

        current = self.players[self.current_player]
        if (
            not self.switzerland_variant
            and not self.nordic_countries_variant
            and self.number_of_current_draws + 1 < self.number_of_cards_draw_per_turn
            and card == "wild"
            and self.train_cards_face_up.get("wild", 0) > 0
            and not current.drawing_train_cards
        ):
            current.hand["wild"] += 1
            self.train_cards_face_up["wild"] -= 1
            self.number_of_current_draws += 2
            self.addFaceUpTrainCard()

            if self.number_of_current_draws == self.number_of_cards_draw_per_turn:
                self.number_of_current_draws = 0
                self.next_players_turn()
            elif self.number_of_current_draws + 1 == self.number_of_cards_draw_per_turn:
                current.drawing_train_cards = True

            return True

        drawn = False
        if card == "top" and sum(self.train_deck.deck.values()) > 0:
            current.hand[self.draw_card(self.train_deck)] += 1
            self.number_of_current_draws += 1
            drawn = True
        elif self.train_cards_face_up.get(card, 0) > 0:
            current.hand[card] += 1
            self.train_cards_face_up[card] -= 1
            self.number_of_current_draws += 1
            self.addFaceUpTrainCard()
            drawn = True

        if not drawn:
            return False

        deck_empty = sum(self.train_deck.deck.values()) == 0
        table_empty = sum(self.train_cards_face_up.values()) == 0
        if (card == "top" and deck_empty) or (deck_empty and table_empty):
            current.drawing_train_cards = False
            self.number_of_current_draws = 0
            self.next_players_turn()
            return True

        if current.drawing_train_cards:
            current.drawing_train_cards = False
            self.number_of_current_draws = 0
            self.next_players_turn()
        elif self.number_of_current_draws + 1 == self.number_of_cards_draw_per_turn:
            current.drawing_train_cards = True

        return True

    def make_move(self, move, args):
        was_last_turn = self.current_player == self.last_turn_player

        if (
            not self.players[self.current_player].choosing_destination_cards
            or move == "chooseDestinationCards"
        ):
            if move == "chooseDestinationCards":
                self.move_choose_destination_cards(args)
            elif move == "claimRoute":
                self.move_claimRoute(args)
            elif move == "drawDestinationCards":
                self.move_drawDestinationCards(args)
            elif move == "drawTrainCard":
                self.move_drawTrainCard(args)
            else:
                move(args)

        if was_last_turn and self.current_player != self.last_turn_player:
            self.calculatePoints()
            self.game_over = True
            return sorted(self.players, key=comparePlayerKey)

        return None

    def player_graph(self, player):
        return self.players[player].graph

    def player_plus_free_graph(self, player):
        graph = nx.Graph()
        for node1, neighbors in self.board.graph.adj.items():
            for node2, edges in neighbors.items():
                for edge in edges.values():
                    if edge["owner"] in {player, -1}:
                        graph.add_edge(node1, node2, weight=edge["weight"])
        return graph

    @staticmethod
    def _available_country_nodes(player_graph):
        return {
            country: [node for node in nodes if node in player_graph]
            for country, nodes in COUNTRY_NODES.items()
        }

    def _score_country_destination(self, player_graph, destination):
        available_nodes = self._available_country_nodes(player_graph)
        max_points = 0
        best_possible = max(destination.points)
        start_city, targets = destination.destinations

        if destination.type == "city" and start_city in player_graph:
            for country, nodes in available_nodes.items():
                if country not in targets:
                    continue
                if any(nx.has_path(player_graph, start_city, node) for node in nodes):
                    pts = destination.points[targets.index(country)]
                    max_points = max(max_points, pts)
                if max_points == best_possible:
                    break
        elif destination.type == "country":
            for start_node in available_nodes.get(start_city, ()):
                for country, nodes in available_nodes.items():
                    if country == start_city or country not in targets:
                        continue
                    if any(
                        nx.has_path(player_graph, start_node, node) for node in nodes
                    ):
                        pts = destination.points[targets.index(country)]
                        max_points = max(max_points, pts)
                    if max_points == best_possible:
                        break

        if max_points > 0:
            return max_points, True
        return -min(destination.points), False

    def _has_mandala(self, player_graph, city1, city2):
        copy_graph = player_graph.copy()
        path = nx.shortest_path(player_graph, city1, city2)
        for i in range(len(path) - 1):
            copy_graph.remove_edge(path[i], path[i + 1])
        return nx.has_path(copy_graph, city1, city2)

    def calculatePoints(self):
        longest_route_value = None
        longest_route_players = []
        max_destinations_completed = 0
        globetrotter_players = []
        asia_route_value = None
        asia_route_players = []

        for player_index, player in enumerate(self.players):
            player_graph = self.player_graph(player_index)
            completed_count = 0
            mandala_count = 0

            for destination in player.hand_destination_cards:
                if getattr(destination, "type", ""):
                    delta, completed = self._score_country_destination(
                        player_graph, destination
                    )
                    player.points += delta
                    completed_count += int(completed)
                    continue

                city1, city2 = destination.destinations
                if (
                    city1 in player_graph
                    and city2 in player_graph
                    and nx.has_path(player_graph, city1, city2)
                ):
                    player.points += destination.points
                    completed_count += 1
                    if self.india_variant and self._has_mandala(
                        player_graph, city1, city2
                    ):
                        mandala_count += 1
                else:
                    player.points -= destination.points

            if self.india_variant and mandala_count > 0:
                player.points += MANDALA_BONUS.get(mandala_count, 40)

            if self.globetrotter_variant:
                if completed_count > max_destinations_completed:
                    max_destinations_completed = completed_count
                    globetrotter_players = [player_index]
                elif completed_count == max_destinations_completed:
                    globetrotter_players.append(player_index)

            if self.longest_route_variant:
                route_lengths = [
                    self.findMaxWeightSumForNode(player_graph, node, [])
                    for node in player_graph.nodes()
                ]
                best_length = max(route_lengths, default=0)
                if longest_route_value is None or best_length > longest_route_value:
                    longest_route_value = best_length
                    longest_route_players = [player_index]
                elif best_length == longest_route_value:
                    longest_route_players.append(player_index)

            if self.asia_variant:
                visited_counts = [
                    len(self.findMaxNodesVistiedForNode(player_graph, node, []))
                    for node in player_graph.nodes()
                ]
                best_asia = max(visited_counts, default=0)
                if asia_route_value is None or best_asia > asia_route_value:
                    asia_route_value = best_asia
                    asia_route_players = [player_index]
                elif best_asia == asia_route_value:
                    asia_route_players.append(player_index)

        if self.globetrotter_variant:
            for player_index in globetrotter_players:
                self.players[player_index].points += self.amount_of_points_globetrotter

        if self.longest_route_variant:
            for player_index in longest_route_players:
                self.players[player_index].points += self.amount_of_points_longest_route

        if self.asia_variant:
            for player_index in asia_route_players:
                self.players[player_index].points += 10

    def returnCurrentPoints(self, player):
        player_graph = self.player_graph(self.players.index(player))
        for destination in player.hand_destination_cards:
            city1, city2 = destination.destinations
            if (
                city1 in player_graph
                and city2 in player_graph
                and nx.has_path(player_graph, city1, city2)
            ):
                player.points += destination.points
            else:
                player.points -= destination.points

    def findMaxWeightSumForNode(self, graph, source, list_of_visited_edges):
        temp_edges = [
            edge
            for edge in graph.edges()
            if edge not in list_of_visited_edges and source in edge
        ]
        if not temp_edges:
            return 0

        results = []
        for x, y in temp_edges:
            next_node = x if source == y else y
            results.append(
                self.findMaxWeightSumForNode(
                    graph, next_node, [*list_of_visited_edges, (x, y)]
                )
                + graph[x][y]["weight"]
            )
        return max(results)

    def findMaxNodesVistiedForNode(self, graph, source, list_of_visited_edges):
        temp_edges = [
            edge
            for edge in graph.edges()
            if edge not in list_of_visited_edges and source in edge
        ]
        if not temp_edges:
            return set()

        results = []
        for x, y in temp_edges:
            next_node = x if source == y else y
            results.append(
                self.findMaxNodesVistiedForNode(
                    graph, next_node, [*list_of_visited_edges, (x, y)]
                ).union((x, y))
            )
        return max(results, key=len)

    def get_possible_moves(self, player_index):
        if self.players_choosing_destination_cards:
            return self._destination_choice_moves(
                player_index, self.destination_deck_draw_rules[1]
            )

        player = self.players[player_index]
        if player.choosing_destination_cards:
            return self._destination_choice_moves(
                player_index, self.destination_deck_draw_rules[3]
            )

        if player.drawing_train_cards:
            return self._second_draw_moves()

        pmoves = self._claim_route_moves(player_index)
        if sum(self.destination_deck.deck.values()) > 0:
            pmoves.append(Move("drawDestinationCards", []))
        if (
            sum(self.train_deck.deck.values())
            + sum(self.train_deck.discard_pile.values())
            > 0
        ):
            pmoves.append(Move("drawTrainCard", "top"))
        pmoves.extend(
            Move("drawTrainCard", card)
            for card, count in self.train_cards_face_up.items()
            if count > 0
        )
        return pmoves

    def _destination_choice_moves(self, player_index, min_cards):
        dest_card_set = self.list_pending_destination_cards(player_index)
        return [
            Move("chooseDestinationCards", [player_index, list(cardset)])
            for size in range(min_cards, len(dest_card_set) + 1)
            for cardset in itertools.combinations(dest_card_set, size)
        ]

    def _second_draw_moves(self):
        pmoves = []
        if (
            sum(self.train_deck.deck.values())
            + sum(self.train_deck.discard_pile.values())
            > 0
        ):
            pmoves.append(Move("drawTrainCard", "top"))

        allow_wild = self.switzerland_variant or self.nordic_countries_variant
        pmoves.extend(
            Move("drawTrainCard", card)
            for card, count in self.train_cards_face_up.items()
            if count > 0 and (allow_wild or card != "wild")
        )
        return pmoves

    def _claim_route_moves(self, player_index):
        pmoves = []
        visited = set()
        trains_left = self.players[player_index].number_of_trains
        special_variant = self.switzerland_variant or self.nordic_countries_variant

        for city1, city2 in self.board.graph.edges():
            pair = frozenset((city1, city2))
            if pair in visited:
                continue
            visited.add(pair)

            special_nordic = self.nordic_countries_variant and {
                city1.lower(),
                city2.lower(),
            } == {"murmansk", "lieksa"}

            for color in TRAIN_COLORS:
                edge = self.board.get_free_connection(
                    city1, city2, color, self.number_of_players, special_variant
                )
                if (
                    edge is not None
                    and trains_left >= edge["weight"] + edge["mountain"]
                    and self.checkPlayerHandRequirements(
                        player_index,
                        edge["weight"],
                        color,
                        edge["ferries"],
                        special_nordic,
                    )
                ):
                    pmoves.append(Move("claimRoute", [city1, city2, color]))

        return pmoves

    def printScoring(self, pnum):
        player = self.players[pnum]
        player_graph = self.player_graph(pnum)

        for destination in player.hand_destination_cards:
            if getattr(destination, "type", ""):
                _, completed = self._score_country_destination(
                    player_graph, destination
                )
            else:
                city1, city2 = destination.destinations
                completed = (
                    city1 in player_graph
                    and city2 in player_graph
                    and nx.has_path(player_graph, city1, city2)
                )

            if completed:
                print(
                    f"{destination.destinations} was completed! +{destination.points}"
                )
            else:
                print(
                    f"{destination.destinations} was not completed! -{destination.points}"
                )

        visited = set()
        for node1, neighbors in self.board.graph.adj.items():
            for node2, edges in neighbors.items():
                pair = frozenset((node1, node2))
                if pair in visited:
                    continue
                for edge in edges.values():
                    if edge["owner"] == pnum:
                        visited.add(pair)
                        print(f"{node1}, {node2}: +{self.point_table[edge['weight']]}")

    def getDCardScore(self, pnum):
        rscore = 0
        player_graph = self.player_graph(pnum)
        for destination in self.players[pnum].hand_destination_cards:
            city1, city2 = destination.destinations
            if (
                city1 in player_graph
                and city2 in player_graph
                and nx.has_path(player_graph, city1, city2)
            ):
                rscore += destination.points
            else:
                rscore -= destination.points
        return rscore

    def getUnclaimedRoutes(self):
        unclaimed = set()
        visited = set()
        special_variant = self.switzerland_variant or self.nordic_countries_variant

        for city1, city2 in self.board.graph.edges():
            pair = frozenset((city1, city2))
            if pair in visited:
                continue
            visited.add(pair)

            if any(
                self.board.get_free_connection(
                    city1, city2, color, self.number_of_players, special_variant
                )
                is not None
                for color in TRAIN_COLORS
            ):
                unclaimed.add((city1, city2))

        return unclaimed

    def winner(self):
        max_points = max(player.points for player in self.players)
        return [
            index
            for index, player in enumerate(self.players)
            if player.points == max_points
        ]
