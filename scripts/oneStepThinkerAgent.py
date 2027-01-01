import operator
import random

import networkx as nx


class OneStepThinkerAgent:
    def __init__(self):
        self.current_objective_route = None
        self.current_objective_color = None
        self.players_previous_points = -1

    def decide(self, game, pnum):
        possible_moves = game.get_possible_moves(pnum)

        if game.players_choosing_destination_cards:
            target_count = game.destination_deck_draw_rules[0]
            for move in possible_moves:
                if len(move.args[1]) == target_count:
                    return move
            return possible_moves[0]

        if possible_moves[0].function == "chooseDestinationCards":
            self.players_previous_points = -1
            return self.choose_destinations(possible_moves, game, pnum)

        move_draw_dest = None
        claim_route_moves = []
        draw_train_card_moves = []

        for move in possible_moves:
            if move.function == "drawDestinationCards":
                move_draw_dest = move
            elif move.function == "claimRoute":
                claim_route_moves.append(move)
            elif move.function == "drawTrainCard":
                draw_train_card_moves.append(move)

        total_current_points = sum(player.points for player in game.players)
        if self.players_previous_points < total_current_points:
            city1, city2, color = self.generate_game_plan(game, pnum)
            self.current_objective_route = [city1, city2]
            self.current_objective_color = color
            self.players_previous_points = total_current_points

        if self.current_objective_color == "drawDestination":
            self.players_previous_points = -1
            if move_draw_dest is not None:
                return move_draw_dest
        elif self.current_objective_color is not None:
            objective_move = self._select_objective_move(
                game, pnum, claim_route_moves, draw_train_card_moves
            )
            if objective_move is not None:
                return objective_move

        if draw_train_card_moves:
            return random.choice(draw_train_card_moves)
        if claim_route_moves:
            return random.choice(claim_route_moves)

        return random.choice(possible_moves)

    def _select_objective_move(
        self, game, pnum, claim_route_moves, draw_train_card_moves
    ):
        target_cities = set(self.current_objective_route)
        for move in claim_route_moves:
            if {move.args[0], move.args[1]} == target_cities:
                return move

        if self.current_objective_color.lower() != "gray":
            desired_color = self.current_objective_color.lower()
        else:
            hand_colors = {
                color: count
                for color, count in game.players[pnum].hand.items()
                if color not in ("destination", "wild")
            }
            desired_color = max(hand_colors.items(), key=operator.itemgetter(1))[
                0
            ].lower()

        draw_top_move = None
        draw_wild_move = None
        for move in draw_train_card_moves:
            card = move.args.lower()
            if card == desired_color:
                return move
            if card == "wild":
                draw_wild_move = move
            elif card == "top":
                draw_top_move = move

        return draw_wild_move or draw_top_move

    def choose_destinations(self, moves, game, pnum):
        best_score = 0.0
        best_move = None
        least_worst_points = None
        least_worst_move = moves[0]
        joint_graph = self.joint_graph(game, pnum)
        available_trains = game.players[pnum].number_of_trains

        for move in moves:
            current_move_value = 0.0
            trains_needed = 0.0
            points = 0

            for dest in move.args[1]:
                value, needed = self.calculate_value(
                    dest.destinations, dest.points, joint_graph
                )
                current_move_value += value
                trains_needed += needed
                points += dest.points

            if least_worst_points is None or points < least_worst_points:
                least_worst_points = points
                least_worst_move = move

            if trains_needed <= available_trains:
                total = (
                    current_move_value / trains_needed
                    if trains_needed > 0
                    else float("inf")
                )
                if total > best_score:
                    best_score = total
                    best_move = move

        return best_move if best_move is not None else least_worst_move

    @staticmethod
    def calculate_value(cities, points, graph):
        city1, city2 = cities[0], cities[1]
        if (
            city1 not in graph
            or city2 not in graph
            or not nx.has_path(graph, city1, city2)
        ):
            return [float(-points), 50.0]

        left_to_claim = 0
        path = nx.shortest_path(graph, city1, city2)
        for i in range(len(path) - 1):
            edges = graph[path[i]][path[i + 1]].values()
            if any(edge["owner"] != -1 for edge in edges):
                continue
            left_to_claim += next(iter(edges))["weight"]

        return [float(points), float(left_to_claim)]

    def generate_game_plan(self, game, pnum):
        min_trains_threshold = 8
        joint_graph = self.joint_graph(game, pnum)
        list_of_destinations = self.destinations_not_completed(game, pnum, joint_graph)

        if list_of_destinations:
            most_valuable = max(
                list_of_destinations, key=operator.itemgetter("points")
            )
            result = self.choose_next_route_target(
                game,
                pnum,
                joint_graph,
                most_valuable["city1"],
                most_valuable["city2"],
            )
            if result is not None:
                return result

        min_number_of_trains = min(player.number_of_trains for player in game.players)
        if (
            min_number_of_trains >= min_trains_threshold
            and sum(game.destination_deck.deck.values()) > 0
        ):
            return ["drawDestination", "drawDestination", "drawDestination"]

        return self.choose_max_route(game, pnum)

    @staticmethod
    def destinations_not_completed(game, pnum, joint_graph):
        result = []
        player_graph = game.player_graph(pnum)

        for card in game.players[pnum].hand_destination_cards:
            city1, city2 = card.destinations[0], card.destinations[1]
            solved = (
                city1 in player_graph
                and city2 in player_graph
                and nx.has_path(player_graph, city1, city2)
            )
            if (
                solved
                or city1 not in joint_graph
                or city2 not in joint_graph
                or not nx.has_path(joint_graph, city1, city2)
            ):
                continue

            entry = {"city1": city1, "city2": city2, "points": card.points}
            if hasattr(card, "type"):
                entry["type"] = card.type
            result.append(entry)

        return result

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
                            owner=-1,
                        )

            visited_nodes.add(node1)

        return free_graph

    def joint_graph(self, game, pnum):
        joint_graph = self.free_routes_graph(game.board.graph, game.number_of_players)
        for city1, city2 in game.player_graph(pnum).edges():
            joint_graph.add_edge(city1, city2, weight=0, color="none", owner=pnum)

        return joint_graph

    @staticmethod
    def choose_next_route_target(game, pnum, graph, city1, city2):
        if (
            city1 not in graph
            or city2 not in graph
            or not nx.has_path(graph, city1, city2)
        ):
            return None

        route_nodes = nx.shortest_path(graph, city1, city2)
        available_colors = set()
        target_cities = []

        for i in range(len(route_nodes) - 1):
            src, dst = route_nodes[i], route_nodes[i + 1]
            edges = graph[src][dst].values()
            if any(edge["owner"] != -1 for edge in edges):
                continue
            target_cities = [src, dst]
            available_colors = {edge["color"].lower() for edge in edges}
            break

        if not target_cities:
            return None

        hand = game.players[pnum].hand
        candidate_colors = (
            [color for color in hand if color != "destination"]
            if "gray" in available_colors
            else list(available_colors)
        )
        desired_color = max(
            candidate_colors, key=lambda color: hand.get(color.lower(), 0)
        )
        return [target_cities[0], target_cities[1], desired_color]

    @staticmethod
    def rank(edge, game, pnum):
        color = edge["color"].lower()
        hand = game.players[pnum].hand
        player_colors_no_wild = {
            card: count
            for card, count in hand.items()
            if card not in ("wild", "destination")
        }
        number_of_wilds = hand["wild"]
        max_color_value = max(player_colors_no_wild.values())
        weight = edge["weight"]

        if color == "gray":
            if max_color_value >= weight:
                return 10
            if max_color_value + number_of_wilds >= weight:
                return 9
            return 10 - weight + max_color_value

        color_count = player_colors_no_wild.get(color, 0)
        if color_count >= weight:
            return 10
        if color_count + number_of_wilds >= weight:
            return 9

        return 9 - weight + max_color_value

    def choose_max_route(self, game, pnum):
        trains_left = game.players[pnum].number_of_trains
        max_size = 0
        candidate_edges = []

        free_graph = self.free_routes_graph(game.board.graph, game.number_of_players)
        for city1, neighbors in free_graph.adj.items():
            for city2, edges in neighbors.items():
                for edge in edges.values():
                    weight = edge["weight"]
                    if weight > trains_left:
                        continue
                    if weight > max_size:
                        max_size = weight
                        candidate_edges = [(edge, city1, city2)]
                    elif weight == max_size:
                        candidate_edges.append((edge, city1, city2))

        if not candidate_edges:
            return [None, None, None]

        best_edge, best_city1, best_city2 = max(
            candidate_edges, key=lambda item: self.rank(item[0], game, pnum)
        )
        return [best_city1, best_city2, best_edge["color"]]