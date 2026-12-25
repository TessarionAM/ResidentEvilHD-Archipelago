"""Barry's Magnum and his photograph (Jessica's Tomb - File 2) lie in Jessica's Tomb whatever happened to Barry
(TessarionAM 2026-12-24: "the file and Magnum should be pickups whether you save him or not").

The game places both only when Barry has died (story flag 0x24):
  * as the room loads: 0x63FEBC asks for that flag, then makes them (0x63FEC5, 0x63FEE2). Our stub also says yes once
    Lisa is beaten (kill flag (2, 0xB0)).
  * the moment she is beaten. Two ways: the coffin's scene (0x642AB4 sets (2, 0xB0)), or shot down, when her own code
    sets it (0x5B075D and 0x5B0861; missed at first, so both were gone in TessarionAM's 2026-12-24 seed). Our stub makes
    them at whichever comes first (the flag is still off), with the game's own calls, unless Barry died, when the
    game did it itself. An already taken one isn't made again (0x4819E0 checks its flag). A Lisa the enemy randomiser
    put elsewhere has another kill number.
  * leaving the room in the middle of the fight kills Barry and marks the Magnum as taken (0x4BD98B): it isn't marked any more.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

LOAD, BEATEN, LEFT = 0x0063FEBC, (0x00642AB4, 0x005B075D, 0x005B0861), 0x004BD98B
TEST, SET, MAKE = 0x004916A0, 0x004919A0, 0x00481C80
FLAGS, STATE = 0x00CF2FC8, 0x00CF2F28
MAGIC = b"RE1HALT2"
D_MAGIC, D_BEATEN, SIZE = 0x00, 0x60, 0x100
D_LOAD = 0x10
#        item, qty, pickup flag, area, kind, light    (0x63FEC5 / 0x63FEE2)
THINGS = ((0xD6, 1, 0x1FA, 4, 9, 0x13), (0x0F, 6, 0x7B, 5, 0x11, 0x13))
SKIP = b"\x83\xc4\x08\x90\x90"                          # add esp, 8: the two arguments the call would have taken


def _call(code: bytearray, base: int, target: int, op: bytes = b"\xe8"):
    code += op + struct.pack("<i", target - (base + len(code) + 5))


def _push(v: int) -> bytes:
    return b"\x6a" + bytes([v]) if v < 0x80 else b"\x68" + struct.pack("<I", v)


def load_code(base: int, mod: int) -> bytes:
    """thiscall (type, number), like 0x4916A0: true when Lisa is beaten, else the game's own answer."""
    c = bytearray(b"\xa1" + struct.pack("<I", STATE + mod))                 # Jill only
    c += b"\x83\xb8\x10\x51\0\0\x01"                                          # cmp [eax+5110h], 1
    c += b"\x75\0"
    jill = len(c)
    c += b"\x51" + _push(0xB0) + _push(2)                                    # push ecx; test (2, 0xB0)
    _call(c, base, TEST + mod)
    c += b"\x59\x84\xc0\x74\x05"                                              # pop ecx; test al, al; jz own
    c += b"\xb0\x01\xc2\x08\0"                                                # mov al, 1; ret 8
    c[jill - 1] = len(c) - jill
    _call(c, base, TEST + mod, b"\xe9")
    return bytes(c)


def beaten_code(base: int, mod: int) -> bytes:
    """In place of a call that sets a kill flag (type, number on the stack). Ends in the game's own set."""
    c = bytearray(b"\x60")                                                   # pushad
    c += b"\x81\x7c\x24\x28\xb0\0\0\0\x75\0"                              # cmp [esp+28h], 0B0h; jne
    n = len(c)
    c += b"\xa1" + struct.pack("<I", STATE + mod) + b"\x83\xb8\x10\x51\0\0\x01"
    c += b"\x75\0"
    a = len(c)
    c += b"\x8b\x0d" + struct.pack("<I", FLAGS + mod) + b"\x81\xc1\xf8\x01\0\0"   # ecx = flags + 1F8h
    c += b"\x51" + _push(0xB0) + _push(2)                                    # beaten already: made already
    _call(c, base, TEST + mod)
    c += b"\x59\x84\xc0\x75\0"
    done = len(c)
    c += _push(0x24) + _push(0)
    _call(c, base, TEST + mod)
    c += b"\x84\xc0\x75\0"
    b = len(c)
    for things in THINGS:
        for v in reversed(things):
            c += _push(v)
        _call(c, base, MAKE + mod)
    for at in (n, a, done, b):
        c[at - 1] = len(c) - at
    c += b"\x61"                                                              # popad
    _call(c, base, SET + mod, b"\xe9")
    return bytes(c)


class AltarPickups:
    def __init__(self, conn):
        self.conn = conn

    def _target(self, site: int):
        code = self.conn.read_bytes(site, 5)
        return (site + 5 + struct.unpack("<i", code[1:])[0]) & 0xFFFFFFFF if code[0] == 0xE8 else None

    def install(self):
        conn, mod = self.conn, rebase(self.conn, 0)
        load, left = rebase(conn, LOAD), rebase(conn, LEFT)
        beaten = [rebase(conn, a) for a in BEATEN]
        own_left = conn.read_bytes(left, 5)
        if own_left != SKIP and self._target(left) != SET + mod:
            raise RuntimeError(f"unexpected game code at {LEFT:#x}")
        base = self._target(load)
        if base == TEST + mod or base is None or conn.read_bytes(base - D_LOAD, 8) != MAGIC:
            old = {TEST + mod, SET + mod}
            now = [self._target(a) for a in (load, *beaten)]
            for a, t in zip((LOAD, *BEATEN), now):       # the game's own, or an earlier build's stub
                if t is None or (t not in old and conn.read_bytes((t & ~0xFFF), 7) != MAGIC[:7]):
                    raise RuntimeError(f"unexpected game code at {a:#x}")
            base = conn.alloc_code(SIZE)
            conn.write_bytes(base + D_MAGIC, MAGIC)
            conn.write_bytes(base + D_LOAD, load_code(base + D_LOAD, mod))
            conn.write_bytes(base + D_BEATEN, beaten_code(base + D_BEATEN, mod))
            conn.write_code(load + 1, struct.pack("<i", base + D_LOAD - (load + 5)))
        else:
            base -= D_LOAD
        for a in beaten:
            if self._target(a) != base + D_BEATEN:
                conn.write_code(a + 1, struct.pack("<i", base + D_BEATEN - (a + 5)))
        if own_left != SKIP:
            conn.write_code(left, SKIP)
        log.info("Barry's Magnum and photograph lie in Jessica's Tomb once Lisa is beaten.")
