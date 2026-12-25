"""Human-readable names for ids found in saves (artifacts, spells, skills, buildings, ...).

Artifact/spell/skill tables derive from h3sed (MIT); see NOTICE.md. Everything is English
game terminology; unknown ids fall back to ``#id`` instead of guessing.
"""
from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

from . import creatures

MASTERY = {1: "Basic", 2: "Advanced", 3: "Expert"}

# hero record artifact slots: name -> byte offset inside the hero record (8 bytes each)
SLOTS = [
    ("helm", 382), ("cloak", 390), ("neck", 398), ("weapon", 406), ("shield", 414), ("armor", 422),
    ("left hand", 430), ("right hand", 438), ("feet", 446),
    ("side 1", 454), ("side 2", 462), ("side 3", 470), ("side 4", 478),
    ("ballista", 486), ("ammo cart", 494), ("first aid tent", 502), ("catapult", 510),
    ("spellbook", 518), ("side 5", 526),
]
BACKPACK_OFFSET, BACKPACK_SLOTS = 534, 64

TOWN_TYPES = {0: "Castle", 1: "Rampart", 2: "Tower", 3: "Inferno", 4: "Necropolis", 5: "Dungeon",
              6: "Stronghold", 7: "Fortress", 8: "Conflux", 9: "Cove", 10: "Factory", 11: "Bulwark"}

# SoD hero classes by id; HotA additions are shown as "class #id" rather than guessed
HERO_CLASSES = ["Knight", "Cleric", "Ranger", "Druid", "Alchemist", "Wizard", "Demoniac", "Heretic",
                "Death Knight", "Necromancer", "Overlord", "Warlock", "Barbarian", "Battle Mage",
                "Beastmaster", "Witch", "Planeswalker", "Elementalist"]

_GENERIC_BUILDINGS = {
    0: "Mage Guild 1", 1: "Mage Guild 2", 2: "Mage Guild 3", 3: "Mage Guild 4", 4: "Mage Guild 5",
    5: "Tavern", 6: "Shipyard", 7: "Fort", 8: "Citadel", 9: "Castle", 10: "Village Hall",
    11: "Town Hall", 12: "City Hall", 13: "Capitol", 14: "Marketplace", 15: "Resource Silo",
    16: "Blacksmith", 17: "Special building 1", 18: "Horde building", 19: "Horde building (upgraded)",
    20: "Boat", 21: "Special building 2", 22: "Special building 3", 23: "Special building 4",
    24: "Horde building 2", 25: "Horde building 2 (upgraded)", 26: "Grail",
}
GROUPS = {"Mage Guild": range(0, 5), "Halls": range(10, 14)}


@lru_cache(maxsize=1)
def _tables() -> dict:
    return json.loads(resources.files("h3analyzer.data").joinpath("names.json").read_text("utf-8"))


def artifact(aid: int, spell: int = -1) -> str:
    name = _tables()["artifacts"].get(str(aid), f"artifact #{aid}")
    return f"{name}: {spell_name(spell)}" if aid == 1 and spell >= 0 else name


def spell_name(sid: int) -> str:
    return _tables()["spells"].get(str(sid), f"spell #{sid}")


def skill(sid: int) -> str:
    sk = _tables()["skills"]
    return sk[sid] if 0 <= sid < len(sk) else f"skill #{sid}"


def hero_class(cid: int) -> str:
    return HERO_CLASSES[cid] if 0 <= cid < len(HERO_CLASSES) else f"class #{cid}"


def town_type(tid: int) -> str:
    return TOWN_TYPES.get(tid, f"town #{tid}")


# Fortress lists Gorgon (level 5) before Serpent Fly/Basilisk in creature ids; other classic towns are in level order
_FORTRESS_ORDER = (98, 100, 104, 106, 102, 108, 110)


def _dwelling(town: int, level: int, upgraded: bool) -> str:
    if town < 8:  # the eight original towns list their creatures as (base, upgrade) pairs
        base = _FORTRESS_ORDER[level - 1] if town == 7 else town * 14 + 2 * (level - 1)
        return creatures.name(base + (1 if upgraded else 0)) + " dwelling"
    return f"Level {level} dwelling" + (" (upgraded)" if upgraded else "")


def buildings(town: int, mask: int) -> list[str]:
    """Names of built buildings, in game order. Only the highest mage guild / hall is listed."""
    bits = [b for b in range(64) if mask >> b & 1]
    out: list[str] = []
    mg = [b for b in bits if b in GROUPS["Mage Guild"]]
    hall = [b for b in bits if b in GROUPS["Halls"]]
    for b in bits:
        if b in GROUPS["Mage Guild"]:
            if b == max(mg):
                out.append(f"Mage Guild {b + 1}")
        elif b in GROUPS["Halls"]:
            if b == max(hall):
                out.append(_GENERIC_BUILDINGS[b])
        elif b in _GENERIC_BUILDINGS:
            out.append(_GENERIC_BUILDINGS[b])
        elif 30 <= b <= 36:
            out.append(_dwelling(town, b - 29, False))
        elif 37 <= b <= 43:
            out.append(_dwelling(town, b - 36, True))
        else:
            out.append(f"other building (#{b})")
    return out
