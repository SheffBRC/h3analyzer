"""Fit and check the advantage index on matches with a known (or provisional) outcome.

Two-player matches only. For every day the model sees the *shares* of Red and Blue in each component
(income, treasury, army, towns, strongest hero, mines) and predicts who wins:
``P(Red) = sigmoid(sum_k beta_k * (share_k(Red) - share_k(Blue)))``. This is the same shape as the hand-made
index (a softmax over scores), so fitted betas convert back into ``advantage.Weights``.

Everything is evaluated *leave one match out*: weights are fitted on the other matches and scored on the
held-out one, so the numbers are honest even with few matches. Days before ``MIN_DAY`` (the opening) and
after ``MAX_FRAC`` of the match (the outcome is almost decided there) are not scored.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import advantage

COMPONENTS = ("income", "treasury", "army", "towns", "heroes", "mines")
MIN_DAY = 7
MAX_FRAC = 0.7


def infer_outcome(final: dict, min_gap: int = 2) -> str | None:
    """PROVISIONAL label: the player clearly ahead in towns at the last save (``None`` if too close).

    A proxy for "who won", not the truth: use it only when real results are unknown.
    """
    if len(final) != 2:
        return None
    (a, fa), (b, fb) = sorted(final.items())
    if abs(fa["towns"] - fb["towns"]) < min_gap:
        return None
    return a if fa["towns"] > fb["towns"] else b


def _raw(df: pd.DataFrame) -> pd.DataFrame:
    r = advantage._raw(df)
    r["mines"] = df["mines"].astype(float)
    return r[list(COMPONENTS)]


def features(df: pd.DataFrame, red: str, blue: str) -> pd.DataFrame:
    """One row per day: share differences (red - blue) per component, plus the day and its position in the match."""
    raw = _raw(df)
    raw["day"], raw["color"] = df["day"].values, df["color"].values
    a = raw[raw.color == red].set_index("day")[list(COMPONENTS)]
    b = raw[raw.color == blue].set_index("day")[list(COMPONENTS)]
    days = a.index.intersection(b.index)
    a, b = a.loc[days], b.loc[days]
    tot = a + b
    share = (a / tot.replace(0, np.nan)).fillna(0.5)
    x = (share - (1 - share)).copy()  # share_red - share_blue = 2*share_red - 1
    x["day"] = days
    x["pos"] = np.arange(len(days)) / max(len(days) - 1, 1)
    return x.reset_index(drop=True)


@dataclass
class Match:
    name: str
    x: pd.DataFrame  # features() output
    y: int  # 1 if Red won


def to_matches(frames: dict[str, pd.DataFrame], outcomes: dict[str, str]) -> list[Match]:
    out = []
    for name, winner in outcomes.items():
        df = frames.get(name)
        if df is None or set(df["color"]) != {"Red", "Blue"}:
            continue
        out.append(Match(name, features(df, "Red", "Blue"), int(winner == "Red")))
    return out


def _window(m: Match) -> pd.DataFrame:
    x = m.x
    return x[(x.day >= MIN_DAY) & (x.pos <= MAX_FRAC)]


def fit_logistic(X: np.ndarray, y: np.ndarray, l2: float = 2.0, nonneg: bool = True, iters: int = 60,
                 prior: np.ndarray | None = None) -> np.ndarray:
    """Ridge logistic regression without intercept, by Newton steps. Samples are mirrored (x -> -x, y -> 1 - y)
    so the model cannot learn a colour bias. ``prior`` pulls the coefficients towards given values (instead of
    zero) with strength ``l2``: with few matches this keeps the result close to the hand-made index.
    ``nonneg`` clips negative coefficients and refits the rest."""
    X = np.vstack([X, -X])
    y = np.concatenate([y, 1 - y]).astype(float)
    prior = np.zeros(X.shape[1]) if prior is None else np.asarray(prior, float)
    active = np.ones(X.shape[1], bool)
    beta = np.zeros(X.shape[1])
    for _ in range(X.shape[1] + 1):
        Xa, pa = X[:, active], prior[active]
        b = pa.copy()
        for _ in range(iters):
            p = 1 / (1 + np.exp(-np.clip(Xa @ b, -30, 30)))
            g = Xa.T @ (p - y) + l2 * (b - pa)
            H = (Xa * (p * (1 - p))[:, None]).T @ Xa + l2 * np.eye(Xa.shape[1])
            step = np.linalg.solve(H, g)
            b -= step
            if np.abs(step).max() < 1e-8:
                break
        beta = np.zeros(X.shape[1])
        beta[active] = b
        if not nonneg or (beta >= 0).all():
            return beta
        active &= beta > 0
        if not active.any():
            return np.zeros(X.shape[1])
    return beta


def _metrics(p: np.ndarray, y: int) -> dict:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    pw = p if y == 1 else 1 - p
    return {"logloss": float(-np.log(pw).mean()), "acc": float((pw > 0.5).mean())}


def evaluate(matches: list[Match], predict) -> pd.DataFrame:
    """``predict(held_out_match, training_matches) -> P(Red) per scored day``."""
    rows = []
    for i, m in enumerate(matches):
        train = matches[:i] + matches[i + 1 :]
        w = _window(m)
        if len(w) < 3:
            continue
        rows.append({"match": m.name, "red_won": m.y, "days": len(w), **_metrics(predict(m, w, train), m.y)})
    return pd.DataFrame(rows)


def predict_with_weights(w: advantage.Weights):
    beta = np.array([w.income, w.treasury, w.army, w.towns, w.heroes, 0.0]) * w.sharpness
    return lambda m, win, train: 1 / (1 + np.exp(-(win[list(COMPONENTS)].values @ beta)))


def prior_beta(w: advantage.Weights | None = None) -> np.ndarray:
    w = w or advantage.Weights()
    return np.array([w.income, w.treasury, w.army, w.towns, w.heroes, 0.0]) * w.sharpness


def predict_fitted(l2: float = 2.0, columns: tuple[str, ...] = COMPONENTS, use_prior: bool = False):
    idx = [COMPONENTS.index(c) for c in columns]

    def fn(m, win, train):
        X = np.vstack([_window(t)[list(COMPONENTS)].values[:, idx] for t in train])
        y = np.concatenate([np.full(len(_window(t)), t.y) for t in train])
        beta = fit_logistic(X, y, l2, prior=prior_beta()[idx] if use_prior else None)
        return 1 / (1 + np.exp(-(win[list(COMPONENTS)].values[:, idx] @ beta)))

    return fn


def fit_all(matches: list[Match], l2: float = 2.0, use_prior: bool = False) -> dict[str, float]:
    X = np.vstack([_window(t)[list(COMPONENTS)].values for t in matches])
    y = np.concatenate([np.full(len(_window(t)), t.y) for t in matches])
    return dict(zip(COMPONENTS, fit_logistic(X, y, l2, prior=prior_beta() if use_prior else None)))


def to_weights(beta: dict[str, float]) -> advantage.Weights:
    """Back to the index parametrisation: sharpness = sum of betas, weights = shares of it (mines are not a weight yet)."""
    b = {k: max(v, 0.0) for k, v in beta.items() if k != "mines"}
    total = float(sum(b.values())) or 1.0
    return advantage.Weights(**{k: round(float(v) / total, 3) for k, v in b.items()}, sharpness=round(float(total), 2))
