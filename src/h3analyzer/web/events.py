"""Match chronicle: what changed between consecutive saves.

Events are derived by diffing neighbouring saves: towns and mines by map position, heroes by
hero type, armies from the timeline. ``importance``: 3 elimination, 2 major (town capture,
hero lost, army collapse), 1 notable, 0 minor.
"""
from __future__ import annotations

from collections import Counter

import pandas as pd

from .. import names
from ..save import PLAYER_COLORS, RESOURCE_NAMES, SaveData

NEUTRAL = 0xFF
ARMY_DROP = 0.6  # army fell to <= 60% of the previous save
ARMY_MIN = 30_000  # ... and was at least this strong (AI value), so tiny armies do not spam events
TREASURY_DROP = 0.5
TREASURY_MIN = 50_000
STANDARD_KIT = {0, 3, 4, 5, 6}  # spellbook, catapult, ballista, ammo cart, first aid tent: every hired hero has them
RES_RU = {"wood": "дерево", "mercury": "ртуть", "ore": "руда", "sulfur": "сера", "crystal": "кристаллы", "gems": "самоцветы", "gold": "золото"}


def _color(owner: int) -> str:
    return PLAYER_COLORS[owner] if 0 <= owner < len(PLAYER_COLORS) else "нейтральный"


def _snapshot(data: SaveData) -> dict:
    heroes_ok = not data.warnings
    arts: dict[int, Counter] = {}
    heroes = {}
    if heroes_ok:
        for h in data.heroes:
            if h.owner < 8:
                heroes[h.hero_type] = h
                arts.setdefault(h.owner, Counter()).update(h.equipment.values())
                arts[h.owner].update(h.backpack)
    return {
        "towns": {(t.x, t.y, t.z): t for t in data.towns},
        "mines": {(m.x, m.y, m.z): m for m in data.mines if m.kind != 100},
        "heroes": heroes, "arts": arts, "heroes_ok": heroes_ok,
    }


def _ev(ref, player, kind, importance, text) -> dict:
    return {"day": ref.day_index, "label": ref.label, "player": player, "kind": kind, "importance": importance, "text": text}


def build_events(parsed: list, df: pd.DataFrame) -> list[dict]:
    """``parsed``: [(ref, SaveData)] ordered by day; ``df``: scored timeline (per day and player)."""
    out: list[dict] = []
    prev = None
    for ref, data in parsed:
        cur = _snapshot(data)
        if prev is not None:
            out += _towns(ref, prev, cur)
            out += _mines(ref, prev, cur)
            if prev["heroes_ok"] and cur["heroes_ok"]:
                out += _heroes(ref, prev, cur)
        prev = cur
    out += _timeline_events(parsed, df)
    out.sort(key=lambda e: (e["day"], -e["importance"]))
    return out


def _towns(ref, prev, cur) -> list[dict]:
    out = []
    for key, t in cur["towns"].items():
        old = prev["towns"].get(key)
        if old is None or old.owner == t.owner:
            continue
        kind = names.town_type(t.town_type)
        if t.owner == NEUTRAL:
            out.append(_ev(ref, _color(old.owner), "town", 1, f"{_color(old.owner)} потерял город «{t.name}» ({kind}): он стал нейтральным"))
        elif old.owner == NEUTRAL:
            out.append(_ev(ref, _color(t.owner), "town", 1, f"{_color(t.owner)} занял нейтральный город «{t.name}» ({kind})"))
        else:
            out.append(_ev(ref, _color(t.owner), "town", 2, f"{_color(t.owner)} захватил город «{t.name}» ({kind}) у {_color(old.owner)}"))
    return out


def _mines(ref, prev, cur) -> list[dict]:
    gained: dict[tuple[int, str], int] = Counter()
    for key, m in cur["mines"].items():
        old = prev["mines"].get(key)
        if old is not None and old.owner != m.owner and m.owner < 8:
            gained[(m.owner, RESOURCE_NAMES[m.kind])] += 1
    by_player: dict[int, list[str]] = {}
    for (owner, kind), n in sorted(gained.items()):
        by_player.setdefault(owner, []).append(f"{RES_RU[kind]} ×{n}")
    return [_ev(ref, _color(o), "mine", 0, f"{_color(o)} захватил шахты: {', '.join(parts)}") for o, parts in by_player.items()]


def _heroes(ref, prev, cur) -> list[dict]:
    out = []
    for ht, h in cur["heroes"].items():
        old = prev["heroes"].get(ht)
        nm = h.name or f"герой #{ht}"
        if old is None or old.owner != h.owner:
            out.append(_ev(ref, _color(h.owner), "hero", 0, f"{_color(h.owner)} нанял героя «{nm}» ({names.hero_class(h.hero_class)})"))
        elif h.level > old.level:
            out.append(_ev(ref, _color(h.owner), "level", 0, f"{_color(h.owner)}: «{nm}» вырос до {h.level} уровня"))
    for ht, old in prev["heroes"].items():
        h = cur["heroes"].get(ht)
        if h is None or h.owner != old.owner:
            nm = old.name or f"герой #{ht}"
            imp = 2 if old.level >= 5 else 1
            out.append(_ev(ref, _color(old.owner), "hero_lost", imp,
                           f"{_color(old.owner)} лишился героя «{nm}» (ур. {old.level}): погиб или распущен"))
    for owner, now in cur["arts"].items():
        gained = Counter({k: v for k, v in (now - prev["arts"].get(owner, Counter())).items() if k[0] not in STANDARD_KIT})
        if gained:
            shown = [names.artifact(a, sp) for (a, sp) in sorted(gained)][:6]
            more = f" и ещё {sum(gained.values()) - len(shown)}" if sum(gained.values()) > len(shown) else ""
            out.append(_ev(ref, _color(owner), "artifact", 0, f"{_color(owner)} получил артефакты: {', '.join(shown)}{more}"))
    return out


def _timeline_events(parsed, df: pd.DataFrame) -> list[dict]:
    out = []
    ref_by_day = {r.day_index: r for r, _ in parsed}
    heroes_ok_by_day = {r.day_index: not d.warnings for r, d in parsed}
    for color, g in df.groupby("color"):
        g = g.sort_values("day")
        eliminated = False
        prev = None
        for row in g.itertuples():
            ref = ref_by_day[row.day]
            if prev is not None:
                if not eliminated and prev.towns > 0 and row.towns == 0:
                    eliminated = True
                    tail = " и без героев" if heroes_ok_by_day[row.day] and row.heroes == 0 else ""
                    out.append(_ev(ref, color, "elim", 3, f"{color} остался без городов{tail}"))
                if heroes_ok_by_day[row.day] and heroes_ok_by_day[prev.day] and prev.army_power >= ARMY_MIN \
                        and row.army_power <= prev.army_power * ARMY_DROP:
                    pct = round(100 * (1 - row.army_power / prev.army_power))
                    out.append(_ev(ref, color, "army", 2,
                                   f"Армия {color} упала на {pct}% ({prev.army_power:,.0f} → {row.army_power:,.0f}): потери в бою или распущена".replace(",", " ")))
                if prev.gold >= TREASURY_MIN and row.gold <= prev.gold * TREASURY_DROP:
                    out.append(_ev(ref, color, "gold", 0, f"Казна {color} упала с {prev.gold:,.0f} до {row.gold:,.0f}".replace(",", " ")))
            prev = row
    return out
