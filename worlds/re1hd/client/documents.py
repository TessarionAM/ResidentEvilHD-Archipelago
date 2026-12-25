"""Maps and files are items (2026-12-22, TessarionAM: "when you get a map or file it doesnt get picked up
and only sends the check. Then add the maps and files into the pool").

How the game does it (disassembly, 2026-12-22):
  * One flag per map / file (type 3, numbers 464.. and 480..: data.DOCUMENTS) means both "gone from the
    room" and "Jill owns it". It stays our check.
  * Picking one up opens the status screen at 0x544DA0 (mode 7 = read a file, mode 9 = look at a
    map); the screen's code sets the flag and hides the object (0x551B70). That function has a "can't
    open now" way out (0x544F93) its callers all live with.
  * The File menu asks for each file's flag (0x557B26, 0x557B8C, 0x55756A), the reader picks
    a picture by flag (0x54A51D.. 0x5569A8..), and text can depend on flags (0x4D7E8F, the
    <FC 0x05 n> tag: Trevor's Diary shows the parts you have).
  * The map screen shows a room when it was visited (flags +0x33C) or "mapped" (flags +0x37C). Looking at a
    map for the first time (0x555A50) sets the mapped bits of its area - that is all a map does.

What this does:
  * 0x544DA0 gets a jump to our code: for a map / file that is a check in this seed, the flag is set
    and the object hidden just like 0x551B70 does, and no screen opens. Everything else is untouched.
  * The "does Jill own it" tests go through OWNED: for this seed's files the answer is "received".
  * A received map sets its area's mapped bits (map_bits), the same ones the game would set.
What Jill owns comes from the items the server sent, so nothing can be lost with a save.
"""
import logging
import struct
from typing import Dict, Iterable, List, Set

from ..data import DOCUMENTS
from .enemy_rando import FLAGS_PTR, IMAGE_BASE, rebase

log = logging.getLogger("RE1HDClient")

OPEN = 0x00544DED                       # in 0x544DA0, after its "can't open now" checks
OPEN_BYTES = bytes.fromhex("8a44241c" "8b4c2414")        # mov al,[esp+1Ch] / mov ecx,[esp+14h]
OPEN_BACK, OPEN_NOT = 0x00544DF5, 0x00544F93
TEST, SET = 0x004916A0, 0x004919A0                       # thiscall (type, number), ret 8
RECORD = 0x004F2FD0                                      # room record by number, ret 4
OBJECT_A, OBJECT_B = 0x004F2130, 0x004F2150              # object by id, ret 4
INVENTORY, PLAYERS = 0x00CF2F28, 0x00CF2E84
PLAYER, STAND_UP = 0x004EC600, 0x006A53C0                # as the screen's closing calls them, 0x549C49 / 0x549C54
FLAG_TABLE = 0x1F8
# Every place must get the same answer: two files have two pictures (Family Picture & Notes, Researcher's Will), and with
# the loader asked differently from the reader the game closed itself, "Failed open file file03_04a_ID.tex"
# (TessarionAM 2026-12-23 19:17).
TEST_SITES = (0x557B26, 0x557B8C, 0x55756A, 0x55738B,    # the File menu's list
              0x5563ED, 0x556410, 0x556437,              # which picture to draw (0x556360)
              0x54A51D, 0x54A540, 0x54A567, 0x5569A8, 0x5569D6, 0x556A0F)    # which picture
# Text that depends on a flag, <FC 0x05 n a b>. In the menus that is Trevor's Diary and the like: what Jill owns.
# In a room it is what has been TAKEN there: Room 003's bookcase asks "Take it?" by it (its text 8), and only that
# gives the note and lets the Red Book in (TessarionAM 2026-12-23: stuck, he had already received that file).
TEXT_SITE = 0x4D7E8F
SCREENS, SCREEN, SCREEN_MODE = 0x00CF30D8, 0x40, 0x60A0  # [[SCREENS]+SCREEN]+SCREEN_MODE: 0 = no status screen
# files the game itself doesn't take away after reading (0x556662: numbers 2 and 23)
KEEP_OBJECT = (202, 223)

VISITED, MAPPED, ROOM_BYTES = 0x33C, 0x37C, 20           # one bit per map room (154)
# which maps show a map room: the game's table, 0x60 per room, a bit per map at +0x40
MAP_TABLE, MAP_TABLE_STEP, MAP_TABLE_ROOMS = 0x00CC8E00, 0x60, 0x9A
# Rooms drawn twice: once the later version was visited, the earlier ones stay off (0x555AAD..0x555F7C).
REPLACED = {0: ((30, (15,)), (33, (23,)), (34, (3, 4)), (35, (9, 19)), (36, (29, 17))),
            4: ((72 + 14, (72 + 2,)), (72 + 30, (72 + 5,)), (72 + 31, (72 + 20,))), 7: ((104 + 24, (104 + 6,)),)}
FIRST_MAP = 464

MAGIC, OLD_MAGIC = b"RE1EDOC2", (b"RE1EDOC1",)
D_MANAGED, D_OWNED, D_TEST, D_OPEN, D_TEXT = 0x10, 0x50, 0x90, 0x100, 0x300
SIZE = 0x340
NUMBERS = 512


def _code(at: int, build) -> bytes:
    """Tiny assembler: build(emit, jump, label, call) with 32-bit jumps."""
    c, fix, labels = bytearray(), [], {}

    def emit(b):
        c.extend(bytes.fromhex(b) if isinstance(b, str) else b)

    def jump(op, target):                    # op: "jmp" or the 0F 8x byte
        emit(b"\xe9" if op == "jmp" else bytes([0x0F, op]))
        fix.append((len(c), target))
        emit(b"\0\0\0\0")

    def call(target):
        emit(b"\xe8")
        fix.append((len(c), target))
        emit(b"\0\0\0\0")

    build(emit, jump, lambda name: labels.__setitem__(name, len(c)), call)
    for pos, target in fix:
        dest = at + labels[target] if isinstance(target, str) else target
        c[pos:pos + 4] = struct.pack("<i", dest - (at + pos + 4))
    return bytes(c)


JE, JNE, JAE, JNC = 0x84, 0x85, 0x83, 0x83


def test_code(base: int, mod: int) -> bytes:
    """In place of the game's flag test: (type, number), ecx = flag table."""
    def build(emit, jump, label, call):
        emit("837c240403"); jump(JNE, "game")                       # cmp [esp+4],3
        emit("8b442408")                                            # mov eax,[esp+8]
        emit(b"\x3d" + struct.pack("<I", NUMBERS)); jump(JAE, "game")
        emit(b"\x0f\xa3\x05" + struct.pack("<I", base + D_MANAGED)); jump(JNC, "game")   # bt [managed],eax
        emit(b"\x0f\xa3\x05" + struct.pack("<I", base + D_OWNED))   # bt [owned],eax
        emit("0f92c0" "c20800")                                     # setc al / ret 8
        label("game")
        jump("jmp", TEST - IMAGE_BASE + mod)
    code = _code(base + D_TEST, build)
    assert len(code) <= D_OPEN - D_TEST, len(code)
    return code


def text_code(base: int, mod: int) -> bytes:
    """TEXT_SITE: in the status screen "does Jill own it", in a room the game's own flag."""
    def build(emit, jump, label, call):
        emit(b"\xa1" + struct.pack("<I", SCREENS - IMAGE_BASE + mod))   # mov eax,[SCREENS]
        emit("85c0"); jump(JE, "game")
        emit(b"\x8b\x40" + bytes([SCREEN]))                            # mov eax,[eax+40h]
        emit("85c0"); jump(JE, "game")
        emit(b"\x83\xb8" + struct.pack("<I", SCREEN_MODE) + b"\0"); jump(JNE, base + D_TEST)   # cmp [eax+60A0h],0
        label("game")
        jump("jmp", TEST - IMAGE_BASE + mod)
    code = _code(base + D_TEXT, build)
    assert len(code) <= SIZE - D_TEXT, len(code)
    return code


def open_code(base: int, mod: int) -> bytes:
    """At 0x544DED: ebx = the status screen, [esp+0Ch] = mode, [esp+14h] = room record number (-1: a
    scripted pickup, its data is in the screen), byte [esp+1Ch] = a dropped item."""
    def g(a):
        return a - IMAGE_BASE + mod

    flags = struct.pack("<I", g(FLAGS_PTR))

    def build(emit, jump, label, call):
        emit("837c240c07"); jump(JE, "ours")                        # mode 7: a file
        emit("837c240c09"); jump(JNE, "plain")                      # mode 9: a map
        label("ours")
        emit("807c241c00"); jump(JNE, "plain")
        emit("56" "57")                                             # push esi / push edi
        emit("8b44241c" "83f8ff"); jump(JE, "scripted")             # mov eax,[esp+1Ch] (record) / cmp -1
        emit("50" "8b0d"); emit(flags); call(g(RECORD))             # push eax / mov ecx,[flags]
        emit("85c0"); jump(JE, "no")
        emit("89c7")                                                # mov edi,eax
        emit("f6473120"); jump(JNE, "no")                           # another flag table: not ours
        emit("0fb77732")                                            # movzx esi,word [edi+32h]  flag number
        call("managed"); jump(JNC, "no")
        call("set")
        emit("0fb74736")                                            # movzx eax,word [edi+36h]  item number
        for n in KEEP_OBJECT:
            emit(b"\x3d" + struct.pack("<I", n)); jump(JE, "done")
        emit("c6470c00")                                            # mov byte [edi+0Ch],0
        emit("8b473c" "85c0"); jump(JE, "done")                     # mov eax,[edi+3Ch]  its object
        emit("50" "8b0d"); emit(flags); call(g(OBJECT_A))
        jump("jmp", "hide")
        label("scripted")
        emit("8bb350620000")                                        # mov esi,[ebx+6250h]
        call("managed"); jump(JNC, "no")
        call("set")
        emit("8b835c620000")                                        # mov eax,[ebx+625Ch]
        emit("85c0"); jump(JNE, "kind1")
        emit("ffb358620000" "8b0d"); emit(flags); call(g(OBJECT_B))
        jump("jmp", "hide")
        label("kind1")
        emit("83f801"); jump(JNE, "done")
        emit("ffb358620000" "8b0d"); emit(flags); call(g(OBJECT_A))
        label("hide")
        emit("85c0"); jump(JE, "done")
        emit("8b10" "89c1" "ff523c")                                # mov edx,[eax] / mov ecx,eax / call [edx+3Ch]
        label("done")
        # For something lying on furniture Jill reaches out first (action 8, inventory +0x2C bit 0x2000) and only
        # the screen's closing (0x549C29) lets her stand up again. No screen opens here, so do the same
        # (TessarionAM 2026-12-22 20:43: stuck at the note in the East Wing Storeroom).
        emit(b"\xa1" + struct.pack("<I", g(INVENTORY)))              # mov eax,[inventory]
        emit("8b402c" "f6c480"); jump(JNE, "end")                   # mov eax,[eax+2Ch] / test ah,80h
        emit("f6c420"); jump(JE, "end")                             # test ah,20h
        emit(b"\x8b\x0d" + struct.pack("<I", g(PLAYERS))); call(g(PLAYER))
        emit("85c0"); jump(JE, "end")
        emit("89c1"); call(g(STAND_UP))                             # mov ecx,eax
        label("end")
        emit("5f" "5e"); jump("jmp", g(OPEN_NOT))
        label("no")
        emit("5f" "5e")
        label("plain")
        emit(OPEN_BYTES); jump("jmp", g(OPEN_BACK))
        label("managed")                                            # esi = number -> carry if ours
        emit(b"\x81\xfe" + struct.pack("<I", NUMBERS)); jump(JAE, "not_ours")
        emit(b"\x0f\xa3\x35" + struct.pack("<I", base + D_MANAGED)); emit("c3")
        label("not_ours")
        emit("f8" "c3")                                             # clc / ret
        label("set")
        emit("56" "6a03" "8b0d"); emit(flags)                       # push esi / push 3 / mov ecx,[flags]
        emit(b"\x81\xc1" + struct.pack("<I", FLAG_TABLE)); call(g(SET)); emit("c3")
    code = _code(base + D_OPEN, build)
    assert len(code) <= D_TEXT - D_OPEN, len(code)
    return code


def _bits(numbers: Iterable[int]) -> bytes:
    v = 0
    for n in numbers:
        v |= 1 << n
    return v.to_bytes(NUMBERS // 8, "little")


def map_bits(rooms: Dict[int, int], maps: Iterable[int], visited: int) -> int:
    """The mapped bits these maps (0 = Mansion 1F, ...) give, as the game's own 0x555A50 would set them."""
    out = 0
    for m in maps:
        bits = rooms.get(m, 0)
        for later, earlier in REPLACED.get(m, ()):
            if visited >> later & 1:
                for r in earlier:
                    bits &= ~(1 << r)
        out |= bits
    return out


class Documents:
    def __init__(self, conn):
        self.conn, self.base = conn, 0
        self.rooms: Dict[int, int] = {}
        self._last = None

    def _call_to(self, site: int, target: int) -> bytes:
        return b"\xe8" + struct.pack("<i", target - (site + 5))

    def install(self):
        """All or nothing: every place is checked before the first one is changed."""
        conn, mod = self.conn, self.conn.module_base
        here, old = rebase(conn, OPEN), 0
        cur = conn.read_bytes(here, len(OPEN_BYTES))
        game_test = rebase(conn, TEST)
        if cur == OPEN_BYTES:
            base = conn.alloc_code(SIZE)
        elif cur[0] == 0xE9:
            base = old = here + 5 + struct.unpack("<i", cur[1:5])[0] - D_OPEN
            magic = conn.read_bytes(base, len(MAGIC))
            if magic != MAGIC and magic not in OLD_MAGIC:
                raise RuntimeError("another mod changed the map / file pickups")
            code = open_code(base, mod)
            if magic != MAGIC or conn.read_bytes(base + D_OPEN, len(code)) != code:    # an older client's: ours goes beside it
                cur, base = OPEN_BYTES, conn.alloc_code(SIZE)
        else:
            raise RuntimeError(f"unexpected game code at {OPEN:#x}")
        sites = [rebase(conn, s) for s in TEST_SITES]
        for site in sites:
            if conn.read_bytes(site, 5) not in (self._call_to(site, game_test), self._call_to(site, base + D_TEST),
                                                self._call_to(site, old + D_TEST)):
                raise RuntimeError(f"unexpected game code at {site - mod + IMAGE_BASE:#x}")
        text = rebase(conn, TEXT_SITE)
        if conn.read_bytes(text, 5) not in [self._call_to(text, t) for t in (
                game_test, base + D_TEXT, old + D_TEXT, old + D_TEST)]:
            raise RuntimeError(f"unexpected game code at {TEXT_SITE:#x}")
        table = conn.read_bytes(rebase(conn, MAP_TABLE), MAP_TABLE_STEP * MAP_TABLE_ROOMS)
        self.rooms = {}
        for r in range(MAP_TABLE_ROOMS):
            shown = struct.unpack_from("<I", table, r * MAP_TABLE_STEP + 0x40)[0]
            for m in range(10):
                if shown >> m & 1:
                    self.rooms[m] = self.rooms.get(m, 0) | 1 << r
        if cur == OPEN_BYTES:
            conn.write_bytes(base + D_MANAGED, b"\0" * 0x80)          # nothing ours until update()
            conn.write_bytes(base + D_TEST, test_code(base, mod))
            conn.write_bytes(base + D_OPEN, open_code(base, mod))
            conn.write_bytes(base + D_TEXT, text_code(base, mod))
            conn.write_bytes(base, MAGIC)
        for site in sites:
            conn.write_code(site, self._call_to(site, base + D_TEST))
        conn.write_code(text, self._call_to(text, base + D_TEXT))
        if cur == OPEN_BYTES:
            conn.write_code(here, b"\xe9" + struct.pack("<i", base + D_OPEN - (here + 5)) + b"\x90" * 3)
        self.base = base
        log.info("Maps and files: picked up as checks, owned when received.")

    def update(self, flags: int, in_seed: Set[str], received: List[str]):
        """in_seed: this seed's maps and files (item names); received: the ones the server sent."""
        managed = {DOCUMENTS[n] for n in in_seed}
        owned = {DOCUMENTS[n] for n in received} & managed
        state = (frozenset(managed), frozenset(owned))
        if state != self._last:
            # owned first: a file must never show as Jill's for a moment, or the other way round
            self.conn.write_bytes(self.base + D_OWNED, _bits(owned))
            self.conn.write_bytes(self.base + D_MANAGED, _bits(managed))
            self._last = state
        maps = [n - FIRST_MAP for n in owned if n < FIRST_MAP + 10]
        if not maps:
            return
        visited = int.from_bytes(self.conn.read_bytes(flags + VISITED, ROOM_BYTES), "little")
        have = self.conn.read_bytes(flags + MAPPED, ROOM_BYTES)
        want = (int.from_bytes(have, "little") | map_bits(self.rooms, maps, visited)).to_bytes(ROOM_BYTES, "little")
        for i in range(ROOM_BYTES):                  # only the bytes that change
            if want[i] != have[i]:
                self.conn.write_bytes(flags + MAPPED + i, want[i:i + 1])
