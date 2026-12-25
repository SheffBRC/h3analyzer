from __future__ import annotations

from pathlib import Path

import typer

from . import extract as ex
from . import report

app = typer.Typer(no_args_is_help=True, help="Heroes III HotA save analyzer")


@app.callback()
def main() -> None:
    """Heroes III HotA save analyzer."""


@app.command()
def analyze(folder: Path, out: Path = Path("out")) -> None:
    """Parse a folder of daily autosaves, write CSV tables and an HTML report."""
    t = ex.extract(folder)
    out.mkdir(parents=True, exist_ok=True)
    df = report.timeline(t)
    for name in ("players", "heroes", "towns", "stacks", "mines"):
        getattr(t, name).to_csv(out / f"{name}.csv", index=False)
    df.to_csv(out / "timeline.csv", index=False)
    (out / "report.html").write_text(report.html(df, folder.name), encoding="utf-8")
    last = df[df["day"] == df["day"].max()]
    typer.echo(f"days: {df['day'].nunique()}, rows: {len(df)}")
    typer.echo(last[["color", "gold", "income_gold", "mines", "towns", "heroes", "army_power"]].to_string(index=False))
    typer.echo(f"report: {out / 'report.html'}")


@app.command()
def validate(root: Path, labels: Path = Path("labels/outcomes.csv")) -> None:
    """Compare the composite index and single-metric baselines on matches with known winners."""
    import pandas as pd

    from . import advantage, validate as v

    lab = v.load_labels(labels)
    frames = v.match_frames(root, lab)
    pd.set_option("display.width", 200)
    summary = []
    for name in (None, "income", "treasury", "army", "towns", "heroes"):
        res = v.evaluate(frames, lab, advantage.Weights(), single=name)
        if name is None:
            typer.echo(res.round(2).to_string(index=False))
        summary.append({"index": name or "COMPOSITE", **res[["p@25%", "p@50%", "p@75%", "days_correct", "locked_in_at"]].mean().round(2).to_dict()})
    typer.echo("\nmeans over matches (p = probability given to the real winner; 0.5 = coin flip):")
    typer.echo(pd.DataFrame(summary).to_string(index=False))


@app.command()
def calibrate(root: Path, labels: Path = Path("labels/outcomes_mp.csv"), column: str = "winner", prior_strength: float = 16.0) -> None:
    """Check the index on two-player matches with known winners and fit weights (leave-one-match-out).

    ``labels`` is a csv with columns ``folder`` (relative to ROOT) and the winner (Red/Blue) in ``--column``
    (empty cells are skipped). Folders may hold
    .GM1 or .GM2 saves. The fit is pulled towards the current weights so a handful of matches cannot overfit.
    """
    import pandas as pd

    from . import advantage, calibrate as c
    from .web import service

    lab = pd.read_csv(labels)
    frames: dict[str, pd.DataFrame] = {}
    for r in lab.itertuples():
        if not isinstance(getattr(r, column), str):
            continue
        d = root / r.folder
        files = [(f.name, f.read_bytes()) for f in sorted(d.iterdir()) if f.is_file() and f.suffix.lower().startswith(".gm")]
        if files:
            frames[r.folder] = pd.DataFrame(service.analyze(files)["rows"])
    wins = {f: w for f, w in zip(lab.folder, lab[column]) if isinstance(w, str) and w in ("Red", "Blue")}
    ms = c.to_matches(frames, wins)
    typer.echo(f"{len(ms)} usable matches ({sum(m.y for m in ms)} won by Red)")
    for name, fn in (("current weights", c.predict_with_weights(advantage.Weights())),
                     ("fitted (prior)", c.predict_fitted(prior_strength, use_prior=True)),
                     ("fitted (free)", c.predict_fitted(2.0))):
        ev = c.evaluate(ms, fn)
        typer.echo(f"{name:16s} held-out log-loss {ev.logloss.mean():.3f}  days rated correctly {ev.acc.mean():.0%}")
    beta = c.fit_all(ms, prior_strength, use_prior=True)
    typer.echo(f"suggested weights: {c.to_weights(beta)}")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> None:
    """Start the web UI. Local-folder analysis is enabled only on loopback hosts."""
    import os
    import webbrowser

    import uvicorn

    if host in ("127.0.0.1", "localhost", "::1"):
        os.environ["H3_ALLOW_LOCAL_PATH"] = "1"
    if open_browser:
        webbrowser.open(f"http://{host}:{port}")
    uvicorn.run("h3analyzer.web.app:app", host=host, port=port)


if __name__ == "__main__":
    app()
