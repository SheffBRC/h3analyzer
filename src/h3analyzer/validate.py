"""Check an advantage index against matches whose winner is known."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import advantage, extract, report

COLOR = {"Red": 0, "Blue": 1, "Tan": 2, "Green": 3, "Orange": 4, "Purple": 5, "Teal": 6, "Pink": 7}


def load_labels(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def match_frames(root: Path, labels: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {r.folder: report.timeline(extract.extract(root / r.folder)) for r in labels.itertuples()}


def winner_curve(df: pd.DataFrame, winner: str) -> pd.DataFrame:
    """p_win of the known winner by day."""
    w = df[df["color"] == winner][["day", "p_win"]].set_index("day")["p_win"]
    return w


def evaluate(frames: dict[str, pd.DataFrame], labels: pd.DataFrame, w: advantage.Weights, single: str | None = None) -> pd.DataFrame:
    """Per-match metrics. ``single`` scores one component only (baseline)."""
    if single:
        w = advantage.Weights(**{**{k: 0.0 for k in w.components()}, single: 1.0}, sharpness=w.sharpness)
    rows = []
    for r in labels.itertuples():
        d = advantage.score(frames[r.folder], w)
        c = winner_curve(d, r.winner)
        c = c[c.index >= 7]  # skip the opening week: positions are not yet meaningful
        n = len(c)
        def at(frac): return float(c.iloc[min(n - 1, int(n * frac))])
        wrong = c[c < 0.5]
        lock = int(wrong.index.max()) + 1 if len(wrong) else int(c.index.min())
        span = (c.index.max() - c.index.min()) or 1
        rows.append({"match": r.folder[:26], "days": int(c.index.max()), "p@25%": at(0.25), "p@50%": at(0.5),
                     "p@75%": at(0.75), "days_correct": float((c > 0.5).mean()),
                     "locked_in_at": (lock - c.index.min()) / span, "conf": r.confidence})
    return pd.DataFrame(rows)
