"""In-memory watch sessions for browser-driven live observation.

A browser that cannot give the server a path (hosted deployment) polls the folder itself and
uploads only new/changed saves. The server keeps the raw saves of each session in memory
(never on disk), bounded by count, total size and idle time. A lost session (restart, eviction)
is harmless: the next sync reports every file as "needed" and the client re-sends them.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import service

MAX_SESSIONS = 8
SESSION_TTL_S = 3 * 3600
MAX_SESSION_BYTES = 200 * 1024 * 1024


@dataclass
class Session:
    id: str
    last_used: float = field(default_factory=time.monotonic)
    files: dict[str, tuple[int, int, bytes]] = field(default_factory=dict)  # name -> (size, mtime, raw)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def nbytes(self) -> int:
        return sum(len(v[2]) for v in self.files.values())


_SESSIONS: dict[str, Session] = {}
_GUARD = threading.Lock()


def _get_or_create(sid: str | None) -> Session:
    now = time.monotonic()
    with _GUARD:
        for k in [k for k, s in _SESSIONS.items() if now - s.last_used > SESSION_TTL_S]:
            del _SESSIONS[k]
        s = _SESSIONS.get(sid or "")
        if s is None:
            while len(_SESSIONS) >= MAX_SESSIONS:  # evict the least recently used
                del _SESSIONS[min(_SESSIONS, key=lambda k: _SESSIONS[k].last_used)]
            s = Session(secrets.token_urlsafe(12))
            _SESSIONS[s.id] = s
        s.last_used = now
        return s


def _clean_manifest(manifest: object) -> dict[str, tuple[int, int]]:
    if not isinstance(manifest, list) or len(manifest) > service.MAX_FILES:
        raise service.InputError(f"Некорректный список файлов (максимум {service.MAX_FILES})")
    out: dict[str, tuple[int, int]] = {}
    for m in manifest:
        try:
            name = Path(str(m["name"]).replace("\\", "/")).name
            size, mtime = int(m["size"]), int(m["mtime"])
        except (KeyError, TypeError, ValueError):
            raise service.InputError("Некорректный список файлов") from None
        if service._is_save(name) and 0 <= size <= service.MAX_FILE_BYTES:
            out[name] = (size, mtime)
    return out


def sync(session_id: str | None, manifest: object, uploads: list[tuple[str, bytes]]) -> dict:
    """Apply a client's folder snapshot and, once the session is complete, analyze it.

    Returns ``{"session", "need": [names]}`` while files are missing, else the analysis
    result (as ``service.analyze``) plus ``"session"``.
    """
    names = _clean_manifest(manifest)
    if not names:
        raise service.InputError("В папке нет файлов сохранений (.GM1 …)")
    sess = _get_or_create(session_id)
    with sess.lock:
        for raw_name, data in uploads:
            name = Path(raw_name.replace("\\", "/")).name
            if name in names:  # ignore anything the manifest does not announce
                size, mtime = names[name]
                sess.files[name] = (size, mtime, data)
        for gone in [n for n in sess.files if n not in names]:
            del sess.files[gone]
        need = [n for n, (size, mtime) in names.items() if n not in sess.files or sess.files[n][:2] != (size, mtime)]
        if need:
            return {"session": sess.id, "need": sorted(need)}
        if sess.nbytes() > MAX_SESSION_BYTES:
            sess.files.clear()
            raise service.InputError("Папка слишком большая для наблюдения через браузер")
        result = service.analyze([(n, v[2]) for n, v in sess.files.items()])
    result["session"] = sess.id
    return result
