"""Boss souls (option boss_souls, TessarionAM 2026-12-22; all seven since 2026-12-24): a boss isn't there until its
soul is received. This is about the seven bosses in their own rooms, never about the copies the enemy randomiser or
the stalker make.

Left out when it is made. Every enemy is made by one function, 0x4E5BA0 (type, ... ret 14h), and each of its three
callers copes with 0 = "none" (0x47F110, 0x47F2CE, 0x47F442):
  * Yawn (type 26) in the Library. Not in the Attic: that scene (uEventR210, 0x621DD7) takes control from Jill and
    waits for him, so without him she'd be stuck.
  * the Black Tiger (type 25) in the Spider Room. The room's scene never looks at it (0x637BC0).
  * Neptune (the mother, type 28) in the Aqua Ring Water Tank. The scene of her attack (event 0x6A, 0x657430) would
    wait for her for ever, so it ends at once, the way it does by itself once it has been seen (0x657BF4). That leaves
    "seen" (type 1 flag 0xC0) off, and without it the crate can't fall in either (0x659396): the fight stays whole.
    The stub notes whether it left her out, so a soul that comes while Jill is in there changes nothing until she's back.

The scene that brings it waits:
  * the Crypt Crimson Head: looking at the coffin once the four masks are in (event 0x72, 0x604DB0) shuts the gate and
    makes him. It ends before its first step, so the coffin stays shut and the gate open.
  * Plant 42: the room's own set-up (0x4C3630) makes the plant and shuts the door behind Jill. Without the soul only its
    first part runs (0x4C3550, what every visit does): an empty room, the door open, the first visit still to come.

Lisa Trevor (Jessica's Tomb) and the Tyrant (Main Laboratory): their scenes start as Jill walks in, so the door to
the room stays shut (data.ABILITY_LOCKS, game_bridge._ability_lock).
"""
import logging
import struct

from .documents import JE, JNE, _code
from .enemy_rando import FLAGS_PTR, IMAGE_BASE, TARGET_ROOM_OFF, TARGET_STAGE_OFF, rebase

log = logging.getLogger("RE1HDClient")

FACTORY, FACTORY_BYTES, BACK = 0x004E5BA0, bytes.fromhex("538b5c2408"), 0x004E5BA5
YAWN, BLACK_TIGER, NEPTUNE = 26, 25, 28
LIBRARY, SPIDER_ROOM, WATER_TANK = 0x216, 0x30C, 0x412
COFFIN, COFFIN_BYTES = 0x00604DB0, bytes.fromhex("5153578bf9")            # push ecx/ebx/edi, mov edi,ecx
ATTACK, ATTACK_BYTES = 0x00657430, bytes.fromhex("558bec83e4f0")          # push ebp, mov ebp,esp, and esp,-16
PLANT, PLANT_ALWAYS = 0x004C3630, 0x004C3550
PLANT_BYTES = b"\xe8" + struct.pack("<i", PLANT_ALWAYS - (PLANT + 5))     # call 4C3550h
STEP = 0x158                                                              # an event's step counter
ENDS = 0x3C                                                               # vtable: the event is over
# -> byte in D_BLOCK (1 = the soul is missing)
SOULS = {"Yawn's Soul": 0, "Black Tiger's Soul": 1, "Crypt Crimson Head's Soul": 2, "Plant 42's Soul": 3,
         "Neptune's Soul": 4}
D_GONE = 0x18                                                             # 1 = Neptune was left out of the tank
D_COFFIN = 0x1C                                                           # counts looks at the shut coffin
# the Library's entrance scene has played (type 1 flag 0xB3): it stays unplayed while Yawn isn't there
YAWN_SCENE, YAWN_KILL = (0x232, 3), (0x2A5, 0)
MAGIC, D_BLOCK, D_CODE, SIZE = b"RE1SOUL2", 0x10, 0x20, 0x200


def stubs(base: int, mod: int) -> tuple:
    """(the code, {site: address in it}). mod = where bhd.exe is loaded."""
    at = {}

    def abs32(a):
        return struct.pack("<I", a)

    def missing(emit, name):                                              # cmp byte [missing],0
        emit(b"\x80\x3d" + abs32(base + D_BLOCK + SOULS[name]) + b"\0")

    def factory(emit, jump, label, call):
        emit("8b442404")                                                  # mov eax,[esp+4]
        for t, name in ((YAWN, "yawn"), (BLACK_TIGER, "tiger"), (NEPTUNE, "neptune")):
            emit(b"\x83\xf8" + bytes([t])); jump(JE, name)
        label("go")
        emit(FACTORY_BYTES); jump("jmp", BACK - IMAGE_BASE + mod)
        for name, soul, room in (("yawn", "Yawn's Soul", LIBRARY), ("tiger", "Black Tiger's Soul", SPIDER_ROOM),
                                 ("neptune", "Neptune's Soul", WATER_TANK)):
            label(name)
            emit(b"\xa1" + abs32(FLAGS_PTR - IMAGE_BASE + mod))           # mov eax,[flags]
            emit("85c0"); jump(JE, "go")
            emit(b"\x83\xb8" + struct.pack("<i", TARGET_STAGE_OFF) + bytes([room >> 8])); jump(JNE, "go")
            emit(b"\x83\xb8" + struct.pack("<i", TARGET_ROOM_OFF) + bytes([room & 0xFF])); jump(JNE, "go")
            if name == "neptune":
                emit(b"\xa0" + abs32(base + D_BLOCK + SOULS[soul]))       # mov al,[missing] / mov [gone],al
                emit(b"\xa2" + abs32(base + D_GONE))
            missing(emit, soul); jump(JE, "go")
            emit("31c0" "c21400")                                         # xor eax,eax / ret 14h

    def event(flag, count, original, back):
        def build(emit, jump, label, call):
            emit(b"\x80\x3d" + abs32(flag) + b"\0"); jump(JE, "go")
            emit(b"\x83\xb9" + struct.pack("<i", STEP) + b"\0"); jump(JNE, "go")     # cmp dword [ecx+158h],0
            if count:
                emit(b"\xff\x05" + abs32(count))                          # inc dword [count]
            emit("8b01" "ff60" + f"{ENDS:02x}")                           # mov eax,[ecx] / jmp [eax+3Ch]
            label("go")
            emit(original); jump("jmp", back - IMAGE_BASE + mod)
        return build

    def plant(emit, jump, label, call):
        missing(emit, "Plant 42's Soul"); jump(JE, "go")
        jump("jmp", PLANT_ALWAYS - IMAGE_BASE + mod)
        label("go")
        call(PLANT_ALWAYS - IMAGE_BASE + mod); jump("jmp", PLANT + len(PLANT_BYTES) - IMAGE_BASE + mod)

    out = b""
    for site, build in ((FACTORY, factory),
                        (COFFIN, event(base + D_BLOCK + SOULS["Crypt Crimson Head's Soul"], base + D_COFFIN,
                                       COFFIN_BYTES, COFFIN + len(COFFIN_BYTES))),
                        (ATTACK, event(base + D_GONE, 0, ATTACK_BYTES, ATTACK + len(ATTACK_BYTES))),
                        (PLANT, plant)):
        at[site] = D_CODE + len(out)
        out += _code(base + D_CODE + len(out), build)
    assert len(out) <= SIZE - D_CODE
    return out, at


SITES = {FACTORY: FACTORY_BYTES, COFFIN: COFFIN_BYTES, ATTACK: ATTACK_BYTES, PLANT: PLANT_BYTES}


class Souls:
    def __init__(self, conn):
        self.conn, self.base, self._last, self._looks = conn, 0, None, None

    def install(self):
        read, mod = self.conn.read_bytes, self.conn.module_base
        now = {site: read(rebase(self.conn, site), len(b)) for site, b in SITES.items()}
        if all(now[s] == b for s, b in SITES.items()):
            base = self.conn.alloc_code(SIZE)
            code, at = stubs(base, mod)
            self.conn.write_bytes(base + D_BLOCK, b"\0" * (D_CODE - D_BLOCK))
            self.conn.write_bytes(base + D_CODE, code)
            self.conn.write_bytes(base, MAGIC)
            for site, original in SITES.items():
                here = rebase(self.conn, site)
                self.conn.write_code(here, b"\xe9" + struct.pack("<i", base + at[site] - (here + 5))
                                     + b"\x90" * (len(original) - 5))
        elif now[FACTORY][0] == 0xE9:                                     # ours, from before the client restarted
            here = rebase(self.conn, FACTORY)
            base = here + 5 + struct.unpack("<i", now[FACTORY][1:5])[0] - D_CODE
            if read(base, len(MAGIC)) != MAGIC:
                raise RuntimeError("another mod (or an older client) changed how enemies are made - restart the game")
        else:
            raise RuntimeError("unexpected game code where the bosses are made")
        self.base = base

    def update(self, missing, flags: int = 0, room=None) -> bool:
        """True when Jill has just looked at the coffin of a Crypt Crimson Head whose soul is missing."""
        block = bytes(int(name in missing) for name in SOULS)
        if block != self._last:
            self.conn.write_bytes(self.base + D_BLOCK, block)
            self._last = block
            log.info("Boss souls: missing %s.", sorted(missing) or "none")
        if block[0] and flags and room is not None and room != LIBRARY:
            at, bit = flags + YAWN_SCENE[0], 1 << YAWN_SCENE[1]
            cur = self.conn.read_bytes(at, 1)[0]
            dead = self.conn.read_bytes(flags + YAWN_KILL[0], 1)[0] >> YAWN_KILL[1] & 1
            if cur & bit and not dead:
                self.conn.write_bytes(at, bytes([cur & ~bit]))
        looks = self.conn.read_bytes(self.base + D_COFFIN, 4)
        was, self._looks = self._looks, looks
        return was is not None and was != looks
