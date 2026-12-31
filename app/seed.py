"""Deterministic sample data. The page generates the same contacts, so counts agree."""
import math
from dataclasses import dataclass

CITIES = ["Lagos", "Abuja", "Port Harcourt", "Accra", "Nairobi"]


class Lcg:
    """Park-Miller generator, identical to the one in web/core.js."""

    def __init__(self, seed: int = 7):
        self.state = seed

    def __call__(self) -> float:
        self.state = (self.state * 16807) % 2147483647
        return self.state / 2147483647


@dataclass(frozen=True)
class Seed:
    pattern: list[list[float]]  # [Sunday..Saturday][hour], openers per 1,000 contacts
    contacts: list[tuple[str, int, int, int]]  # city, days since open, orders, days since order


def _bump(h: float, mid: float, spread: float) -> float:
    return math.exp(-((h - mid) ** 2) / (2 * spread * spread))


def build() -> Seed:
    rnd = Lcg()
    weeks = [(10, 6, 22), (17, 7, 25), (18, 9, 29), (17, 8, 31), (19, 10, 27), (14, 9, 15), (8, 14, 24)]
    pattern = []
    for d, (morning, midday, evening) in enumerate(weeks):
        row = []
        for h in range(24):
            v = 1.5 + morning * _bump(h, 7.6 if d % 6 else 9.6, 1.4) + midday * _bump(h, 12.8, 1.5)
            v += evening * _bump(h, 18.4 if d == 5 else 20.2, 1.8) + rnd() * 1.6
            row.append(round(v, 1))
        pattern.append(row)
    contacts = []
    for _ in range(12480):
        r, o = rnd(), rnd()
        city = CITIES[0 if r < 0.46 else 1 if r < 0.66 else 2 if r < 0.78 else 3 if r < 0.9 else 4]
        opened = min(180, math.floor(-math.log(1 - rnd() * 0.985) * 46))
        orders = 0 if o < 0.44 else 1 if o < 0.7 else 2 if o < 0.85 else 3 if o < 0.94 else 4 + math.floor(rnd() * 6)
        contacts.append((city, opened, orders, math.floor(rnd() * 240)))
    return Seed(pattern, contacts)


# name, days ago, hour, delivered, opened, clicked, sales in thousand naira
CAMPAIGNS = [
    ("Harmattan knitwear", 5, 14, 10920, 1955, 240, 412),
    ("Gift guide, last call", 10, 20, 11040, 3621, 618, 1486),
    ("Free delivery weekend", 16, 8, 10870, 3022, 467, 1015),
    ("New indigo prints", 24, 20, 10710, 3438, 546, 1204),
    ("Founder’s letter", 33, 11, 10660, 2708, 213, 238),
    ("Black Friday, final hours", 37, 20, 10590, 3780, 784, 2240),
    ("Black Friday opens", 41, 8, 10540, 3426, 651, 1873),
    ("Care guide for adire", 52, 13, 10310, 2361, 196, 164),
    ("Rainy day edit", 61, 19, 10180, 3034, 427, 892),
    ("Meet the dyers", 70, 9, 10060, 2676, 221, 187),
    ("Independence sale", 88, 20, 9890, 3353, 598, 1377),
]
# id, name, contacts, expected open rate, day index (0 is tomorrow), hour
SCHEDULED = [
    (1, "Weekend lookbook", 9840, 0.27, 1, 15),
    (2, "VIP early access", 2210, 0.41, 3, 10),
    (3, "Back in stock", 6120, 0.31, 5, 20),
]
# name, impressions, clicks, spend in thousand naira
ADS = [("Indigo prints banner", 184200, 1326, 96), ("Basket retargeting", 62800, 892, 54), ("Gift guide tile", 141500, 623, 71)]
# name, people who entered, opened, clicked, bought
AUTOMATIONS = [("Welcome series", 1284, 803, 311, 118), ("Basket reminder", 946, 521, 208, 131), ("Win back", 1730, 294, 71, 19)]
