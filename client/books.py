"""Room 003's red books, put on the shelf in another order (option room_003_books, TessarionAM 2026-12-24 21:08:
"Shuffling the starting locations whilst keeping the solution the same might be the only option").

Room 0x40A. The seven books (models 0x3C-0x42) share one picture and each shows its own strip, so they must stand 0 to 6
from the left. When Jill comes in, the room's own function (0x4C2400) puts one model after another on fixed places and
notes which book stands where, a digit each, at [0xCF2FC8]+0x66C; the solved shelf has a list of its own. Everything is a
number in the code: the models, the digits and the solved places are changed together. Book 0 is the one Jill puts in
herself (place 3): it stays.
"""
import logging
import struct
from typing import Dict, Sequence

from ..data import BOOKS_VANILLA
from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

ROOM, FIRST = 0x40A, 0x3C
VANILLA = BOOKS_VANILLA                                  # the book on each place, from the left
PUT_IN = 3                                               # the place of the book Jill puts in
# place -> (push model, the digit: and / or, the solved shelf: push place)
MODEL = {0: 0x004C249B, 1: 0x004C250E, 2: 0x004C2585, 4: 0x004C2610, 5: 0x004C26CD, 6: 0x004C2750}
DIGIT = {0: (0x004C29CE, 0x004C29D1), 1: (0x004C2A28, 0x004C2A2E), 2: (0x004C2A8E, 0x004C2A94),
         4: (0x004C2B4E, 0x004C2B51), 5: (0x004C2BAE, 0x004C2BB4), 6: (0x004C2C14, 0x004C2C1A)}
SOLVED = {0: 0x004C2D06, 1: 0x004C2D27, 2: 0x004C2D48, 4: 0x004C2D8A, 5: 0x004C2DAB, 6: 0x004C2DCC}
SPOTS = (0x00CBE110, 0x00CBE130, 0x00CBE150, 0x00CBE170, 0x00CBE190, 0x00CBE1B0, 0x00CBE1D0)


def code(conn, order: Sequence[int]) -> Dict[int, bytes]:
    """The instructions for this order: {address: bytes}."""
    out = {}
    for place, site in MODEL.items():
        book = order[place]
        out[site] = bytes([0x6A, FIRST + book])
        out[SOLVED[place]] = b"\x68" + struct.pack("<I", rebase(conn, SPOTS[book]))
        keep, put = DIGIT[place]
        shift = 8 * (place % 4)
        if not shift:
            reg = 0 if place == 0 else 1                 # eax / ecx
            out[keep] = bytes([0x83, 0xE0 + reg, 0xF0 | book])
            out[put] = bytes([0x83, 0xC8 + reg, book])
        else:
            out[keep] = b"\x81\xe1" + struct.pack("<I", ~(0xF << shift) & 0xFFFFFFFF | book << shift)
            out[put] = b"\x81\xc9" + struct.pack("<I", book << shift)
    return out


class Books:
    def __init__(self, conn):
        self.conn, self.order = conn, None

    def set_order(self, order: Sequence[int]):
        order = tuple(order)
        if order == self.order:
            return
        conn, new = self.conn, code(self.conn, order)
        now = {a: conn.read_bytes(rebase(conn, a), len(b)) for a, b in new.items()}
        found = tuple(now[MODEL[p]][1] - FIRST if p != PUT_IN else 0 for p in range(7))
        if sorted(found) != list(range(7)) or now != code(conn, found):
            raise RuntimeError("unexpected game code in Room 003")
        for a, b in new.items():
            if now[a] != b:
                conn.write_code(rebase(conn, a), b)
        self.order = order
        log.info("Room 003's books: %s.", "the game's own order" if order == VANILLA else "this seed's order")
