import os
from pathlib import Path

import pytest

from h3analyzer import save
from h3analyzer.extract import discover

SAVES = Path(os.environ.get("H3_SAVES", "../games/HotA Random/2026.01.06 18;34 JO-Community-2.2"))
needs_saves = pytest.mark.skipif(not SAVES.is_dir(), reason="sample save folder not available")


def test_unpack_rejects_non_gzip():
    with pytest.raises(save.SaveFormatError):
        save.unpack(b"not a save")


@needs_saves
def test_all_saves_consistent_with_player_counters():
    """Town ownership found by scanning must match each player's own town counter."""
    refs = discover(SAVES)
    assert len(refs) == 51
    for ref in refs:
        d = save.load(ref.path)
        assert (d.major, d.minor) == (44, 10)
        for p in d.players:
            assert sum(t.owner == p.color for t in d.towns) == p.town_count, ref.label


@needs_saves
def test_first_day_values():
    d = save.load(discover(SAVES)[0].path)
    assert d.players[1].resources["gold"] == 10900
    assert {h.name for h in d.heroes} == {"Монер", "Сияль"}


@needs_saves
def test_income_model_matches_gold_growth_for_red_late_game():
    """Late in the sample match Red spends nothing: daily gold delta == modelled income."""
    from h3analyzer import income

    refs = {r.day_index: r for r in discover(SAVES)}
    for day in (46, 48, 49, 50):  # gold on day+1 minus gold on day == income on day
        a, b = save.load(refs[day].path), save.load(refs[day + 1].path)
        delta = b.players[0].resources["gold"] - a.players[0].resources["gold"]
        assert delta == income.daily_income(a)[0]["gold"]


@needs_saves
def test_mines_found():
    d = save.load(discover(SAVES)[0].path)
    assert len(d.mines) == 80 and all(m.owner == 0xFF for m in d.mines)
