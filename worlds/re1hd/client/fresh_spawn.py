"""An enemy the client makes is a new one, never one that was killed before.

TessarionAM 2026-12-24 18:07, Main Hall defence: "Some dogs couldn't be attacked and just patrolled". The game makes an
enemy in 0x47F340. If the kill flag of its number is on, it isn't made as asked: it is put back the way the game last
saw it (0x47F500: the remembered spot, behaviour set 9), or left out. All enemies the client makes have number 0x7F,
which is one flag for all of them, and an enemy that died a moment ago turns it on. In his run five of nine dogs came
out like that, all at (87, 300, -229) on the stairs. Our stub answers "not killed" for number 0x7F, which no room's own
enemy has.
"""
import struct

from .enemy_rando import rebase

SITE, TEST = 0x0047F3CA, 0x004916A0                                   # "is this kill flag on?" (type, number)
NUMBER = 0x7F
MAGIC, D_CODE, SIZE = b"RE1HNEW1", 0x10, 0x40


def code(base: int, mod: int) -> bytes:
    """In place of the call; edi = the enemy's entry, its number at +32h."""
    c = b"\x80\x7f\x32" + bytes([NUMBER]) + b"\x75\x05"                # cmp byte [edi+32h], 7Fh; jne own
    c += b"\x31\xc0\xc2\x08\x00"                                      # xor eax, eax; ret 8
    return c + b"\xe9" + struct.pack("<i", TEST + mod - (base + len(c) + 5))


class FreshSpawn:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        conn, mod = self.conn, rebase(self.conn, 0)
        site = rebase(conn, SITE)
        now = conn.read_bytes(site, 5)
        target = (site + 5 + struct.unpack("<i", now[1:])[0]) & 0xFFFFFFFF if now[0] == 0xE8 else None
        if target == TEST + mod:
            base = conn.alloc_code(SIZE)
            conn.write_bytes(base, MAGIC)
            conn.write_bytes(base + D_CODE, code(base + D_CODE, mod))
            conn.write_code(site + 1, struct.pack("<i", base + D_CODE - (site + 5)))
        elif target is None or conn.read_bytes(target - D_CODE, len(MAGIC)) != MAGIC:
            raise RuntimeError(f"unexpected game code at {SITE:#x}")
