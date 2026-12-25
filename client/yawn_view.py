"""Yawn can be seen from every camera in rooms that aren't his (TessarionAM 2026-12-24: "In labs I encountered Yawn and
he worked really well except for one camera angle where he could not be seen").

For some cameras a room has an outline of what that camera sees ("mInses" in room\\cch; the 'O' Room has them for its
cameras 1, 2 and 3), and an enemy outside it isn't drawn (0x681260, answer kept at +0x166C, read by the drawing code
0x5E1CF0). Every other enemy keeps the point that is compared, +0x1670, up to date as it moves. Yawn doesn't: his own
rooms (Attic, Library) have no outlines, so nobody noticed, and elsewhere the game went on asking about the spot he was
made at. Of his 33 body parts any may be the one in view, so our stub asks about every joint: one inside and he's drawn.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

SITE, CHECK, SEEN = 0x005D872B, 0x005E29C0, 0x00681260      # uEm30's call; what it calls; "is this spot seen?"
JOINTS, JOINT_LIST, JOINT_SIZE, JOINT_POS, SHOWN = 0x480, 0x484, 0xA0, 0x40, 0x166C
MAGIC, D_CODE, SIZE = b"RE1HYWN1", 0x10, 0x80


def code(base: int, mod: int) -> bytes:
    """In place of the call, with edi = Yawn."""
    c = bytearray()

    def call(target):
        c.extend(b"\xe8" + struct.pack("<i", target + mod - (base + len(c) + 5)))

    call(CHECK)
    c += b"\x53\x56"                                                      # push ebx, esi
    c += b"\x8b\x9f" + struct.pack("<I", JOINTS)                         # ebx = how many joints
    c += b"\x8b\xb7" + struct.pack("<I", JOINT_LIST)                     # esi = the first one's place
    c += b"\x83\xc6" + bytes([JOINT_POS])
    c += b"\x85\xdb\x74\0"                                              # none (not made yet): the game's own answer
    none = len(c)
    loop = len(c)
    c += b"\x56\x8b\xcf"                                                  # push esi; mov ecx, edi
    call(SEEN)
    c += b"\x84\xc0\x75\0"
    seen = len(c)
    c += b"\x81\xc6" + struct.pack("<I", JOINT_SIZE) + b"\x4b\x75"       # next joint
    c += struct.pack("<b", loop - (len(c) + 1))
    c[seen - 1] = len(c) - seen
    c += b"\x88\x87" + struct.pack("<I", SHOWN)                          # [edi+166Ch] = al
    c[none - 1] = len(c) - none
    c += b"\x5e\x5b\xc3"
    return bytes(c)


class YawnView:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        conn, mod = self.conn, rebase(self.conn, 0)
        site = rebase(conn, SITE)
        now = conn.read_bytes(site, 5)
        target = (site + 5 + struct.unpack("<i", now[1:])[0]) & 0xFFFFFFFF if now[0] == 0xE8 else None
        if target == CHECK + mod:
            base = conn.alloc_code(SIZE)
            conn.write_bytes(base, MAGIC)
            conn.write_bytes(base + D_CODE, code(base + D_CODE, mod))
            conn.write_code(site + 1, struct.pack("<i", base + D_CODE - (site + 5)))
        elif target is None or conn.read_bytes(target - D_CODE, len(MAGIC)) != MAGIC:
            raise RuntimeError(f"unexpected game code at {SITE:#x}")
