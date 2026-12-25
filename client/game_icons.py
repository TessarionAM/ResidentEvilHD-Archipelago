"""The game's own item pictures for the Item Tracker (2026-12-22), read from the player's installed game at
run time - none of the game's art is in this world.

nativePC\\arc\\id\\e_rom\\subscr\\itemicon.arc holds one 128 x 128 picture per item, named by the game's
item number ("i063s_ID"). ARC: "ARC\\0", version, count (u16 each), then 0x50-byte entries: name (64),
type, packed size, size, offset; the data is zlib. TEX: 0x14 bytes of header, then DXT5 blocks.
Pure Python, no Kivy (tested offline).
"""
import re
import struct
import zlib
from pathlib import Path
from typing import Dict, Iterable, Optional

ICON_ARC = Path("nativePC") / "arc" / "id" / "e_rom" / "subscr" / "itemicon.arc"
# The Stars Emblems' picture: the S.T.A.R.S. medallion on the Samurai Edge's grip, from the game's own
# texture (512 x 512, DXT1): a circle of radius 30 around (440, 430).
MEDAL_ARC = Path("nativePC") / "arc" / "id" / "e_rom" / "result" / "result.arc"
MEDAL_NAME, MEDAL_X, MEDAL_Y, MEDAL_R = "i005v_00_BM", 440, 430, 31
SIDE = 128
HEADER = 0x14
ENTRY = 0x50


def icon_file(exe_path) -> Optional[Path]:
    """The icon archive of the game this exe belongs to, or None."""
    if not exe_path:
        return None
    p = Path(exe_path).parent / ICON_ARC
    return p if p.is_file() else None


def read_icons(path, wanted: Iterable[int]) -> Dict[int, bytes]:
    """item number -> its DXT5 data."""
    data = Path(path).read_bytes()
    if data[:4] != b"ARC\0":
        raise ValueError("not an ARC file")
    wanted, out = set(wanted), {}
    for i in range(struct.unpack_from("<H", data, 6)[0]):
        at = 8 + i * ENTRY
        name = data[at:at + 64].split(b"\0")[0].decode("latin1")
        m = re.search(r"\\i(\d+)s_ID$", name)
        if not m or int(m[1]) not in wanted:
            continue
        _kind, packed, _size, off = struct.unpack_from("<4I", data, at + 64)
        tex = zlib.decompress(data[off:off + packed])
        if tex[:4] == b"TEX\0" and len(tex) == HEADER + SIDE * SIDE:
            out[int(m[1])] = tex[HEADER:]
    return out


def entry(data: bytes, ending: str) -> Optional[bytes]:
    """One unpacked file of an archive, by the end of its name."""
    for i in range(struct.unpack_from("<H", data, 6)[0]):
        at = 8 + i * ENTRY
        if data[at:at + 64].split(b"\0")[0].decode("latin1").endswith(ending):
            _kind, packed, _size, off = struct.unpack_from("<4I", data, at + 64)
            return zlib.decompress(data[off:off + packed])
    return None


def read_medal(icon_path) -> Optional[bytes]:
    """The medallion as 64 x 64 RGBA, round, or None. icon_path: the item pictures' archive."""
    tex = entry((Path(icon_path).parent.parent / "result" / "result.arc").read_bytes(), MEDAL_NAME)
    if not tex or tex[:4] != b"TEX\0":
        return None
    dims, start = struct.unpack_from("<I", tex, 8)[0], struct.unpack_from("<I", tex, 16)[0]
    w, h = dims >> 6 & 0x1FFF, dims >> 19 & 0x1FFF
    if w < 512 or h < 512:
        return None
    out = bytearray(64 * 64 * 4)
    for y in range(64):
        for x in range(64):
            dx, dy = (x - 31.5) / 32, (y - 31.5) / 32
            if dx * dx + dy * dy > 1:
                continue
            px, py = round(MEDAL_X + dx * MEDAL_R), round(MEDAL_Y + dy * MEDAL_R)
            c0, c1, bits = struct.unpack_from("<HHI", tex, start + (py // 4 * (w // 4) + px // 4) * 8)
            p, q = _colours(c0), _colours(c1)
            if c0 > c1:
                cols = (p, q, tuple((2 * a + b) // 3 for a, b in zip(p, q)), tuple((a + 2 * b) // 3 for a, b in zip(p, q)))
            else:
                cols = (p, q, tuple((a + b) // 2 for a, b in zip(p, q)), (0, 0, 0))
            out[(y * 64 + x) * 4:(y * 64 + x) * 4 + 4] = bytes(cols[bits >> 2 * (py % 4 * 4 + px % 4) & 3] + (255,))
    return bytes(out)


def _colours(v: int):
    r, g, b = v >> 11, v >> 5 & 63, v & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def decode_dxt5(data: bytes, side: int = SIDE, half: bool = True) -> bytes:
    """DXT5 -> RGBA, top row first. half: every second pixel each way (64 x 64 is plenty for the
    tracker and four times quicker)."""
    step = 2 if half else 1
    w = side // step
    out = bytearray(w * w * 4)
    for n in range(side * side // 16):
        a0, a1 = data[n * 16], data[n * 16 + 1]
        abits = int.from_bytes(data[n * 16 + 2:n * 16 + 8], "little")
        c0, c1, cbits = struct.unpack_from("<HHI", data, n * 16 + 8)
        if a0 > a1:
            alpha = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
        else:
            alpha = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
        if not any(alpha[abits >> 3 * i & 7] for i in range(16)):
            continue
        p, q = _colours(c0), _colours(c1)
        cols = (p, q, tuple((2 * x + y) // 3 for x, y in zip(p, q)), tuple((x + 2 * y) // 3 for x, y in zip(p, q)))
        bx, by = n % (side // 4) * 4, n // (side // 4) * 4
        for y in range(0, 4, step):
            at = ((by + y) // step * w + bx // step) * 4
            for x in range(0, 4, step):
                i = y * 4 + x
                out[at:at + 4] = bytes(cols[cbits >> 2 * i & 3] + (alpha[abits >> 3 * i & 7],))
                at += 4
    return bytes(out)


FITTED = 80


def fitted(rgba: bytes, size: int = FITTED) -> bytes:
    """The whole picture, nothing cut off, in the middle of size x size (TessarionAM 2026-12-22 21:42: "the guns
    icons on the tracker are clipped"). The empty border goes; small things grow by a third at most."""
    side = int((len(rgba) // 4) ** 0.5)
    alpha = rgba[3::4]
    lines = [y for y in range(side) if max(alpha[y * side:(y + 1) * side]) > 40]
    if not lines:
        return bytes(size * size * 4)
    across = [x for x in range(side) if max(alpha[x::side]) > 40]
    x0, x1, y0, y1 = across[0], across[-1] + 1, lines[0], lines[-1] + 1
    span = max(x1 - x0, y1 - y0, side * 0.75)
    left, top, step = (x0 + x1 - span) / 2, (y0 + y1 - span) / 2, span / size
    out = bytearray(size * size * 4)
    cols = [(max(0, int(left + step * i)), min(side, max(int(left + step * i) + 1, int(left + step * (i + 1))))) for i in range(size)]
    rows = [(max(0, int(top + step * i)), min(side, max(int(top + step * i) + 1, int(top + step * (i + 1))))) for i in range(size)]
    for y, (ya, yb) in enumerate(rows):
        for x, (xa, xb) in enumerate(cols):
            r = g = b = t = n = 0
            for yy in range(ya, yb):
                for i in range((yy * side + xa) * 4, (yy * side + xb) * 4, 4):
                    a = rgba[i + 3]
                    r, g, b, t, n = r + rgba[i] * a, g + rgba[i + 1] * a, b + rgba[i + 2] * a, t + a, n + 1
            if t:
                at = (y * size + x) * 4
                out[at:at + 4] = bytes((r // t, g // t, b // t, t // n))
    return bytes(out)
