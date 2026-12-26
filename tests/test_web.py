import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from h3analyzer.web.app import create_app

SAVES = Path(os.environ.get("H3_SAVES", "../games/HotA Random/2026.01.06 18;34 JO-Community-2.2"))
needs_saves = pytest.mark.skipif(not SAVES.is_dir(), reason="sample save folder not available")


@pytest.fixture
def client():
    return TestClient(create_app(allow_local_path=False))


def _files(n=8, rename=None):
    out = []
    for i, p in enumerate(sorted(SAVES.glob("*.GM1"))[:n]):
        out.append(("files", (rename(i) if rename else p.name, p.read_bytes())))
    return out


def test_health_and_index(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    home = client.get("/").text
    assert "h3analyzer" in home and 'href="/privacy"' in home
    privacy = client.get("/privacy")
    assert privacy.status_code == 200
    assert "Политика конфиденциальности" in privacy.text and "Google" in privacy.text
    assert client.get("/api/config").json()["allow_local_path"] is False


def test_rejects_non_saves(client):
    r = client.post("/api/analyze", files=[("files", ("notes.txt", b"hello"))])
    assert r.status_code == 400


def test_garbage_save_is_reported_not_crashing(client):
    r = client.post("/api/analyze", files=[("files", ("111.GM1", b"not a save at all"))])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "none_parsed"


@needs_saves
def test_upload_saves(client):
    r = client.post("/api/analyze", files=_files(8))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["players"] == ["Blue", "Red"] and j["meta"]["files"] == 8
    row = next(x for x in j["rows"] if x["color"] == "Blue" and x["day"] == 1)
    assert row["gold"] == 10900 and 0 <= row["p_win"] <= 1
    assert {"share_income", "share_army", "share_towns"} <= row.keys()


@needs_saves
def test_upload_zip_and_mixed_garbage(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for _, (n, data) in _files(5):
            z.writestr("nested/dir/" + n, data)
        z.writestr("../evil.txt", b"x")  # path tricks are ignored, only basenames are used
    r = client.post("/api/analyze", files=[("files", ("match.zip", buf.getvalue())), ("files", ("readme.md", b"x"))])
    assert r.status_code == 200
    j = r.json()
    assert j["meta"]["files"] == 5 and any(w["code"] == "skipped_file" and "readme.md" in str(w["args"]) for w in j["warnings"])


@needs_saves
def test_custom_names_become_a_sequence(client):
    r = client.post("/api/analyze", files=_files(4, rename=lambda i: f"my_save_{i}.GM1"))
    assert r.status_code == 200
    j = r.json()
    assert sorted({x["day"] for x in j["rows"]}) == [1, 2, 3, 4]
    assert any(w["code"] == "custom_names" for w in j["warnings"])


@needs_saves
def test_local_path_disabled_by_default_and_works_when_enabled(client):
    assert client.post("/api/analyze-path", json={"path": str(SAVES)}).status_code == 403
    local = TestClient(create_app(allow_local_path=True))
    r = local.post("/api/analyze-path", json={"path": str(SAVES)})
    assert r.status_code == 200 and r.json()["meta"]["files"] == 51
    assert local.post("/api/analyze-path", json={"path": "/definitely/not/here"}).status_code == 400


HOTSEAT = Path(os.environ.get("H3_HOTSEAT", "../games/HotA Random/t_player"))
needs_hotseat = pytest.mark.skipif(not HOTSEAT.is_dir(), reason="hot-seat sample saves not available")


def _upload_folder(client, name, n=6):
    fs = sorted((HOTSEAT / name).glob("*.GM2"))[:n]
    return client.post("/api/analyze", files=[("files", (f.name, f.read_bytes())) for f in fs])


@needs_hotseat
def test_hotseat_gm2_with_prefix_parses(client):
    """.GM2 files carry a 73-byte prefix; the economy must be readable even if heroes are not."""
    r = _upload_folder(client, "2026.04.01 21;41 JO-com-3.1")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["players"] == ["Blue", "Red"] and j["meta"]["files"] == 6


@needs_hotseat
def test_hotseat_heroes_are_decoded(client):
    """Multiplayer saves mask the hero array; it is recovered from the file itself (see gm2.py)."""
    r = _upload_folder(client, "2026.09.18 21;43 JO-com-3.1", n=12)
    assert r.status_code == 200, r.text
    j = r.json()
    assert not any(w["code"] == "heroes_missing" for w in j["warnings"]) and j["heroes_available"]
    assert j["weights"]["army"] > 0 and j["weights"]["heroes"] > 0
    last = j["details"][-1]["players"]
    assert all(p["heroes"] for p in last)
    h = last[0]["heroes"][0]
    assert h["name"] and h["level"] >= 1 and h["army"] and h["skills"] and h["equipment"]
    exps = [p["heroes"][0]["exp"] for d in j["details"] for p in d["players"][:1] if p["heroes"]]
    assert exps == sorted(exps)  # experience only grows over the match


def test_hotseat_key_layout_and_level_table():
    from h3analyzer import gm2
    assert len(gm2._IDX) == 1160 and 0 <= gm2._IDX.max() <= 7
    assert [gm2.level_for_exp(e) for e in (0, 999, 1090, 1101, 2000, 20600, 24320, 409821)] == [1, 1, 1, 2, 3, 12, 13, 28]


@pytest.mark.skipif(not (HOTSEAT / "2025.09.19 20;21 JO Community 2.1").is_dir(), reason="44.9 sample not available")
def test_unreadable_heroes_degrade_gracefully(client):
    """Older (44.9) multiplayer saves use another layout: economy stays, heroes are reported unavailable."""
    r = _upload_folder(client, "2025.09.19 20;21 JO Community 2.1")
    assert r.status_code == 200, r.text
    j = r.json()
    assert any(w["code"] == "heroes_missing" for w in j["warnings"]) and not j["heroes_available"]
    assert max(x["income_gold"] for x in j["rows"]) > 0  # economy is still analysed
    assert j["weights"]["army"] == 0 and j["weights"]["heroes"] == 0  # no data -> no weight


def test_folder_state_requires_local_mode(client):
    assert client.post("/api/folder-state", json={"path": "."}).status_code == 403


@needs_saves
def test_folder_state_tracks_new_saves(tmp_path):
    c = TestClient(create_app(allow_local_path=True))
    saves = sorted(SAVES.glob("*.GM1"))[:4]
    for p in saves[:2]:
        (tmp_path / p.name).write_bytes(p.read_bytes())
    s1 = c.post("/api/folder-state", json={"path": str(tmp_path)}).json()
    assert s1["files"] == 2 and c.post("/api/folder-state", json={"path": str(tmp_path)}).json() == s1  # stable
    a1 = c.post("/api/analyze-path", json={"path": str(tmp_path)}).json()
    (tmp_path / saves[2].name).write_bytes(saves[2].read_bytes())  # a new autosave appears
    s2 = c.post("/api/folder-state", json={"path": str(tmp_path)}).json()
    assert s2["files"] == 3 and s2["signature"] != s1["signature"] and s2["latest"] == saves[2].name
    a2 = c.post("/api/analyze-path", json={"path": str(tmp_path)}).json()
    assert a2["meta"]["files"] == a1["meta"]["files"] + 1


def test_folder_state_missing_folder():
    c = TestClient(create_app(allow_local_path=True))
    assert c.post("/api/folder-state", json={"path": "/no/such/folder"}).status_code == 400


def _manifest(paths):
    import json
    return json.dumps([{"name": p.name, "size": p.stat().st_size, "mtime": int(p.stat().st_mtime * 1000)} for p in paths])


@needs_saves
def test_watch_sync_flow():
    c = TestClient(create_app(allow_local_path=False))  # must work on a hosted (non-local) server
    saves = sorted(SAVES.glob("*.GM1"))[:4]
    r = c.post("/api/watch/sync", data={"manifest": _manifest(saves[:2])}).json()
    assert sorted(r["need"]) == sorted(p.name for p in saves[:2]) and r["session"]
    sid = r["session"]
    up = [("files", (p.name, p.read_bytes())) for p in saves[:2]]
    r = c.post("/api/watch/sync", data={"manifest": _manifest(saves[:2]), "session": sid}, files=up).json()
    assert r["session"] == sid and r["meta"]["files"] == 2 and "rows" in r
    # a new autosave appears: only it is requested and uploaded
    m3 = _manifest(saves[:3])
    r = c.post("/api/watch/sync", data={"manifest": m3, "session": sid}).json()
    assert r["need"] == [saves[2].name]
    r = c.post("/api/watch/sync", data={"manifest": m3, "session": sid},
               files=[("files", (saves[2].name, saves[2].read_bytes()))]).json()
    assert r["meta"]["files"] == 3
    # server lost the session: everything is requested again, nothing crashes
    r = c.post("/api/watch/sync", data={"manifest": m3, "session": "unknown"}).json()
    assert len(r["need"]) == 3 and r["session"] != "unknown"


@needs_saves
def test_watch_sync_ignores_unannounced_and_traversal_names():
    c = TestClient(create_app(allow_local_path=False))
    saves = sorted(SAVES.glob("*.GM1"))[:2]
    files = [("files", ("../../evil/" + saves[0].name, saves[0].read_bytes())),
             ("files", ("999.GM1", saves[1].read_bytes()))]  # not in the manifest
    r = c.post("/api/watch/sync", data={"manifest": _manifest(saves[:1])}, files=files).json()
    assert r["meta"]["files"] == 1  # only the announced (basename-sanitised) file was used


def test_watch_sync_validation():
    c = TestClient(create_app())
    assert c.post("/api/watch/sync", data={"manifest": "not json"}).status_code == 400
    assert c.post("/api/watch/sync", data={"manifest": "[]"}).status_code == 400
    assert c.post("/api/watch/sync", data={"manifest": '[{"name": 1}]'}).status_code == 400
    assert c.post("/api/watch/sync", data={"manifest": '[{"name":"a.txt","size":1,"mtime":1}]'}).status_code == 400


def test_names_lookup_and_fallbacks():
    from h3analyzer import names
    assert names.artifact(7) == "Centaur's Axe" and names.artifact(1, 9) == "Spell Scroll: Town Portal"
    assert names.spell_name(15) == "Magic Arrow" and names.skill(13) == "Estates"
    assert names.artifact(9999) == "artifact #9999" and names.hero_class(99) == "class #99"
    # Fortress levels are not consecutive creature ids; the eight classic towns map level -> creature
    assert names.buildings(7, 1 << 32) == ["Serpent Fly dwelling"] and names.buildings(0, 1 << 30) == ["Pikeman dwelling"]
    # only the highest mage guild / hall is listed
    assert names.buildings(0, 0b11 | (1 << 10) | (1 << 12)) == ["Mage Guild 2", "City Hall"]


@needs_saves
def test_analysis_contains_day_details(client):
    r = client.post("/api/analyze", files=_files(6)).json()
    assert len(r["details"]) == r["meta"]["files"]
    d = r["details"][-1]
    assert {"day", "label", "heroes_available", "players"} <= d.keys()
    p = d["players"][0]
    assert set(p["resources"]) == {"wood", "mercury", "ore", "sulfur", "crystal", "gems", "gold"}
    assert p["towns"] and "buildings" in p["towns"][0] and "garrison" in p["towns"][0]
    h = p["heroes"][0]
    assert h["level"] >= 1 and {"skills", "army", "equipment", "backpack", "spells"} <= h.keys()


@needs_saves
def test_analysis_contains_map_and_events(client):
    r = client.post("/api/analyze", files=_files(8)).json()
    m = r["details"][-1]["map"]
    assert m["towns"] and m["mines"] and all(0 <= t["x"] < 256 and t["z"] in (0, 1) for t in m["towns"])
    assert all(h["x"] >= 0 for h in m["heroes"])  # unknown positions are dropped, never plotted at (-1, -1)
    assert isinstance(r["events"], list) and all({"day", "kind", "importance", "code", "args"} <= e.keys() for e in r["events"])


def test_map_object_classification():
    from h3analyzer.save import MapObject
    from h3analyzer.web.mapobjects import classify
    mk = lambda cls, sub=0, name="x.def": MapObject(5, 5, 0, cls, sub, name)  # noqa: E731
    assert classify(mk(54, 39, "avwnagx0.def")) == ("monster", "Guard: Naga Queen")
    assert classify(mk(79, 6, "avtgold0.def")) == ("resource", "Gold")
    assert classify(mk(5, 21, "ava0021.def")) == ("artifact", "Helm of Chaos")
    assert classify(mk(53)) is None and classify(mk(98)) is None  # mines/towns come with owners from their own records
    assert classify(mk(134, 0, "avlmtds3.def")) is None and classify(mk(140, 0, "grsmnt03.def")) is None  # scenery
    assert classify(mk(146, 0, "avxtwngt.def")) == ("other", "Town Gate")


@needs_saves
def test_analysis_contains_map_catalogue(client):
    r = client.post("/api/analyze", files=_files(3)).json()
    mo = r["map_objects"]
    kinds = {o[3] for o in mo["objects"]}
    assert {"monster", "resource", "artifact"} <= kinds and mo["size"] >= 36
    assert all(len(row) == mo["size"] for row in mo["obstacles"]["0"]) and len(mo["obstacles"]["0"]) == mo["size"]
    assert any(c != "0" for row in mo["obstacles"]["0"] for c in row)  # scenery produced an obstacle density


@needs_saves
def test_tilemap_terrain_and_presence_in_ordinary_saves():
    from h3analyzer import save
    files = sorted(SAVES.glob("*.GM1"))
    a, b = save.parse(files[0].read_bytes()), save.parse(files[-1].read_bytes())
    tm = a.tilemap
    assert tm is not None and tm.size >= 36 and len(tm.terrain) == tm.size ** 2 * tm.levels
    assert max(tm.terrain) <= 12 and len(set(tm.terrain[: tm.size ** 2])) >= 2
    gone = {i for i in tm.present if i not in b.tilemap.present}  # defeated guards / picked items disappear
    assert gone and all(i < len(a.objects) for i in gone)


@needs_hotseat
def test_tilemap_of_multiplayer_saves_is_decoded():
    from h3analyzer import save
    f = sorted((HOTSEAT / "2026.09.18 21;43 JO-com-3.1").glob("*.GM2"))[0]
    tm = save.parse(f.read_bytes()).tilemap
    assert tm is not None and tm.levels == 2 and tm.size == 144
    assert max(tm.terrain) <= 12 and len(set(tm.terrain[: tm.size ** 2])) >= 3  # real relief, not noise
    assert sum(tm.terrain[tm.size ** 2 :].count(9) for _ in [0]) > tm.size ** 2 // 2  # unused underground = rock


@needs_saves
def test_map_catalogue_has_terrain_and_object_lifetimes(client):
    r = client.post("/api/analyze", files=_files(8)).json()
    mo = r["map_objects"]
    assert mo["terrain"] and "0" in mo["terrain"]["levels"]
    rows = mo["terrain"]["levels"]["0"]["terrain"]
    assert len(rows) == mo["terrain"]["size"] and all(len(x) == len(rows) for x in rows)
    assert any(o[5] is not None for o in mo["objects"])  # something was defeated or picked up within 8 days
    assert any(e["kind"] in ("guard", "pickup", "loot") for e in r["events"])


@needs_saves
def test_regions_and_clearing_events(client):
    r = client.post("/api/analyze", files=_files(8)).json()
    mo = r["map_objects"]
    assert mo["regions"] and all(0 <= o[6] < len(mo["regions"]) for o in mo["objects"] if o[6] >= 0)
    guards = [e for e in r["events"] if e["kind"] == "guard"]
    assert guards and all(e["code"] == "guards_defeated" for e in guards)
    assert any(e["args"]["region"] for e in guards)
