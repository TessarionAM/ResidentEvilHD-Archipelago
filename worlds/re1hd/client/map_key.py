"""The key on the game's own map: which colour is which key (TessarionAM 2026-12-25 15:14: "there is no key so I dont know
which keys are for which doors can we add a key to the map screen").

The words are painted into an empty corner of the map screen's own picture (tex\\<language>\\sub\\map\\map_00_ID_HQ, 2048 x 1024;
528 x 296 at 1520, 728 is empty in all eight languages) while the game reads it from disk, like the names in the Files screen
(file_names.py), with the same letters: cut from the player's own game. The stalker's skull (skull.py) is under them.
game_map.py then draws the bars, the words and the skull.
"""
import logging
import struct
from typing import Dict, List, Optional, Tuple

from . import read_hook, skull
from .file_names import DOWN, SIZE as PICTURE_SIZE, UP, letter, picture

log = logging.getLogger("RE1HDClient")

CANT, ONE_WAY, USED, NEW = "Can't open", "One-way", "Used", "Not used"
LABELS = {"Book of Curses": "Sword", "Armor Key": "Armor", "Shield Key": "Shield", "Helmet Key": "Helmet",
          "Royal Insignia Key": "Royal", "Closet Key": "Closet", "Lock Pick": "Lock Pick", "Master Key": "Master",
          "Power Key": "Power", "001 Key": "001", "003 Key": "003", "Gallery Key": "Gallery",
          CANT: CANT, ONE_WAY: ONE_WAY, USED: USED, NEW: NEW, "Control Room Key": "Control Room"}     # (the last has two cells)
LEFT, TOP, WIDE, HIGH, COLUMNS = 1520, 728, 176, 32, 3                       # the corner; one label's cell
ROWS = 9                                                                   # six of words, the rest for the skull
SKULL = LEFT, TOP + 208                                                    # skull.SIZE each way
STEP, GAP, SPACE = WIDE * COLUMNS, 3, 9
MARKS = ((0xBBE7C, 0x5C5C5C54), (0x156F9C, 0xFFEBFABA))                      # the picture: the same in every language, in no other
MAGIC = read_hook.MAP_KEY
D_PAINTED, D_CODE, D_PIXELS = 0x08, 0x10, 0x100


def where(name: str) -> Tuple[int, int]:
    n = list(LABELS).index(name)
    return LEFT + n % COLUMNS * WIDE, TOP + n // COLUMNS * HIGH


def words(tex: bytes) -> Tuple[bytes, Dict[str, int]]:
    """The whole corner as DXT5 blocks (STEP wide, ROWS cells high), and how wide each word is."""
    field = [bytearray(STEP) for _ in range(ROWS * HIGH)]
    widths = {}
    for name, text in LABELS.items():
        x0, y0 = where(name)
        x, y = x0 - LEFT + 2, y0 - TOP
        for ch in text:
            if ch == " ":
                x += SPACE
                continue
            rows = letter(tex, ch)
            for n, row in enumerate(rows):
                field[y + n][x:x + len(row)] = row
            x += len(rows[0]) + GAP
        widths[name] = x - (x0 - LEFT)
        if widths[name] > (WIDE * 2 if name == list(LABELS)[-1] else WIDE):
            raise ValueError(f"{text} is too wide")
    head = bytes((255, 255)) + bytes(6) + struct.pack("<HH", 15 << 11 | 63 << 5 | 14, 15 << 11 | 14)     # white; ink / none
    out = bytearray()
    for y in range(0, ROWS * HIGH, 4):
        for x in range(0, STEP, 4):
            bits = 0
            for k in range(16):
                v = field[y + k // 4][x + k % 4]
                bits |= (0 if v > 182 else 2 if v > 110 else 3 if v > 36 else 1) << 2 * k
            out += head + struct.pack("<I", bits)
    for n, row in enumerate(skull.blocks()):
        at = ((SKULL[1] - TOP) // 4 + n) * STEP * 4 + (SKULL[0] - LEFT) * 4
        out[at:at + len(row)] = row
    return bytes(out), widths


def stub(base: int, read: int) -> bytes:
    """In place of the read: does it, then paints our corner if it was the map's picture."""
    at = base + D_CODE
    c = bytearray(read_hook.START)
    c += struct.pack("<i", read - (at + len(c) + 4))
    outs = []

    def unless_equal():
        c.extend(b"\x0f\x85" + bytes(4))
        outs.append(len(c))
    c += b"\x81\x7c\x24\x08" + struct.pack("<I", PICTURE_SIZE)                                       # its size?
    unless_equal()
    c += b"\x8b\x4c\x24\x04"                                                                         # ecx = what was read
    for place, value in MARKS:
        c += b"\x81\xb9" + struct.pack("<II", place, value)
        unless_equal()
    c += b"\x60\xfc\x8b\x7c\x24\x24\x81\xc7" + struct.pack("<I", (TOP // 4 * 512 + LEFT // 4) * 16)   # pushad; edi = our corner
    c += b"\xbe" + struct.pack("<I", base + D_PIXELS) + b"\xba" + struct.pack("<I", ROWS * HIGH // 4)
    loop = len(c)
    c += b"\x57\xb9" + struct.pack("<I", STEP) + b"\xf3\xa5\x5f\x81\xc7" + struct.pack("<I", 512 * 16) + b"\x4a\x0f\x85"
    c += struct.pack("<i", loop - (len(c) + 4))
    c += b"\xc7\x05" + struct.pack("<II", base + D_PAINTED, 1) + b"\x61"
    for spot in outs:
        struct.pack_into("<i", c, spot - 4, len(c) - spot)
    return bytes(c + b"\xc2\x08\x00")


class MapKey:
    def __init__(self, conn):
        self.conn, self.base, self.widths = conn, 0, {}

    def install(self):
        conn = self.conn
        tex = picture(getattr(conn, "exe_path", None))
        if tex is None:
            raise RuntimeError("the letters aren't in the picture this was made for")
        data, self.widths = words(tex)
        self.base = dict(read_hook.chain(conn)).get(MAGIC, 0)                 # an earlier client's: the same size
        if self.base:
            if conn.read_bytes(self.base + D_PIXELS, len(data)) != data:
                conn.write_bytes(self.base + D_PAINTED, bytes(4))              # laid out otherwise: good from the next read on
                conn.write_bytes(self.base + D_PIXELS, data)
            return
        call, read = read_hook.place(conn, MAGIC)
        self.base = conn.alloc_code(D_PIXELS + len(data))
        conn.write_bytes(self.base + D_PIXELS, data)
        conn.write_bytes(self.base + D_CODE, stub(self.base, read))
        conn.write_bytes(self.base, MAGIC + bytes(4))
        read_hook.turn(conn, call, self.base)

    def painted(self) -> bool:
        """The map's picture has been read since: the words are on it."""
        return self.conn.read_bytes(self.base + D_PAINTED, 4) != bytes(4)
