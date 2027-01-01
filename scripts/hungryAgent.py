import operator
import random
from contextlib import suppress

import networkx as nx


class HungryAgent:
    def __init__(self):
        self.players_previous_points = 0
        self.colors_needed = {}
        self.routes_by_color = {}
        self.current_threshold = 0

    def decide(self, game, pnum):
        possible_moves = game.get_possible_moves(pnum)
        free_connections_graph = self.free_routes_graph(
            game.board.graph, game.number_of_players
        )
        joint_graph = free_connections_graph
        for city1, city2 in game.player_graph(pnum).edges():
            joint_graph.add_edge(
                city1, city2, weight=0, color="none", underground=False, ferries=0
            )

        list_of_cities = []
        d_points = 0
        for card in game.players[pnum].hand_destination_cards:
            if (
                card.destinations[0] in joint_graph
                and card.destinations[1] in joint_graph
            ):
                list_of_cities.extend(card.destinations)
                d_points += card.points

        if possible_moves[0].function == "chooseDestinationCards":
            return self._choose_destination_cards(
                game, pnum, possible_moves, list_of_cities, d_points, joint_graph
            )

        total_current_points = sum(player.points for player in game.players)
        if self.players_previous_points < total_current_points:
            _, _, plan_routes, plan_colors = self.generate_game_plan(
                list_of_cities, joint_graph
            )
            self.colors_needed = plan_colors
            self.routes_by_color = plan_routes
            self.players_previous_points = total_current_points

        if self.current_threshold < game.players[pnum].number_of_trains - 8:
            for move in possible_moves:
                if move.function == "drawDestinationCards":
                    return move

        routes_to_take = [
            (move.args, move)
            for move in possible_moves
            if move.function == "claimRoute"
        ]

        total_planned_routes = (
            sum(len(routes) for routes in self.routes_by_color.values())
            if self.routes_by_color is not None
            else 0
        )

        if total_planned_routes <= 0 and routes_to_take:
            max_route_move = None
            max_route_value = None
            for args, move in routes_to_take:
                if (
                    args[0] not in free_connections_graph
                    or args[1] not in free_connections_graph[args[0]]
                ):
                    continue
                for edge in free_connections_graph[args[0]][args[1]].values():
                    if edge["color"] in (args[2], "GRAY") and (
                        max_route_value is None or max_route_value < edge["weight"]
                    ):
                        max_route_value = edge["weight"]
                        max_route_move = move

            if max_route_move is not None:
                return max_route_move

        if routes_to_take and self.routes_by_color is not None:
            for route, move in routes_to_take:
                city1, city2 = sorted((route[0], route[1]))
                pair = [city1, city2]
                rev_pair = [city2, city1]
                color_targets = self.routes_by_color.get(route[2], [])

                if pair in color_targets or rev_pair in color_targets:
                    return move

                gray_targets = self.routes_by_color.get("GRAY", [])
                if (
                    pair in gray_targets or rev_pair in gray_targets
                ) and self.colors_needed.get(route[2], 0) <= 0:
                    return move

        moves_by_color = {
            move.args.upper(): move
            for move in possible_moves
            if move.function == "drawTrainCard"
        }

        colors_available = game.train_cards_face_up.copy()
        max_color_available = max(colors_available.items(), key=operator.itemgetter(1))
        max_color_key = max_color_available[0].upper()

        most_needed_color = (
            max(self.colors_needed.items(), key=operator.itemgetter(1))[0]
            if self.colors_needed
            else "NONE"
        )

        if (
            self.colors_needed
            and self.colors_needed.get(most_needed_color, 0) > 0
            and colors_available.get(most_needed_color.lower(), 0) > 0
            and most_needed_color.upper() in moves_by_color
        ):
            return moves_by_color[most_needed_color.upper()]

        if (
            self.colors_needed
            and self.colors_needed.get(max_color_key, 0) > 0
            and max_color_key in moves_by_color
        ):
            return moves_by_color[max_color_key]

        if (
            most_needed_color == "GRAY"
            and max_color_available[1] > 1
            and max_color_key in moves_by_color
        ):
            return moves_by_color[max_color_key]

        if "TOP" in moves_by_color:
            return moves_by_color["TOP"]

        return random.choice(possible_moves)

    def _choose_destination_cards(
        self, game, pnum, possible_moves, list_of_cities, d_points, joint_graph
    ):
        max_trains = game.players[pnum].number_of_trains
        best_ratio = 0.0
        min_over_train_requirements = max_trains
        best_move = None
        min_points = None
        min_move = possible_moves[0]
        croutes = {}
        cneeded = {}
        best_threshold = 0

        for move in possible_moves:
            destinations = list(list_of_cities)
            points = d_points
            for card in move.args[1]:
                destinations.extend(card.destinations)
                points += card.points

            if min_points is None or points < min_points:
                min_points = points
                min_move = move

            destinations = list(set(destinations))
            plan_points, plan_trains, plan_routes, plan_colors = (
                self.generate_game_plan(destinations, joint_graph)
            )
            if plan_points is None or plan_trains is None:
                continue

            fitness = (
                (points + plan_points) / plan_trains
                if plan_trains > 0
                else float("inf")
            )

            if plan_trains <= max_trains - 5 and fitness > best_ratio:
                best_ratio = fitness
                best_move = move
                croutes = plan_routes
                cneeded = plan_colors
                best_threshold = plan_trains
            elif (
                max_trains - 5 < plan_trains <= max_trains
                and plan_trains < min_over_train_requirements
            ):
                min_over_train_requirements = plan_trains
                best_move = move
                croutes = plan_routes
                cneeded = plan_colors
                best_threshold = plan_trains

        if best_move is None:
            return min_move

        self.colors_needed = cneeded
        self.routes_by_color = croutes
        self.current_threshold = best_threshold
        self.players_previous_points += sum(
            player.points for i, player in enumerate(game.players) if i != pnum
        )
        return best_move

    @staticmethod
    def _add_path_to_routes_dict(routes_dict, path):
        for i in range(len(path) - 1):
            temp1, temp2 = sorted((path[i], path[i + 1]))
            if temp1 not in routes_dict and temp2 not in routes_dict:
                routes_dict[temp1] = [temp2]
            elif temp1 in routes_dict:
                if temp2 not in routes_dict[temp1]:
                    routes_dict[temp1].append(temp2)
            elif temp1 not in routes_dict[temp2]:
                routes_dict[temp2].append(temp1)

    @classmethod
    def generate_game_plan(cls, dkey_nodes, graph):
        size_longest_route = 0
        result = {"start": set(), "end": set()}

        for x in range(len(dkey_nodes) - 1):
            for y in range(x + 1, len(dkey_nodes)):
                with suppress(nx.NetworkXNoPath, nx.NodeNotFound):
                    temp_route_size = nx.dijkstra_path_length(
                        graph, dkey_nodes[x], dkey_nodes[y]
                    )
                    if temp_route_size > size_longest_route:
                        size_longest_route = temp_route_size
                        result["start"] = {dkey_nodes[x]}
                        result["end"] = {dkey_nodes[y]}

        key_nodes = list((set(dkey_nodes) - result["start"]) - result["end"])
        where = ""
        size_shortest_route = None
        which = []
        routes_dict = {}
        total_points_from_routes = 0

        for x in key_nodes:
            for y in result["start"]:
                with suppress(nx.NetworkXNoPath, nx.NodeNotFound):
                    temp_route_size = nx.dijkstra_path_length(graph, x, y)
                    if (
                        size_shortest_route is None
                        or temp_route_size < size_shortest_route
                    ):
                        size_shortest_route = temp_route_size
                        which = [x, y]
                        where = "start"

            for y in result["end"]:
                with suppress(nx.NetworkXNoPath, nx.NodeNotFound):
                    temp_route_size = nx.dijkstra_path_length(graph, x, y)
                    if (
                        size_shortest_route is None
                        or temp_route_size < size_shortest_route
                    ):
                        size_shortest_route = temp_route_size
                        which = [x, y]
                        where = "end"

            if not where:
                return [None, None, None, None]

            result[where] |= {x}
            try:
                temp_path = nx.dijkstra_path(graph, x, which[1])
            except (nx.NetworkXNoPath, nx.NodeNotFound, IndexError):
                temp_path = []

            cls._add_path_to_routes_dict(routes_dict, temp_path)

        size_shortest_route = None
        for x in result["start"]:
            for y in result["end"]:
                with suppress(nx.NetworkXNoPath, nx.NodeNotFound):
                    temp_route_size = nx.dijkstra_path_length(graph, x, y)
                    if (
                        size_shortest_route is None
                        or temp_route_size < size_shortest_route
                    ):
                        size_shortest_route = temp_route_size
                        which = [x, y]

        try:
            temp_path = nx.dijkstra_path(graph, which[0], which[1])
        except (nx.NetworkXNoPath, nx.NodeNotFound, IndexError):
            temp_path = []

        cls._add_path_to_routes_dict(routes_dict, temp_path)

        colors_needed = {
            "BLUE": 0,
            "GREEN": 0,
            "RED": 0,
            "PINK": 0,
            "ORANGE": 0,
            "BLACK": 0,
            "YELLOW": 0,
            "WHITE": 0,
            "GRAY": 0,
            "WILD": 0,
        }
        color_routes = {
            "BLUE": [],
            "GREEN": [],
            "RED": [],
            "PINK": [],
            "ORANGE": [],
            "BLACK": [],
            "YELLOW": [],
            "WHITE": [],
            "GRAY": [],
        }
        double_opt = []
        point_dict = {1: 1, 2: 2, 3: 4, 4: 7, 5: 10, 6: 15, 8: 21, 9: 27}

        for key, neighbors in routes_dict.items():
            for neighbor in neighbors:
                edges = graph[key][neighbor]
                if len(edges) > 1:
                    temp = []
                    owned = False
                    for edge in edges.values():
                        if edge["weight"] == 0:
                            owned = True
                            break
                        temp.append(
                            (
                                edge["color"],
                                edge["weight"],
                                edge["ferries"],
                                key,
                                neighbor,
                            )
                        )
                    if not owned:
                        double_opt.append(temp)
                else:
                    edge = next(iter(edges.values()))
                    if edge["weight"] > 0:
                        colors_needed[edge["color"]] += edge["weight"]
                        colors_needed["WILD"] += edge["ferries"]
                        color_routes[edge["color"]].append([key, neighbor])
                        total_points_from_routes += point_dict[edge["weight"]]

        for edge_list in double_opt:
            min_val = 0
            max_color = None
            best_edge = None
            matched_zero = False

            for color, weight, ferries, city1, city2 in edge_list:
                if colors_needed[color] == 0:
                    colors_needed[color] += weight
                    colors_needed["WILD"] += ferries
                    color_routes[color].append([city1, city2])
                    total_points_from_routes += point_dict[weight]
                    matched_zero = True
                    break
                if max_color is None or colors_needed[color] < min_val:
                    max_color = color
                    min_val = colors_needed[color]
                    best_edge = (color, weight, ferries, city1, city2)

            if not matched_zero and best_edge is not None:
                color, weight, ferries, city1, city2 = best_edge
                colors_needed[color] += weight
                colors_needed["WILD"] += ferries
                color_routes[color].append([city1, city2])
                total_points_from_routes += point_dict[weight]

        return [
            total_points_from_routes,
            sum(colors_needed.values()),
            color_routes,
            colors_needed,
        ]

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
                            underground=edge["underground"],
                            ferries=edge["ferries"],
                        )

            visited_nodes.add(node1)

        return free_graph