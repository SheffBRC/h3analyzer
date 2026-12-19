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
