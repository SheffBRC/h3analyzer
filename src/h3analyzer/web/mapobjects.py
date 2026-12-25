"""Static catalogue of the adventure map for the map view.

The save keeps the list of all placed objects in their *initial* arrangement (guards, resources,
artifacts, dwellings, scenery). Which of them were later defeated or picked up lives in per-tile
structures that are not decoded yet, so everything here shows the initial placement.
Scenery (mountains, trees, rocks...) is condensed into an obstacle density grid that doubles as
a rough relief.
"""
from __future__ import annotations

import numpy as np

from .. import creatures, names
from ..save import MapObject, SaveData

KIND_LABEL = {
    "monster": "Охраны", "artifact": "Артефакты", "resource": "Ресурсы", "treasure": "Сокровища",
    "dwelling": "Жилища", "bank": "Банки", "other": "Прочие объекты",
}
RESOURCE_RU = ["Дерево", "Ртуть", "Руда", "Сера", "Кристаллы", "Самоцветы", "Золото"]
BANKS = {0: "Cyclops Stockpile", 1: "Dwarven Treasury", 2: "Griffin Conservatory", 3: "Imp Cache",
         4: "Medusa Stores", 5: "Naga Bank", 6: "Wyvern Nest", 7: "Crypt"}
# object classes of the original game (verified against the maps: 5 artifacts, 54 monsters, 79 resources ...)
CLASS_NAMES = {
    2: "Altar of Sacrifice", 4: "Arena", 7: "Black Market", 10: "Keymaster", 12: "Campfire", 13: "Cartographer",
    14: "Swan Pond", 22: "Corpse", 23: "Marletto Tower", 24: "Derelict Ship", 25: "Dragon Utopia", 27: "Eye of the Magi",
    28: "Faerie Ring", 30: "Fountain of Fortune", 31: "Fountain of Youth", 32: "Garden of Revelation", 35: "Hill Fort",
    37: "Hut of the Magi", 38: "Idol of Fortune", 39: "Lean To", 41: "Library of Enlightenment", 42: "Lighthouse",
    43: "Monolith", 44: "Monolith", 45: "Monolith", 47: "School of Magic", 48: "Magic Spring", 49: "Magic Well",
    51: "Mercenary Camp", 52: "Mermaids", 55: "Mystical Garden", 56: "Oasis", 57: "Obelisk", 58: "Redwood Observatory",
    60: "Pillar of Fire", 61: "Star Axis", 62: "Prison", 63: "Pyramid", 64: "Rally Flag", 80: "Sanctuary", 81: "Scholar",
    82: "Sea Chest", 83: "Seer's Hut", 84: "Crypt", 85: "Shipwreck", 86: "Shipwreck Survivor", 87: "Shipyard",
    88: "Shrine", 89: "Shrine", 90: "Shrine", 91: "Sign", 92: "Sirens", 94: "Stables", 95: "Tavern", 96: "Temple",
    97: "Den of Thieves", 99: "Trading Post", 100: "Learning Stone", 102: "Tree of Knowledge", 103: "Subterranean Gate",
    104: "University", 105: "Wagon", 106: "War Machine Factory", 107: "School of War", 108: "Warrior's Tomb",
    109: "Water Wheel", 110: "Watering Hole", 111: "Whirlpool", 112: "Windmill", 113: "Witch Hut",
}
INTERACTIVE_MAX = 113  # classes above are scenery unless the template name says otherwise
INTERACTIVE_PREFIXES = ("avs", "avx", "avw", "avm", "avt")  # special / visitable / wandering / mine / treasure templates
HOTA_NAMES = {"avxtwngt": "Town Gate", "avsmgarn": "Garrison"}
SKIP = {53, 98}  # mines and towns are drawn from their own (owner-aware) records


def classify(o: MapObject) -> tuple[str, str] | None:
    """(kind, hover label) for objects worth showing, None for scenery and objects drawn elsewhere."""
    c = o.cls
    if c in SKIP:
        return None
    if c == 54:
        return "monster", f"Охрана: {creatures.name(o.sub)}"
    if c == 79:
        return "resource", RESOURCE_RU[o.sub] if 0 <= o.sub < 7 else "Ресурс"
    if c == 5:
        return "artifact", names.artifact(o.sub)
    if c == 6:
        return "treasure", "Pandora's Box"
    if c == 101:
        return "treasure", "Treasure Chest"
    if c == 93:
        return "treasure", "Spell Scroll"
    if c in (17, 18, 19, 20):
        return "dwelling", "Жилище существ"
    if c == 16:
        return "bank", BANKS.get(o.sub, "Creature Bank")
    if c in CLASS_NAMES:
        return "other", CLASS_NAMES[c]
    if c <= INTERACTIVE_MAX:
        return "other", f"объект (класс {c})"
    if not o.name.startswith(INTERACTIVE_PREFIXES):
        return None
    stem = o.name.rsplit(".", 1)[0]
    return "other", HOTA_NAMES.get(stem, f"объект ({stem})")


def build(saves: list[SaveData]) -> dict | None:
    """Catalogue from the first save that carries an object list."""
    objs = next((s.objects for s in saves if s.objects), None)
    if not objs:
        return None
    size = max(36, max(max(o.x, o.y) for o in objs) + 1)
    levels = sorted({o.z for o in objs})
    out: list[list] = []
    grids = {z: np.zeros((size, size), np.int16) for z in levels}
    for o in objs:
        r = classify(o)
        if r is None:
            if o.cls not in SKIP:
                grids[o.z][o.y, o.x] += 1
            continue
        out.append([o.x, o.y, o.z, r[0], r[1]])
    obstacles = {}
    for z, grid in grids.items():
        pad = np.pad(grid, 1)  # 3x3 box sum: clumps of mountains and forests read as impassable massifs
        blur = sum(pad[dy : dy + size, dx : dx + size] for dy in range(3) for dx in range(3))
        obstacles[str(z)] = ["".join(str(v) for v in row) for row in np.clip(blur, 0, 9)]
    return {"size": size, "objects": out, "obstacles": obstacles, "kinds": KIND_LABEL,
            "note": "Показано начальное расположение объектов; убитые охраны и подобранные предметы пока не отслеживаются."}
