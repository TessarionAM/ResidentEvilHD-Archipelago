"""The Dining Room clock (random_puzzles: dining_room_clock, TessarionAM 2026-12-24 20:36: "the clock in the dining room").

Room 0x105. The clock's two hands are swords: object 8 the long one, object 9 the short one, both at 12 when Jill comes in.
A turn of a gear moves one by a quarter (0x5FB3E0, 0x5FBF90). When she stops, 0x5FBC70 wants the long one at 0 degrees and
the short one at 180, give or take 15. Angles run against the clock (0 = 12, 90 = 9, 180 = 6, 270 = 3: the hands' models,
the numbers on the clock's face and the game's own way of turning things agree).

Before each of the two comparisons our code turns the angle so that this seed's place falls on the game's own. The
picture in the room shows the normal answer (a short sword in the breast, a long one through the head), so its text is
changed, and says where the file with this seed's time is.
"""
import logging
import math
import struct
from typing import Sequence

from .dog_statues import wrapped
from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

ROOM, PICTURE = 0x105, 1                                  # room text 1
LONG, LONG_LIMIT = 0x005FBE63, 0x00C454C4                 # comiss xmm1,[6.02]
SHORT, SHORT_LIMIT = 0x005FBEE0, 0x00C454BC               # movss xmm0,[2.88]
VANILLA = (12, 6)
ANGLE = {12: 0.0, 9: 90.0, 6: 180.0, 3: 270.0}
MAGIC = b"RE1CLCK1"
D_LONG, D_SHORT, D_ZERO, D_TURN, D_A, D_B, SIZE = 0x08, 0x0C, 0x10, 0x14, 0x20, 0x60, 0x100
PICTURE_CUT = b"<CUT 8><F 0x03 0x00 0x01>\r\n"               # the game's own beginning and end of it
PICTURE_END = b"<OC>"


def picture_text(where=()) -> bytes:
    """where: (whose game, "" = this one; the room or the place there) of the file with the time, () when it isn't lying
    anywhere."""
    pages = wrapped("A picture of two knights fighting. Someone has scratched out their swords.")
    if where and where[1]:
        whose, place = where
        pages += wrapped("Under it someone wrote:")
        pages += wrapped(f"\"The Researcher's Will is in {whose}'s world: {place}.\"" if whose else
                         f"\"I left the Researcher's Will here: {place}.\"")
    return PICTURE_CUT + "<PAGE>\r\n".join(pages).encode("ascii") + PICTURE_END


def own_code(conn, site: int) -> bytes:
    if site == LONG:
        return b"\x0f\x2f\x0d" + struct.pack("<I", rebase(conn, LONG_LIMIT))
    return b"\xf3\x0f\x10\x05" + struct.pack("<I", rebase(conn, SHORT_LIMIT))


def stub(base: int, off: int, own: bytes) -> bytes:
    """xmm1 = the hand's angle: less [off], round again if below 0, then what was there."""
    at = lambda d: struct.pack("<I", base + d)
    return (b"\xf3\x0f\x5c\x0d" + at(off) + b"\x0f\x2f\x0d" + at(D_ZERO) + b"\x73\x08"
            + b"\xf3\x0f\x58\x0d" + at(D_TURN) + own + b"\xc3")


class Clock:
    def __init__(self, conn):
        self.conn, self.base, self.hands = conn, 0, None

    def set_hands(self, hands: Sequence[int]):
        """hands: (long, short), each 12, 3, 6 or 9."""
        hands = tuple(hands)
        if hands == self.hands:
            return
        conn = self.conn
        if not self.base:
            now = {s: conn.read_bytes(rebase(conn, s), len(own_code(conn, s))) for s in (LONG, SHORT)}
            if all(now[s] == own_code(conn, s) for s in now):
                if hands != VANILLA:
                    self.base = base = conn.alloc_code(SIZE)
                    conn.write_bytes(base, MAGIC + bytes(8) + struct.pack("<2f", 0.0, 2 * math.pi))
                    self._angles(hands)
                    for s, d, off in ((LONG, D_A, D_LONG), (SHORT, D_B, D_SHORT)):
                        own, at = own_code(conn, s), rebase(conn, s)
                        conn.write_bytes(base + d, stub(base, off, own))
                        conn.write_code(at, (b"\xe8" + struct.pack("<i", base + d - (at + 5))).ljust(len(own), b"\x90"))
            elif now[LONG][0] == 0xE8:                       # ours, from before the client restarted
                base = rebase(conn, LONG) + 5 + struct.unpack("<i", now[LONG][1:5])[0] - D_A
                if conn.read_bytes(base, len(MAGIC)) != MAGIC:
                    raise RuntimeError("the clock was changed by something else")
                self.base = base
            else:
                raise RuntimeError(f"unexpected game code at {LONG:#x}")
        if self.base:
            self._angles(hands)
        self.hands = hands
        log.info("Dining Room clock: %s.", "the game's own time" if hands == VANILLA else "this seed's time")

    def _angles(self, hands):
        long, short = ANGLE[hands[0]], (ANGLE[hands[1]] - 180.0) % 360.0
        self.conn.write_bytes(self.base + D_LONG, struct.pack("<2f", math.radians(long), math.radians(short)))
