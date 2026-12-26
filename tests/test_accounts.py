import io

import pytest
from fastapi.testclient import TestClient

from h3analyzer.web import h3a, stamp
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


def S(result=None, secret="s3cret", now=None) -> dict:
    """A stamp as the server attaches to a real analysis."""
    return stamp.make(result or make_result(), secret, now)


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
    assert client.post("/api/matches", json={"title": "Финал", "stamp": S()}).status_code == 403  # csrf
    r = client.post("/api/matches", json={"title": "Финал", "stamp": S()}, headers=H)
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
    mid = client.post("/api/matches", json={"stamp": S()}, headers=H).json()["id"]
    login(client, "tok-boris")
    assert client.get("/api/matches").json()["matches"] == []
    assert client.get(f"/api/matches/{mid}").status_code == 404
    assert client.get(f"/api/matches/{mid}/download").status_code == 404
    assert client.delete(f"/api/matches/{mid}", headers=H).status_code == 404
    assert client.patch(f"/api/matches/{mid}", json={"title": "x"}, headers=H).status_code == 404
    login(client, "tok-anna")
    assert client.get(f"/api/matches/{mid}").status_code == 200  # still there for the owner


def test_quota_and_the_stamp_is_required(client):
    login(client)
    for i in range(3):
        assert client.post("/api/matches", json={"stamp": S()}, headers=H).status_code == 200
    r = client.post("/api/matches", json={"stamp": S()}, headers=H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "quota_matches"
    assert client.post("/api/matches", content=b"not json", headers=H).status_code == 400
    assert client.post("/api/matches", json={"result": make_result()}, headers=H).status_code == 400  # no ready data accepted
    assert client.post("/api/matches", json={"stamp": {"blob": "AAAA", "ts": 1, "sig": "00"}}, headers=H).status_code == 400


def test_forged_stale_and_foreign_stamps_are_rejected(client):
    login(client)
    st = S()
    forged = {**st, "blob": S(make_result(9))["blob"]}                 # blob from another stamp, signature of this one
    assert client.post("/api/matches", json={"stamp": forged}, headers=H).status_code == 400
    assert client.post("/api/matches", json={"stamp": S(secret="other-server")}, headers=H).status_code == 400
    old = S(now=1_000_000)                                           # more than two days old
    r = client.post("/api/matches", json={"stamp": old}, headers=H)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "stamp_stale"
    own = h3a.pack(make_result())[0]                                  # a valid .h3a someone made by hand: no signature
    import base64
    assert client.post("/api/matches", json={"stamp": {"blob": base64.b64encode(own).decode(), "ts": 1, "sig": "x"}}, headers=H).status_code == 400
    assert client.get("/api/matches").json()["matches"] == []


def test_update_replaces_a_saved_match_and_keeps_its_title(client):
    login(client)
    mid = client.post("/api/matches", json={"title": "Онлайн", "stamp": S(make_result(3))}, headers=H).json()["id"]
    r = client.put(f"/api/matches/{mid}", json={"stamp": S(make_result(7))}, headers=H)
    assert r.status_code == 200 and r.json()["title"] == "Онлайн"
    lst = client.get("/api/matches").json()["matches"]
    assert len(lst) == 1 and lst[0]["days"] == 7 and lst[0]["title"] == "Онлайн"
    assert client.get(f"/api/matches/{mid}").json()["details"][-1]["day"] == 7
    assert client.put(f"/api/matches/{mid}", json={"stamp": S()}).status_code == 403  # csrf
    login(client, "tok-boris")
    assert client.put(f"/api/matches/{mid}", json={"stamp": S()}, headers=H).status_code == 404  # not the owner


def test_no_way_to_upload_a_ready_file_into_the_cabinet(client):
    login(client)
    blob = h3a.pack(make_result())[0]
    r = client.post("/api/matches/import", files={"file": ("m.h3a", blob)}, headers=H)
    assert r.status_code in (404, 405)


def test_h3a_roundtrip_open_and_untrusted_fields(client):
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


def test_real_analysis_is_stamped_and_can_be_saved(client, tmp_path):
    import os
    from pathlib import Path
    saves = Path(os.environ.get("H3_SAVES", "../games/HotA Random/2026.01.06 18;34 JO-Community-2.2"))
    if not saves.is_dir():
        pytest.skip("sample saves not available")
    files = [("files", (p.name, p.read_bytes())) for p in sorted(saves.glob("*.GM1"))[:5]]
    r = client.post("/api/analyze", files=files).json()
    assert set(r["stamp"]) == {"blob", "ts", "sig"}
    login(client)
    mid = client.post("/api/matches", json={"title": "Разбор", "stamp": r["stamp"]}, headers=H).json()["id"]
    back = client.get(f"/api/matches/{mid}").json()
    assert back["rows"] == r["rows"] and "stamp" not in back  # the stamp itself is not stored in the match
    plain = TestClient(create_app(allow_local_path=False, accounts_cfg=AccountsConfig()))
    assert "stamp" not in plain.post("/api/analyze", files=files).json()  # nothing extra without accounts
