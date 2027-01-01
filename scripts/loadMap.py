import re
from pathlib import Path

import networkx as nx

EDGE_PATTERN = re.compile(
    r"^(?P<node1>.+?)\s+(?P<num>[+-]?\d+(?:\.\d+)?)\s+(?P<color>\S+)\s+(?P<node2>.+)$"
)


def loadgraphfromfile(filename):
    graph = nx.MultiGraph()

    with Path(filename).open(encoding="utf-8") as file:
        for raw_line in file:
            city = raw_line.strip()
            if not city:
                break
            graph.add_node(city)

        for raw_line in file:
            line = raw_line.strip()
            if not line:
                continue

            match = EDGE_PATTERN.match(line)
            if match is None:
                continue

            num = match.group("num")
            if num.startswith("+"):
                mountain = int(num[1])
                raw_weight = float(num[2:])
            else:
                mountain = 0
                raw_weight = float(num)

            graph.add_edge(
                match.group("node1"),
                match.group("node2"),
                weight=int(abs(raw_weight)),
                color=match.group("color"),
                mountain=mountain,
                owner=-1,
                underground=raw_weight < 0,
                ferries=round((abs(raw_weight) % 1) * 10),
            )

    return graph
