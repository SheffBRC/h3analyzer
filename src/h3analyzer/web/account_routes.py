"""HTTP API of the personal cabinet. Google sign-in uses Google Identity Services: the browser gets an ID token,
we verify it (signature, audience, expiry, verified e-mail) and keep the user in a signed, HttpOnly session cookie.
State-changing calls also need the custom header ``X-H3A-Request`` (a cross-site form cannot send it), on top of
the SameSite cookie."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from starlette.middleware.sessions import SessionMiddleware

from . import h3a
from . import stamp as stamp_mod
from .accounts import AccountsConfig, QuotaError, Store

MAX_BODY = 12 * 1024 * 1024
CSRF_HEADER = "x-h3a-request"


def verify_google_token(credential: str, client_id: str) -> dict:
    """Validate a Google ID token and return its claims (raises ValueError otherwise)."""
    from google.auth.transport import requests as grequests
    from google.oauth2 import id_token

    claims = id_token.verify_oauth2_token(credential, grequests.Request(), client_id)
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("wrong issuer")
    if not claims.get("email_verified"):
        raise ValueError("e-mail is not verified")
    return claims


def register(app: FastAPI, cfg: AccountsConfig, verify: Callable[[str, str], dict] = verify_google_token) -> Store:
    store = Store(cfg)  # first: a broken database must fail before anything is attached to the app
    app.add_middleware(SessionMiddleware, secret_key=cfg.session_secret, session_cookie="h3a_session", same_site="lax",
                       https_only=cfg.secure_cookie, max_age=30 * 24 * 3600)

    def need_csrf(request: Request) -> None:
        if request.headers.get(CSRF_HEADER) != "1":
            raise HTTPException(403, "нет заголовка защиты запроса")

    def current(request: Request, required: bool = True):
        uid = request.session.get("uid")
        user = store.get_user(uid) if uid else None
        if user is None and required:
            raise HTTPException(401, "нужно войти через Google")
        return user

    def quota(uid: int) -> dict:
        n, total = store.usage(uid)
        return {"matches": n, "max_matches": cfg.max_matches, "bytes": total, "max_bytes": cfg.max_bytes}

    def me_payload(user) -> dict:
        return {"user": {"name": user.name, "email": user.email, "picture": user.picture}, "quota": quota(user.id)}

    @app.post("/api/auth/google")
    async def auth_google(request: Request) -> dict:
        need_csrf(request)
        try:
            credential = (await request.json())["credential"]
            claims = verify(str(credential), cfg.client_id)
        except Exception:  # bad JSON, forged/expired token, wrong audience ...
            raise HTTPException(401, "не удалось подтвердить вход через Google") from None
        email = str(claims.get("email", "")).lower()
        if cfg.allowed_emails and email not in cfg.allowed_emails:
            raise HTTPException(403, "этот аккаунт не допущен")
        user = store.upsert_user(str(claims["sub"]), email, str(claims.get("name", "")), str(claims.get("picture", "")))
        request.session.clear()
        request.session["uid"] = user.id
        return me_payload(user)

    @app.post("/api/auth/logout")
    def logout(request: Request) -> dict:
        need_csrf(request)
        request.session.clear()
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request) -> dict:
        user = current(request, required=False)
        return me_payload(user) if user else {"user": None}

    @app.get("/api/matches")
    def list_matches(request: Request) -> dict:
        user = current(request)
        return {"matches": store.list_matches(user.id), "quota": quota(user.id)}

    def stamped_blob(stamp: object, title: str) -> tuple[bytes, dict]:
        try:
            blob = stamp_mod.verify(stamp, cfg.session_secret)
            meta, result = h3a.unpack(blob)
            title = title.strip() or str(meta.get("title", ""))
            return (blob, meta) if title == meta.get("title") else h3a.pack(result, title)
        except h3a.H3AError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/matches")
    async def save_match(request: Request) -> dict:
        """Save an analysis. Only a server-issued stamp is accepted, there is no way to upload a ready file."""
        need_csrf(request)
        user = current(request)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "слишком большой запрос")
        try:
            body = json.loads(raw)
            stamp, title = body["stamp"], str(body.get("title", ""))
        except (ValueError, KeyError, TypeError):
            raise HTTPException(400, "нет подтверждения разбора: разберите партию заново") from None
        blob, meta = stamped_blob(stamp, title)
        try:
            mid = store.add_match(user.id, meta["title"], meta, blob)
        except QuotaError as e:
            raise HTTPException(409, str(e)) from e
        return {"id": mid, "title": meta["title"], "quota": quota(user.id)}

    @app.put("/api/matches/{mid}")
    async def update_match(mid: int, request: Request) -> dict:
        """Replace a saved match with a newer analysis of the same game (live watching keeps one entry up to date)."""
        need_csrf(request)
        user = current(request)
        try:
            body = json.loads(await request.body())
            stamp = body["stamp"]
        except (ValueError, KeyError, TypeError):
            raise HTTPException(400, "нет подтверждения разбора: разберите партию заново") from None
        found = store.get_blob(user.id, mid)
        if found is None:
            raise HTTPException(404, "партия не найдена")
        blob, meta = stamped_blob(stamp, found[0])
        try:
            if not store.replace(user.id, mid, meta, blob):
                raise HTTPException(404, "партия не найдена")
        except QuotaError as e:
            raise HTTPException(409, str(e)) from e
        return {"id": mid, "title": found[0], "quota": quota(user.id)}

    def load(user, mid: int) -> tuple[str, bytes]:
        found = store.get_blob(user.id, mid)
        if found is None:
            raise HTTPException(404, "партия не найдена")
        return found

    @app.get("/api/matches/{mid}")
    def open_match(mid: int, request: Request) -> dict:
        title, blob = load(current(request), mid)
        try:
            return h3a.unpack(blob)[1] | {"saved_title": title, "saved_id": mid}
        except h3a.H3AError as e:
            raise HTTPException(500, f"сохранённая партия повреждена: {e}") from e

    @app.get("/api/matches/{mid}/download")
    def download_match(mid: int, request: Request) -> Response:
        title, blob = load(current(request), mid)
        safe = re.sub(r"[^\w.\- ]+", "_", title, flags=re.U).strip()[:60] or f"match-{mid}"
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", safe).strip("_") or f"match-{mid}"
        return Response(blob, media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}.h3a\"; filename*=UTF-8''{quote(safe + '.h3a')}"})

    @app.patch("/api/matches/{mid}")
    async def rename_match(mid: int, request: Request) -> dict:
        need_csrf(request)
        user = current(request)
        try:
            title = str((await request.json())["title"]).strip()
        except (ValueError, KeyError, TypeError):
            raise HTTPException(400, "нужно поле title") from None
        if not title or not store.rename(user.id, mid, title):
            raise HTTPException(404 if title else 400, "партия не найдена" if title else "пустое название")
        return {"ok": True}

    @app.delete("/api/matches/{mid}")
    def delete_match(mid: int, request: Request) -> dict:
        need_csrf(request)
        user = current(request)
        if not store.delete(user.id, mid):
            raise HTTPException(404, "партия не найдена")
        return {"ok": True, "quota": quota(user.id)}

    return store
