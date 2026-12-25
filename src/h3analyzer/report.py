"""Build the per-day player timeline and an HTML report."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import advantage, creatures
from .extract import Tables

COLORS = {"Red": "#d62728", "Blue": "#1f77b4", "Tan": "#c8a46a", "Green": "#2ca02c",
          "Orange": "#ff7f0e", "Purple": "#9467bd", "Teal": "#17becf", "Pink": "#e377c2"}


def timeline(t: Tables) -> pd.DataFrame:
    """One row per (day, player) with the headline metrics."""
    st = t.stacks.copy()
    st["power"] = st["creature_id"].map(creatures.ai_value) * st["count"]
    army = st.groupby(["day", "player"], as_index=False).agg(army_power=("power", "sum"), creatures=("count", "sum"))
    # strongest hero = the one with the highest level (ties: most artifacts); extras are summed separately
    ranked = t.heroes.sort_values(["day", "player", "level", "artifacts"])
    heroes = ranked.groupby(["day", "player"], as_index=False).agg(
        hero_levels=("level", "sum"), artifacts=("artifacts", "sum"),
        top_hero_level=("level", "last"), top_hero_artifacts=("artifacts", "last"))
    towns = t.towns.groupby(["day", "player"], as_index=False).agg(buildings=("buildings", "sum"))
    df = t.players.merge(army, how="left", on=["day", "player"]).merge(heroes, how="left", on=["day", "player"]).merge(towns, how="left", on=["day", "player"])
    df = df.fillna({"army_power": 0, "creatures": 0, "hero_levels": 0, "artifacts": 0, "buildings": 0,
                   "top_hero_level": 0, "top_hero_artifacts": 0})
    num = ["army_power", "creatures", "hero_levels", "artifacts", "buildings", "top_hero_level", "top_hero_artifacts"]
    df[num] = df[num].astype(float)  # empty source tables would otherwise leave object dtype
    return df


def html(df: pd.DataFrame, title: str) -> str:
    df = advantage.score(df)
    metrics = [("p_win", "Индекс преимущества v1: вероятность победы (НЕ откалиброван)"), ("gold", "Золото"), ("income_gold", "Доход золота в день"), ("mines", "Шахты"), ("army_power", "Сила армии (AI value, приблизительно)"),
               ("towns", "Города"), ("hero_levels", "Сумма уровней героев")]
    metrics = metrics[:8]
    fig = make_subplots(rows=4, cols=2, subplot_titles=[m[1] for m in metrics], vertical_spacing=0.1)
    for i, (col, _) in enumerate(metrics):
        r, c = divmod(i, 2)
        for color, g in df.groupby("color"):
            fig.add_trace(go.Scatter(x=g["day"], y=g[col], name=color, legendgroup=color,
                                     showlegend=(i == 0), line={"color": COLORS.get(color)}),
                          row=r + 1, col=c + 1)
    fig.update_layout(title=title, height=1250, template="plotly_white", hovermode="x unified")
    fig.update_xaxes(title_text="День")
    return fig.to_html(include_plotlyjs="cdn", full_html=True)
