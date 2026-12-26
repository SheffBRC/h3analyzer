"""``.h3a``: the app's own compact container for one analysed match.

A match is stored as its *analysis* (timelines, per-day snapshots, chronicle, map catalogue), not as the
game saves: 37 saves of ~9 MB become ~50 KB. Layout (little endian)::

    0   3   magic "H3A"
    3   1   format version (1)
    4   1   codec (1 = LZMA)
    5   1   reserved (0)
    6   4   N, length of the metadata block
    10  N   metadata, UTF-8 JSON: title/map/players/days/... (readable without unpacking the payload)
    ..  4   CRC32 of the payload
    ..  *   payload: LZMA-compressed UTF-8 JSON of the analysis result

Files from users are untrusted: size limits apply while decompressing and :func:`sanitize` coerces the
fields that the page puts into attributes before anything is stored or shown.
"""
from __future__ import annotations

import json
import lzma
import struct
import zlib
from datetime import datetime, timezone

from .errors import CodedError

MAGIC = b"H3A"
VERSION = 1
CODEC_LZMA = 1
MAX_UNPACKED = 40 * 1024 * 1024  # decompressed payload
MAX_META = 16 * 1024
MAX_FILE = 8 * 1024 * 1024  # packed file
KEYS = ("meta", "players", "rows", "details", "events", "weights", "warnings", "heroes_available", "map_objects")


class H3AError(CodedError):
    """The file is not a valid .h3a (or too large)."""


def make_meta(result: dict, title: str = "") -> dict:
    m = result.get("meta") or {}
    days = len(result.get("details") or [])
    return {
        "title": (title or f"{m.get('map') or 'Match'} · {' vs '.join(result.get('players') or [])} · {days} d.")[:120],
        "map": str(m.get("map") or "")[:80], "version": str(m.get("version") or "")[:16],
        "players": [str(p)[:24] for p in (result.get("players") or [])][:8], "days": days,
        "files": int(m.get("files") or 0), "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def pack(result: dict, title: str = "") -> tuple[bytes, dict]:
    """Serialise an analysis result; returns ``(blob, meta)``."""
    result = sanitize(result)
    meta = make_meta(result, title)
    payload = lzma.compress(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode(), preset=6)
    mb = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode()
    blob = MAGIC + bytes([VERSION, CODEC_LZMA, 0]) + struct.pack("<I", len(mb)) + mb + struct.pack("<I", zlib.crc32(payload)) + payload
    if len(blob) > MAX_FILE:
        raise H3AError("h3a_pack_big")
    return blob, meta


def _header(blob: bytes) -> tuple[dict, int]:
    if len(blob) > MAX_FILE:
        raise H3AError("h3a_too_big")
    if len(blob) < 14 or blob[:3] != MAGIC:
        raise H3AError("h3a_not_file")
    if blob[3] != VERSION or blob[4] != CODEC_LZMA:
        raise H3AError("h3a_version", version=blob[3])
    (n,) = struct.unpack_from("<I", blob, 6)
    if n > MAX_META or 10 + n + 4 > len(blob):
        raise H3AError("h3a_header")
    try:
        meta = json.loads(blob[10 : 10 + n].decode())
    except ValueError:
        raise H3AError("h3a_meta") from None
    if not isinstance(meta, dict):
        raise H3AError("h3a_meta")
    return meta, 10 + n


def peek(blob: bytes) -> dict:
    """Metadata only (cheap)."""
    return _header(blob)[0]


def unpack(blob: bytes) -> tuple[dict, dict]:
    """``(meta, sanitised analysis result)``; raises :class:`H3AError` for anything unexpected."""
    meta, off = _header(blob)
    (crc,) = struct.unpack_from("<I", blob, off)
    payload = blob[off + 4 :]
    if zlib.crc32(payload) != crc:
        raise H3AError("h3a_checksum")
    dec = lzma.LZMADecompressor()
    try:
        raw = dec.decompress(payload, max_length=MAX_UNPACKED)
    except lzma.LZMAError:
        raise H3AError("h3a_compression") from None
    if not dec.eof:
        raise H3AError("h3a_unpacked_big")
    try:
        result = json.loads(raw.decode())
    except ValueError:
        raise H3AError("h3a_data") from None
    return meta, sanitize(result)


def _int(v, default=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _plain(v, depth=0):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return v[:80]
    if isinstance(v, list) and depth < 3:
        return [_plain(x, depth + 1) for x in v[:20]]
    return None


def _args(a) -> dict:
    """Event arguments are rendered by the page: only plain scalars and short lists survive."""
    return {str(k)[:20]: _plain(v) for k, v in list(a.items())[:12]} if isinstance(a, dict) else {}


def sanitize(result: object) -> dict:
    """Keep known top-level keys and force the values the page uses unescaped (numbers, classes) to numbers."""
    if not isinstance(result, dict):
        raise H3AError("h3a_structure")
    out = {k: result[k] for k in KEYS if k in result}
    if not isinstance(out.get("rows"), list) or not isinstance(out.get("details"), list) or not out["details"]:
        raise H3AError("h3a_no_data")
    if len(out["rows"]) > 100_000 or len(out["details"]) > 2_000:
        raise H3AError("h3a_too_many")
    out["details"] = [d for d in out["details"] if isinstance(d, dict)]
    for d in out["details"]:
        d["day"] = _int(d.get("day"))
    out["events"] = [
        {**e, "day": _int(e.get("day")), "importance": max(0, min(3, _int(e.get("importance")))),
         "kind": str(e.get("kind", ""))[:20], "player": str(e.get("player", ""))[:24], "text": str(e.get("text", ""))[:400],
         "code": str(e.get("code", ""))[:40], "args": _args(e.get("args")),
         "label": str(e.get("label", ""))[:40]}
        for e in (out.get("events") or []) if isinstance(e, dict)
    ][:20_000]
    out["players"] = [str(p)[:24] for p in (out.get("players") or [])][:8]
    out["heroes_available"] = bool(out.get("heroes_available", True))
    return out
