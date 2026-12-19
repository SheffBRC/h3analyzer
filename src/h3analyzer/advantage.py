"""Advantage index v1: an interpretable, hand-weighted position score.

For each day every player gets a score in [0, 1] = weighted sum of their *share*
of each component among all active players. Win probability is a softmax over
scores (for two players: logistic of the score difference). The weights are a
starting guess, not a fitted model; see validate.py for how they are checked.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# resource -> gold-equivalent per unit of daily income (rough market-style values)
RES_GOLD = {"wood": 125, "ore": 125, "mercury": 250, "sulfur": 250, "crystal": 250, "gems": 250}


@dataclass(frozen=True)
class Weights:
    income: float = 0.30
    treasury: float = 0.10
    army: float = 0.25
    towns: float = 0.25
    heroes: float = 0.10
    sharpness: float = 6.0  # score difference -> probability steepness

    def components(self) -> dict[str, float]:
        return {k: getattr(self, k) for k in ("income", "treasury", "army", "towns", "heroes")}


def _raw(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    res_income = sum(df[f"income_{r}"] * g for r, g in RES_GOLD.items())
    out["income"] = df["income_gold"] + res_income
    out["treasury"] = df["gold"].clip(lower=0)
    out["army"] = df["army_power"]
    out["towns"] = df["towns"] * 1.0 + df["buildings"] * 0.1  # town count dominates, buildings refine
    out["heroes"] = df["hero_levels"] + 0.25 * df["artifacts"]
    return out.astype(float)


def score(timeline: pd.DataFrame, w: Weights = Weights()) -> pd.DataFrame:
    """Add ``score`` and ``p_win`` columns (per day, over active players)."""
    df = timeline.copy()
    raw = _raw(df)
    raw["day"] = df["day"]
    total = raw.groupby("day").transform("sum")
    sc = np.zeros(len(df))
    for comp, weight in w.components().items():
        share = np.where(total[comp] > 0, raw[comp] / total[comp].replace(0, np.nan), 1 / df.groupby("day")["player"].transform("count"))
        df[f"share_{comp}"] = share
        sc += weight * np.nan_to_num(share)
    df["score"] = sc
    z = np.exp(w.sharpness * df["score"])
    df["p_win"] = z / z.groupby(df["day"]).transform("sum")
    return df
