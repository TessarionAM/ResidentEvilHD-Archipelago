"""Boss pictures for the Items tracker, drawn from the player's own game (TessarionAM 2026-12-22 21:42: "change
the skull icon of each boss to their own icon so the Tyrant is a picture of the Tyrant"). None of the game's
art is in this world: the model and its textures are read from nativePC\\arc\\em and drawn here.

MOD (version 0xD2): +6 bones, +8 meshes, +10 materials (u16 each); +0x2C material names (128 bytes each),
+0x30 meshes (48 bytes each), +0x34 vertices, +0x38 indices; +0x50 / +0x60 the box the positions are scaled
to. Mesh: +0 kind, +4 bits 12-23 material, +10 bytes per vertex, +16 where its vertices start, +24 first index,
+28 how many (triangles). Vertex: position 3 x s16, texture place 2 x half float.
Pure Python (the client has no numpy): one picture takes about a second, so they are drawn in a thread.
"""
import math
import struct
import zlib
from pathlib import Path
from typing import Dict, Optional, Tuple

from .game_icons import ENTRY, _colours

SIZE = 64
UV = {0x14: 16, 0x18: 16, 0x1C: 20, 0x40: 20}               # where the texture place is, by bytes per vertex
SHADOW = 0x1020                                   # meshes that only cast the shadow
# boss: model (archive/model where the archive has several), turned (degrees around, up), what is in the picture: (middle x, y, z; half its width) in the
# model's own units, material name's end -> texture's end where they differ (None: leave it out)
BOSSES: Dict[str, Tuple] = {
    "Yawn": ("em30", (-38, 8), (0, -8, 20, 84), {}),
    "Black Tiger": ("em21", (25, 28), (-10, 45, 45, 170), {}),
    "Tyrant": ("em0b", (20, 0), (0, 233, 0, 26), {"arml02_blood": "arml02"}),
    "Lisa Trevor": ("em0a", (-10, 0), (-2, 167, 10, 31), {"mask_eye": "mask", "fuku": "huku", "fuku_kekkan": None}),
    "Neptune": ("em41", (-40, 5), (0, 20, 60, 230), {}),
    "Plant 42": ("em08/em08a", (0, -20), (0, -190, 0, 230), {}),
    "Crypt Crimson Head": ("em1b", (20, 0), (0, 168, 0, 20), {}),
}


def _entries(data: bytes):
    out = {}
    for i in range(struct.unpack_from("<H", data, 6)[0]):
        at = 8 + i * ENTRY
        name = data[at:at + 64].split(b"\0")[0].decode("latin1")
        _kind, packed, _size, off = struct.unpack_from("<4I", data, at + 64)
        out.setdefault(name, []).append((off, packed))
    return out


class Texture:
    """A TEX file, one pixel at a time."""
    def __init__(self, tex: bytes, level: int = 1):
        dims = struct.unpack_from("<I", tex, 8)[0]
        self.dxt5 = tex[13] == 0x18
        level = min(level, max(0, (dims & 0x3F) - 1))
        self.w, self.h = max(4, (dims >> 6 & 0x1FFF) >> level), max(4, (dims >> 19 & 0x1FFF) >> level)
        self.start = struct.unpack_from("<I", tex, 16 + 4 * level)[0]
        self.data, self.blocks = tex, {}

    def at(self, u: float, v: float):
        x, y = int(u * self.w) % self.w, int(v * self.h) % self.h
        key = y // 4 * (self.w // 4) + x // 4
        cols = self.blocks.get(key)
        if cols is None:
            o = self.start + key * (16 if self.dxt5 else 8) + (8 if self.dxt5 else 0)
            c0, c1, bits = struct.unpack_from("<HHI", self.data, o)
            p, q = _colours(c0), _colours(c1)
            if c0 > c1 or self.dxt5:
                four = (p, q, tuple((2 * a + b) // 3 for a, b in zip(p, q)), tuple((a + 2 * b) // 3 for a, b in zip(p, q)))
            else:
                four = (p, q, tuple((a + b) // 2 for a, b in zip(p, q)), (0, 0, 0))
            cols = self.blocks[key] = (four, bits)
        return cols[0][cols[1] >> 2 * (y % 4 * 4 + x % 4) & 3]


class Hair(Texture):
    """With holes: None where the picture is see-through."""
    def at(self, u: float, v: float):
        x, y = int(u * self.w) % self.w, int(v * self.h) % self.h
        o = self.start + (y // 4 * (self.w // 4) + x // 4) * 16
        a0, a1, shift = self.data[o], self.data[o + 1], 3 * (y % 4 * 4 + x % 4)
        n = int.from_bytes(self.data[o + 2:o + 8], "little") >> shift & 7
        if a0 > a1:
            a = (a0, a1)[n] if n < 2 else ((8 - n) * a0 + (n - 1) * a1) // 7
        else:
            a = (a0, a1)[n] if n < 2 else (0, 255)[n - 6] if n > 5 else ((6 - n) * a0 + (n - 1) * a1) // 5
        return super().at(u, v) if a > 110 else None


def meshes(mod: bytes):
    """[(material name's end, group, {index: (x, y, z, u, v)}, [indices])]"""
    n_mesh, n_mat = struct.unpack_from("<HH", mod, 8)
    names, table, verts, index = struct.unpack_from("<4I", mod, 0x2C)
    lo, hi = struct.unpack_from("<3f", mod, 0x50), struct.unpack_from("<3f", mod, 0x60)
    scale = (max(hi) - min(lo)) / 32767                          # one scale for all three
    mats = [mod[names + i * 128:names + i * 128 + 128].split(b"\0")[0].decode("latin1") for i in range(n_mat)]
    out = []
    for i in range(n_mesh):
        m = table + i * 48
        kind, _n, bits = struct.unpack_from("<HHI", mod, m)
        if kind == SHADOW or mod[m + 10] not in UV:
            continue
        stride, off = mod[m + 10], struct.unpack_from("<I", mod, m + 16)[0]
        first, count = struct.unpack_from("<II", mod, m + 24)
        idx = struct.unpack_from(f"<{count}H", mod, index + first * 2)
        points = {}
        for k in set(idx):
            at = verts + off + k * stride
            x, y, z = struct.unpack_from("<3h", mod, at)
            u, v = struct.unpack_from("<2e", mod, at + UV[stride])
            points[k] = (lo[0] + x * scale, lo[1] + y * scale, lo[2] + z * scale, u, v)
        out.append((mats[bits >> 12 & 0xFFF].split("__")[-1], bits & 0xFFF, points, idx))
    return out


def reader(data: bytes):
    """read(name, magic) -> one unpacked file of an archive, or None"""
    files = _entries(data)

    def read(name, magic):
        for off, packed in files.get(name, ()):
            raw = zlib.decompress(data[off:off + packed])
            if raw[:4] == magic:
                return raw
        return None
    return read


def draw(data: bytes, boss: str, size: int = SIZE, over: int = 3) -> bytes:
    """The boss as size x size RGBA, drawn `over` times larger and averaged down."""
    model, (turn, tip), (cx, cy, cz, half), names = BOSSES[boss]
    read = reader(data)
    folder, _, part = model.partition("/")
    base = f"model\\em\\{folder}\\{folder}"
    mod = read(f"model\\em\\{folder}\\{part or folder}", b"MOD\0")
    if mod is None or struct.unpack_from("<H", mod, 4)[0] != 0xD2:
        raise ValueError(f"no usable model in {model}")
    ca, sa = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    cb, sb = math.cos(math.radians(tip)), math.sin(math.radians(tip))
    n = size * over
    k = n / 2 / half
    shapes, textures = [], {}
    for mat, _group, points, idx in meshes(mod):
        end = names.get(mat, mat)
        if end is None:
            continue
        if end not in textures:
            raw = read(f"{base}_{end}_BM", b"TEX\0")
            textures[end] = Texture(raw) if raw else None
        tex = textures[end]
        if tex is None:
            continue
        seen = {}
        for i, (x, y, z, u, v) in points.items():
            x, y, z = x - cx, y - cy, z - cz
            x, z = x * ca + z * sa, z * ca - x * sa               # turned round, then tipped towards us
            y, z = y * cb - z * sb, z * cb + y * sb
            seen[i] = (n / 2 + x * k, n / 2 - y * k, z * k, u, v)
        shapes.append((tex, seen, idx))
    return render(shapes, size, over)


def render(shapes, size: int, over: int) -> bytes:
    """shapes: [(Texture, {index: (x right, y down, z towards us, u, v) in drawn pixels}, [indices])]"""
    n = size * over
    depth, picture = [-1e9] * (n * n), {}
    for tex, seen, idx in shapes:
        for t in range(0, len(idx) - 2, 3):
            a, b, c = seen[idx[t]], seen[idx[t + 1]], seen[idx[t + 2]]
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area) < 1e-6:
                continue
            x0, x1 = max(0, int(min(a[0], b[0], c[0]))), min(n - 1, int(max(a[0], b[0], c[0])) + 1)
            y0, y1 = max(0, int(min(a[1], b[1], c[1]))), min(n - 1, int(max(a[1], b[1], c[1])) + 1)
            if x0 > x1 or y0 > y1:
                continue
            nx = (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1])
            ny = (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])
            long = math.sqrt(nx * nx + ny * ny + area * area)
            if area < 0:
                nx, ny = -nx, -ny
            light = 0.65 + 1.55 * max(0.0, (abs(area) * 0.75 - nx * 0.4 - ny * 0.52) / long)     # from the upper left
            for py in range(y0, y1 + 1):
                for px in range(x0, x1 + 1):
                    fx, fy = px + 0.5, py + 0.5
                    w1 = ((fx - a[0]) * (c[1] - a[1]) - (fy - a[1]) * (c[0] - a[0])) / area
                    w2 = ((b[0] - a[0]) * (fy - a[1]) - (b[1] - a[1]) * (fx - a[0])) / area
                    if w1 < 0 or w2 < 0 or w1 + w2 > 1:
                        continue
                    z = a[2] + w1 * (b[2] - a[2]) + w2 * (c[2] - a[2])
                    at = py * n + px
                    if z > depth[at]:
                        dot = tex.at(a[3] + w1 * (b[3] - a[3]) + w2 * (c[3] - a[3]),
                                     a[4] + w1 * (b[4] - a[4]) + w2 * (c[4] - a[4]))
                        if dot is None:
                            continue
                        depth[at] = z
                        r, g, bl = dot
                        picture[at] = (r * light, g * light, bl * light)
    out = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            got = [p for p in (picture.get((y * over + j) * n + x * over + i) for j in range(over) for i in range(over)) if p]
            if got:
                m = len(got)
                out[(y * size + x) * 4:(y * size + x) * 4 + 4] = bytes(
                    [min(255, int(sum(p[c] for p in got) / m)) for c in range(3)] + [255 * m // (over * over)])
    return bytes(out)


# Jill, for the death counter: material -> texture, turned, the middle and half the width of the picture
JILL_PARTS = {"hairall": "hairall", "hairall1": "hairall", "face": "face", "eye": "eye", "cap": "cap", "body": "body", "sholder": "sholder",
              "arm": "arm", "op_leather": "option", "op_metal": "option", "op_plastic": "option"}
JILL_TURN, JILL_TIP, JILL_Y, JILL_HALF = -25, 3, 158, 16


def jill(folder, size: int = SIZE, over: int = 4) -> bytes:
    """Jill's head and shoulders, from the player's own game. folder: nativePC\\arc."""
    read = reader((Path(folder) / "pl" / "pl01.arc").read_bytes())
    model = "model\\pl\\pl01\\pl01"
    ca, sa = math.cos(math.radians(JILL_TURN)), math.sin(math.radians(JILL_TURN))
    cb, sb = math.cos(math.radians(JILL_TIP)), math.sin(math.radians(JILL_TIP))
    n = size * over
    k = n / 2 / JILL_HALF
    shapes, textures = [], {}
    for mat, group, points, idx in meshes(read(model, b"MOD\0")):
        end = JILL_PARTS.get(mat)
        if end is None or group:
            continue
        if end not in textures:
            textures[end] = (Hair if end == "hairall" else Texture)(read(f"{model}_{end}_BM", b"TEX\0"))
        seen = {}
        for i, (x, y, z, u, v) in points.items():
            y -= JILL_Y
            x, z = x * ca + z * sa, z * ca - x * sa
            y, z = y * cb - z * sb, z * cb + y * sb
            seen[i] = (n / 2 + x * k, n / 2 - y * k, z * k, u, v)
        shapes.append((textures[end], seen, idx))
    return render(shapes, size, over)


def picture(folder, boss: str, size: int = SIZE) -> bytes:
    """folder: the game's nativePC\\arc."""
    return draw((Path(folder) / "em" / (BOSSES[boss][0].partition("/")[0] + ".arc")).read_bytes(), boss, size)
