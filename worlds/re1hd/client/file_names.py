"""The names in the Files screen's index are a picture, not text (TessarionAM 2026-12-24 16:33: "The item names are not
changed on the file select screen"): id\\e_rom\\common\\tex\\eng\\sub\\sub_file_00_ID_HQ, 2048 x 1024, in subscr_eng.arc,
which the game reads from disk again each time the menu opens.

While it does, rTexture's loader (0x88F780) reads the picture's data into a buffer (0x88FAFB) before the graphics card
gets it. Our stub sits on that one call and, for this picture alone, copies our cells over the names.

A cell is 400 x 72. The letters are cut from the player's own copy of the same picture (nothing of the game's is in
this world), set on its line and spacing; the ones none of its names has (STROKES) are drawn here. How the picture
stores things: green = where there is ink, alpha = brightness, red and blue (nearly) constant.

Only the English picture, exactly as the game ships it: anything else stays as it is.
"""
import hashlib
import logging
import math
import struct
from pathlib import Path
from typing import Dict, List, Optional

from . import read_hook
from .game_icons import entry
from .stalker import path_crc

log = logging.getLogger("RE1HDClient")

ARC = Path("nativePC") / "arc" / "id" / "e_rom" / "subscr" / "subscr_eng.arc"
PICTURE = b"id\\e_rom\\common\\tex\\eng\\sub\\sub_file_00_ID_HQ"
MD5 = "c5a137452c399e584460e0abacb15568"
HEADER, WIDE, SIZE = 20, 2048, 2048 * 1024
CELL_W, CELL_H, PITCH, BASELINE = 400, 72, 17.6, 29
SECOND = 35                                             # a second line stands this much lower
CELLS = {**{f: (592, 80 * n) for n, f in enumerate((    # file -> its cell's corner
             "Trevor's Diary", "Keeper's Diary", "Researcher's Will", "Mail to the Chief of Security", None,
             "Suicide Note", "Plant 42 Report", "Organic Chemistry Lab Experiment", "Family Picture & Notes",
             "Barry's Photograph", None, "Observation Note")) if f},
         **{f: (992, 80 * n) for n, f in enumerate(("Security Protocols", "V-ACT", "Fax", None, "Botany Book",
                                                    "Body Disposal", "Crumpled Memo", "Kenneth's Film")) if f}}
# letter -> left, right, the line it stands on
LETTERS = {"L": (668, 683, 625), "V": (1148, 1163, 109), "D": (827, 842, 29), "R": (641, 657, 189),
           "P": (659, 674, 509), "S": (801, 816, 304), "a": (862, 877, 29), "b": (705, 718, 625), "d": (775, 789, 429),
           "e": (705, 718, 29), "g": (678, 691, 589), "i": (850, 855, 29), "l": (912, 916, 189), "m": (835, 851, 589),
           "n": (713, 726, 509), "o": (740, 753, 29), "r": (688, 699, 29), "s": (793, 806, 29), "t": (784, 797, 269),
           "u": (854, 868, 304),
           "'": (773, 782, 29), "2": (782, 799, 509), "4": (764, 781, 509), "&": (855, 872, 668), "-": (1165, 1181, 109),
           ".": (1059, 1068, 268), "A": (1181, 1200, 109), "B": (667, 684, 347), "C": (641, 658, 304),
           "E": (737, 754, 625), "F": (1244, 1261, 589), "K": (667, 684, 109), "M": (693, 711, 269),
           "N": (826, 843, 429), "O": (641, 658, 589), "T": (667, 684, 29), "W": (869, 888, 189),
           "X": (1199, 1217, 188), "c": (836, 851, 304), "f": (712, 727, 304), "h": (765, 780, 189),
           "k": (721, 736, 347), "p": (721, 736, 109), "v": (721, 737, 29), "x": (756, 772, 625), "y": (898, 912, 29)}
UP, DOWN = 24, 8                                        # rows above and below the line
STROKES = {"H": (15, ((2.2, -19, 2.2, -1.5), (12.8, -19, 12.8, -1.5), (2.2, -10.5, 12.8, -10.5))),
           "w": (16, ((1.8, -13.5, 4.8, -1.8), (4.8, -1.8, 8, -11), (8, -11, 11.2, -1.8), (11.2, -1.8, 14.2, -13.5))),
           "I": (13, ((6.5, -19, 6.5, -1.5), (2.5, -19, 10.5, -19), (2.5, -1.5, 10.5, -1.5))),
           "J": (15, ((11, -19, 11, -5), (11, -5, 9, -2), (9, -2, 5.5, -1.5), (5.5, -1.5, 2.5, -4))),
           "U": (15, ((2.2, -19, 2.2, -5), (2.2, -5, 4.5, -2), (4.5, -2, 10.5, -2), (10.5, -2, 12.8, -5),
                      (12.8, -5, 12.8, -19))),
           "Y": (15, ((2, -19, 7.5, -10.5), (13, -19, 7.5, -10.5), (7.5, -10.5, 7.5, -1.5))),
           "G": (15, ((12.5, -16, 9.5, -19), (9.5, -19, 5.5, -19), (5.5, -19, 2.2, -15), (2.2, -15, 2.2, -5.5),
                      (2.2, -5.5, 5.5, -1.5), (5.5, -1.5, 9.5, -1.5), (9.5, -1.5, 12.8, -4), (12.8, -4, 12.8, -9),
                      (12.8, -9, 8, -9))),
           "0": (15, ((5.5, -19, 9.5, -19), (9.5, -19, 12.8, -14.5), (12.8, -14.5, 12.8, -6), (12.8, -6, 9.5, -1.5),
                      (9.5, -1.5, 5.5, -1.5), (5.5, -1.5, 2.2, -6), (2.2, -6, 2.2, -14.5), (2.2, -14.5, 5.5, -19))),
           "1": (13, ((3, -15.5, 7, -19), (7, -19, 7, -1.5), (3, -1.5, 11, -1.5))),
           "3": (15, ((2.5, -17, 5.5, -19), (5.5, -19, 9.5, -19), (9.5, -19, 12, -15.5), (12, -15.5, 9, -11),
                      (9, -11, 6, -11), (9, -11, 12.8, -6.5), (12.8, -6.5, 9.5, -1.5), (9.5, -1.5, 5, -1.5),
                      (5, -1.5, 2, -4))),
           "j": (12, ((7.5, -13.5, 7.5, 3), (7.5, 3, 5.5, 5.5), (5.5, 5.5, 2.5, 4.5), (4, -13.5, 7.5, -13.5),
                      (7.2, -18.8, 7.8, -18.8))),
           "q": (14, ((11.5, -13.5, 11.5, 5.5), (11.5, -11.5, 8.5, -13.5), (8.5, -13.5, 5, -13.5), (5, -13.5, 2.2, -10),
                      (2.2, -10, 2.2, -5), (2.2, -5, 5, -1.5), (5, -1.5, 8.5, -1.5), (8.5, -1.5, 11.5, -4))),
           "z": (13, ((2, -13.5, 11, -13.5), (11, -13.5, 2, -1.5), (2, -1.5, 11, -1.5))),
           "(": (9, ((7, -21, 3, -15), (3, -15, 3, -5), (3, -5, 7, 1))),
           ")": (9, ((2, -21, 6, -15), (6, -15, 6, -5), (6, -5, 2, 1))),
           ",": (8, ((4.5, -2.5, 4.5, -1.5), (4.5, -1.5, 2.5, 2.5)))}
THIS, CRC = 0x28, 0x58                                  # our stub's stack: the rTexture; its path
MAGIC = read_hook.NAMES
D_COUNT, D_CODE, D_ROWS = 0x08, 0x10, 0x80
ROW = CELL_W // 4 * 16                                  # a row of blocks
MAX_ROWS = len(CELLS) * CELL_H // 4


def ink(tex: bytes, x: int, y: int) -> int:
    """The green of one pixel (DXT5)."""
    at = (y // 4 * (WIDE // 4) + x // 4) * 16 + 8
    c0, c1, bits = struct.unpack_from("<HHI", tex, at)
    g = [((c >> 5 & 63) * 255 + 31) // 63 for c in (c0, c1)]
    return (g + [(2 * g[0] + g[1]) // 3, (g[0] + 2 * g[1]) // 3])[bits >> 2 * (y % 4 * 4 + x % 4) & 3]


def drawn(ch: str) -> List[bytes]:
    wide, lines = STROKES[ch]
    rows = []
    for y in range(-UP, DOWN):
        row = bytearray()
        for x in range(wide):
            px, py = x + 0.5, y + 0.5
            near = 99.0
            for x0, y0, x1, y1 in lines:
                dx, dy = x1 - x0, y1 - y0
                t = min(1.0, max(0.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
                near = min(near, math.hypot(px - x0 - t * dx, py - y0 - t * dy))
            row.append(int(219 * min(1.0, max(0.0, 2.0 - near))))
        rows.append(bytes(row))
    return rows


def letter(tex: bytes, ch: str) -> List[bytes]:
    if ch in STROKES:
        return drawn(ch)
    left, right, line = LETTERS[ch]
    return [bytes(ink(tex, x, y) for x in range(left, right)) for y in range(line - UP, line + DOWN)]


def split(name: str) -> List[str]:
    """One line if it fits, else two of about the same length."""
    if PITCH * len(name) <= CELL_W - 10:
        return [name]
    words = name.split()
    at = min(range(1, len(words)), key=lambda n: abs(len(" ".join(words[:n])) - len(" ".join(words[n:]))))
    return [" ".join(words[:at]), " ".join(words[at:])]


def cell(tex: bytes, name: str) -> List[bytes]:
    """The name as CELL_H / 4 rows of DXT5 blocks."""
    field = [bytearray(CELL_W) for _ in range(CELL_H)]
    for under, part in enumerate(split(name)):
        start, line = (CELL_W - PITCH * len(part)) / 2, BASELINE + SECOND * under
        for n, ch in enumerate(part):
            if ch == " ":
                continue
            rows = letter(tex, ch)
            left = round(start + PITCH * (n + 0.5) - len(rows[0]) / 2)
            for y, row in enumerate(rows):
                field[line - UP + y][left:left + len(row)] = row
    head = bytes((24, 24)) + bytes(6) + struct.pack("<HH", 15 << 11 | 54 << 5 | 14, 15 << 11 | 14)     # ink / none
    out = []
    for y in range(0, CELL_H, 4):
        line = bytearray()
        for x in range(0, CELL_W, 4):
            bits = 0
            for k in range(16):
                v = field[y + k // 4][x + k % 4]
                bits |= (0 if v > 182 else 2 if v > 110 else 3 if v > 36 else 1) << 2 * k
            line += head + struct.pack("<I", bits)
        out.append(bytes(line))
    return out


def picture(exe_path) -> Optional[bytes]:
    """The game's own picture (its data), or None if it isn't the one we know."""
    try:
        tex = entry((Path(exe_path).parent / ARC).read_bytes(), PICTURE.decode())
    except (OSError, TypeError, ValueError):
        return None
    return tex[HEADER:] if tex and hashlib.md5(tex).hexdigest() == MD5 else None


def stub(base: int, read: int) -> bytes:
    """In place of the read: does it, then, for our picture, copies the prepared rows into the buffer."""
    c = bytearray(read_hook.START)                                          # push size; push buffer; the game's read
    c += struct.pack("<i", read - (base + len(c) + 4))
    c += b"\x81\x7c\x24\x08" + struct.pack("<I", SIZE) + b"\x75\0"           # size? else out
    a = len(c)
    c += bytes((0x8B, 0x44, 0x24, THIS)) + b"\x81\x78" + bytes([CRC]) + struct.pack("<I", path_crc(PICTURE)) + b"\x75\0"
    b = len(c)
    data = base - D_CODE
    c += b"\x60\x8b\x5c\x24\x24\x8b\x15" + struct.pack("<I", data + D_COUNT)      # pushad; ebx = buffer; edx = rows
    c += b"\xbd" + struct.pack("<I", data + D_ROWS) + b"\xfc"                     # ebp = the list; cld
    loop = len(c)
    c += b"\x85\xd2\x74\0"                                                        # none left
    d = len(c)
    c += b"\x8b\x7d\x00\x01\xdf\x8b\x75\x04\xb9" + struct.pack("<I", ROW // 4) + b"\xf3\xa5"    # to, from, copy
    c += b"\x83\xc5\x08\x4a\xeb" + bytes([(loop - (len(c) + 6)) & 0xFF])
    c[d - 1] = len(c) - d
    c += b"\x61"
    c[a - 1], c[b - 1] = len(c) - a, len(c) - b
    return bytes(c + b"\xc2\x08\x00")


class FileNames:
    def __init__(self, conn):
        self.conn, self.base, self.names, self.tex = conn, 0, None, None

    def install(self):
        conn = self.conn
        self.tex = picture(getattr(conn, "exe_path", None))
        if self.tex is None:
            raise RuntimeError("not the English picture this was made for")
        self.base = dict(read_hook.chain(conn)).get(MAGIC, 0)
        if self.base:                                    # an earlier client's
            conn.write_bytes(self.base + D_COUNT, bytes(4))
            return
        call, read = read_hook.place(conn, MAGIC)
        self.base = conn.alloc_code(D_ROWS + MAX_ROWS * (8 + ROW))
        conn.write_bytes(self.base, MAGIC + bytes(4))
        conn.write_bytes(self.base + D_CODE, stub(self.base + D_CODE, read))
        read_hook.turn(conn, call, self.base)

    def set_names(self, names: Dict[str, str]):
        """names: file -> its name in this seed; {} = all the game's own. Seen the next time the menu opens."""
        names = {f: n for f, n in names.items() if f in CELLS}
        if names == self.names:
            return
        count, pixels = self.base + D_COUNT, self.base + D_ROWS + 8 * MAX_ROWS
        self.conn.write_bytes(count, bytes(4))
        table, data = bytearray(), bytearray()
        for file, name in names.items():
            x, y = CELLS[file]
            for i, row in enumerate(cell(self.tex, name)):
                table += struct.pack("<II", ((y // 4 + i) * (WIDE // 4) + x // 4) * 16, pixels + len(data))
                data += row
        if data:
            self.conn.write_bytes(pixels, bytes(data))
            self.conn.write_bytes(self.base + D_ROWS, bytes(table))
            self.conn.write_bytes(count, struct.pack("<I", len(table) // 8))
        self.names = names
        log.info("Files screen: %s.", ", ".join(f"{f} is called {n}" for f, n in names.items()) or "the game's own names")
