"""Enemy research watch (2026-12-17, READ-ONLY - writes nothing to the game).

Purpose: confirm live what the static research found in bhd.exe (Sept 2026 build), before
anything is built on it (stalker, enemy swaps). See project doc
claude/research-2026-12-17-enemy-system.md.

What the game code shows (MT Framework class names are still in bhd.exe):
  * sEnemyManager: one object, 0xC270 bytes; bhd.exe 0x00CF2DF4 holds the pointer to it
    (written by its constructor at 0x4E933F). That address sits 0x1D4 before the flags pointer.
  * Every enemy is a uEm.. object (uEmBase <- uCharacterBase, the same base class as Jill),
    NPCs are uNpc00..07. Jill's health is int32 +0x13BC / max +0x13C0 in uCharacterBase, so
    the enemies' HP is probably at the same offsets - this watch checks that.
  * Any MT object's class can be read from memory: [object] = vtable, [vtable+0x10] = its
    getDTI function, which is "mov eax, <DTI>; ret", and [DTI+4] points to the class name.

What this watch does (only while /enemywatch is on):
  * A moment after each room loads, it scans the enemy manager for pointers to uEm/uNpc objects
    and logs each one: class, the manager offset that holds it, HP at +0x13BC/+0x13C0 and the
    three floats at +0x40 (Jill's position is at +0x40 of her object).
  * While in the room it logs HP changes and enemies that appear or disappear.
  * It also logs where the manager keeps the room's enemy list (rEnemySet, the room's
    room\\ems\\rXXX file), if it finds it.
"""
import logging
import re
import struct
import time
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("RE1HDClient")

ENEMY_MANAGER_BEFORE_FLAGS = 0x00CF2FC8 - 0x00CF2DF4    # Sept 2026 build (bhd.exe static addresses)
ENEMY_MANAGER_SIZE = 0xC270
HP_OFFSET, MAX_HP_OFFSET, POS_OFFSET = 0x13BC, 0x13C0, 0x40
SETTLE = 2.0                 # seconds after a room change before the scan
TICK = 1.0                   # HP checks while in the room
_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_:]{1,60}")

# Enemy set id (room\ems\rXXX mIdTbl) -> class, from the game's create switch at 0x4E5BA0
# (id = case + 2). Names in brackets are from where the ids appear (room files), not yet
# confirmed in game - this watch is how we confirm them.
ID_CLASS = {
    9: "uEm00 [Cerberus]", 10: "uEm01 [Crow]", 11: "uEm02", 12: "uEm03", 14: "uEm05",
    15: "uEm06 [Hunter?]", 16: "uEm07 [Chimera?]", 17: "uEm08 [Plant 42]", 18: "uEm09",
    19: "uEm0a [Lisa Trevor]", 20: "uEm10 zombie", 21: "uEm11 zombie", 22: "uEm12 zombie",
    23: "uEm13 zombie", 24: "uEm20 [spider]", 25: "uEm21 [Black Tiger; uEm21web = its webs, sets 1-6]", 26: "uEm30 [Yawn?]",
    27: "uEm40 [Neptune]", 28: "uEm41 [Neptune]", 31: "uEm14 zombie", 32: "uEm15 zombie",
    33: "uEm16 zombie [Forest?]", 34: "uEm17 zombie", 49: "uEm0b [Tyrant?]",
}


class EnemyWatch:
    def __init__(self, conn, flags_ptr_address: int):
        self.conn = conn
        self.mgr_ptr = flags_ptr_address - ENEMY_MANAGER_BEFORE_FLAGS
        self.names: Dict[int, Optional[str]] = {}      # vtable -> class name
        self.room: Optional[int] = None
        self.room_since = 0.0
        self.scanned = False
        self.next_tick = 0.0
        self.known: Dict[int, Tuple[str, int, int]] = {}  # object -> (class, hp, max hp)

    def rebind(self, conn, flags_ptr_address: int):
        """The client reconnects after a game restart: follow the new connection."""
        if conn is not self.conn:
            self.conn, self.names = conn, {}
        self.mgr_ptr = flags_ptr_address - ENEMY_MANAGER_BEFORE_FLAGS

    # --- reading -------------------------------------------------------------------------
    def _u32(self, addr: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(addr, 4))[0]

    def class_of(self, obj: int) -> Optional[str]:
        """Class name of an MT object, or None (never raises)."""
        try:
            vt = self._u32(obj)
        except Exception:
            return None
        if vt in self.names:
            return self.names[vt]
        name = None
        try:
            base = self.conn.module_base
            if base <= vt < base + 0x1000000:
                fn = self._u32(vt + 0x10)
                code = self.conn.read_bytes(fn, 6)
                if code[0] == 0xB8 and code[5] == 0xC3:
                    dti = struct.unpack("<I", code[1:5])[0]
                    raw = self.conn.read_bytes(self._u32(dti + 4), 64).split(b"\0")[0]
                    if _NAME.fullmatch(raw):
                        name = raw.decode()
        except Exception:
            name = None
        self.names[vt] = name
        return name

    def manager(self) -> int:
        try:
            return self._u32(self.mgr_ptr)
        except Exception:
            return 0

    def scan(self) -> Tuple[List[Tuple[int, int, str]], List[Tuple[int, int, str]]]:
        """One pass over the enemy manager: (characters, other MT objects of interest).
        Each entry is (manager offset, object address, class)."""
        mgr = self.manager()
        if not mgr:
            return [], []
        block = self.conn.read_bytes(mgr, ENEMY_MANAGER_SIZE)
        chars, other, seen = [], [], set()
        for off in range(0, len(block) - 3, 4):
            p = struct.unpack_from("<I", block, off)[0]
            if p < 0x10000 or p & 3 or p in seen or mgr <= p < mgr + ENEMY_MANAGER_SIZE:
                continue
            seen.add(p)
            name = self.class_of(p)
            if not name:
                continue
            if name.startswith(("uEm", "uNpc")):
                chars.append((off, p, name))
            elif name.startswith(("rEnemySet", "sEnemy", "cEnemy")):
                other.append((off, p, name))
        return chars, other

    def _hp(self, obj: int) -> Tuple[int, int, Tuple[float, float, float]]:
        hp, mx = struct.unpack("<ii", self.conn.read_bytes(obj + HP_OFFSET, 8))
        pos = struct.unpack("<3f", self.conn.read_bytes(obj + POS_OFFSET, 12))
        return hp, mx, pos

    # --- reporting -----------------------------------------------------------------------
    def report(self, room: Optional[int], why: str) -> str:
        chars, other = self.scan()
        lines = [f"Enemy watch ({why}, room {room or 0:#x}): manager {self.manager():#x}, "
                 f"{len(chars)} characters."]
        self.known = {}
        for off, obj, name in chars:
            try:
                hp, mx, (x, y, z) = self._hp(obj)
                self.known[obj] = (name, hp, mx)
                lines.append(f"  +{off:#x} -> {obj:#x} {name}: HP {hp}/{mx} at ({x:.0f}, {y:.0f}, {z:.0f})")
            except Exception:
                lines.append(f"  +{off:#x} -> {obj:#x} {name}: (unreadable)")
        for off, obj, name in other:
            try:
                head = self.conn.read_bytes(obj, 0xB8).hex()
            except Exception:
                head = "?"
            lines.append(f"  +{off:#x} -> {obj:#x} {name}: {head}")
        return "\n".join(lines)

    def tick(self, room: Optional[int]):
        now = time.time()
        if room != self.room:
            self.room, self.room_since, self.scanned, self.known = room, now, False, {}
            return
        if not self.scanned and now >= self.room_since + SETTLE:
            self.scanned = True
            log.info(self.report(room, "room loaded"))
            self.next_tick = now + TICK
            return
        if not self.scanned or now < self.next_tick:
            return
        self.next_tick = now + TICK
        chars, _ = self.scan()
        current = {obj: name for _off, obj, name in chars}
        changes = []
        for obj, name in current.items():
            try:
                hp, mx, _pos = self._hp(obj)
            except Exception:
                continue
            old = self.known.get(obj)
            if old is None:
                changes.append(f"new {name} {obj:#x} HP {hp}/{mx}")
            elif (old[1], old[2]) != (hp, mx) or old[0] != name:
                changes.append(f"{old[0]}->{name} {obj:#x} HP {old[1]}->{hp} (max {mx})"
                               if old[0] != name else f"{name} {obj:#x} HP {old[1]}->{hp} (max {mx})")
            self.known[obj] = (name, hp, mx)
        for obj in [o for o in self.known if o not in current]:
            changes.append(f"gone {self.known.pop(obj)[0]} {obj:#x}")
        if changes:
            log.info("Enemy watch (room %#x): %s", room or 0, "; ".join(changes))
