"""Creature id -> name / AI value.

Ids and names come from h3sed (MIT, via h3forge). AI values are community
figures and NOT yet verified against the game; treat army power as approximate.
"""
from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources


@lru_cache(maxsize=1)
def table() -> dict[int, dict]:
    raw = json.loads(resources.files("h3analyzer.data").joinpath("creatures.json").read_text("utf-8"))
    return {int(k): v for k, v in raw.items()}


def name(cid: int) -> str:
    return table().get(cid, {}).get("name", f"creature#{cid}")


def ai_value(cid: int) -> int:
    return table().get(cid, {}).get("ai_value") or 0
