"""UI-independent analysis service: raw uploads in, JSON-ready result out."""
from __future__ import annotations

import hashlib
import io
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

from .. import advantage, report, save
from ..extract import SaveRef, build, parse_name
from .details import day_details
from .events import build_events
from .mapobjects import build as build_map_objects
from .mapobjects import object_events

MAX_FILES = 300
MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_TOTAL_BYTES = 400 * 1024 * 1024
SAVE_SUFFIXES = (".gm1", ".gm2", ".gm3", ".gm4", ".gm5", ".gm6", ".gm7", ".gm8", ".cgm")


_PARSE_CACHE: OrderedDict[bytes, save.SaveData] = OrderedDict()
_PARSE_CACHE_MAX = 512


def parse_cached(raw: bytes) -> save.SaveData:
    """``save.parse`` memoised by content hash: re-analysing a growing folder only parses new files."""
    key = hashlib.blake2b(raw, digest_size=16).digest()
    hit = _PARSE_CACHE.get(key)
    if hit is not None:
        _PARSE_CACHE.move_to_end(key)
        return hit
    data = save.parse(raw)  # failures are not cached: the exception propagates
    _PARSE_CACHE[key] = data
    while len(_PARSE_CACHE) > _PARSE_CACHE_MAX:
        _PARSE_CACHE.popitem(last=False)
    return data


class InputError(ValueError):
    """The user's input cannot be analyzed (reported as HTTP 400)."""


def _is_save(name: str) -> bool:
    return name.lower().endswith(SAVE_SUFFIXES)


def flatten(uploads: list[tuple[str, bytes]]) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Expand zip archives in memory. Names are reduced to their basename (no path use)."""
    out: list[tuple[str, bytes]] = []
    warnings: list[str] = []
    total = 0
    for name, data in uploads:
        base = Path(name.replace("\\", "/")).name
        if base.lower().endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                warnings.append(f"{base}: не zip-архив")
                continue
            for info in zf.infolist():
                member = Path(info.filename.replace("\\", "/")).name
                if info.is_dir() or not _is_save(member):
                    continue
                total += info.file_size
                if info.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise InputError("Архив слишком большой после распаковки")
                out.append((member, zf.read(info)))
        elif _is_save(base):
            total += len(data)
            out.append((base, data))
        else:
            warnings.append(f"{base}: пропущен (ожидаются файлы .GM1…)")
        if total > MAX_TOTAL_BYTES or len(out) > MAX_FILES:
            raise InputError(f"Слишком много данных: максимум {MAX_FILES} файлов")
    return out, warnings


def _order(files: list[tuple[str, bytes]], warnings: list[str]) -> list[tuple[SaveRef, bytes]]:
    named = [(r, d) for n, d in files if (r := parse_name(n))]
    if named:
        for n, _ in files:
            if parse_name(n) is None:
                warnings.append(f"{n}: имя не вида NNN.GMk, файл пропущен")
        # same day twice (e.g. several GMk views of one day): keep the first
        seen, uniq = set(), []
        for r, d in sorted(named, key=lambda x: (x[0].day_index, x[0].name)):
            if r.day_index in seen:
                warnings.append(f"{r.name}: день {r.label} уже есть, пропущен")
                continue
            seen.add(r.day_index)
            uniq.append((r, d))
        return uniq


def analyze(uploads: list[tuple[str, bytes]]) -> dict:
    files, warnings = flatten(uploads)
    if not files:
        raise InputError("Не найдено ни одного файла сохранения (.GM1 …)")
    named = [(parse_name(n), d) for n, d in files]
    custom = not any(r for r, _ in named)
    parsed: list[tuple[SaveRef, save.SaveData]] = []
    no_heroes = False
    if custom:
        warnings.append("Имена не вида NNN.GMk: файлы упорядочены по имени, «день» = номер файла")
        entries = [(SaveRef(n, 1, 1, 1), d) for n, d in sorted(files)]
    else:
        entries = _order(files, warnings)
    for i, (ref, raw) in enumerate(entries, 1):
        try:
            data = parse_cached(raw)
        except (save.SaveFormatError, IndexError, ValueError, KeyError) as e:
            warnings.append(f"{ref.name}: не удалось разобрать ({e})")
            continue
        if custom:
            ref = _SeqRef(ref.name, i)
        if data.warnings:
            no_heroes = True
            note = f"{ref.name}: {data.warnings[0]}"
            if note not in warnings and sum(w.endswith(data.warnings[0]) for w in warnings) < 3:
                warnings.append(note)
        parsed.append((ref, data))
    if not parsed:
        raise InputError("Ни один файл не удалось разобрать. " + "; ".join(warnings[:3]))
    meta = {"map": parsed[-1][1].map_name, "version": f"{parsed[-1][1].major}.{parsed[-1][1].minor}"}
    tables = build(parsed)
    df = advantage.score(report.timeline(tables))
    df = df.replace([np.inf, -np.inf], np.nan).fillna(0)
    cols = [c for c in df.columns if c not in ("player",)]
    weights = dict(advantage.Weights().__dict__)
    if no_heroes:  # armies live mostly in hero stacks: without them army/hero shares would mislead
        weights["army"] = weights["heroes"] = 0.0
    catalogue = build_map_objects([data for _, data in parsed])
    events = sorted(build_events(parsed, df) + object_events(parsed, catalogue), key=lambda e: (e["day"], -e["importance"]))
    return {
        "meta": {**meta, "files": len(parsed), "skipped": len(files) - len(parsed)},
        "players": sorted(df["color"].unique().tolist()),
        "rows": df[cols].to_dict("records"),
        "details": [day_details(ref, data) for ref, data in parsed],
        "events": events,
        "map_objects": catalogue,
        "warnings": warnings,
        "weights": weights,
        "heroes_available": not no_heroes,
    }


def folder_state(folder: str) -> dict:
    """Cheap fingerprint of a save folder (names, sizes, mtimes) for change polling."""
    p = Path(folder).expanduser()
    if not p.is_dir():
        raise InputError(f"Папка не найдена: {p}")
    items = []
    for f in sorted(p.iterdir()):
        if f.is_file() and _is_save(f.name):
            st = f.stat()
            items.append((f.name, st.st_size, st.st_mtime_ns))
    sig = hashlib.blake2b(repr(items).encode(), digest_size=8).hexdigest()
    latest = max(items, key=lambda i: i[2])[0] if items else None
    return {"files": len(items), "signature": sig, "latest": latest}


def analyze_folder(folder: str) -> dict:
    p = Path(folder).expanduser()
    if not p.is_dir():
        raise InputError(f"Папка не найдена: {p}")
    files = [(f.name, f.read_bytes()) for f in sorted(p.iterdir()) if f.is_file() and _is_save(f.name)]
    return analyze(files)


class _SeqRef(SaveRef):
    """Reference for custom-named saves: day index = sequence number."""

    def __init__(self, name: str, seq: int):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "month", 1)
        object.__setattr__(self, "week", 1)
        object.__setattr__(self, "day", seq)
        object.__setattr__(self, "path", None)

    @property
    def day_index(self) -> int:
        return self.day

    @property
    def label(self) -> str:
        return self.name
