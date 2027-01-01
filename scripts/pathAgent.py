import pickle
import queue
import random
from pathlib import Path

import networkx as nx

COUNTRY_REFERENCE = {
    "FRANCE": ["FRANCEA", "FRANCEB", "FRANCEC", "FRANCED"],
    "ITALIA": ["ITALIAA", "ITALIAB", "ITALIAC", "ITALIAD", "ITALIAE"],
    "OSTERREICH": ["OSTERREICHA", "OSTERREICHB", "OSTERREICHC"],
    "DEUTSCHLAND": [
        "DEUTSCHLANDA",
        "DEUTSCHLANDB",
        "DEUTSCHLANDC",
        "DEUTSCHLANDD",
        "DEUTSCHLANDE",
    ],
}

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


class PathAgent:
    def decide(self, game, pnum):
        possible_moves = game.get_possible_moves(pnum)

        if not possible_moves:
            with Path("disaster.go").open("wb") as file:
                pickle.dump(game, file)
            return None

        if possible_moves[0].function == "chooseDestinationCards":
            target_count = game.destination_deck_draw_rules[0]
            for move in possible_moves:
                if len(move.args[1]) == target_count:
                    return move
            return max(possible_moves, key=lambda move: len(move.args[1]))

        player_graph = game.player_graph(pnum)
        list_of_destinations = self.destinations_not_complete(
            game.players[pnum].hand_destination_cards, player_graph
        )

        joint_graph = self.free_routes_graph(game.board.graph, game.number_of_players)
        player_edges = {frozenset(edge) for edge in player_graph.edges()}
        for city1, city2 in player_graph.edges():
            joint_graph.add_edge(city1, city2, weight=0, color="none")

        paths_to_take = self._collect_destination_paths(
            game, pnum, list_of_destinations, joint_graph, player_edges
        )

        free_connections_graph = self.free_routes_graph(
            game.board.graph, game.number_of_players
        )

        if not paths_to_take:
            trains_left = game.players[pnum].number_of_trains
            for node1, neighbors in free_connections_graph.adj.items():
                for node2, edges in neighbors.items():
                    for edge in edges.values():
                        if edge["weight"] <= trains_left:
                            paths_to_take.append(
                                (game.point_table[edge["weight"]], node1, node2)
                            )

        claim_move, first_max_color = self._select_claim_move(
            game, pnum, possible_moves, free_connections_graph, paths_to_take
        )
        if claim_move is not None:
            return claim_move

        return self._select_draw_or_fallback_move(
            game, possible_moves, first_max_color
        )

    def _collect_destination_paths(
        self, game, pnum, list_of_destinations, joint_graph, player_edges
    ):
        paths_to_take = []
        seen_edges = set()
        trains_left = game.players[pnum].number_of_trains

        for destination in list_of_destinations:
            path = self._find_destination_path(joint_graph, destination)
            dest_points = (
                destination["points"]
                if isinstance(destination["points"], int)
                else max(destination["points"])
            )

            for i in range(len(path) - 1):
                city1, city2 = path[i], path[i + 1]
                edge_pair = frozenset((city1, city2))
                if edge_pair in player_edges or edge_pair in seen_edges:
                    continue

                board_edges = game.board.graph.get_edge_data(city1, city2)
                if not board_edges:
                    continue

                weight = next(iter(board_edges.values()))["weight"]
                if weight <= trains_left:
                    priority = -(game.point_table[weight] + 2 * dest_points)
                    paths_to_take.append((priority, city1, city2))
                    seen_edges.add(edge_pair)

        return paths_to_take

    @staticmethod
    def _find_destination_path(joint_graph, destination):
        city1, city2 = destination["city1"], destination["city2"]
        dest_type = destination.get("type")

        if dest_type == "city":
            if city1 not in joint_graph:
                return []
            for idx, country in enumerate(city2):
                for node in COUNTRY_REFERENCE.get(country, ()):
                    if node in joint_graph and nx.has_path(joint_graph, city1, node):
                        if isinstance(destination["points"], list):
                            destination["points"] = destination["points"][idx]
                        return nx.shortest_path(joint_graph, city1, node)
            return []

        if dest_type == "country":
            for node1 in COUNTRY_REFERENCE.get(city1, ()):
                if node1 not in joint_graph:
                    continue
                for idx, country2 in enumerate(city2):
                    for node2 in COUNTRY_REFERENCE.get(country2, ()):
                        if node2 in joint_graph and nx.has_path(
                            joint_graph, node1, node2
                        ):
                            if isinstance(destination["points"], list):
                                destination["points"] = destination["points"][idx]
                            return nx.shortest_path(joint_graph, node1, node2)
            return []

        if (
            city1 in joint_graph
            and city2 in joint_graph
            and nx.has_path(joint_graph, city1, city2)
        ):
            return nx.shortest_path(joint_graph, city1, city2)

        return []

    @staticmethod
    def _select_claim_move(
        game, pnum, possible_moves, free_connections_graph, paths_to_take
    ):
        priority_queue = queue.PriorityQueue()
        for path in paths_to_take:
            priority_queue.put(path)

        hand = game.players[pnum].hand
        first_max_color = None

        while not priority_queue.empty():
            _, city1, city2 = priority_queue.get()
            edges = free_connections_graph.get_edge_data(city1, city2)
            if not edges:
                continue

            colors = [edge["color"] for edge in edges.values()]
            if "GRAY" in colors:
                colors = list(TRAIN_COLORS)

            max_color = max(colors, key=lambda color: hand.get(color.lower(), 0))
            if first_max_color is None:
                first_max_color = max_color

            target_pair = {city1, city2}
            moves_available = [
                move
                for move in possible_moves
                if move.function == "claimRoute"
                and {move.args[0], move.args[1]} == target_pair
            ]
            if not moves_available:
                continue

            for move in moves_available:
                if move.args[2].upper() == max_color.upper():
                    return move, first_max_color

            return moves_available[0], first_max_color

        return None, first_max_color

    @staticmethod
    def _select_draw_or_fallback_move(game, possible_moves, first_max_color):
        has_train_deck = sum(game.train_deck.deck.values()) > 0
        draw_moves = [
            move for move in possible_moves if move.function == "drawTrainCard"
        ]

        if has_train_deck:
            top_draw = None
            for move in draw_moves:
                card = move.args.lower()
                if first_max_color is not None and card == first_max_color.lower():
                    return move
                if card == "top":
                    top_draw = move
            if top_draw is not None:
                return top_draw

        preferred_card = "top" if has_train_deck else "wild"
        for move in draw_moves:
            if move.args.lower() == preferred_card:
                return move

        return random.choice(possible_moves)

    @classmethod
    def destinations_not_complete(cls, destination_cards, graph):
        result = []
        for card in destination_cards:
            if cls._is_destination_solved(card, graph):
                continue

            city1, city2 = card.destinations
            entry = {"city1": city1, "city2": city2, "points": card.points}
            if hasattr(card, "type"):
                entry["type"] = card.type
            result.append(entry)

        return result

    @staticmethod
    def _is_destination_solved(card, graph):
        city1, city2 = card.destinations
        card_type = getattr(card, "type", None)

        if card_type == "city":
            return city1 in graph and any(
                node in graph and nx.has_path(graph, city1, node)
                for country in city2
                for node in COUNTRY_REFERENCE.get(country, ())
            )

        if card_type == "country":
            return any(
                node1 in graph
                and node2 in graph
                and nx.has_path(graph, node1, node2)
                for node1 in COUNTRY_REFERENCE.get(city1, ())
                for country2 in city2
                for node2 in COUNTRY_REFERENCE.get(country2, ())
            )

        return (
            city1 in graph
            and city2 in graph
            and nx.has_path(graph, city1, city2)
        )

    @staticmethod
    def free_routes_graph(graph, number_of_players):
        free_graph = nx.MultiGraph()
        visited_nodes = set()

        for node1, neighbors in graph.adj.items():
            for node2, edges in neighbors.items():
                if node2 in visited_nodes:
                    continue

                locked = number_of_players < 4 and any(
                    edge["owner"] != -1 for edge in edges.values()
                )
                if locked:
                    continue

                for edge in edges.values():
                    if edge["owner"] == -1:
                        free_graph.add_edge(
                            node1,
                            node2,
                            weight=edge["weight"],
                            color=edge["color"],
                        )

            visited_nodes.add(node1)

        return free_graph