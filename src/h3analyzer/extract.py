"""Turn a folder of per-day autosaves into tidy pandas tables."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from . import income as inc
from . import save as s

_NAME = re.compile(r"^(\d)(\d)(\d)\.GM(\d)$", re.IGNORECASE)


@dataclass(frozen=True)
class SaveRef:
    path: Path
    month: int
    week: int
    day: int

    @property
    def day_index(self) -> int:
        """1-based absolute day (M1 W1 D1 == 1)."""
        return (self.month - 1) * 28 + (self.week - 1) * 7 + self.day

    @property
    def label(self) -> str:
        return f"M{self.month} W{self.week} D{self.day}"


def discover(folder: str | Path) -> list[SaveRef]:
    refs = []
    for p in Path(folder).iterdir():
        m = _NAME.match(p.name)
        if m:
            refs.append(SaveRef(p, int(m[1]), int(m[2]), int(m[3])))
    return sorted(refs, key=lambda r: r.day_index)


@dataclass
class Tables:
    players: pd.DataFrame
    heroes: pd.DataFrame
    towns: pd.DataFrame
    stacks: pd.DataFrame  # every creature stack (hero armies + town garrisons)
    mines: pd.DataFrame  # owned mines per day


def extract(folder: str | Path) -> Tables:
    prow, hrow, trow, srow, mrow = [], [], [], [], []
    for ref in discover(folder):
        data = s.load(ref.path)
        base = {"day": ref.day_index, "label": ref.label}
        active = {h.owner for h in data.heroes} | {t.owner for t in data.towns if t.owner < 8}
        income = inc.daily_income(data)
        for p in data.players:
            if p.town_count == 0 and p.hero_count == 0 and not any(p.resources.values()):
                continue  # unused slot
            i = income.get(p.color, {})
            owned = [m for m in data.mines if m.owner == p.color and m.kind != s.LIGHTHOUSE]
            prow.append(
                {**base, "player": p.color, "color": s.PLAYER_COLORS[p.color],
                 "heroes": p.hero_count, "towns": p.town_count, **p.resources,
                 "mines": len(owned),
                 "income_gold": i.get("gold", 0), "income_gold_mines": i.get("gold_mines", 0),
                 "income_gold_towns": i.get("gold_towns", 0), "income_gold_estates": i.get("gold_estates", 0),
                 **{f"income_{r}": i.get(r, 0) for r in s.RESOURCE_NAMES[:6]}}
            )
        for m in data.mines:
            if m.owner < 8 and m.kind != s.LIGHTHOUSE:
                mrow.append({**base, "player": m.owner, "kind": s.RESOURCE_NAMES[m.kind], "x": m.x, "y": m.y})
        for h in data.heroes:
            hrow.append(
                {**base, "player": h.owner, "hero_type": h.hero_type, "name": h.name,
                 "hero_class": h.hero_class, "level": h.level, "xp": h.experience,
                 "attack": h.attack, "defense": h.defense, "spell_power": h.spell_power,
                 "knowledge": h.knowledge, "artifacts": len(h.artifacts),
                 "artifact_ids": h.artifacts, "skills": h.skills, "x": h.x, "y": h.y}
            )
            for st in h.army:
                srow.append({**base, "player": h.owner, "where": "hero:" + h.name,
                             "creature_id": st.creature_id, "count": st.count})
        for t in data.towns:
            if t.owner >= 8:
                continue
            trow.append(
                {**base, "player": t.owner, "name": t.name, "town_type": t.town_type,
                 "x": t.x, "y": t.y, "buildings": t.built_mask.bit_count(),
                 "built_mask": t.built_mask, "mage_guild": t.mage_guild}
            )
            for st in t.garrison:
                srow.append({**base, "player": t.owner, "where": "town:" + t.name,
                             "creature_id": st.creature_id, "count": st.count})
    return Tables(*(pd.DataFrame(r) for r in (prow, hrow, trow, srow, mrow)))
