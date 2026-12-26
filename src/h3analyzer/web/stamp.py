"""Proof that a match really came out of this server's analyser.

Every analysis response carries a *stamp*: the packed ``.h3a`` blob of the result, a timestamp and an HMAC over both
(key derived from ``SESSION_SECRET``). The cabinet only saves a match when the stamp verifies, so users can save
what they analysed here (including a live-watched match) but cannot put hand-made or imported files into it.
Stateless, so it survives server restarts.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

from . import h3a

MAX_AGE_S = 48 * 3600


def _key(secret: str) -> bytes:
    return hashlib.sha256(b"h3a-stamp|" + secret.encode()).digest()


def make(result: dict, secret: str, now: float | None = None) -> dict:
    blob, _ = h3a.pack(result)
    ts = int(now if now is not None else time.time())
    sig = hmac.new(_key(secret), str(ts).encode() + b"|" + blob, hashlib.sha256).hexdigest()
    return {"blob": base64.b64encode(blob).decode(), "ts": ts, "sig": sig}


def verify(stamp: object, secret: str, now: float | None = None) -> bytes:
    """The stamped blob, or :class:`h3a.H3AError`."""
    try:
        blob = base64.b64decode(stamp["blob"], validate=True)
        ts, sig = int(stamp["ts"]), str(stamp["sig"])
    except (KeyError, TypeError, ValueError):
        raise h3a.H3AError("нет подтверждения разбора: разберите партию заново") from None
    good = hmac.new(_key(secret), str(ts).encode() + b"|" + blob, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, sig):
        raise h3a.H3AError("подтверждение разбора не прошло проверку")
    if (now if now is not None else time.time()) - ts > MAX_AGE_S:
        raise h3a.H3AError("разбор устарел (больше двух суток): разберите партию заново")
    return blob
