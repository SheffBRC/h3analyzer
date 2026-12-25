"""Advantage index v1: an interpretable, hand-weighted position score.

For each day every player gets a score in [0, 1] = weighted sum of their *share*
of each component among all active players. Win probability is a softmax over
scores (for two players: logistic of the score difference). The weights are a
starting guess, not a fitted model; see validate.py for how they are checked.

v1.1 (2026-12): hero strength = strongest hero (not the sum over heroes) and a shift of weight from
income/army to heroes. Checked on 8 decided games vs the computer (always won by the same side, so
this is a sanity check, not a calibration): share of days the winner is rated >50% went 29% -> 46%.
A full fit collapses to "heroes only", which just separates the human from the AI, so weights were
only moved part of the way.

Calibration attempt (2026-12), NOT adopted: two-human matches never end in elimination (the loser concedes
after a final battle of the two strongest heroes), so winners cannot be read from saves. Two proxies were tried
on 6-8 matches: "clearly more towns at the last save" and "stronger main-hero army at the last save". They
disagree in 2 of 4 comparable matches; weights fitted on the first looked better (log-loss 0.515 -> 0.467) but
that label is partly circular with the towns component, and on the second nothing beat a coin flip (0.69-0.72).
Weights therefore stay at v1.1 until real results are available: put them in ``labels/outcomes_mp.csv`` and run
``h3analyzer calibrate``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# resource -> gold-equivalent per unit of daily income (rough market-style values)
RES_GOLD = {"wood": 125, "ore": 125, "mercury": 250, "sulfur": 250, "crystal": 250, "gems": 250}


@dataclass(frozen=True)
class Weights:
    income: float = 0.20
    treasury: float = 0.10
    army: float = 0.20
    towns: float = 0.25
    heroes: float = 0.25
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
    # strongest hero only: the sum would reward hiring many weak heroes (and punish one-hero templates)
    out["heroes"] = df["top_hero_level"] + 0.25 * df["top_hero_artifacts"]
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
