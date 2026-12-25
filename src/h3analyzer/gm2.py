"""Hero array of multiplayer (``.GM2``) saves.

In multiplayer saves HotA masks the first ~240 bytes of every 1160-byte hero record (the rest, i.e.
spell book, artifacts and backpack, is stored in the clear). The mask is a byte-wise XOR whose key
bytes are all taken from **eight numbers that are constant for one game** (the number of the
player-visible password plays no role: we did not find it in the file and no hash of it matches).
Which of the eight numbers masks which byte is the same for every game and save version
(44.10/44.11, verified on 27 games), see ``_RUNS``. Multi-byte hero values (experience, spell
points, the four primary skills, map position) are additionally stored byte-reversed.

The eight numbers are recovered from the file itself: the 4th and 7th army slot of almost every
unowned hero is empty (creature id 0xFFFFFFFF, count 0), so the ciphertext there reveals them.
The hero's level is not stored in readable form, it is derived from experience.
"""
from __future__ import annotations

import collections
import struct

import numpy as np

STRIDE = 1160
N_HEROES = 215
ARRAY_GAP = 25  # hero array starts this many bytes after the end of the last town record

# column ranges -> key source. "mJ" = key number J (J=0..7), "mJ^X" = number J xor X, "kV" = constant V
_RUNS = """0+19:m4 19+1:m3 20+1:m1 21+1:m5 22+1:m2 23+1:m3 24+1:m1 25+1:m5 26+1:m2 27+1:m6 28+1:m7 29+1:m6 30+1:m7 31+1:m3 32+1:m1 33+1:m5 34+1:m2 35+1:m3 36+1:m1 37+1:m5 38+1:m2 39+1:m3 40+1:m1 41+1:m5 42+1:m2 43+1:m3 44+1:m1 45+1:m5 46+1:m2 47+1:m6 48+1:m7 49+1:m6^1 50+1:m7^1 51+1:m6 52+1:m7 53+1:m3 54+1:m1 55+1:m5 56+1:m2 57+1:m3 58+1:m1 59+1:m5 60+1:m2 61+1:m3 62+1:m1 63+1:m5 64+1:m2 65+1:m3 66+1:m1 67+1:m5 68+1:m2 69+1:m3 70+1:m1 71+1:m5 72+1:m2 73+1:m3 74+1:m1 75+1:m5 76+1:m2 77+1:m3 78+1:m1 79+1:m5 80+1:m2 81+1:m3 82+1:m1 83+1:m5 84+1:m2 85+1:m3 86+1:m1 87+1:m5 88+1:m2 89+1:m3 90+1:m1 91+1:m5 92+1:m2 93+1:m3 94+1:m1 95+1:m5 96+1:m2 97+1:m3 98+1:m1 99+1:m5 100+1:m2 101+1:m3 102+1:m1 103+1:m5 104+1:m2 105+1:m3 106+1:m1 107+1:m5 108+1:m2 109+1:m3 110+1:m1 111+1:m5 112+1:m2 113+8:k1 121+1:m0 122+1:m1 123+1:m2 124+1:m3 125+1:m4 126+1:m5 127+1:m6 128+1:m7 129+8:k1 137+1:m0 138+1:m1 139+1:m2 140+1:m3 141+8:k1 149+1:m0 150+1:m1 151+1:m2 152+1:m3 153+1:m4 154+1:m5 155+1:m6 156+1:m7 157+8:k1 165+1:m0 166+1:m1 167+1:m2 168+1:m3 169+1:m7 170+1:m6 171+1:m5 172+1:m4 173+1:m3 174+1:m2 175+1:m1 176+1:m0 177+13:k1 190+1:m0 191+1:m1 192+1:m2 193+1:m3 194+1:m4 195+1:m5 196+1:m6 197+1:m7 198+8:k1 206+1:m0 207+1:m1 208+1:m2 209+1:m3 210+8:k1 218+1:m0 219+1:m1 220+1:m2 221+1:m3 222+1:m4 223+1:m5 224+1:m6 225+1:m7 226+8:k1 234+1:m0 235+1:m1 236+1:m2 237+2:m3 239+1:m1 240+1:m5 241+1:m2 242+819:k0 1061+1:m4 1062+6:k0 1068+1:m3 1069+1:m1 1070+1:m5 1071+1:m2 1072+1:m3 1073+1:m1 1074+1:m5 1075+1:m2 1076+5:k0 1081+1:m1^5 1082+1:m5^5 1083+1:k0 1084+1:m3 1085+1:m1 1086+1:m5 1087+1:m2 1088+1:m3 1089+1:m1 1090+1:m5 1091+1:m2 1092+30:k0 1122+1:m4 1123+1:k0 1124+1:m1^7 1125+1:m5^7 1126+1:k0 1127+1:m6 1128+1:m7 1129+1:m4 1130+1:m3 1131+1:m1 1132+1:m5 1133+1:m2 1134+1:m6 1135+1:m7 1136+1:m6 1137+1:m7 1138+1:m6 1139+1:m7 1140+1:m4 1141+1:m3 1142+1:m1 1143+1:m5 1144+1:m2 1145+1:m3 1146+1:m1 1147+1:m5 1148+1:m2 1149+1:m4 1150+1:m3 1151+1:m1 1152+1:m5 1153+1:m2 1154+2:m4 1156+1:m3 1157+1:m1 1158+1:m5 1159+1:m2"""

# experience needed to *start* each level (SoD formula: increments grow by 20% from level 12 on)
_EXP = [0, 1000, 2000, 3200, 4600, 6200, 8000, 10000, 12200, 14700, 17500, 20600]
_inc = 24320 - 20600
while len(_EXP) < 90:
    _EXP.append(_EXP[-1] + _inc)
    _inc = int(_inc * 1.2)
FRESH_EXP_CAP = 1100  # heroes start with up to ~1090 experience at level 1


def level_for_exp(exp: int) -> int:
    if exp <= FRESH_EXP_CAP:
        return 1
    lv = 1
    for i, need in enumerate(_EXP):
        if exp >= need:
            lv = i + 1
        else:
            break
    return lv


def _layout() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    idx = np.full(STRIDE, -1, np.int16)  # which of the eight numbers (-1: constant)
    xor = np.zeros(STRIDE, np.uint8)
    const = np.zeros(STRIDE, np.uint8)
    for tok in _RUNS.split():
        span, src = tok.split(":")
        start, n = (int(v) for v in span.split("+"))
        if src[0] == "k":
            const[start : start + n] = int(src[1:])
        else:
            j, _, x = src[1:].partition("^")
            idx[start : start + n] = int(j)
            xor[start : start + n] = int(x or 0)
    return idx, xor, const


_IDX, _XOR, _CONST = _layout()


class Gm2Error(ValueError):
    """The hero array of this save cannot be located or decoded with confidence."""


def locate(d: bytes, lo: int, hi: int, plausible_name) -> tuple[int, int, int]:
    """Find the hero array: ``(end of last town, array offset, type-byte key)``.

    Town records are scanned in order; the array starts right after the town block, so the first
    town end that is followed by a valid array wins (a later false "town" inside the masked array
    must not be taken for the last town).
    """
    k = lo
    while k < hi - 100:
        o = d[k]
        if (o < 8 or o == 0xFF) and d[k + 3] <= 12 and d[k + 6] <= 1 and (d[k + 4] or d[k + 5]):
            nl = struct.unpack_from("<H", d, k + 69)[0]
            if 3 <= nl <= 40 and plausible_name(d[k + 71 : k + 71 + nl]):
                end = k + 567 + nl
                try:
                    b0, k8 = _find_start(d, end)
                    return end, b0, k8
                except Gm2Error:
                    k = end
                    continue
        k += 1
    raise Gm2Error("hero array not found")


def _find_start(d: bytes, towns_end: int) -> tuple[int, int]:
    """(array offset, type-byte key). The type byte of record i is i xor key."""
    for delta in range(ARRAY_GAP - 3, ARRAY_GAP + 40):
        b = towns_end + delta
        if b + N_HEROES * STRIDE > len(d) or b < STRIDE:
            continue
        col = np.frombuffer(d, np.uint8, count=30 * STRIDE, offset=b + 10)[::STRIDE]
        x = col ^ np.arange(30, dtype=np.uint8)
        if (x == x[0]).all():
            return b, int(x[0])
    raise Gm2Error("hero array not found")


def _numbers(recs: np.ndarray) -> list[int]:
    """The eight key numbers from the (almost always empty) 4th and 7th army slot."""
    def mode(col: int) -> int:
        return collections.Counter(recs[:, col].tolist()).most_common(1)[0][0]

    est: list[list[int]] = [[] for _ in range(8)]
    for i in range(4):
        est[i] += [mode(137 + i) ^ 0xFF, mode(165 + i)]  # slot 7: ids 0xFF.., counts 0
        est[4 + i] += [mode(125 + i) ^ 0xFF, mode(153 + i)]  # slot 4
    if any(len(set(e)) != 1 for e in est):
        raise Gm2Error("key numbers are inconsistent")
    return [e[0] for e in est]


def decode_array(d: bytes, b0: int, k8: int) -> bytearray:
    """Decode the hero array into ordinary (.GM1-style) hero records.

    Returns the decoded region: record i starts at STRIDE * (i + 1) in it
    (record -1 only carries the position bytes that belong to hero 0).
    """
    buf = np.frombuffer(d, np.uint8, count=N_HEROES * STRIDE, offset=b0).reshape(N_HEROES, STRIDE)
    nums = _numbers(buf)
    if nums[4] != k8:
        raise Gm2Error("key numbers disagree with the type byte")
    key = np.where(_IDX >= 0, np.array(nums, np.uint8)[np.maximum(_IDX, 0)] ^ _XOR, _CONST).astype(np.uint8)
    dec = buf ^ key
    owners = dec[:, 0]
    if not ((owners < 8) | (owners == 0xFF)).all() or (owners < 8).sum() > 8:
        raise Gm2Error("decoded owners are implausible")
    names = dec[:, 169:182]
    printable = ((names == 0) | (names >= 0x20)).all(axis=1) & (names[:, 0] >= 0x20)
    if printable.mean() < 0.9:
        raise Gm2Error("decoded hero names are implausible")

    region = bytearray((N_HEROES + 1) * STRIDE)
    tail = np.frombuffer(d, np.uint8, count=STRIDE - 1122, offset=b0 - STRIDE + 1122) if b0 >= STRIDE else None
    if tail is not None:
        region[1122:STRIDE] = bytes(tail ^ key[1122:])
    for i in range(N_HEROES):
        r = bytearray(dec[i].tobytes())
        exp = int.from_bytes(r[39:43], "big")
        r[39:43] = exp.to_bytes(4, "little")
        r[47:49] = r[47:49][::-1]
        r[238:242] = bytes((r[241], r[240], r[239], r[238]))  # stored as knowledge, power, defense, attack
        r[49] = level_for_exp(exp)
        region[(i + 1) * STRIDE : (i + 2) * STRIDE] = r
    # the position (x, y, z as uint16) sits 26 bytes before each record, in the previous record's tail
    for i in range(N_HEROES + 1):
        s = i * STRIDE + 1134
        for k in range(0, 6, 2):
            region[s + k : s + k + 2] = region[s + k : s + k + 2][::-1]
    return region


def numbers_at(d: bytes, b0: int) -> list[int]:
    """The eight key numbers of the game, read from the hero array at ``b0``."""
    buf = np.frombuffer(d, np.uint8, count=N_HEROES * STRIDE, offset=b0).reshape(N_HEROES, STRIDE)
    return _numbers(buf)


def decode_tilemap(d: bytes, end: int, nums: list[int]):
    """Terrain, rivers, roads and referenced object ids of a multiplayer save.

    Tile records are 22 + 4n bytes like in ordinary saves, but masked column by column: single bytes
    with key number 4, 16-bit values with numbers 6/7, 32-bit values with the word (3, 1, 5, 2); all
    multi-byte values are byte-reversed. Returns ``(size, levels, terrain, river, road, ids)`` or None.
    """
    m4, w = nums[4], bytes((nums[3], nums[1], nums[5], nums[2]))
    k16 = bytes((nums[6], nums[7]))
    unpack = struct.unpack_from

    def count(o: int) -> int:
        return int.from_bytes(bytes(d[o + 18 + i] ^ w[i] for i in range(4)), "big")

    for s in range(1500, min(end, 12_000)):
        if (d[s] ^ m4) > 12:
            continue
        o, n, ok = s, 0, True
        while o + 22 <= end:
            if (d[o] ^ m4) > 12:
                ok = False
                break
            c = count(o)
            if c > 300:
                ok = False
                break
            o += 22 + 4 * c
            n += 1
        if not ok or o != end:
            continue
        for levels in (1, 2, 3, 4):
            size = round((n / levels) ** 0.5)
            if size * size * levels == n and size >= 36:
                break
        else:
            continue
        terrain, river, road, ids = bytearray(n), bytearray(n), bytearray(n), set()
        o = s
        for i in range(n):
            terrain[i], river[i], road[i] = d[o] ^ m4, d[o + 2] ^ m4, d[o + 4] ^ m4
            oid = ((d[o + 12] ^ k16[0]) << 8) | (d[o + 13] ^ k16[1])
            if oid != 0xFFFF:
                ids.add(oid)
            c = count(o)
            for k in range(c):  # entry = byte-reversed u32 masked with the word; object id in the two low bytes
                e = o + 22 + 4 * k
                ids.add(((d[e + 2] ^ w[2]) << 8) | (d[e + 3] ^ w[3]))
            o += 22 + 4 * c
        return size, levels, bytes(terrain), bytes(river), bytes(road), frozenset(ids)
    return None
