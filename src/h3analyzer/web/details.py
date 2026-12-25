"""Per-day snapshot of a match for the UI: resources, towns, heroes, armies."""
from __future__ import annotations

from collections import Counter

from .. import creatures, income, names
from ..save import PLAYER_COLORS, RESOURCE_NAMES, SaveData, Stack

NO_OWNER = 0xFF


def _army(stacks: list[Stack]) -> list[dict]:
    return [{"name": creatures.name(s.creature_id), "count": s.count} for s in stacks]


def _hero(h) -> dict:
    return {
        "name": h.name or "(имя не сохранено)",
        "class": names.hero_class(h.hero_class),
        "level": h.level, "exp": h.experience, "mana": h.spell_points,
        "stats": {"attack": h.attack, "defense": h.defense, "power": h.spell_power, "knowledge": h.knowledge},
        "skills": [{"name": names.skill(k), "level": names.MASTERY.get(v, str(v))} for k, v in sorted(h.skills.items())],
        "army": _army(h.army),
        "equipment": [{"slot": slot, "name": names.artifact(a, sp)} for slot, (a, sp) in h.equipment.items()],
        "backpack": [names.artifact(a, sp) for a, sp in h.backpack],
        "spells": [names.spell_name(i) for i in h.spellbook],
        "pos": [h.x, h.y],
    }


def _town(t) -> dict:
    return {
        "name": t.name, "type": names.town_type(t.town_type), "pos": [t.x, t.y],
        "mage_guild": t.mage_guild, "buildings": names.buildings(t.town_type, t.built_mask),
        "garrison": _army(t.garrison),
    }


def _map(data: SaveData, heroes_ok: bool) -> dict:
    """Everything with a position, for the map view. owner: colour name or None (neutral)."""
    own = lambda o: PLAYER_COLORS[o] if 0 <= o < 8 else None  # noqa: E731
    return {
        "towns": [{"x": t.x, "y": t.y, "z": t.z, "owner": own(t.owner), "name": t.name, "type": names.town_type(t.town_type)} for t in data.towns],
        "mines": [{"x": m.x, "y": m.y, "z": m.z, "owner": own(m.owner), "kind": RESOURCE_NAMES[m.kind]} for m in data.mines if m.kind != 100],
        "heroes": [{"x": h.x, "y": h.y, "z": h.z, "owner": own(h.owner), "name": h.name or "(без имени)", "level": h.level}
                   for h in data.heroes if heroes_ok and h.owner < 8 and h.x >= 0 and h.on_map],
    }


def day_details(ref, data: SaveData) -> dict:
    inc = income.daily_income(data)
    heroes_ok = not data.warnings
    players = []
    for p in data.players:
        towns = [t for t in data.towns if t.owner == p.color]
        heroes = [h for h in data.heroes if h.owner == p.color] if heroes_ok else []
        if p.town_count == 0 and p.hero_count == 0 and not towns and not any(p.resources.values()):
            continue  # unused slot
        total: Counter[str] = Counter()
        for st in (s for h in heroes for s in h.army):
            total[creatures.name(st.creature_id)] += st.count
        for t in towns:
            for st in t.garrison:
                total[creatures.name(st.creature_id)] += st.count
        i = inc.get(p.color, {})
        players.append({
            "color": PLAYER_COLORS[p.color],
            "resources": {r: p.resources.get(r, 0) for r in RESOURCE_NAMES},
            "income": {r: i.get(r, 0) for r in RESOURCE_NAMES if i.get(r)},
            "income_gold_parts": {k: i[k] for k in ("gold_mines", "gold_towns", "gold_estates") if i.get(k)},
            "mines": sum(1 for m in data.mines if m.owner == p.color and m.kind != 100),
            "hero_count": p.hero_count,
            "towns": [_town(t) for t in towns],
            "heroes": [_hero(h) for h in sorted(heroes, key=lambda h: -h.level)],
            "army_total": [{"name": n, "count": c} for n, c in total.most_common()],
        })
    return {"day": ref.day_index, "label": ref.label, "heroes_available": heroes_ok, "players": players, "map": _map(data, heroes_ok)}
