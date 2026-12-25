"""Chronicle events from hand-built saves (no game files needed)."""
import pandas as pd

from h3analyzer.extract import SaveRef
from h3analyzer.save import HeroRec, MineRec, PlayerRec, SaveData, TownRec
from h3analyzer.web.events import build_events

NEUTRAL = 0xFF


def town(owner, name="Alpha", x=10, y=10):
    return TownRec(owner, 0, x, y, 0, name, [], 0, 0)


def hero(owner, ht=5, level=1, name="Orrin"):
    return HeroRec(ht, owner, 0, name, level, 0, 0, 1, 1, 1, 1, [], [], {}, 3, 3)


def save(towns=(), heroes=(), mines=()):
    players = [PlayerRec(i, 0, 0, [], {"gold": 0}) for i in range(8)]
    return SaveData(44, 11, "t", players, list(heroes), list(towns), list(mines), [])


def ref(day):
    return SaveRef(f"{day}.GM1", 1, 1, day)


def frame(rows):  # rows: (day, color, towns, heroes, army, gold)
    return pd.DataFrame(rows, columns=["day", "color", "towns", "heroes", "army_power", "gold"])


def texts(events, kind=None):
    return [e["text"] for e in events if kind is None or e["kind"] == kind]


def test_town_capture_neutral_and_enemy():
    a = save(towns=[town(NEUTRAL, "Alpha", 1, 1), town(1, "Beta", 2, 2)])
    b = save(towns=[town(0, "Alpha", 1, 1), town(0, "Beta", 2, 2)])
    ev = build_events([(ref(1), a), (ref(2), b)], frame([]))
    t = {e["text"]: e["importance"] for e in ev if e["kind"] == "town"}
    assert t["Red занял нейтральный город «Alpha» (Castle)"] == 1
    assert t["Red захватил город «Beta» (Castle) у Blue"] == 2


def test_hero_lost_hired_and_level_up_and_no_false_hero_events_without_heroes_data():
    a = save(heroes=[hero(1, 5, 8, "Sorsha"), hero(0, 6, 3, "Mephala")])
    b = save(heroes=[hero(0, 6, 4, "Mephala"), hero(0, 7, 1, "Gem")])
    ev = build_events([(ref(1), a), (ref(2), b)], frame([]))
    assert any("лишился героя «Sorsha» (ур. 8)" in x and e["importance"] == 2 for e in ev for x in [e["text"]])
    assert any("нанял героя «Gem»" in x for x in texts(ev, "hero"))
    assert any("«Mephala» вырос до 4 уровня" in x for x in texts(ev, "level"))
    unreadable = save(); unreadable.warnings.append("no heroes")  # GM2-like: heroes are not readable
    ev2 = build_events([(ref(1), a), (ref(2), unreadable)], frame([]))
    assert not [e for e in ev2 if e["kind"] in ("hero", "hero_lost", "level", "artifact")]


def test_mines_aggregated_and_elimination_army_and_treasury():
    mine = lambda o: MineRec(o, 2, 5, 5, 0)  # noqa: E731
    ev = build_events([(ref(1), save(mines=[mine(NEUTRAL)])), (ref(2), save(mines=[mine(0)]))], frame([]))
    assert texts(ev, "mine") == ["Red захватил шахты: руда ×1"]
    df = frame([(1, "Blue", 2, 1, 100_000, 80_000), (2, "Blue", 0, 0, 20_000, 10_000)])
    ev = build_events([(ref(1), save()), (ref(2), save())], df)
    assert texts(ev, "elim") == ["Blue остался без городов и без героев"]
    assert next(e for e in ev if e["kind"] == "army")["importance"] == 2 and "на 80%" in texts(ev, "army")[0]
    assert len(texts(ev, "gold")) == 1
    small = frame([(1, "Red", 1, 1, 1_000, 10), (2, "Red", 1, 1, 10, 5)])  # tiny armies/treasuries stay quiet
    assert not [e for e in build_events([(ref(1), save()), (ref(2), save())], small) if e["kind"] in ("army", "gold")]
