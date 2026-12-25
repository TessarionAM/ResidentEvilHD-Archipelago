"""Barry's Acid Shells when his scene can't come any more (TessarionAM 2026-12-24 23:55: "Research what makes this
cutscene trigger and when it no longer triggers) if you reach past the point of the cutscene triggering spawn the acid
shells in the main hall").

The scene (Main Hall, Jill, 0x4A44C7): she walks in from the Art Room, or from the 'C' Corridor if Barry hasn't freed her
from the falling ceiling (0, 60h), once the Book of Curses' spot in the Crypt is taken (3, 6Ah), and it hasn't been yet
(0, 5). It never comes again once she has found Richard in the Pillar Room (0, 62h: 0x61F925, 0x61FCBF).

From then on, whenever the Main Hall loads, our stub at the end of the room's set-up for Jill (0x4A464B) makes the shells
with the game's own call, on the floor in front of the stairs: room area 1, where the hall has a Handgun for someone else
(0x4A3FAB), with that Handgun's pickup flag, (3, 12h), which Jill's game never uses. The model is added to the hall's list.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

SITE, NEXT = 0x004A464B, 0x004A4220                     # jmp NEXT, this = the room
FLAGS, TEST, MAKE = 0x00CF2FC8, 0x004916A0, 0x00481C40
RICHARD = (0, 0x62)
ITEM, QTY, FLAG, AREA, KIND, LIGHT = 19, 6, 0x12, 1, 0x19, 0x13
ROOM, MODEL = 0x106, b"i019p"
MAGIC = b"RE1BARRY"
D_ON, D_PLACE, D_CODE, SIZE = 0x08, 0x10, 0x20, 0x80


def stub(at: int, base: int, addr) -> bytes:
    c = bytearray(b"\x51\x80\x3d" + struct.pack("<I", base + D_ON) + b"\0\x74\0")            # push ecx; switched off: out
    a = len(c)
    c += b"\x6a" + bytes([RICHARD[1]]) + b"\x6a" + bytes([RICHARD[0]])
    c += b"\x8b\x0d" + struct.pack("<I", addr(FLAGS)) + b"\x81\xc1\xf8\x01\0\0"
    c += b"\xe8" + struct.pack("<i", addr(TEST) - (at + len(c) + 5)) + b"\x84\xc0\x74\0"
    b = len(c)
    c += b"\x8b\x0c\x24\x81\xc1\x84\x01\0\0"                                                 # ecx = the room + 184h
    for v in (LIGHT, KIND, AREA, FLAG, QTY, 0):                                              # (0: which way it lies)
        c += b"\x6a" + bytes([v])
    c += b"\x68" + struct.pack("<I", base + D_PLACE) + b"\x6a" + bytes([ITEM])
    c += b"\xe8" + struct.pack("<i", addr(MAKE) - (at + len(c) + 5))
    c[a - 1], c[b - 1] = len(c) - a, len(c) - b
    c += b"\x59"
    return bytes(c + b"\xe9" + struct.pack("<i", addr(NEXT) - (at + len(c) + 5)))


class BarryShells:
    def __init__(self, conn):
        self.conn, self.base, self.on = conn, 0, None

    def install(self):
        conn = self.conn
        site = rebase(conn, SITE)
        code = conn.read_bytes(site, 5)
        to = (site + 5 + struct.unpack("<i", code[1:])[0]) & 0xFFFFFFFF
        if code[:1] != b"\xe9":
            raise RuntimeError(f"unexpected game code at {SITE:#x}")
        if to != rebase(conn, NEXT):
            if conn.read_bytes(to - D_CODE, 8) != MAGIC:
                raise RuntimeError(f"unexpected game code at {SITE:#x}")
            self.base = to - D_CODE                      # an earlier client's
            return
        base = conn.alloc_code(SIZE)
        conn.write_bytes(base, MAGIC + bytes(D_CODE - 8))
        put = stub(base + D_CODE, base, lambda a: rebase(conn, a))
        assert D_CODE + len(put) <= SIZE
        conn.write_bytes(base + D_CODE, put)
        conn.write_code(site + 1, struct.pack("<i", base + D_CODE - (site + 5)))
        self.base = base

    def set_on(self, on: bool, room, lists):
        """Only while Jill is somewhere else: the hall must have loaded the model before it makes them."""
        if on == self.on or (on and room in (None, ROOM)):
            return
        if on:
            lists.set_owner_extra("barry", {ROOM: [MODEL]})
        self.conn.write_bytes(self.base + D_ON, bytes([on]))
        self.on = on
        if on:
            log.info("Barry's Acid Shells: they lie in the Main Hall once his scene can't come any more.")
