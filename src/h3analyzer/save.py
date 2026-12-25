"""Low-level reader for Heroes III / HotA ``.GM*`` savegames.

Layout knowledge comes from reverse-engineering HotA 44/10 saves plus the
public format notes of the h3forge project. Records are located by structural
scanning because variable-length fields shift everything after them.
"""
from __future__ import annotations

import re
import struct
import zlib

import numpy as np
from dataclasses import dataclass, field
from pathlib import Path

from . import gm2, names

PLAYER_COLORS = ("Red", "Blue", "Tan", "Green", "Orange", "Purple", "Teal", "Pink")
PLAYER_SIZE = 149

RESOURCE_NAMES = ("wood", "mercury", "ore", "sulfur", "crystal", "gems", "gold")
NO_OWNER = 0xFF
EMPTY_CREATURE = -1


class SaveFormatError(ValueError):
    pass


MAX_UNPACKED = 128 * 1024 * 1024  # real saves are ~1.5-6 MB; guards against zip bombs


def unpack(raw: bytes) -> bytes:
    """Inflate a .GM* file. It is gzip with a wrong CRC, so use raw deflate."""
    if raw[:2] != b"\x1f\x8b":
        raise SaveFormatError("not a gzip container")
    try:
        dec = zlib.decompressobj(-15)
        out = dec.decompress(raw[10:], MAX_UNPACKED)
    except zlib.error as e:
        raise SaveFormatError(f"corrupt deflate stream: {e}") from e
    if dec.unconsumed_tail:
        raise SaveFormatError("save is too large when unpacked")
    return out


@dataclass(frozen=True)
class Stack:
    creature_id: int
    count: int


@dataclass
class PlayerRec:
    color: int
    hero_count: int
    town_count: int
    town_ids: list[int]
    resources: dict[str, int]


@dataclass
class HeroRec:
    hero_type: int
    owner: int
    hero_class: int
    name: str
    level: int
    experience: int
    spell_points: int
    attack: int
    defense: int
    spell_power: int
    knowledge: int
    army: list[Stack]
    artifacts: list[int]
    skills: dict[int, int]  # skill index -> mastery 1..3
    x: int
    y: int
    equipment: dict[str, tuple[int, int]] = field(default_factory=dict)  # slot -> (artifact id, scroll spell)
    backpack: list[tuple[int, int]] = field(default_factory=list)
    spellbook: list[int] = field(default_factory=list)  # spell ids in the book
    z: int = 0  # 0 surface, 1 underground
    on_map: bool = True  # False: inside a town/boat or inactive


@dataclass
class TownRec:
    owner: int
    town_type: int
    x: int
    y: int
    z: int
    name: str
    garrison: list[Stack]
    built_mask: int
    mage_guild: int


MINE_SIZE = 62
LIGHTHOUSE = 100


@dataclass
class MineRec:
    owner: int  # 0..7 or 0xFF (neutral)
    kind: int  # 0..6 = wood, mercury, ore, sulfur, crystal, gems, gold; 100 = lighthouse
    x: int
    y: int
    z: int


@dataclass(frozen=True)
class MapObject:
    """One object of the adventure map (guards, resources, artifacts, dwellings, scenery...)."""
    x: int
    y: int
    z: int  # 0 surface, 1 underground
    cls: int  # object class (54 = monster, 79 = resource, 5 = artifact, 53 = mine, 98 = town ...)
    sub: int  # subtype (creature id for monsters, resource kind, artifact id ...)
    name: str  # lower-case def file name, e.g. "avwnagx0.def"


@dataclass(frozen=True)
class TileMap:
    """Terrain of the adventure map plus the set of object instances that are still on it."""
    size: int
    levels: int
    terrain: bytes  # levels * size * size terrain codes, row-major (x fastest), level 0 first
    river: bytes  # river type per tile (0 = none)
    road: bytes  # road type per tile (0 = none)
    present: frozenset[int]  # indices (into SaveData.objects) of objects still standing


@dataclass
class SaveData:
    major: int
    minor: int
    map_name: str
    players: list[PlayerRec]
    heroes: list[HeroRec]
    towns: list[TownRec]
    mines: list[MineRec]
    warnings: list[str] = field(default_factory=list)
    objects: list[MapObject] = field(default_factory=list)
    tilemap: TileMap | None = None


def _decode(b: bytes) -> str:
    return b.split(b"\0")[0].decode("cp1251", "replace")


def find_players(d: bytes) -> int:
    """Offset of Player[8]: eight 149-byte records whose first byte is 0..7."""
    k = d.find(b"\x00", 0)
    n = len(d) - PLAYER_SIZE * 8
    while 0 <= k < n:
        ok = True
        for i in range(8):
            b = k + PLAYER_SIZE * i
            if d[b] != i or d[b + 1] > 8 or d[b + 24] > 72:
                ok = False
                break
        if ok:
            return k
        k = d.find(b"\x00", k + 1)
    raise SaveFormatError("player block not found")


def find_heroes(d: bytes, start: int) -> tuple[int, int, int]:
    """Try strict name matching first, then allow empty names."""
    try:
        return _find_heroes(d, start, allow_empty_name=False)
    except SaveFormatError:
        return _find_heroes(d, start, allow_empty_name=True)


def _find_heroes(d: bytes, start: int, allow_empty_name: bool) -> tuple[int, int, int]:
    """Locate the hero array: ``(offset, stride, count)``.

    Records are equally spaced. Their order is NOT always by hero type (hot-seat saves are
    permuted) and some slots are empty (all 0xFF), so the array is found by the plausibility
    of owner/name/class/level fields rather than by an index sequence.
    """
    a = np.frombuffer(d, dtype=np.uint8)
    n = len(a) - 200
    own = (a[:n] < 8) | (a[:n] == NO_OWNER)
    first = a[169 : n + 169]
    # the name may be empty (default hero names are not stored in some saves)
    name_ok = ((first >= 0x41) | ((first == 0) if allow_empty_name else False)) & (a[181 : n + 181] == 0) & (a[179 : n + 179] != 0xFF)
    stats_ok = (a[11 : n + 11] < 30) & (a[49 : n + 49] >= 1) & (a[49 : n + 49] <= 80) & (a[10 : n + 10] != 0xFF)
    real = own & name_ok & stats_ok
    empty = (a[:n] == 0xFF) & (a[10 : n + 10] == 0xFF) & (a[49 : n + 49] == 0xFF)
    cond = real | empty
    best = (0, 0, 0, 0)  # real records, offset, stride, run length
    strides = [1160, 1122, 1121] + [s for s in range(1100, 1260) if s not in (1160, 1122, 1121)]
    for stride in strides:
        ok = real[start : n - 30 * stride].copy()
        cnt = ok.astype(np.int8)
        for i in range(1, 30):
            ok &= cond[start + i * stride : n - (30 - i) * stride]
            cnt += real[start + i * stride : n - (30 - i) * stride]
        ok &= cnt >= 20  # padding (0xFF runs) also looks "empty": demand mostly real records
        idx = np.flatnonzero(ok)
        if not len(idx):
            continue
        k = int(idx[0]) + start
        while k - stride >= start and cond[k - stride]:
            k -= stride
        run = 0
        while k + run * stride < n and cond[k + run * stride]:
            run += 1
        n_real = int(real[k : k + run * stride : stride].sum())
        if n_real > best[0]:
            best = (n_real, k, stride, run)
        if n_real >= 100:
            break
    n_real, k, stride, run = best
    if n_real < 50:
        raise SaveFormatError("hero array not found")
    return k, stride, run


def _stacks(d: bytes, ids_off: int, cnt_off: int) -> list[Stack]:
    ids = struct.unpack_from("<7i", d, ids_off)
    cnt = struct.unpack_from("<7i", d, cnt_off)
    return [Stack(i, c) for i, c in zip(ids, cnt) if i != EMPTY_CREATURE and c > 0]


def parse_hero(d: bytes, b: int) -> HeroRec | None:
    if d[b + 10] == 0xFF and d[b] == 0xFF:
        return None
    arts = []
    equipment: dict[str, tuple[int, int]] = {}
    for slot, off in names.SLOTS:
        a, sp = struct.unpack_from("<ii", d, b + off)
        if a != -1:
            arts.append(a)
            equipment[slot] = (a, sp)
    backpack: list[tuple[int, int]] = []
    for i in range(names.BACKPACK_SLOTS):
        a, sp = struct.unpack_from("<ii", d, b + names.BACKPACK_OFFSET + 8 * i)
        if a != -1:
            arts.append(a)
            backpack.append((a, sp))
    spellbook = [i for i, v in enumerate(d[b + 242 : b + 312]) if v == 1]
    # Map position sits 26 bytes *before* the record (x, y, z as uint16; on-map flag at -20).
    # With a hero biography the layout shifts, so implausible values are reported as unknown (-1).
    x = y = -1
    z, on_map = 0, True
    if b >= 26:
        px, py, pz = struct.unpack_from("<HHH", d, b - 26)
        if px < 256 and py < 256 and pz <= 1:
            x, y, z, on_map = px, py, pz, d[b - 20] == 1
    skills = {i: v for i, v in enumerate(d[b + 182 : b + 212]) if v}
    return HeroRec(
        hero_type=d[b + 10],
        owner=d[b],
        hero_class=d[b + 11],
        name=_decode(d[b + 169 : b + 182]),
        level=d[b + 49],
        experience=struct.unpack_from("<I", d, b + 39)[0],
        spell_points=struct.unpack_from("<H", d, b + 47)[0],
        attack=d[b + 238],
        defense=d[b + 239],
        spell_power=d[b + 240],
        knowledge=d[b + 241],
        army=_stacks(d, b + 113, b + 141),
        artifacts=arts,
        skills=skills,
        x=x,
        y=y,
        z=z,
        on_map=on_map,
        equipment=equipment,
        backpack=backpack,
        spellbook=spellbook,
    )


def _plausible_name(nm: bytes) -> bool:
    # 0xFF is a valid letter in cp1251 ('я'), but a run of 0xFF is filler
    return nm[0] != 0xFF and all(c >= 0x20 for c in nm) and nm.count(0xFF) * 2 < len(nm)


def find_towns(d: bytes, lo: int, hi: int) -> list[TownRec]:
    """Scan [lo, hi) for town records (variable length, so validate by fields)."""
    out: list[TownRec] = []
    k = lo
    while k < hi - 100:
        o = d[k]
        if (o < 8 or o == NO_OWNER) and d[k + 3] <= 12 and d[k + 6] <= 1 and (d[k + 4] or d[k + 5]):
            nl = struct.unpack_from("<H", d, k + 69)[0]
            if 3 <= nl <= 40:
                nm = d[k + 71 : k + 71 + nl]
                if _plausible_name(nm):
                    built = int.from_bytes(d[k + 71 + nl + 97 : k + 71 + nl + 105], "little")
                    out.append(
                        TownRec(
                            owner=o,
                            town_type=d[k + 3],
                            x=d[k + 4],
                            y=d[k + 5],
                            z=d[k + 6],
                            name=nm.decode("cp1251", "replace"),
                            garrison=_stacks(d, k + 9, k + 37),
                            built_mask=built,
                            mage_guild=d[k + 67],
                        )
                    )
                    k += 567 + nl  # exact record length: skip body to avoid false hits
                    continue
        k += 1
    return out


def _mine_ok(d: bytes, k: int) -> bool:
    if k + MINE_SIZE > len(d):
        return False
    return (
        (d[k] < 8 or d[k] == NO_OWNER)
        and (d[k + 1] <= 6 or d[k + 1] == LIGHTHOUSE)
        and d[k + 2] <= 1
        and 0 < d[k + 0x3B] < 255
        and 0 < d[k + 0x3C] < 255
        and d[k + 0x3D] <= 1
    )


def find_mines(d: bytes, players_off: int) -> list[MineRec]:
    """Mines and lighthouses form one array of 62-byte records before Player[8]."""
    best: tuple[int, int] = (0, 0)
    lo = max(0, players_off - 200_000)
    k = lo
    while k < players_off:
        if _mine_ok(d, k):
            j, seen = k, set()
            while _mine_ok(d, j):
                seen.add((d[j + 0x3B], d[j + 0x3C], d[j + 0x3D]))
                j += MINE_SIZE
            n = (j - k) // MINE_SIZE
            if len(seen) == n and n > best[1]:  # positions must be unique
                best = (k, n)
            k = j if n > 1 else k + 1
        else:
            k += 1
    off, n = best
    return [
        MineRec(d[b], d[b + 1], d[b + 0x3B], d[b + 0x3C], d[b + 0x3D])
        for b in range(off, off + n * MINE_SIZE, MINE_SIZE)
    ]


def parse(raw: bytes) -> SaveData:
    d = unpack(raw)
    # Multiplayer/hot-seat saves (.GM2 ...) carry a short 0xCC-filled prefix before the payload.
    start = d.find(b"H3SVG", 0, 256)
    if start < 0:
        raise SaveFormatError(f"not a Heroes III savegame (starts with {d[:5].hex()})")
    d = d[start:]
    major, minor = struct.unpack_from("<II", d, 8)
    names = [m for m in _ascii_runs(d[:400]) if len(m) > 3]
    p = find_players(d)
    players = []
    for i in range(8):
        b = p + PLAYER_SIZE * i
        res = struct.unpack_from("<7i", d, b + 98)
        players.append(
            PlayerRec(
                color=i,
                hero_count=d[b + 1],
                town_count=d[b + 24],
                town_ids=list(d[b + 26 : b + 26 + d[b + 24]]),
                resources=dict(zip(RESOURCE_NAMES, res)),
            )
        )
    warnings: list[str] = []
    heroes = []
    gm2_nums: list[int] | None = None
    try:
        h0, stride, count = find_heroes(d, p)
        for t in range(count):
            h = parse_hero(d, h0 + stride * t)
            if h is not None and h.owner != NO_OWNER:
                heroes.append(h)
        _check_heroes(heroes)
        # cross-check with each player's own hero counter: a wrong table would not agree
        for pl in players:
            if abs(sum(h.owner == pl.color for h in heroes) - pl.hero_count) > 1:
                raise SaveFormatError("hero array disagrees with player hero counters")
        if not heroes and any(pl.hero_count for pl in players):
            raise SaveFormatError("no owned heroes found although players have heroes")
        towns_end = max(h0, min(len(d), p + 120_000))
    except SaveFormatError:
        heroes = []  # a rejected table is garbage: never let it leak into army/income
        try:
            heroes, towns_end, gm2_nums = _gm2_heroes(d, p, players)  # multiplayer saves mask their hero array
        except (gm2.Gm2Error, SaveFormatError, struct.error, IndexError, ValueError):
            # economy, towns and mines are still readable; heroes/army are not
            heroes = []
            warnings.append("массив героев не найден: армия и уровни героев недоступны")
            towns_end = min(len(d), p + 120_000)
    towns = find_towns(d, p + PLAYER_SIZE * 8, towns_end)
    mines = find_mines(d, p)
    return SaveData(major, minor, names[3] if len(names) > 3 else "", players, heroes, towns, mines, warnings,
                    find_map_objects(d), _tilemap_of(d, gm2_nums))


def _check_heroes(heroes: list[HeroRec]) -> None:
    """Reject a hero table that produced garbage (names with control bytes, absurd level/experience)."""
    for h in heroes:
        if not (1 <= h.level <= 80) or h.experience > 400_000_000 or any(ord(c) < 32 for c in h.name):
            raise SaveFormatError("hero table holds implausible heroes")


def _gm2_heroes(d: bytes, p: int, players: list[PlayerRec]) -> tuple[list[HeroRec], int, list[int]]:
    """Heroes of a multiplayer save (masked hero array, see gm2.py)."""
    _, b0, k8 = gm2.locate(d, p + PLAYER_SIZE * 8, min(len(d), p + 120_000), _plausible_name)
    region = gm2.decode_array(d, b0, k8)
    heroes = []
    for i in range(gm2.N_HEROES):
        h = parse_hero(region, gm2.STRIDE * (i + 1))
        if h is not None and h.owner < 8:
            heroes.append(h)
    _check_heroes(heroes)
    for pl in players:
        if abs(sum(h.owner == pl.color for h in heroes) - pl.hero_count) > 1:
            raise SaveFormatError("decoded heroes disagree with player hero counters")
    return heroes, b0, gm2.numbers_at(d, b0)


_DEF_RE = re.compile(rb"[A-Za-z0-9_]{3,12}\.[dD][eE][fF]")
_DEF_TAIL = 33  # bytes after the name of every object template


def find_map_objects(d: bytes) -> list[MapObject]:
    """Object templates (def table) followed by the placed object instances (x, y, template).

    Verified against the town and mine arrays (21/21 towns, 76/76 mines on a 144x144 map).
    Returns [] when the structure is not recognised.
    """
    m = _DEF_RE.search(d)
    if not m or m.start() < 6:
        return []
    try:
        o = m.start() - 6
        count = struct.unpack_from("<I", d, o)[0]
        if not 20 <= count <= 20_000 or struct.unpack_from("<H", d, o + 4)[0] != len(m.group()):
            return []
        o += 4
        defs: list[tuple[str, int, int]] = []
        for _ in range(count):
            ln = struct.unpack_from("<H", d, o)[0]
            name = d[o + 2 : o + 2 + ln]
            if not 4 <= ln <= 40 or not name.lower().endswith(b".def"):
                return []
            tail = d[o + 2 + ln : o + 2 + ln + _DEF_TAIL]
            defs.append((name.decode("latin1").lower(), struct.unpack_from("<H", tail, 26)[0], struct.unpack_from("<I", tail, 28)[0]))
            o += 2 + ln + _DEF_TAIL
        n = struct.unpack_from("<I", d, o)[0]
        o += 4
        if not 0 < n < 100_000 or o + 5 * n > len(d):
            return []
        out = []
        for i in range(n):
            x, y, di = struct.unpack_from("<BHH", d, o + 5 * i)  # y holds the level in its high byte
            if di >= count or (y >> 8) > 1:
                return []
            name, cls, sub = defs[di]
            out.append(MapObject(x, y & 0xFF, y >> 8, cls, sub, name))
        return out
    except (struct.error, UnicodeDecodeError):
        return []


def _def_table_start(d: bytes) -> int:
    m = _DEF_RE.search(d)
    return m.start() - 6 if m and m.start() >= 6 else -1


def _tile_chain(d: bytes, start: int, end: int) -> int | None:
    """Walk tile records from ``start``; the count of tiles if the chain ends exactly at ``end``."""
    o, n = start, 0
    unpack = struct.unpack_from
    while o + 22 <= end:
        c = unpack("<I", d, o + 18)[0]
        if c > 300 or d[o] > 12 or d[o + 7] > 0x1F:
            return None
        o += 22 + 4 * c
        n += 1
    return n if o == end else None


def find_tilemap(d: bytes) -> TileMap | None:
    """Per-tile records: 7 bytes (terrain, sprite, river, river dir, road, road dir, flags), a flag byte,
    optional object info and a list of (object instance, 2 bytes) references; length 22 + 4 * count.

    The array directly precedes the object template table. Verified on 41472 tiles (144x144, 2 levels)
    in every save of a match, and against the in-game minimap.
    """
    end = _def_table_start(d)
    if end < 0:
        return None
    try:
        for s in range(1500, min(end, 12_000)):
            if d[s - 4 : s] != b"\xff\xff\xff\xff" or d[s] > 12 or d[s + 7] not in (0, 1, 0x10):
                continue
            n = _tile_chain(d, s, end)
            if not n:
                continue
            for levels in (1, 2, 3, 4):
                size = round((n / levels) ** 0.5)
                if size * size * levels == n and size >= 36:
                    break
            else:
                continue
            terrain, river, road, ids = bytearray(n), bytearray(n), bytearray(n), set()
            o = s
            unpack = struct.unpack_from
            for i in range(n):
                terrain[i], river[i], road[i] = d[o], d[o + 2], d[o + 4]
                oid = unpack("<H", d, o + 12)[0]
                if d[o + 7] != 0 and oid != 0xFFFF:
                    ids.add(oid)
                c = unpack("<I", d, o + 18)[0]
                for k in range(c):
                    ids.add(unpack("<H", d, o + 22 + 4 * k)[0])
                o += 22 + 4 * c
            return TileMap(size, levels, bytes(terrain), bytes(river), bytes(road), frozenset(ids))
    except (struct.error, IndexError):
        return None
    return None


def _tilemap_of(d: bytes, gm2_nums: list[int] | None) -> TileMap | None:
    tm = find_tilemap(d)
    if tm is None and gm2_nums is not None:  # multiplayer save: the tile array is masked with the game's key numbers
        end = _def_table_start(d)
        try:
            r = gm2.decode_tilemap(d, end, gm2_nums) if end > 0 else None
        except (struct.error, IndexError):
            r = None
        if r:
            tm = TileMap(*r[:5], r[5])
    return tm


def _ascii_runs(b: bytes) -> list[str]:
    out, cur = [], bytearray()
    for c in b:
        if 32 <= c < 127:
            cur.append(c)
        else:
            if cur:
                out.append(cur.decode())
            cur = bytearray()
    if cur:
        out.append(cur.decode())
    return out


def load(path: str | Path) -> SaveData:
    return parse(Path(path).read_bytes())
