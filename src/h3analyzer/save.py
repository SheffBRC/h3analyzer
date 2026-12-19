"""Low-level reader for Heroes III / HotA ``.GM*`` savegames.

Layout knowledge comes from reverse-engineering HotA 44/10 saves plus the
public format notes of the h3forge project. Records are located by structural
scanning because variable-length fields shift everything after them.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

PLAYER_COLORS = ("Red", "Blue", "Tan", "Green", "Orange", "Purple", "Teal", "Pink")
PLAYER_SIZE = 149
HERO_STRIDES = (1160, 1122, 1121)  # 44/10, 44/11-doc, older
RESOURCE_NAMES = ("wood", "mercury", "ore", "sulfur", "crystal", "gems", "gold")
NO_OWNER = 0xFF
EMPTY_CREATURE = -1


class SaveFormatError(ValueError):
    pass


def unpack(raw: bytes) -> bytes:
    """Inflate a .GM* file. It is gzip with a wrong CRC, so use raw deflate."""
    if raw[:2] != b"\x1f\x8b":
        raise SaveFormatError("not a gzip container")
    return zlib.decompressobj(-15).decompress(raw[10:])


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


def find_heroes(d: bytes, start: int) -> tuple[int, int]:
    """Return (array offset, stride). Hero records are indexed by hero type."""
    for stride in HERO_STRIDES:
        k = d.find(b"\x00", start)
        while k >= 0:
            # candidate record start is k-10 (type byte at +10 == 0)
            r = k - 10
            if r >= start and all(
                r + stride * i + 10 < len(d) and d[r + stride * i + 10] == i
                for i in range(1, 12)
            ):
                return r, stride
            k = d.find(b"\x00", k + 1)
    raise SaveFormatError("hero array not found")


def _stacks(d: bytes, ids_off: int, cnt_off: int) -> list[Stack]:
    ids = struct.unpack_from("<7i", d, ids_off)
    cnt = struct.unpack_from("<7i", d, cnt_off)
    return [Stack(i, c) for i, c in zip(ids, cnt) if i != EMPTY_CREATURE and c > 0]


def parse_hero(d: bytes, b: int) -> HeroRec | None:
    if d[b + 10] == 0xFF and d[b] == 0xFF:
        return None
    arts = []
    for i in range(19):
        a = struct.unpack_from("<i", d, b + 382 + 8 * i)[0]
        if a != -1:
            arts.append(a)
    for i in range(64):
        a = struct.unpack_from("<i", d, b + 534 + 8 * i)[0]
        if a != -1:
            arts.append(a)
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
        x=d[b + 15],
        y=d[b + 16],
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
    if d[:5] != b"H3SVG":
        raise SaveFormatError(f"unexpected magic {d[:5]!r}")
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
    h0, stride = find_heroes(d, p)
    heroes = []
    for t in range(256):
        b = h0 + stride * t
        if b + stride > len(d) or d[b + 10] != t:
            break
        h = parse_hero(d, b)
        if h is not None and h.owner != NO_OWNER:
            heroes.append(h)
    towns = [t for t in find_towns(d, p + PLAYER_SIZE * 8, h0)]
    mines = find_mines(d, p)
    return SaveData(major, minor, names[3] if len(names) > 3 else "", players, heroes, towns, mines)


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
