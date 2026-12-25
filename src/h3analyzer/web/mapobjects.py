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
    # a "region" is the area around the nearest town (any owner) on the same level of the map
    towns = [(t.x, t.y, t.z, t.name) for t in first.towns]
    regions = [{"name": f"«{t[3]}»", "x": t[0], "y": t[1], "z": t[2]} for t in towns]

    def region_of(o: MapObject) -> int:
        best, idx = None, -1
        for i, (tx, ty, tz, _) in enumerate(towns):
            if tz != o.z:
                continue
            dist = (tx - o.x) ** 2 + (ty - o.y) ** 2
            if best is None or dist < best:
                best, idx = dist, i
        return idx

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
        out.append([o.x, o.y, o.z, r[0], r[1], until, region_of(o)])
    obstacles = {}
    for z, grid in grids.items():
        pad = np.pad(grid, 1)  # 3x3 box sum: clumps of mountains and forests read as impassable massifs
        blur = sum(pad[dy : dy + size, dx : dx + size] for dy in range(3) for dx in range(3))
        obstacles[str(z)] = ["".join(str(v) for v in row) for row in np.clip(blur, 0, 9)]
    result = {"size": size, "objects": out, "obstacles": obstacles, "kinds": KIND_LABEL, "terrain": None, "regions": regions,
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
    """Chronicle entries for defeated guards, picked-up items and cleared regions.

    The player is the owner of the nearest hero (within 6 tiles, on that or the previous save).
    """
    if not catalogue:
        return []
    regions = catalogue.get("regions", [])
    name_of = lambda r: regions[r]["name"] if 0 <= r < len(regions) else None  # noqa: E731
    out: list[dict] = []
    by_day: dict[int, list[list]] = {}
    for item in catalogue["objects"]:
        if item[5] is not None:
            by_day.setdefault(item[5], []).append(item)
    credit: dict[int, str | None] = {}  # id(item) -> player colour, for region leaders
    for j, items in sorted(by_day.items()):
        ref, data = parsed[j]
        heroes = [h for h in data.heroes if h.owner < 8 and h.on_map and h.x >= 0] if not data.warnings else []
        prev_heroes = ([h for h in parsed[j - 1][1].heroes if h.owner < 8 and h.on_map and h.x >= 0]
                       if j > 0 and not parsed[j - 1][1].warnings else [])

        def who(x: int, y: int, z: int) -> str | None:
            best = None
            for h in heroes + prev_heroes:
                if h.z == z:
                    dist = max(abs(h.x - x), abs(h.y - y))
                    if dist <= 6 and (best is None or dist < best[0]):
                        best = (dist, h.owner)
            return PLAYER_COLORS[best[1]] if best else None

        groups: dict[tuple, list[str]] = {}
        for item in items:
            x, y, z, kind, label, _, reg = item
            w = who(x, y, z)
            credit[id(item)] = w
            where = f" в районе {name_of(reg)}" if name_of(reg) else ""
            if kind == "artifact":
                out.append({"day": ref.day_index, "label": ref.label, "player": w or "", "kind": "pickup", "importance": 1,
                            "text": f"{w or 'Кто-то'} подобрал артефакт «{label}»{where}"})
            elif kind == "monster":
                groups.setdefault((w, "guard", reg), []).append(label.replace("Охрана: ", ""))
            elif kind in ("resource", "treasure"):
                groups.setdefault((w, "loot", reg), []).append(label)
        for (w, kind, reg), labels in groups.items():
            cnt = collections.Counter(labels)
            text = ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in cnt.most_common(6))
            more = f" и ещё {len(labels) - sum(v for _, v in cnt.most_common(6))}" if len(cnt) > 6 else ""
            where = f" в районе {name_of(reg)}" if name_of(reg) else ""
            verb = "победил охрану" if kind == "guard" else "собрал"
            out.append({"day": ref.day_index, "label": ref.label, "player": w or "", "kind": kind, "importance": 0,
                        "text": f"{w or 'Кто-то'} {verb}{where}: {text}{more}"})
    out += _clearing_events(parsed, catalogue, credit)
    return out


def _clearing_events(parsed: list, catalogue: dict, credit: dict) -> list[dict]:
    """Milestones for regions whose guards are being cleared (half, and everything)."""
    regions = catalogue.get("regions", [])
    guards: dict[int, list[list]] = collections.defaultdict(list)
    for item in catalogue["objects"]:
        if item[3] == "monster" and item[6] >= 0:
            guards[item[6]].append(item)
    out = []
    for reg, items in guards.items():
        total = len(items)
        if total < 3:
            continue
        gone = sorted(i[5] for i in items if i[5] is not None)
        leaders = collections.Counter(credit.get(id(i)) for i in items if credit.get(id(i)))
        leader = leaders.most_common(1)[0][0] if leaders else ""
        name = regions[reg]["name"]
        half = -(-total // 2)
        if len(gone) >= half and half < total:
            ref = parsed[gone[half - 1]][0]
            out.append({"day": ref.day_index, "label": ref.label, "player": leader, "kind": "clear", "importance": 0,
                        "text": f"Район {name}: зачищена половина охран ({half} из {total})" + (f", больше всех — {leader}" if leader else "")})
        if len(gone) == total:
            ref = parsed[gone[-1]][0]
            out.append({"day": ref.day_index, "label": ref.label, "player": leader, "kind": "clear", "importance": 1,
                        "text": (f"{leader} зачистил район {name} (все {total} охран)" if leader else f"Район {name} зачищен (все {total} охран)")})
    return out
