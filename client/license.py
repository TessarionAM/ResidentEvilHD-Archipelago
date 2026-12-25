"""Gun License: the inventory's Equip command says no (TessarionAM 2026-12-22 20:44: "Jill T-poses when it
unequips her items for a second").

0x54D9C0 is Equip: the screen's +0x60D0 is the item chosen; if it is the equipped one it is put away, else
(0x54D9E7) it is equipped, and Jill changes weapon when the screen closes. Our code sits at 0x54D9E7: a gun in
the mask does nothing, so no weapon ever changes hands. A counter tells the client that Jill tried.
"""
import logging
import struct

from .documents import JAE, JNC, _code
from .enemy_rando import IMAGE_BASE, rebase

log = logging.getLogger("RE1HDClient")

EQUIP = 0x0054D9E7
GET = 0x00549270
EQUIP_BYTES = b"\x53\x56\xe8" + struct.pack("<i", GET - (EQUIP + 7))      # push ebx / push esi / call
MAGIC = b"RE1ELIC1"
D_MASK, D_TRIED, D_CODE, SIZE = 0x10, 0x14, 0x20, 0x80


def stub(base: int, mod: int) -> bytes:
    def build(emit, jump, label, call):
        emit("8b87d0600000" "83f820"); jump(JAE, "go")              # mov eax,[edi+60D0h] / cmp eax,32
        emit(b"\x0f\xa3\x05" + struct.pack("<I", base + D_MASK)); jump(JNC, "go")        # bt [mask],eax
        emit(b"\xff\x05" + struct.pack("<I", base + D_TRIED))       # inc [tried]
        emit("5f" "c3")                                             # pop edi / ret, as the put-away way does
        label("go")
        emit("53" "56"); call(GET - IMAGE_BASE + mod)
        jump("jmp", EQUIP + 7 - IMAGE_BASE + mod)
    code = _code(base + D_CODE, build)
    assert len(code) <= SIZE - D_CODE
    return code


class License:
    def __init__(self, conn):
        self.conn, self.base, self.mask, self.tried = conn, 0, None, 0

    def install(self):
        here = rebase(self.conn, EQUIP)
        cur = self.conn.read_bytes(here, 7)
        if cur == EQUIP_BYTES:
            base = self.conn.alloc_code(SIZE)
            self.conn.write_bytes(base + D_MASK, b"\0" * 8)
            self.conn.write_bytes(base + D_CODE, stub(base, self.conn.module_base))
            self.conn.write_bytes(base, MAGIC)
            self.conn.write_code(here, b"\xe9" + struct.pack("<i", base + D_CODE - (here + 5)) + b"\x90\x90")
        elif cur[0] == 0xE9:
            base = here + 5 + struct.unpack("<i", cur[1:5])[0] - D_CODE
            if self.conn.read_bytes(base, len(MAGIC)) != MAGIC:
                raise RuntimeError("another mod changed the Equip command")
        else:
            raise RuntimeError(f"unexpected game code at {EQUIP:#x}")
        self.base = base
        self.tried = self._count()

    def _count(self) -> int:
        return struct.unpack("<I", self.conn.read_bytes(self.base + D_TRIED, 4))[0]

    def set(self, guns) -> bool:
        """guns: the item numbers that can't be equipped now. True if Jill tried one since the last call."""
        mask = sum(1 << g for g in guns)
        if mask != self.mask:
            self.conn.write_bytes(self.base + D_MASK, struct.pack("<I", mask))
            self.mask = mask
            log.info("Gun License: guns %s.", "can't be equipped" if mask else "can be equipped")
        n, before = self._count(), self.tried
        self.tried = n
        return n != before
