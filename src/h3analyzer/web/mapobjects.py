"""Static catalogue of the adventure map for the map view.

The save keeps the list of all placed objects in their *initial* arrangement (guards, resources,
artifacts, dwellings, scenery). Which of them were later defeated or picked up lives in per-tile
structures that are not decoded yet, so everything here shows the initial placement.
Scenery (mountains, trees, rocks...) is condensed into an obstacle density grid that doubles as
a rough relief.
"""
from __future__ import annotations

import collections

import numpy as np

from .. import creatures, names
from ..save import PLAYER_COLORS, MapObject, SaveData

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


TERRAIN_CHARS = "0123456789ab"  # terrain codes 0..11 as one hex-like digit per tile


def _rows(data: bytes, size: int, level: int, table=None) -> list[str]:
    chunk = data[level * size * size : (level + 1) * size * size]
    if table is None:
        table = TERRAIN_CHARS
    return ["".join(table[min(v, len(table) - 1)] for v in chunk[y * size : (y + 1) * size]) for y in range(size)]


def build(saves: list[SaveData]) -> dict | None:
    """Catalogue from the first save that carries an object list, with per-object lifetime and terrain."""
    first = next((s for s in saves if s.objects), None)
    if first is None:
        return None
    objs = first.objects
    size = max(36, max(max(o.x, o.y) for o in objs) + 1)
    # an object that is on the map in some save but no longer in a later one was defeated / picked up
    sets = [s.tilemap.present if s.tilemap else None for s in saves]
    last_seen: dict[int, int] = {}
    for i, pres in enumerate(sets):
        if pres is not None:
            for k in pres:
                last_seen[k] = i
    n = len(saves)
    out: list[list] = []
    grids = {z: np.zeros((size, size), np.int16) for z in sorted({o.z for o in objs})}
    for idx, o in enumerate(objs):
        r = classify(o)
        if r is None:
            if o.cls not in SKIP:
                grids[o.z][o.y, o.x] += 1
            continue
        seen = last_seen.get(idx)
        until = seen + 1 if seen is not None and seen < n - 1 and any(p is not None for p in sets) else None
        out.append([o.x, o.y, o.z, r[0], r[1], until])
    obstacles = {}
    for z, grid in grids.items():
        pad = np.pad(grid, 1)  # 3x3 box sum: clumps of mountains and forests read as impassable massifs
        blur = sum(pad[dy : dy + size, dx : dx + size] for dy in range(3) for dx in range(3))
        obstacles[str(z)] = ["".join(str(v) for v in row) for row in np.clip(blur, 0, 9)]
    result = {"size": size, "objects": out, "obstacles": obstacles, "kinds": KIND_LABEL, "terrain": None,
              "note": "Охраны, ресурсы и артефакты пропадают с карты, когда их уничтожают или подбирают."}
    tm = next((s.tilemap for s in saves if s.tilemap), None)
    if tm is None:
        result["note"] = "Показано начальное расположение объектов; убитые охраны и подобранные предметы в этом сейве не отслеживаются."
    else:
        per = tm.size * tm.size
        levels = {}
        for z in range(tm.levels):
            codes = tm.terrain[z * per : (z + 1) * per]
            if z == 0 or any(c != 9 for c in codes):  # an unused underground (all rock) is not worth sending
                levels[str(z)] = {"terrain": _rows(tm.terrain, tm.size, z), "river": _rows(tm.river, tm.size, z, "01111111"),
                                  "road": _rows(tm.road, tm.size, z, "01111111")}
        result["terrain"] = {"size": tm.size, "levels": levels}
        result["size"] = max(size, tm.size)
    return result


def object_events(parsed: list, catalogue: dict | None) -> list[dict]:
    """Chronicle entries for guards defeated and items picked up, attributed to the nearest hero."""
    if not catalogue:
        return []
    first = next((d for _, d in parsed if d.objects), None)
    if first is None:
        return []
    out: list[dict] = []
    objs = [o for o in first.objects if classify(o) and o.cls not in SKIP]
    cat = {(o.x, o.y, o.z): None for o in objs}
    by_pos: dict[int, list[tuple]] = {}
    for item in catalogue["objects"]:
        if item[5] is not None:
            by_pos.setdefault(item[5], []).append(item)
    for j, items in sorted(by_pos.items()):
        ref, data = parsed[j]
        heroes = [h for h in data.heroes if h.owner < 8 and h.on_map and h.x >= 0] if not data.warnings else []
        prev_heroes = [h for h in parsed[j - 1][1].heroes if h.owner < 8 and h.on_map and h.x >= 0] if j > 0 and not parsed[j - 1][1].warnings else []

        def who(x: int, y: int, z: int) -> str | None:
            best = None
            for h in heroes + prev_heroes:
                if h.z != z:
                    continue
                dist = max(abs(h.x - x), abs(h.y - y))
                if dist <= 6 and (best is None or dist < best[0]):
                    best = (dist, h.owner)
            return PLAYER_COLORS[best[1]] if best else None

        groups: dict[tuple[str | None, str], list[str]] = {}
        for x, y, z, kind, label, _ in items:
            who_ = who(x, y, z)
            if kind == "artifact":
                out.append({"day": ref.day_index, "label": ref.label, "player": who_ or "", "kind": "pickup", "importance": 1,
                            "text": f"{who_ or 'Кто-то'} подобрал артефакт: {label}"})
            elif kind == "monster":
                groups.setdefault((who_, "guard"), []).append(label.replace("Охрана: ", ""))
            elif kind in ("resource", "treasure"):
                groups.setdefault((who_, "loot"), []).append(label)
        for (who_, kind), labels in groups.items():
            cnt = collections.Counter(labels)
            text = ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in cnt.most_common(6))
            more = f" и ещё {len(labels) - sum(list(cnt.values())[:6])}" if len(cnt) > 6 else ""
            if kind == "guard":
                out.append({"day": ref.day_index, "label": ref.label, "player": who_ or "", "kind": "guard", "importance": 0,
                            "text": f"{who_ or 'Кто-то'} победил охрану: {text}{more}"})
            else:
                out.append({"day": ref.day_index, "label": ref.label, "player": who_ or "", "kind": "loot", "importance": 0,
                            "text": f"{who_ or 'Кто-то'} собрал: {text}{more}"})
    return out
