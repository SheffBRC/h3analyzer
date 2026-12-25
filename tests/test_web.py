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
    assert "h3analyzer" in client.get("/").text
    assert client.get("/api/config").json()["allow_local_path"] is False


def test_rejects_non_saves(client):
    r = client.post("/api/analyze", files=[("files", ("notes.txt", b"hello"))])
    assert r.status_code == 400


def test_garbage_save_is_reported_not_crashing(client):
    r = client.post("/api/analyze", files=[("files", ("111.GM1", b"not a save at all"))])
    assert r.status_code == 400 and "разобрать" in r.json()["detail"]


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
    assert j["meta"]["files"] == 5 and any("readme.md" in w for w in j["warnings"])


@needs_saves
def test_custom_names_become_a_sequence(client):
    r = client.post("/api/analyze", files=_files(4, rename=lambda i: f"my_save_{i}.GM1"))
    assert r.status_code == 200
    j = r.json()
    assert sorted({x["day"] for x in j["rows"]}) == [1, 2, 3, 4]
    assert any("NNN.GMk" in w for w in j["warnings"])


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
def test_hotseat_without_heroes_degrades_gracefully(client):
    r = _upload_folder(client, "2026.09.18 21;43 JO-com-3.1")
    assert r.status_code == 200, r.text
    j = r.json()
    assert any("массив героев" in w for w in j["warnings"])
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
