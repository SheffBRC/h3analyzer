import numpy as np
import pandas as pd

from h3analyzer import advantage, calibrate as c


def test_infer_outcome_needs_a_clear_gap():
    final = lambda a, b: {"Red": {"towns": a}, "Blue": {"towns": b}}  # noqa: E731
    assert c.infer_outcome(final(8, 3)) == "Red" and c.infer_outcome(final(2, 6)) == "Blue"
    assert c.infer_outcome(final(5, 4)) is None  # too close: no label
    assert c.infer_outcome({"Red": {"towns": 9}}) is None


def test_fit_logistic_recovers_a_signal_and_ignores_noise():
    rng = np.random.default_rng(0)
    X = rng.uniform(-1, 1, (600, 3))
    y = (rng.uniform(size=600) < 1 / (1 + np.exp(-4 * X[:, 0]))).astype(int)  # only feature 0 matters
    b = c.fit_logistic(X, y, l2=1.0)
    assert b[0] > 2.5 and abs(b[1]) < 0.7 and abs(b[2]) < 0.7
    assert (c.fit_logistic(X, 1 - y, l2=1.0) >= 0).all()  # non-negative: a reversed signal is dropped, not flipped


def test_prior_keeps_the_fit_near_the_given_weights():
    rng = np.random.default_rng(1)
    X = rng.uniform(-1, 1, (80, 2)); y = (X[:, 1] > 0).astype(int)
    free = c.fit_logistic(X, y, l2=1.0)
    pulled = c.fit_logistic(X, y, l2=500.0, prior=np.array([3.0, 1.0]))
    assert abs(pulled[0] - 3.0) < abs(free[0] - 3.0) and pulled[1] < free[1]


def test_to_weights_roundtrip_and_default_weights_are_normalised():
    w = c.to_weights({"income": 1.0, "treasury": 0.0, "army": 2.0, "towns": 1.0, "heroes": 1.0, "mines": 3.0})
    assert abs(w.income + w.treasury + w.army + w.towns + w.heroes - 1.0) < 0.02 and w.sharpness == 5.0
    d = advantage.Weights()
    assert abs(d.income + d.treasury + d.army + d.towns + d.heroes - 1.0) < 1e-9


def _frame(red_ahead: float, days: int = 24) -> pd.DataFrame:
    rows = []
    for d in range(1, days + 1):
        for col, k in (("Red", red_ahead), ("Blue", 1.0)):
            rows.append({"day": d, "color": col, "gold": 100.0, "income_gold": 1000 * k, "army_power": 1000 * k * d, "towns": 2 + (k > 1),
                         "buildings": 5, "top_hero_level": 5 * k, "top_hero_artifacts": 2, "mines": 2,
                         **{f"income_{r}": 0 for r in ("wood", "ore", "mercury", "sulfur", "crystal", "gems")}})
    return pd.DataFrame(rows)


def test_evaluate_scores_matches_leave_one_out():
    frames = {f"m{i}": _frame(2.0 if i % 2 else 0.5) for i in range(6)}
    outcomes = {f"m{i}": "Red" if i % 2 else "Blue" for i in range(6)}
    ms = c.to_matches(frames, outcomes)
    assert len(ms) == 6
    ev = c.evaluate(ms, c.predict_fitted(4.0, use_prior=True))
    assert len(ev) == 6 and ev.acc.mean() > 0.9  # the side that is ahead all game wins
