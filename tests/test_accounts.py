import io

import pytest
from fastapi.testclient import TestClient

from h3analyzer.web import h3a
from h3analyzer.web.accounts import AccountsConfig
from h3analyzer.web.app import create_app

H = {"X-H3A-Request": "1"}
USERS = {"tok-anna": {"sub": "g-1", "email": "anna@example.com", "name": "Anna", "picture": "https://x/p.png"},
         "tok-boris": {"sub": "g-2", "email": "boris@example.com", "name": "Boris", "picture": ""}}


def fake_verify(credential: str, client_id: str) -> dict:
    if client_id != "cid" or credential not in USERS:
        raise ValueError("bad token")
    return USERS[credential]


def make_result(n_days=3) -> dict:
    return {"meta": {"map": "Test map", "version": "44.11", "files": n_days}, "players": ["Red", "Blue"],
            "rows": [{"day": d, "color": c, "gold": 1} for d in range(1, n_days + 1) for c in ("Red", "Blue")],
            "details": [{"day": d, "label": f"D{d}", "heroes_available": True, "players": [], "map": {"towns": [], "mines": [], "heroes": []}}
                        for d in range(1, n_days + 1)],
            "events": [{"day": 1, "label": "D1", "player": "Red", "kind": "town", "importance": 2, "text": "Red захватил город"}],
            "weights": {"income": 0.2}, "warnings": [], "heroes_available": True, "map_objects": None}


@pytest.fixture
def client(tmp_path):
    cfg = AccountsConfig(client_id="cid", session_secret="s3cret", database_url=f"sqlite:///{tmp_path}/a.db", max_matches=3, secure_cookie=False)
    return TestClient(create_app(allow_local_path=False, accounts_cfg=cfg, google_verify=fake_verify))


def login(c, who="tok-anna"):
    r = c.post("/api/auth/google", json={"credential": who}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_disabled_without_configuration():
    c = TestClient(create_app(allow_local_path=False, accounts_cfg=AccountsConfig()))
    assert c.get("/api/config").json()["accounts"] == {"enabled": False, "client_id": None, "max_matches": 30}
    assert c.get("/api/me").status_code == 404 and c.get("/api/matches").status_code == 404


def test_login_logout_and_csrf_header(client):
    assert client.get("/api/config").json()["accounts"]["client_id"] == "cid"
    assert client.get("/api/me").json() == {"user": None}
    assert client.post("/api/auth/google", json={"credential": "tok-anna"}).status_code == 403  # no custom header
    assert client.post("/api/auth/google", json={"credential": "forged"}, headers=H).status_code == 401
    assert login(client)["user"]["email"] == "anna@example.com"
    assert client.get("/api/me").json()["user"]["name"] == "Anna"
    assert client.post("/api/auth/logout", headers=H).status_code == 200
    assert client.get("/api/me").json() == {"user": None} and client.get("/api/matches").status_code == 401


def test_allowlist(tmp_path):
    cfg = AccountsConfig(client_id="cid", session_secret="s", database_url=f"sqlite:///{tmp_path}/a.db", secure_cookie=False,
                         allowed_emails=frozenset({"anna@example.com"}))
    c = TestClient(create_app(allow_local_path=False, accounts_cfg=cfg, google_verify=fake_verify))
    assert c.post("/api/auth/google", json={"credential": "tok-boris"}, headers=H).status_code == 403
    assert c.post("/api/auth/google", json={"credential": "tok-anna"}, headers=H).status_code == 200


def test_save_list_open_rename_download_delete(client):
    login(client)
    assert client.post("/api/matches", json={"title": "Финал", "result": make_result()}).status_code == 403  # csrf
    r = client.post("/api/matches", json={"title": "Финал", "result": make_result()}, headers=H)
    assert r.status_code == 200 and r.json()["quota"]["matches"] == 1
    mid = r.json()["id"]
    lst = client.get("/api/matches").json()["matches"]
    assert lst[0]["title"] == "Финал" and lst[0]["players"] == ["Red", "Blue"] and lst[0]["days"] == 3 and lst[0]["size"] < 5000
    got = client.get(f"/api/matches/{mid}").json()
    assert got["rows"] == make_result()["rows"] and got["saved_id"] == mid
    assert client.patch(f"/api/matches/{mid}", json={"title": "Новое имя"}, headers=H).status_code == 200
    assert client.get("/api/matches").json()["matches"][0]["title"] == "Новое имя"
    d = client.get(f"/api/matches/{mid}/download")
    assert d.status_code == 200 and d.content[:3] == b"H3A" and ".h3a" in d.headers["content-disposition"]
    assert client.delete(f"/api/matches/{mid}", headers=H).status_code == 200
    assert client.get(f"/api/matches/{mid}").status_code == 404 and client.get("/api/matches").json()["matches"] == []


def test_users_cannot_touch_each_others_matches(client):
    login(client, "tok-anna")
    mid = client.post("/api/matches", json={"result": make_result()}, headers=H).json()["id"]
    login(client, "tok-boris")
    assert client.get("/api/matches").json()["matches"] == []
    assert client.get(f"/api/matches/{mid}").status_code == 404
    assert client.get(f"/api/matches/{mid}/download").status_code == 404
    assert client.delete(f"/api/matches/{mid}", headers=H).status_code == 404
    assert client.patch(f"/api/matches/{mid}", json={"title": "x"}, headers=H).status_code == 404
    login(client, "tok-anna")
    assert client.get(f"/api/matches/{mid}").status_code == 200  # still there for the owner


def test_quota_and_validation(client):
    login(client)
    for i in range(3):
        assert client.post("/api/matches", json={"result": make_result()}, headers=H).status_code == 200
    r = client.post("/api/matches", json={"result": make_result()}, headers=H)
    assert r.status_code == 409 and "лимит" in r.json()["detail"]
    assert client.post("/api/matches", content=b"not json", headers=H).status_code == 400
    assert client.post("/api/matches", json={"result": {"rows": []}}, headers=H).status_code == 400


def test_h3a_roundtrip_import_open_and_untrusted_fields(client):
    res = make_result()
    res["events"][0]["importance"] = '2" onmouseover="alert(1)'  # would land in a class attribute
    res["details"][0]["day"] = "1<script>"
    blob, meta = h3a.pack(res, "T")
    _, back = h3a.unpack(blob)
    assert back["events"][0]["importance"] == 0 and back["details"][0]["day"] == 0  # coerced to numbers
    assert meta["title"] == "T" and h3a.peek(blob)["days"] == 3
    for bad in (b"", b"H3A\x09" + b"\0" * 20, blob[:-3] + b"xyz", b"H3A" + blob[3:12]):
        with pytest.raises(h3a.H3AError):
            h3a.unpack(bad)
    # viewing a file needs no account and stores nothing
    o = client.post("/api/open-h3a", files={"file": ("m.h3a", blob)})
    assert o.status_code == 200 and len(o.json()["rows"]) == 6
    assert client.post("/api/open-h3a", files={"file": ("m.h3a", b"junk")}).status_code == 400
    login(client)
    i = client.post("/api/matches/import", files={"file": ("m.h3a", blob)}, headers=H)
    assert i.status_code == 200 and client.get("/api/matches").json()["matches"][0]["title"] == "T"
    assert client.post("/api/matches/import", files={"file": ("m.h3a", b"junk")}, headers=H).status_code == 400


def test_h3a_is_small_and_sane_for_a_real_match():
    import os
    from pathlib import Path
    saves = Path(os.environ.get("H3_SAVES", "../games/HotA Random/2026.01.06 18;34 JO-Community-2.2"))
    if not saves.is_dir():
        pytest.skip("sample saves not available")
    from h3analyzer.web import service
    files = [(p.name, p.read_bytes()) for p in sorted(saves.glob("*.GM1"))[:10]]
    blob, _ = h3a.pack(service.analyze(files))
    assert len(blob) < 150_000 and len(blob) < sum(len(b) for _, b in files) / 5


def test_broken_database_does_not_take_the_site_down(tmp_path):
    cfg = AccountsConfig(client_id="cid", session_secret="s", database_url="postgresql://nobody:x@127.0.0.1:1/none", secure_cookie=False)
    c = TestClient(create_app(allow_local_path=False, accounts_cfg=cfg, google_verify=fake_verify))
    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/api/config").json()["accounts"]["enabled"] is False
    assert c.get("/api/me").status_code == 404
