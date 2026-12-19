"""Daily income model (what a player receives at the start of each day).

Gold: mines (1000 each) + highest town hall in every town + Estates skill.
Other resources: sawmill/ore pit 2 per day, other mines 1.
Not modelled yet: resource silos, Mystic Garden/Windmill-type objects (weekly),
income artifacts, Necropolis/other special town bonuses.
"""
from __future__ import annotations

from collections import defaultdict

from .save import RESOURCE_NAMES, SaveData

# H3 building ids 10..13: Village Hall, Town Hall, City Hall, Capitol (cumulative bits)
HALL_GOLD = {13: 4000, 12: 2000, 11: 1000, 10: 500}
MINE_DAILY = {0: 2, 1: 1, 2: 2, 3: 1, 4: 1, 5: 1, 6: 1000}  # indexed like RESOURCE_NAMES order of kinds
ESTATES_SKILL = 13
ESTATES_GOLD = {1: 125, 2: 250, 3: 500}


def town_hall_gold(mask: int) -> int:
    for bit, gold in HALL_GOLD.items():  # dict is ordered high -> low
        if mask >> bit & 1:
            return gold
    return 0


def daily_income(data: SaveData) -> dict[int, dict[str, int]]:
    """player color -> {resource: amount per day, plus gold_mines / gold_towns / gold_estates}."""
    out: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for m in data.mines:
        if m.owner < 8 and m.kind in MINE_DAILY:
            out[m.owner][RESOURCE_NAMES[m.kind]] += MINE_DAILY[m.kind]
            if m.kind == 6:
                out[m.owner]["gold_mines"] += MINE_DAILY[6]
    for t in data.towns:
        if t.owner < 8:
            g = town_hall_gold(t.built_mask)
            out[t.owner]["gold"] += g
            out[t.owner]["gold_towns"] += g
    for h in data.heroes:
        if h.owner < 8 and (lvl := h.skills.get(ESTATES_SKILL)):
            g = ESTATES_GOLD[lvl]
            out[h.owner]["gold"] += g
            out[h.owner]["gold_estates"] += g
    return {k: dict(v) for k, v in out.items()}
