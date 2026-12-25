"""Every enemy plays its own sounds (2026-12-22, TessarionAM: "Once these are complete implement the
sound fixes"). Research: claude/research-2026-12-21-multiple-enemy-sounds.

The game keeps ONE enemy sound bank: sBhdSound ([0xD5971C]) +0x5C6F8 (the bank), +0x5C700 (its id),
+0x5C704 (1 = a zombie bank). Playing an enemy sound, 0x4E0E20 (thiscall on sBhdSound: sound index,
enemy, ?), uses that bank for every enemy; an enemy whose type [enemy+0x1460] isn't the bank's id
gets the wrong part of it (index +0x40) - so a randomised room had one kind's sounds right and
the rest wrong or silent.

What this does:
  * The archives of a room's enemies bring their sound banks along (the loader at 0x48CC55..0x48D0A9
    loads "se\\em\\emXX" with every "emXX"; stalker.HUNTER_SOUNDS does it for added Hunters). In a room
    with randomised enemies the client looks up which of those banks the game has (the game's own
    resource table, read only). A bank that isn't loaded is never asked for: the game would look
    for the loose file, show "Failed open file" and exit (2026-12-22 review).
  * The first time a bank is used, a small routine of ours takes a reference to it on the game thread
    (hold_code: exactly what the game's getResource does with a loaded resource, +1 at +0x48), so
    it stays in memory while the game runs - once per bank. The game's own sound slot is never
    changed for this. In later rooms the bank is used again after checking the game still has it at
    the same address.
  * 0x4E0E20 starts with a jump to our stub. For an enemy whose type has a bank in the table - and
    only while the game's current room is the room the table was made for - the stub puts that
    bank, id and flag in sBhdSound, runs the game's function, and puts the real ones back. Any
    other enemy runs the game's code untouched.
"""
import logging
import struct
from typing import Dict, Optional

from .enemy_rando import FLAGS_PTR, IMAGE_BASE, ROOM_OFF, STAGE_OFF, CRIMSON, CRIMSON_TYPE, rebase, room_index
from .stalker import find_resource, path_crc, se_bank

log = logging.getLogger("RE1HDClient")

FUNC = 0x004E0E20
FUNC_BYTES = bytes.fromhex("558bec83e4f0")        # push ebp / mov ebp,esp / and esp,0FFFFFFF0h
BACK = 0x004E0E26
SOUND_PTR = 0x00D5971C
BANK_OFF, ID_OFF, ZF_OFF = 0x5C6F8, 0x5C700, 0x5C704
BANK_TO_ID = 0x00C2F1B0                           # byte table, banks 0..0x21 (0x4E2EE9)
ENEMY_TYPE_OFF = 0x1460
BANK_DTI = 0x00D5A08C                             # the sound bank's class info (pushed at 0x4E2ED5)

MAGIC = b"RE1ESND2"
OLD_MAGICS = (b"RE1ESND1",)                       # (2026-12-22 14:00 build, never played)
D_ROOM, D_CODE, D_BANKS, D_IDS, D_ZF, D_HOLD = 0x10, 0x20, 0x200, 0x300, 0x400, 0x440
SIZE = 0x500
NO_ROOM = 0xFFFFFFFF
SETTLE = 1.0                                      # s in a room before its banks are loaded
CALL_TIMEOUT = 5.0

# ecx = the bank, (path key, class id): still that resource and usable? then take a reference; returns the
# bank, or 0. (0x7644AF: test byte [res+50h],50h / inc dword [res+48h])
HOLD_CODE = bytes.fromhex(
    "8b442404" "394158" "7519"                    # mov eax,[esp+4] / cmp [ecx+58h],eax / jne no
    "8b442408" "39415c" "7510"                    # mov eax,[esp+8] / cmp [ecx+5Ch],eax / jne no
    "f6415050" "750a"                              # test byte [ecx+50h],50h / jne no
    "f0ff4148" "89c8" "c20800" "90"                # lock inc dword [ecx+48h] / mov eax,ecx / ret 8
    "31c0" "c20800")                               # no: xor eax,eax / ret 8


def stub_code(base: int, conn_base: int) -> bytes:
    flags_ptr = FLAGS_PTR - IMAGE_BASE + conn_base
    back = BACK - IMAGE_BASE + conn_base
    c, fix, labels = bytearray(), {}, {}

    def emit(b):
        c.extend(b)

    def jcc(op, label):
        emit(b"\xe9\0\0\0\0" if op == 0xEB else bytes([0x0F, op + 0x10]) + b"\0\0\0\0")
        fix.setdefault(label, []).append(len(c) - 4)

    def call(label):
        emit(b"\xe8\0\0\0\0")
        fix.setdefault(label, []).append(len(c) - 4)

    # on entry: ecx = sBhdSound, [esp+4] = sound index, [esp+8] = enemy, [esp+0Ch] = third argument.
    # eax / edx are free here (the game's function sets them itself).
    emit(b"\x8b\x44\x24\x08")                 # mov eax,[esp+8]        enemy
    emit(b"\x85\xc0")                         # test eax,eax
    jcc(0x74, "plain")                        # jz plain
    emit(b"\x8b\x80" + struct.pack("<I", ENEMY_TYPE_OFF))   # mov eax,[eax+1460h]   its type
    emit(b"\x83\xf8\x3f")                     # cmp eax,3Fh
    jcc(0x77, "plain")                        # ja plain
    emit(b"\x83\x3c\x85" + struct.pack("<I", base + D_BANKS) + b"\x00")   # cmp dword [eax*4+banks],0
    jcc(0x74, "plain")                        # je plain
    emit(b"\x8b\x15" + struct.pack("<I", flags_ptr))        # mov edx,[flags]
    emit(b"\x85\xd2")                         # test edx,edx
    jcc(0x74, "plain")                        # jz plain
    emit(b"\x56")                             # push esi
    emit(b"\x8b\xb2" + struct.pack("<i", STAGE_OFF))        # mov esi,[edx-3E0h]   stage
    emit(b"\x4e")                             # dec esi
    emit(b"\x83\xfe\x04")                     # cmp esi,4
    jcc(0x77, "plain_esi")                    # ja plain_esi
    emit(b"\xc1\xe6\x05")                     # shl esi,5
    emit(b"\x03\xb2" + struct.pack("<i", ROOM_OFF))         # add esi,[edx-3DCh]   room index
    emit(b"\x3b\x35" + struct.pack("<I", base + D_ROOM))    # cmp esi,[room the table is for]
    emit(b"\x5e")                             # pop esi (flags kept)
    jcc(0x75, "plain")                        # jne plain
    # this enemy's own bank: swap it in around the game's function
    emit(b"\x51")                             # push ecx                       (sBhdSound)
    emit(b"\xff\xb1" + struct.pack("<I", BANK_OFF))         # push dword [ecx+bank]
    emit(b"\xff\xb1" + struct.pack("<I", ID_OFF))           # push dword [ecx+id]
    emit(b"\x0f\xb6\x91" + struct.pack("<I", ZF_OFF))       # movzx edx,byte [ecx+zf]
    emit(b"\x52")                             # push edx
    emit(b"\x8b\x14\x85" + struct.pack("<I", base + D_BANKS))   # mov edx,[eax*4+banks]
    emit(b"\x89\x91" + struct.pack("<I", BANK_OFF))         # mov [ecx+bank],edx
    emit(b"\x8b\x14\x85" + struct.pack("<I", base + D_IDS))     # mov edx,[eax*4+ids]
    emit(b"\x89\x91" + struct.pack("<I", ID_OFF))           # mov [ecx+id],edx
    emit(b"\x8a\x90" + struct.pack("<I", base + D_ZF))      # mov dl,[eax+zf]
    emit(b"\x88\x91" + struct.pack("<I", ZF_OFF))           # mov [ecx+zf],dl
    # stack: zf, id, bank, sBhdSound, return, index, enemy, third
    emit(b"\xff\x74\x24\x1c")                 # push dword [esp+1Ch]   third
    emit(b"\xff\x74\x24\x1c")                 # push dword [esp+1Ch]   enemy
    emit(b"\xff\x74\x24\x1c")                 # push dword [esp+1Ch]   index
    call("plain")                             # the game's function (it pops its 3 arguments)
    emit(b"\x5a")                             # pop edx                zf
    emit(b"\x8b\x4c\x24\x08")                 # mov ecx,[esp+8]        sBhdSound
    emit(b"\x88\x91" + struct.pack("<I", ZF_OFF))           # mov [ecx+zf],dl
    emit(b"\x5a")                             # pop edx                id
    emit(b"\x89\x91" + struct.pack("<I", ID_OFF))           # mov [ecx+id],edx
    emit(b"\x5a")                             # pop edx                bank
    emit(b"\x89\x91" + struct.pack("<I", BANK_OFF))         # mov [ecx+bank],edx
    emit(b"\x59")                             # pop ecx
    emit(b"\xc2\x0c\x00")                     # ret 0Ch
    labels["plain_esi"] = len(c)
    emit(b"\x5e")                             # pop esi
    labels["plain"] = len(c)
    emit(FUNC_BYTES)                          # the game's first instructions
    emit(b"\xe9" + struct.pack("<i", back - (base + D_CODE + len(c) + 5)))   # jmp 0x4E0E26
    for label, sites in fix.items():
        for s in sites:
            c[s:s + 4] = struct.pack("<i", labels[label] - (s + 4))
    assert len(c) <= D_BANKS - D_CODE, len(c)
    return bytes(c)


def bank_id_and_flag(bank: int, id_table: bytes):
    """What the game's loader writes at +0x5C700 / +0x5C704 for a bank (0x4E2EE9..0x4E2F0B)."""
    ident = id_table[bank] if bank < 0x22 else id_table[0]
    return ident, 1 if 0x10 <= bank <= 0x1F else 0


def bank_path(bank: int) -> bytes:
    return b"sound\\se\\em\\em%02x\\em%02x" % (bank, bank)


class EnemySounds:
    def __init__(self, conn):
        self.conn = conn
        self.base = 0
        self.id_table = b""
        self.room: Optional[int] = None          # the room the table is being made / was made for
        self.want: Dict[int, int] = {}           # type -> bank, for self.room
        self.held: Dict[int, int] = {}           # bank -> pointer we hold a reference to
        self.checked = False                     # self.want was checked against the game's resources
        self.loaded: Dict[int, int] = {}         # bank -> address, as looked up in this room
        self.pending = None                      # (bank, its address, started at)
        self.ready_room: Optional[int] = None

    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def install(self):
        here = rebase(self.conn, FUNC)
        cur = self.conn.read_bytes(here, len(FUNC_BYTES))
        if cur == FUNC_BYTES:
            base = self.conn.alloc_code(SIZE)
        elif cur[0] == 0xE9:
            base = (here + 5 + struct.unpack("<i", cur[1:5])[0]) - D_CODE
            magic = self.conn.read_bytes(base, len(MAGIC))
            if magic in OLD_MAGICS:
                base, cur = self.conn.alloc_code(SIZE), FUNC_BYTES        # a new block, the jump moved to it
            elif magic != MAGIC:
                raise RuntimeError("Another mod has hooked the enemy sounds; they stay as the game has them.")
        else:
            raise RuntimeError(f"Unexpected game code at {FUNC:#x}; enemy sounds stay as the game has them.")
        self.id_table = self.conn.read_bytes(rebase(self.conn, BANK_TO_ID), 0x22)
        self.conn.write_bytes(base + D_ROOM, struct.pack("<I", NO_ROOM))
        self.conn.write_bytes(base + D_BANKS, b"\0" * 0x100)
        self.conn.write_bytes(base + D_IDS, b"\0" * 0x100)
        self.conn.write_bytes(base + D_ZF, b"\0" * 0x40)
        self.conn.write_bytes(base + D_CODE, stub_code(base, self.conn.module_base))
        self.conn.write_bytes(base + D_HOLD, HOLD_CODE)
        self.conn.write_bytes(base, MAGIC)
        if cur == FUNC_BYTES:
            self.conn.write_code(here, b"\xe9" + struct.pack("<i", (base + D_CODE) - (here + 5)) + b"\x90")
        self.base = base
        log.info("Enemy sounds: every enemy plays its own sounds.")

    def _off(self):
        """The table stops being used (room left)."""
        self.conn.write_bytes(self.base + D_ROOM, struct.pack("<I", NO_ROOM))
        self.ready_room = None

    def tick(self, room: Optional[int], room_since: float, now: float, saver, types, busy: bool):
        """types: every enemy type in this room as it is now (randomised), or None to leave the room
        as the game has it."""
        if not self.base:
            return
        if room != self.room:
            self._off()
            self.room, self.want, self.checked = room, {}, False
            for t in set(types or ()):
                t = CRIMSON_TYPE if t == CRIMSON else t
                b = se_bank(t)
                if b != 255:
                    self.want[t] = b
        if self.pending is not None:
            self._finish(saver, now)
            return
        if not self.want or self.ready_room == room or room is None or room_index(room) is None:
            return
        if busy or now < room_since + SETTLE or saver is None:
            return
        if not self.checked:
            loaded = self.loaded = {}
            for b in set(self.want.values()):
                try:
                    loaded[b] = find_resource(self.conn, bank_path(b), BANK_DTI)
                except Exception:
                    return                                        # not readable yet: next tick
            self.want = {t: b for t, b in self.want.items() if loaded[b]}
            self.held = {b: p for b, p in self.held.items() if b not in loaded or loaded[b] == p}
            self.checked = True
        missing = [(t, b) for t, b in sorted(self.want.items()) if b not in self.held]
        if missing:
            if not saver.call_ready():
                return
            b = missing[0][1]
            try:
                self.loaded[b] = find_resource(self.conn, bank_path(b), BANK_DTI)
                if self.loaded[b]:
                    saver.request_call_at(self.base + D_HOLD, HOLD_CODE, self.loaded[b],
                                          (path_crc(bank_path(b)), self._u32(rebase(self.conn, BANK_DTI) + 0x1C)))
            except Exception as exc:
                log.debug("Enemy sounds: could not use bank %#x: %s", b, exc)
                self.loaded[b] = 0
            if self.loaded[b]:
                self.pending = (b, self.loaded[b], now)
            else:
                self.want = {t: x for t, x in self.want.items() if x != b}
            return
        if not self.want:
            return
        # all loaded: fill the table, then switch it on for this room
        for t, b in self.want.items():
            ident, zf = bank_id_and_flag(b, self.id_table)
            self.conn.write_bytes(self.base + D_BANKS + t * 4, struct.pack("<I", self.held[b]))
            self.conn.write_bytes(self.base + D_IDS + t * 4, struct.pack("<I", ident))
            self.conn.write_bytes(self.base + D_ZF + t, bytes([zf]))
        for t in range(64):
            if t not in self.want:
                self.conn.write_bytes(self.base + D_BANKS + t * 4, struct.pack("<I", 0))
        self.conn.write_bytes(self.base + D_ROOM, struct.pack("<I", room_index(room)))
        self.ready_room = room
        log.debug("Enemy sounds: room %#x has its own sounds for types %s.", room, sorted(self.want))

    def _finish(self, saver, now: float):
        bank, ptr, started = self.pending
        if not saver.call_done():
            if now - started >= CALL_TIMEOUT:
                self.pending, self.want = None, {}
                log.debug("Enemy sounds: bank %#x: the game thread didn't answer.", bank)
            return
        self.pending = None
        if saver.call_result() == ptr:
            self.held[bank] = ptr
        else:                                          # gone meanwhile: this room plays without it
            self.want = {t: b for t, b in self.want.items() if b != bank}
