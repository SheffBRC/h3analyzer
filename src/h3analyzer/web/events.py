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


def _color(owner: int) -> str:
    return PLAYER_COLORS[owner] if 0 <= owner < len(PLAYER_COLORS) else "Neutral"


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


def _ev(ref, _player, _kind, _importance, _code, **args) -> dict:
    """``code`` + ``args`` are rendered into text by the browser (language-neutral; names are canonical English)."""
    return {"day": ref.day_index, "label": ref.label, "player": _player, "kind": _kind, "importance": _importance,
            "code": _code, "args": args}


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
            out.append(_ev(ref, _color(old.owner), "town", 1, "town_became_neutral", player=_color(old.owner), town=t.name, type=kind))
        elif old.owner == NEUTRAL:
            out.append(_ev(ref, _color(t.owner), "town", 1, "town_neutral_taken", player=_color(t.owner), town=t.name, type=kind))
        else:
            out.append(_ev(ref, _color(t.owner), "town", 2, "town_captured", player=_color(t.owner), town=t.name, type=kind, **{"from": _color(old.owner)}))
    return out


def _mines(ref, prev, cur) -> list[dict]:
    gained: dict[tuple[int, str], int] = Counter()
    for key, m in cur["mines"].items():
        old = prev["mines"].get(key)
        if old is not None and old.owner != m.owner and m.owner < 8:
            gained[(m.owner, RESOURCE_NAMES[m.kind])] += 1
    by_player: dict[int, list[list]] = {}
    for (owner, kind), n in sorted(gained.items()):
        by_player.setdefault(owner, []).append([kind, n])
    return [_ev(ref, _color(o), "mine", 0, "mines_taken", player=_color(o), mines=parts) for o, parts in by_player.items()]


def _heroes(ref, prev, cur) -> list[dict]:
    out = []
    for ht, h in cur["heroes"].items():
        old = prev["heroes"].get(ht)
        nm = h.name or ""
        if old is None or old.owner != h.owner:
            out.append(_ev(ref, _color(h.owner), "hero", 0, "hero_hired", player=_color(h.owner), hero=nm, id=ht, cls=names.hero_class(h.hero_class)))
        elif h.level > old.level:
            out.append(_ev(ref, _color(h.owner), "level", 0, "hero_level", player=_color(h.owner), hero=nm, id=ht, level=h.level))
    for ht, old in prev["heroes"].items():
        h = cur["heroes"].get(ht)
        if h is None or h.owner != old.owner:
            nm = old.name or ""
            imp = 2 if old.level >= 5 else 1
            out.append(_ev(ref, _color(old.owner), "hero_lost", imp,
                           "hero_lost", player=_color(old.owner), hero=nm, id=ht, level=old.level))
    for owner, now in cur["arts"].items():
        gained = Counter({k: v for k, v in (now - prev["arts"].get(owner, Counter())).items() if k[0] not in STANDARD_KIT})
        if gained:
            shown = [names.artifact(a, sp) for (a, sp) in sorted(gained)][:6]
            more = max(0, sum(gained.values()) - len(shown))
            out.append(_ev(ref, _color(owner), "artifact", 0, "artifacts_gained", player=_color(owner), items=shown, more=more))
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
                    no_heroes = bool(heroes_ok_by_day[row.day] and row.heroes == 0)
                    out.append(_ev(ref, color, "elim", 3, "eliminated", player=color, no_heroes=no_heroes))
                if heroes_ok_by_day[row.day] and heroes_ok_by_day[prev.day] and prev.army_power >= ARMY_MIN \
                        and row.army_power <= prev.army_power * ARMY_DROP:
                    pct = round(100 * (1 - row.army_power / prev.army_power))
                    out.append(_ev(ref, color, "army", 2,
                                   "army_drop", player=color, pct=pct, before=round(prev.army_power), after=round(row.army_power)))
                if prev.gold >= TREASURY_MIN and row.gold <= prev.gold * TREASURY_DROP:
                    out.append(_ev(ref, color, "gold", 0, "treasury_drop", player=color, before=round(prev.gold), after=round(row.gold)))
            prev = row
    return out
