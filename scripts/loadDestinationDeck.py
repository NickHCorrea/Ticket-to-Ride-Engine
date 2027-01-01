import re
from pathlib import Path

DESTINATION_PATTERN = re.compile(
    r"^(?P<dest1>.+?)\s+(?P<points>\d+)\s+(?P<dest2>.+)$"
)
COUNTRY_HEADER_PATTERN = re.compile(r"^(?P<dest1>.+?)\s+(?P<rest>\d+.*)$")
COUNTRY_ENTRY_PATTERN = re.compile(r"(\d+)\s+(.+?)(?=\s+\d+\s+|$)")


class DestinationCard:
    def __init__(self, dest1, dest2, points):
        self.destinations = [dest1, dest2]
        self.points = points

    def __getstate__(self):
        return self.__dict__

    def __setstate__(self, state):
        self.__dict__.update(state)

    def __str__(self):
        return f"{self.destinations} {self.points}"


class DestinationCountryCard(DestinationCard):
    def __init__(self, dest1, dest2, points, ctype=""):
        super().__init__(dest1, dest2, points)
        self.type = ctype

    def __str__(self):
        return f"{self.destinations} {self.points} {self.type}"


def loaddestinationdeckfromfile(filename):
    deck = []

    with Path(filename).open(encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line:
                break

            match = DESTINATION_PATTERN.match(line)
            if match is None:
                continue

            deck.append(
                DestinationCard(
                    match.group("dest1"),
                    match.group("dest2"),
                    int(match.group("points")),
                )
            )

    return deck


def loadcountrydestinationdeck(filename, ctype):
    deck = []

    with Path(filename).open(encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line:
                break

            header_match = COUNTRY_HEADER_PATTERN.match(line)
            if header_match is None:
                continue

            dest1 = header_match.group("dest1")
            entries = COUNTRY_ENTRY_PATTERN.findall(header_match.group("rest"))
            points = [int(pts) for pts, _ in entries]
            dests2 = [dest.strip() for _, dest in entries]

            deck.append(DestinationCountryCard(dest1, dests2, points, ctype))

    return deck


def destinationdeckdict(dest_list, board="usa"):
    if board in {"europe", "asia"}:
        result = dict.fromkeys(dest_list[6:], 1)
        result["long_routes"] = dest_list[:6]
        return result

    return dict.fromkeys(dest_list, 1)


def loadswitzerlanddestinationdeck(
    dest_filename, country_country_dest_filename, city_country_dest_filename
):
    dest_deck = loaddestinationdeckfromfile(dest_filename)
    country_deck = loadcountrydestinationdeck(country_country_dest_filename, "country")
    city_deck = loadcountrydestinationdeck(city_country_dest_filename, "city")

    return destinationdeckdict(dest_deck + country_deck + city_deck)