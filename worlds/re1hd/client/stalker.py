"""Stalker - TEST BUILD (TessarionAM, 2026-12-17). Dev commands only; not a YAML option yet.

What TessarionAM asked for (14:27 / 14:45 / 15:10):
  * a stalker enemy (Lisa Trevor or the Tyrant) that follows Jill room to room;
  * it can go into any room except 5 safe rooms (Drug Room, East Wing Storeroom, Cabin, Residence
    Storeroom, Lab Item Box Room);
  * its model is added to EVERY allowed room's model list (he will test the longer door loads);
  * it can be downed, but never killed for good: it comes back 60 s later. The game's own Lisa
    and Tyrant stay killable as normal.
  * test settings: 15-30 s per room, and a command to move it one room at once.

How (research: claude/research-2026-12-17-loading-enemy-models-anywhere.md):
  1. Models. The room loader 0x48C9E0 reads one list of archive names per room from 5 tables in
     bhd.exe's writable .data (one per stage). ModelLists gives every allowed room a copy of its
     list with "em0a" (Lisa) / "em0b" (Tyrant) added, in memory the client reserves in the game,
     and puts the original pointers back when switched off. The loader's code is checked first
     (it must read exactly these tables), so nothing is written into an unknown build.
     A model only takes effect for rooms that load AFTER the change - the stalker (and
     /spawntest) never appears in a room that loaded without its model.
  2. Appearing. The game creates room enemies with 0x47F340 (spawn one entry of the room's enemy
     list). The client builds its own one-entry list (type 19 Lisa / 49 Tyrant, at the door the
     stalker comes through) and asks the game-thread routine (autosave.py) to call 0x47F340 on
     it, only while Jill can move. The room's own enemies and lists are never touched.
  3. Never killed for good. An enemy that dies sets its kill flag (flags+0x25C, bit = the enemy's
     kill index +0x156C). The stalker's index is remembered with that bit's value before it
     appeared; when the stalker goes down the bit is put back, so no other enemy is marked dead.
     Then the stalker gets up after 60 s and comes after Jill again.
"""
import logging
import random
import struct
import time
import zlib
from collections import deque
from typing import Callable, Dict, List, Optional, Tuple

from .door_data import ARRIVALS, DOOR_PAIRS

log = logging.getLogger("RE1HDClient")

IMAGE_BASE = 0x00400000
SAFE_ROOMS = frozenset({0x100, 0x118, 0x314, 0x403, 0x502})   # TessarionAM 2026-12-17 14:45/14:50

# (stage, table, last room index, the loader instruction "mov eax,[ebp*4+table]" that reads it)
LOAD_TABLES = (
    (1, 0x00CB7718, 0x1C, 0x0048CB21),
    (2, 0x00CB7A00, 0x1C, 0x0048CB2F),
    (3, 0x00CB7C90, 0x1A, 0x0048CB3D),
    (4, 0x00CB7E48, 0x12, 0x0048CB4B),
    (5, 0x00CB8090, 0x15, 0x0048CB59),
)
DATA_SECTION = (0x00CB6000, 0x00D62000)        # bhd.exe .data (writable)
ENEMY_MANAGER = 0x00CF2DF4
FLAGS_POINTER = 0x00CF2FC8
KILL_FLAGS = 0x25C                             # flags + this: type-2 (enemy kill) bits, by kill index
KILL_INDEX = 0x156C                            # enemy object: its kill index
HP = 0x13BC                                    # uCharacterBase health (Jill's; enemies share the base)
SOUND_PTR = 0x00D5971C                         # the sound system (sBhdSound)
ENEMY_SE_SLOT, ENEMY_SE_ID = 0x5C6F8, 0x5C700  # its one enemy sound set, and which enemy type it is
ROOM_ENEMY = 0xC0C0                            # sEnemyManager: the room's own enemy type (0xFF = none)
# enemy type -> enemy sound set (bhd.exe table 0xC2F17C; 0xFF = none)
SE_BANK = [255, 255, 255, 255, 255, 255, 255, 255, 255, 0, 1, 2, 3, 255, 5, 6, 7, 8, 9, 10, 16, 17, 16,
           24, 32, 33, 11, 13, 13, 255, 255, 22, 17, 23, 21, 255, 16, 17, 16, 17, 255, 255, 255, 255,
           255, 255, 255, 255, 255, 12, 255]


def se_bank(enemy_type: int) -> int:
    return SE_BANK[enemy_type] if 0 <= enemy_type < len(SE_BANK) else 255

STALKERS = {
    # name: (enemy type id, model archive, class, own boss rooms it never appears in)
    "lisa": (19, b"em0a", "uEm0a", frozenset({0x315})),
    "tyrant": (49, b"em0b", "uEm0b", frozenset({0x513, 0x303})),
}
MODEL_FOR_TYPE = {19: b"em0a", 49: b"em0b"}
# Behaviour (TessarionAM, 2026-12-18 10:16):
ROAM_DELAY = (10.0, 15.0)        # roaming: a new room every 10-15 s
CHASE_DELAY = 7.5                # chasing: a new room every 7.5 s
REGION_DELAY = 30.0              # Jill changed region (not chased): it reaches the region's entrance 30 s later
LOSE_DISTANCE = 3                # chasing stops once Jill is this many rooms away
ROOM_DELAY = ROAM_DELAY          # (older name)
ARRIVE_SETTLE = 2.0              # a room must have been loaded this long before the stalker appears
MIN_SETTLE = 0.5                 # ... unless the game reports its model loaded: then this long
RESOURCE_MANAGER = 0x00D59674    # sResource (bhd.exe; its constructor 0x7634D8 writes it)
RMODEL_DTI = 0x00D5B010          # rModel's class info; +0x1C = the class id resources are keyed by
RES_TABLE = 0x4038               # sResource: 2048 buckets x 4 resource pointers
# collision shape every character keeps at +0x10E0 (set by 0x46FAB0; the Tyrant: offset (0,-125,0),
# sizes 65/45/45, height 250; its AI resizes it with 0x46FEC0). +0x3E: flags word - see set_collision()
COLL = 0x10E0
COLL_FLAGS = COLL + 0x3E
PUSH_SIZE = 0x1114               # = COLL + 0x34: 0 on either character = no push between them
UNIT_FLAGS, UNIT_MOVE = 0xC, 0x400  # cUnit flags: "Move" (0x7C4C80)
PUSH_FLAGS = 0xFF4               # bit 0x08 needed on both for the push (0x470D3D, 0x470E5B)


def path_crc(path: bytes) -> int:
    """The game's resource key for a path (0x6D9E30: CRC32 without the final xor)."""
    return zlib.crc32(path) ^ 0xFFFFFFFF


def find_resource(conn, path: bytes, dti: int = RMODEL_DTI) -> int:
    """The game's loaded, usable resource for `path` (0 = not there), the way its own getResource
    (0x764440 -> lookup 0x7658F0) decides: key = CRC of the path | class id << 32, bucket =
    (key >> n) & 0x7FF for n = 0..16, 4 slots each; a resource matches on +0x58 (path CRC) and
    +0x5C (class id) and is usable unless +0x50 has 0x50 set. Raises if it can't be read."""
    u32 = lambda a: struct.unpack("<I", conn.read_bytes(a, 4))[0]
    mgr = u32(rebase(conn, RESOURCE_MANAGER))
    if not mgr:
        raise StalkerError("no resource manager yet")
    cls = u32(rebase(conn, dti) + 0x1C)
    crc = path_crc(path)
    key = crc | cls << 32
    for shift in range(17):
        bucket = (key >> shift) & 0x7FF
        for ptr in struct.unpack("<4I", conn.read_bytes(mgr + RES_TABLE + bucket * 16, 16)):
            if ptr:
                head = conn.read_bytes(ptr + 0x50, 0x10)
                if struct.unpack_from("<II", head, 8) == (crc, cls):
                    return 0 if head[0] & 0x50 else ptr
    return 0


def resource_ready(conn, path: bytes) -> Optional[bool]:
    """Whether the game has the model `path` loaded (find_resource). Not loaded: the game would try the
    loose file and close itself ("Failed open file ...em0b.mod", 2026-12-18 13:09). None when it
    can't be read (then the caller waits the old 2 s)."""
    try:
        return bool(find_resource(conn, path))
    except Exception:
        return None


BS = b"\\"


def model_path(archive: bytes) -> bytes:
    return b"model" + BS + b"em" + BS + archive + BS + archive


GONE_WAIT = 2.0                  # its object vanished: a room change within this = Jill left, not down
NEAR, NEAR_WAIT = 200.0, 8.0     # Jill within this of its door: it waits up to this long for her to move
# downed: back after this long - YAML tyrant_stalker_down_time, default 120 s (TessarionAM 2026-12-21;
# 60 s from 2026-12-18 15:12; was 30-60). Set from slot data by the client.
DOWN_TIME = (120.0, 120.0)
START_DISTANCE = 3               # the stalker starts this many doors away
WALK_IN_MIN = 300.0              # Jill walks into its room: it stands at least this far from her door
TYRANT_OVER = (0x237, 1)         # flag (1, 0xD9), set at the end of the fight's last scene (0x666CC0) and kept
TYRANT_KILL = (0x2AE, 1)         # flags: the real Tyrant's kill bit (data.BOSSES "Tyrant Defeated")


def _regions() -> Dict[int, str]:
    """Room number -> region (Mansion, Courtyard, Residence, Laboratory), from the door table's
    areas. Doors between two regions (area "Mansion/Courtyard" etc.) are left out, so each room
    gets the region of its own doors. The Heliport (0x303) only has the lab door: Laboratory."""
    from ..door_table import DOOR_TABLE
    out: Dict[int, str] = {}
    for d in DOOR_TABLE.values():
        if "/" not in d["area"]:
            for r in d["rooms"]:
                out.setdefault(r, d["area"])
    out.setdefault(0x303, "Laboratory")
    return out


REGION_OF = _regions()


def region(room: Optional[int]) -> Optional[str]:
    return REGION_OF.get(room) if room is not None else None


def rebase(conn, address: int) -> int:
    return address - IMAGE_BASE + conn.module_base


def table_room(stage: int, index: int) -> int:
    return stage * 0x100 + index


class StalkerError(Exception):
    pass


# --------------------------------------------------------------------------------------- models
# How the game loads a room's enemy archives (2026-12-22 review; 0x48CBA0..0x48D0B5, names in list order):
#   * the first "em06.." (Hunter) name asks 0x4F2820 whether this room has its Hunters now. Most rooms:
#     always yes. 0x101, 0x103, 0x109, 0x10A, 0x111, 0x202, 0x203, 0x206, 0x207, 0x30B: by story flags.
#   * yes: from there on ONLY em06 names are loaded - every other "em.." name after it is skipped
#     (the Mansion's zombies are gone once the Hunters are back).
#   * no: em06 names are skipped, everything else is loaded.
# A model that was skipped isn't in memory; when an enemy that needs it is made, the game looks for the
# loose file, shows "Fatal error. Failed open file ..." and exits (0x6F76E0 -> exit; no Windows crash
# record). That was every enemy randomiser crash of 2026-12-20..22: our names were simply added at
# the end in alphabetical order, so what sorts after em06 (em07 Chimera, em10, em20 spider, em30 ...)
# was skipped wherever a Hunter was listed too, and Hunters were skipped in the Mansion early on.
# So: our other models go in FRONT of the room's own list, our Hunters at the END, and hunter_cave lets
# the loader take our em06 names (told apart by their address) when the answer is "no".
HUNTER_SITE = 0x0048CD30
HUNTER_BYTES = bytes.fromhex("837c2418067428")          # cmp dword [esp+18h],6 / je 0x48CD5F
HUNTER_LOAD, HUNTER_SKIP = 0x0048CD37, 0x0048CD5F       # load it (or its sounds, "em06-") / the "no" branch
HUNTER_SOUNDS = b"em06-"                                # the game's own name for "only the Hunter's sounds"


def hunter_cave(at: int, conn_base: int, lo: int, hi: int) -> bytes:
    """In place of HUNTER_BYTES: esi = the name. Our own names (lo <= esi < hi) are always loaded."""
    fix = lambda a: a - 0x400000 + conn_base
    c = bytearray(HUNTER_BYTES[:5])                       # cmp dword [esp+18h],6

    def jump(op, target):
        c.extend(op)
        c.extend(struct.pack("<i", target - (at + len(c) + 4)))
    jump(b"\x0f\x85", fix(HUNTER_LOAD))                   # jne load      (not a Hunter: as the game)
    c.extend(b"\x81\xfe" + struct.pack("<I", lo))         # cmp esi,lo
    jump(b"\x0f\x82", fix(HUNTER_SKIP))                   # jb  skip      (the game's own name)
    c.extend(b"\x81\xfe" + struct.pack("<I", hi))         # cmp esi,hi
    jump(b"\x0f\x83", fix(HUNTER_SKIP))                   # jae skip
    jump(b"\xe9", fix(HUNTER_LOAD))                       # jmp load
    return bytes(c)


def is_hunter(name: bytes) -> bool:
    return name.startswith(b"em06") and b"-" not in name


def list_order(own: List[bytes], want: List[bytes]) -> Tuple[List[bytes], List[bytes]]:
    """(names to put in front of the room's own list, names to put after it) so that everything in
    `want` is loaded whatever 0x4F2820 answers. A name already in the room's list is only given
    again where the game might skip its own copy; the loader drops a path it already has (0x482330)."""
    risky = any(is_hunter(n) for n in own)
    want = list(dict.fromkeys(want))
    front = [m for m in want if not m.startswith(b"em06") and (risky or m not in own)]
    back = [m for m in want if is_hunter(m)]
    return front, back + ([HUNTER_SOUNDS] if back else [])


class ModelLists:
    MAGIC = b"RE1STLK1"
    SIZE = 0x8000
    ORIG = 0x10          # (entry address, original pointer) pairs (118 rooms at most: up to 0x3C0)
    CAVE = 0x500         # the loader hook (hunter_cave)
    STRINGS = 0x600      # up to 32 names
    LISTS = 0x800

    def __init__(self, conn):
        self.conn = conn
        self.block: Optional[int] = None
        self.applied: Dict[int, Tuple[int, int]] = {}      # entry address -> (original, our list)
        self.models: List[bytes] = []
        self.applied_at = 0.0

    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def _in_data(self, p: int) -> bool:
        lo, hi = (rebase(self.conn, x) for x in DATA_SECTION)
        return lo <= p < hi

    def verify(self):
        """The loader must read exactly these tables (else: unknown build, write nothing)."""
        for _stage, table, _last, code in LOAD_TABLES:
            want = b"\x8b\x04\xad" + struct.pack("<I", rebase(self.conn, table))
            if self.conn.read_bytes(rebase(self.conn, code), 7) != want:
                raise StalkerError(f"Unexpected game code at {code:#x}; the model lists were not changed.")

    def _names(self, lst: int) -> List[Tuple[int, bytes]]:
        out = []
        for i in range(64):
            p = self._u32(lst + i * 4)
            if not p:
                return out
            out.append((p, self.conn.read_bytes(p, 16).split(b"\0")[0]))
        raise StalkerError(f"A model list at {lst:#x} has no end.")

    def room_models(self, room: int) -> List[bytes]:
        for stage, table, last, _code in LOAD_TABLES:
            if room >> 8 == stage and (room & 0xFF) <= last:
                lst = self._u32(rebase(self.conn, table) + (room & 0xFF) * 4)
                return [n for _p, n in self._names(lst)] if lst else []
        return []

    def _entries(self):
        for stage, table, last, _code in LOAD_TABLES:
            for i in range(last + 1):
                yield table_room(stage, i), rebase(self.conn, table) + i * 4

    def _forget_old_block(self):
        """A client that restarted finds its own earlier lists (entry outside .data, our magic)."""
        for _room, entry in self._entries():
            p = self._u32(entry)
            if p and not self._in_data(p):
                base = p & ~0xFFFF
                if self.conn.read_bytes(base, 8) != self.MAGIC:
                    raise StalkerError(f"Room model list {entry:#x} points outside the game; not touching it.")
                count = self._u32(base + 8)
                for k in range(count):
                    addr, orig = struct.unpack("<II", self.conn.read_bytes(base + self.ORIG + k * 8, 8))
                    if addr == entry:
                        self.conn.write_bytes(entry, struct.pack("<I", orig))
                        break

    def apply(self, models: List[bytes]) -> int:
        """The stalker's models, added to every allowed room's list (with any per-room extras
        kept). Returns how many rooms changed."""
        self.models = list(models)
        return self._rebuild()

    def set_room_extra(self, extra: Dict[int, List[bytes]]) -> int:
        """Per-room extra models (enemy randomiser, 2026-12-18): room -> models it must load."""
        return self.set_owner_extra("rando", extra)

    def set_owner_extra(self, owner: str, extra: Dict[int, List[bytes]]) -> int:
        """Per-room extra models of one owner (enemy randomiser, Main Hall defence); all owners'
        models are loaded together."""
        owners = getattr(self, "owners", {})
        owners[owner] = {r: list(m) for r, m in extra.items() if m}
        self.owners = owners
        merged: Dict[int, List[bytes]] = {}
        for ex in owners.values():
            for r, ms in ex.items():
                merged.setdefault(r, [])
                merged[r] += [m for m in ms if m not in merged[r]]
        self.room_extra = merged
        return self._rebuild()

    def _rebuild(self) -> int:
        self.verify()
        self._undo()
        self._forget_old_block()
        extra = getattr(self, "room_extra", {})
        if not self.models and not extra:
            return 0
        if self.block is None:
            self.block = self.conn.alloc_code(self.SIZE)
        base = self.block
        strings = {}
        every = sorted(set(self.models) | {m for ms in extra.values() for m in ms} | {HUNTER_SOUNDS})
        if len(every) > (self.LISTS - self.STRINGS) // 16:
            raise StalkerError("Too many model names.")
        for k, m in enumerate(every):
            strings[m] = base + self.STRINGS + k * 16
            self.conn.write_bytes(strings[m], m + b"\0")
        pos, pairs, plan = base + self.LISTS, [], []
        for room, entry in self._entries():
            want = ([] if room in SAFE_ROOMS else list(self.models)) + extra.get(room, [])
            if not want:
                continue
            orig = self._u32(entry)
            if orig and not self._in_data(orig):
                raise StalkerError(f"Room {room:#x}'s model list is not the game's own; not touching it.")
            names = self._names(orig) if orig else []
            front, back = list_order([n for _p, n in names], want)
            if not front and not back:
                continue
            ptrs = [strings[m] for m in front] + [p for p, _n in names] + [strings[m] for m in back] + [0]
            data = struct.pack(f"<{len(ptrs)}I", *ptrs)
            if pos + len(data) > base + self.SIZE:
                raise StalkerError("Not enough room for the model lists.")
            self.conn.write_bytes(pos, data)
            plan.append((entry, orig, pos))
            pairs.append(struct.pack("<II", entry, orig))
            pos += len(data)
        self.conn.write_bytes(base, self.MAGIC + struct.pack("<I", len(pairs)) + b"\0" * 4 + b"".join(pairs))
        self._hook_loader(base)
        for entry, orig, lst in plan:                         # lists first, table entries last
            self.conn.write_bytes(entry, struct.pack("<I", lst))
            self.applied[entry] = (orig, lst)
        self.applied_at = time.time()
        log.info("Extra models %s added to %d room model lists.",
                 [m.decode() for m in every], len(plan))
        return len(plan)

    def _hook_loader(self, base: int):
        """Let the game's room loader take our Hunter names in rooms whose Hunters aren't back yet."""
        site = rebase(self.conn, HUNTER_SITE)
        cur = self.conn.read_bytes(site, len(HUNTER_BYTES))
        at = base + self.CAVE
        jump = b"\xe9" + struct.pack("<i", at - (site + 5)) + HUNTER_BYTES[5:]
        if cur == jump:
            return
        # a jump is ours (this or an earlier client session's) when it leads to a block with our magic
        ours = False
        if cur[0] == 0xE9 and cur[5:] == HUNTER_BYTES[5:]:
            old = site + 5 + struct.unpack("<i", cur[1:5])[0] - self.CAVE
            try:
                ours = self.conn.read_bytes(old, 8) == self.MAGIC
            except Exception:
                ours = False
        if cur != HUNTER_BYTES and not ours:
            log.warning("Room loader: unexpected game code at %#x - added Hunters only load where the "
                        "room has its own.", HUNTER_SITE)
            return
        self.conn.write_bytes(at, hunter_cave(at, self.conn.module_base, base + self.STRINGS, base + self.LISTS))
        self.conn.write_code(site, jump)

    def _undo(self) -> int:
        n = 0
        for entry, (orig, lst) in list(self.applied.items()):
            try:
                if self._u32(entry) == lst:
                    self.conn.write_bytes(entry, struct.pack("<I", orig))
                    n += 1
            except Exception:
                log.debug("Restoring a model list failed", exc_info=True)
        self.applied = {}
        return n

    def restore(self) -> int:
        """The stalker is off: its models go (the enemy randomiser's stay)."""
        self.models = []
        if getattr(self, "room_extra", {}):
            return self._rebuild()
        n = self._undo()
        if n:
            log.info("Room model lists restored (%d rooms).", n)
        return n


_SHARED: Dict[int, "ModelLists"] = {}


def shared_lists(conn) -> "ModelLists":
    """One ModelLists per game connection: the stalker and the enemy randomiser share it."""
    key = id(conn)
    lists = _SHARED.get(key)
    if lists is None or lists.conn is not conn:
        lists = _SHARED[key] = ModelLists(conn)
    return lists


# --------------------------------------------------------------------------------------- spawning
class Spawner:
    """A one-pattern, one-entry enemy list of our own, in game memory, for spawn_entry."""
    SIZE = 0x400
    HOLDER, RES, PATTERNS, DATAS, PATTERN, DATA = 0x000, 0x040, 0x110, 0x118, 0x120, 0x160

    def __init__(self, conn):
        self.conn = conn
        self.block: Optional[int] = None

    def prepare(self, type_id: int, pos: Tuple[float, float, float], yaw_degrees: float,
                variant: int = 0, set_no: int = 0) -> int:
        if self.block is None:
            self.block = self.conn.alloc_code(self.SIZE)
        b = self.block
        img = bytearray(self.SIZE)
        struct.pack_into("<I", img, self.HOLDER + 4, b + self.RES)               # holder+4 = list
        struct.pack_into("<I", img, self.RES + 0x80, 1)                          # 1 pattern
        struct.pack_into("<I", img, self.RES + 0x8C, b + self.PATTERNS)
        struct.pack_into("<I", img, self.RES + 0x94, 1)                          # 1 entry
        struct.pack_into("<I", img, self.RES + 0xA0, b + self.DATAS)
        struct.pack_into("<I", img, self.PATTERNS, b + self.PATTERN)
        struct.pack_into("<I", img, self.DATAS, b + self.DATA)
        struct.pack_into("<HHH", img, self.PATTERN + 4, 1, 0, 1)                 # ids, first, count
        struct.pack_into("<4I", img, self.PATTERN + 0xC, type_id, 0xFF, 0xFF, 0xFF)
        struct.pack_into("<4f", img, self.DATA + 0x10, pos[0], pos[1], pos[2], 0.0)
        struct.pack_into("<4f", img, self.DATA + 0x20, 0.0, yaw_degrees * 3.14159265 / 180.0, 0.0, 0.0)
        img[self.DATA + 0x30:self.DATA + 0x34] = bytes([0, variant, 0x7F, set_no])   # idx, variant, kill no., set
        self.conn.write_bytes(b, bytes(img))
        return b + self.HOLDER


# --------------------------------------------------------------------------------------- map
def path(start: int, goal: int) -> List[int]:
    """Shortest door path start -> goal (both included), never through a safe room."""
    if start == goal:
        return [start]
    prev = {start: None}
    q = deque([start])
    while q:
        r = q.popleft()
        for n in DOOR_PAIRS.get(r, ()):
            if n in prev or (n in SAFE_ROOMS and n != goal):
                continue
            prev[n] = r
            if n == goal:
                out = [n]
                while prev[out[-1]] is not None:
                    out.append(prev[out[-1]])
                return out[::-1]
            q.append(n)
    return []


def distance(a: Optional[int], b: Optional[int]) -> int:
    """Doors between two rooms (not through safe rooms); 99 if there's no way."""
    if a is None or b is None:
        return 99
    route = path(a, b)
    return len(route) - 1 if route else 99


def rooms_at_distance(start: int, distance: int) -> List[int]:
    seen, frontier = {start}, [start]
    for _ in range(distance):
        nxt = []
        for r in frontier:
            for n in DOOR_PAIRS.get(r, ()):
                if n not in seen and n not in SAFE_ROOMS:
                    seen.add(n)
                    nxt.append(n)
        if not nxt:
            break
        frontier = nxt
    return [r for r in frontier if r != start]


def arrival(room: int, came_from: Optional[int]):
    """(x, y, z, angle) where someone coming from `came_from` enters `room` (the game's door spot)."""
    spots = ARRIVALS.get(room, [])
    for frm, x, y, z, ang, _cut in spots:
        if frm == came_from:
            return (x, y, z), ang
    if spots:
        _frm, x, y, z, ang, _cut = spots[0]
        return (x, y, z), ang
    return None


# --------------------------------------------------------------------------------------- control
class StalkerControl:
    """Owns the model lists, the spawner and the stalker; ticked by the bridge."""

    def __init__(self, conn, flags_ptr_address: int, get_saver: Callable, class_of: Callable,
                 jill_position: Callable, rng=None, clock=time.time):
        self.conn = conn
        self.flags_ptr = flags_ptr_address
        self.get_saver = get_saver
        self.class_of = class_of
        self.jill_position = jill_position
        self.rng = rng or random.Random()
        self.clock = clock
        self.lists = shared_lists(conn)
        self.spawner = Spawner(conn)
        self.jill_room: Optional[int] = None
        self.jill_prev: Optional[int] = None
        self.room_since = 0.0
        self.loaded: Dict[int, List[bytes]] = {}    # room Jill is in -> the models it loaded with
        self.pending: Optional[dict] = None         # a spawn request on its way
        # the stalker
        self.kind: Optional[str] = None
        self.room: Optional[int] = None
        self.came_from: Optional[int] = None
        self.next_move = 0.0
        self.down_until = 0.0
        self.obj = 0
        self._held = 0                  # the unit we stopped (_hold)
        self.guard: Optional[Tuple[int, bool]] = None   # (kill index, bit was set before it appeared)
        self.sound_touched = False                  # we changed the room's enemy sound set
        self.room_enemy_map = None                  # enemy randomiser: (room, type) -> type
        self._ready_logged: Optional[int] = None
        self.coll_mask = 0                          # /stalker col (test): flag bits kept off
        # TessarionAM 2026-12-18 14:23: size0 works ("his attacks are still hitting me which is
        # good") - the default: Jill can get past it in corridors and doorways
        self.coll_mode = "size0"
        self._coll_logged = None
        self._waiting: Optional[int] = None
        self._near_since: Optional[float] = None
        self._walked_in = False
        self._gone_since: Optional[float] = None
        self.game_t = clock()
        self._last_real: Optional[float] = None
        self.sound_pending: Optional[Tuple[int, float]] = None
        # behaviour (2026-12-18): "roam" its region, "chase" Jill, or "travel" to her new region
        self.mode = "roam"
        self.noise = False                          # Jill fired a gun: its next move is towards her
        # travelling to her new region (2026-12-18 10:35): (entrance room, seconds per door) - it
        # walks the map there one room at a time, the whole way taking REGION_DELAY
        self.travel: Optional[Tuple[int, float]] = None
        self.retired = False                        # the real Tyrant is dead: never again

    # ---- helpers
    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def _flags(self) -> int:
        return self._u32(self.flags_ptr)

    def _kill_bit(self, index: int) -> Tuple[int, int]:
        return self._flags() + KILL_FLAGS + index // 8, 1 << (index % 8)

    def _get_bit(self, index: int) -> bool:
        a, m = self._kill_bit(index)
        return bool(self.conn.read_bytes(a, 1)[0] & m)

    def _set_bit(self, index: int, on: bool):
        a, m = self._kill_bit(index)
        v = self.conn.read_bytes(a, 1)[0]
        new = v | m if on else v & ~m
        if new != v:
            self.conn.write_bytes(a, bytes([new]))

    # ---- test commands
    def model_test(self, which: str) -> str:
        if which == "off":
            n = self.lists.restore()
            return f"Model lists back to normal ({n} rooms)."
        models = [STALKERS[k][1] for k in (("lisa", "tyrant") if which == "both" else (which,))]
        n = self.lists.apply(models)
        return (f"Added {', '.join(m.decode() for m in models)} to {n} rooms' model lists. "
                "Go through a door: the next room loads with it (watch the door time).")

    def spawn_test(self, type_id: int, force: bool = False) -> str:
        room = self.jill_room
        if room is None:
            return "Not in a room yet."
        model = MODEL_FOR_TYPE.get(type_id)
        if model is None and not force:
            return "Only 19 (Lisa) and 49 (Tyrant) are known to be safe; add 'force' to try another type."
        if model is not None and model not in self.loaded.get(room, []):
            return (f"This room loaded without {model.decode()} - use /modeltest first, then go through "
                    "a door, then try again (spawning without the model would crash the game).")
        spot = arrival(room, self.jill_prev)
        if spot is None:
            pos = self.jill_position()
            if not pos:
                return "Couldn't find a place to put it."
            spot = (pos[0] + 150.0, pos[1], pos[2]), 0.0
        return self._request_spawn(type_id, spot, "test")

    # ---- the stalker
    def start(self, kind: str) -> str:
        if kind not in STALKERS:
            return "Use /stalker on lisa or /stalker on tyrant."
        if self.jill_room is None:
            return "Load your game first."
        if kind == "tyrant":
            self.kind = kind
            dead = self._tyrant_dead()
            self.kind = None
            if dead:
                return "The Tyrant is dead - the stalker is gone for this game."
        self.lists.apply([STALKERS[kind][1]])
        self.kind = kind
        self.room = self._start_room()
        self.obj, self.down_until = 0, 0.0
        # as if it came in by one of its doors (so the Key Map knows which part of a split room)
        doors = [n for n in dict.fromkeys(DOOR_PAIRS.get(self.room, ())) if n != self.room]
        self.came_from = self.rng.choice(doors) if doors else None
        self.mode, self.noise, self.travel = "roam", False, None
        self.next_move = self._now() + self.rng.uniform(*ROAM_DELAY)
        d = distance(self.room, self.jill_room)
        log.info("Stalker (%s) starts roaming the %s in room %#x, %d doors from Jill.", kind,
                 region(self.room), self.room, d)
        return (f"Stalker on ({kind}): roaming the {region(self.room)}, starts in room {self.room:#x}, "
                f"{d} doors away. /stalker next moves it now.")

    def _allowed(self, room: int) -> bool:
        """A room it may stand in: not a safe room, not its own boss rooms."""
        return room not in SAFE_ROOMS and room not in STALKERS[self.kind][3]

    def _start_room(self) -> int:
        """A room in Jill's region, START_DISTANCE doors away if there is one, else the furthest."""
        home = region(self.jill_room)
        seen, frontier, best = {self.jill_room}, [self.jill_room], []
        for _ in range(START_DISTANCE):
            nxt = [n for r in frontier for n in DOOR_PAIRS.get(r, ())
                   if n not in seen and n not in SAFE_ROOMS and region(n) == home]
            nxt = list(dict.fromkeys(nxt))
            if not nxt:
                break
            seen.update(nxt)
            frontier = nxt
            best = [r for r in nxt if self._allowed(r)] or best
        return self.rng.choice(best) if best else self.jill_room

    def stop(self) -> str:
        self.kind = self.room = None
        self.travel = None
        self.obj = 0
        self._release_guard()
        self.lists.restore()
        return "Stalker off. Model lists back to normal (rooms already loaded keep the model until you leave)."

    def advance(self) -> str:
        if not self.kind:
            return "The stalker is off."
        self.next_move = 0.0
        self.down_until = 0.0
        moved = self._move(self._now())
        return moved or self.status()

    def status(self) -> str:
        if not self.kind:
            return "The stalker is off."
        now = self._now()
        if self.travel:
            return (f"Stalker ({self.kind}) in room {self.room:#x}, on its way to the "
                    f"{region(self.travel[0])} (room {self.travel[0]:#x}, {distance(self.room, self.travel[0])} "
                    f"doors, {self.travel[1]:.1f} s each), next move in {max(0.0, self.next_move - now):.0f} s.")
        d = distance(self.room, self.jill_room)
        state = ("down, back in %.0f s" % (self.down_until - now) if self.down_until > now else
                 "waiting next door - your room loaded before it was switched on, go through a door"
                 if self._waiting == self.jill_room and self.jill_room is not None
                 and STALKERS[self.kind][1] not in self.loaded.get(self.jill_room, []) else
                 "waiting next door" if self._waiting == self.jill_room and self.jill_room is not None else
                 "in your room" if self.obj else
                 "next move in %.0f s" % max(0.0, self.next_move - now))
        return f"Stalker ({self.kind}) {self.mode}ing, in room {self.room:#x}, {d} doors from you, {state}."

    def map_position(self) -> Optional[Tuple[float, float, float]]:
        """Where it is inside its room, for the Key Map: the spot of the door it came in by. Some
        game rooms are two rooms on the map (0x103 = Tea Room + Northern Corridor, TessarionAM
        2026-12-18: "he shows twice on the tracker"); the door spot says which one. None when it
        hasn't come through a door yet."""
        if self.room is None or self.came_from is None:
            return None
        for frm, x, y, z, _ang, _cut in ARRIVALS.get(self.room, []):
            if frm == self.came_from:
                return (x, y, z)
        return None

    def heard_shot(self):
        """Jill fired a gun: while roaming, it heads for the room the shot came from, room by room,
        until it gets there (2026-12-20 13:20, TessarionAM: "I just emptied a magazine and he went
        the other way" - one step towards her, then roaming again, wasn't enough)."""
        if self.kind and self.mode == "roam" and not self.travel:
            if self.noise != self.jill_room:
                log.info("Stalker heard a shot: heading for room %s.",
                         f"{self.jill_room:#x}" if self.jill_room is not None else "?")
            self.noise = self.jill_room or True
        elif self.kind and getattr(self, "_shot_logged", None) != self.jill_room:
            # (test build: shows the shot was seen even when it changes nothing - once per room)
            log.info("Stalker heard a shot (%s - no change).",
                     "chasing" if self.mode == "chase" else "on its way" if self.travel else "already coming")
        self._shot_logged = self.jill_room

    def _delay(self) -> float:
        if self.mode == "chase":
            return CHASE_DELAY
        if self.travel:
            return self.travel[1]
        return self.rng.uniform(*ROAM_DELAY)

    def _meet(self):
        if self.mode != "chase":
            log.info("Stalker met Jill in room %#x: chasing.", self.room)
        self.mode, self.noise, self.travel = "chase", False, None

    def _move(self, now: float) -> Optional[str]:
        if self.room is None or self.room == self.jill_room:
            return None
        d = distance(self.room, self.jill_room)
        if self.mode == "chase" and d >= LOSE_DISTANCE:
            self.mode = "roam"
            log.info("Stalker lost Jill (%d rooms away): roaming again.", d)
        if self.travel and self.mode != "chase":
            # on its way to Jill's new region, one room at a time along the map
            why = "on its way to the " + str(region(self.travel[0]))
            route = path(self.room, self.travel[0])
            step = route[1] if len(route) >= 2 else None
        elif self.mode == "chase" or self.noise or region(self.room) != region(self.jill_room):
            # towards Jill: chasing, a shot was heard (to the shot's room), or outside her region
            why = "chasing" if self.mode == "chase" else "heard a shot" if self.noise else "back to her region"
            target = self.noise if (self.mode != "chase" and isinstance(self.noise, int)
                                    and not isinstance(self.noise, bool)) else self.jill_room
            route = path(self.room, target)
            step = route[1] if len(route) >= 2 else None
            if step is None or step == target or self.mode == "chase":
                self.noise = False                # got there (or chasing anyway)
        else:
            why = "roaming"
            step = self._roam_step()
        if step is None:
            self.next_move = now + self._delay()
            return None
        if step in SAFE_ROOMS or (step == self.jill_room and not self._can_appear(step)):
            # Jill is in a safe room, its own boss room, or a room that loaded without its model
            # (2026-12-17 17:06, TessarionAM: "he tracks but he hasn't appeared in my room"): it
            # waits at the door instead of standing in her room unseen, and comes in after her
            # next door.
            if self._waiting != step:
                self._waiting = step
                log.info("Stalker waits next door (room %#x): it can't come into room %#x.", self.room, step)
            self.next_move = now + self._delay()
            return None
        self._waiting = None
        self.came_from, self.room = self.room, step
        self._walked_in = False
        if step == self.jill_room:
            self._meet()
        elif self.travel and step == self.travel[0]:
            self.travel = None                    # arrived: back to roaming her region
            log.info("Stalker reached the %s (room %#x): roaming it.", region(step), step)
        self.next_move = now + self._delay()
        msg = (f"Stalker ({why}) moved to room {step:#x} "
               f"({distance(step, self.jill_room)} doors from you).")
        log.info(msg)
        return msg

    def _roam_step(self) -> Optional[int]:
        """A random neighbouring room in its region (not back where it came from, if it can help
        it). Jill's room only if it can appear there."""
        home = region(self.room)
        options = [n for n in dict.fromkeys(DOOR_PAIRS.get(self.room, ()))
                   if region(n) == home and self._allowed(n)
                   and (n != self.jill_room or self._can_appear(n))]
        if not options:
            return None
        onward = [n for n in options if n != self.came_from]
        return self.rng.choice(onward or options)

    def _jill_moved(self, now: float, prev: Optional[int]):
        """Jill went through a door (her new room is self.jill_room)."""
        if not self.kind:
            return
        if self.room == self.jill_room:
            self._meet()
            return
        if self.mode == "chase":
            # chasing: it keeps following her, CHASE_DELAY behind (also into another region)
            if prev == self.room:
                self.next_move = now + CHASE_DELAY
            else:
                self.next_move = min(self.next_move, now + CHASE_DELAY)
            return
        old, new = region(prev), region(self.jill_room)
        if old is None or new is None or old == new:
            return
        entry = self.jill_room
        if not self._allowed(entry):
            # her first room is a safe room: the nearest room it may use in that region
            seen, q = {entry}, deque([entry])
            entry = None
            while q and entry is None:
                for n in DOOR_PAIRS.get(q.popleft(), ()):
                    if n in seen or region(n) != new:
                        continue
                    seen.add(n)
                    if self._allowed(n):
                        entry = n
                        break
                    q.append(n)
        if entry is None:
            return
        steps = distance(self.room, entry)
        if steps >= 99:
            return
        if steps == 0:
            self.travel = None
            return
        each = REGION_DELAY / steps
        self.travel, self._waiting, self.noise = (entry, each), None, False
        self.next_move = now + each
        log.info("Jill went into the %s: the stalker walks there (room %#x), %d doors at %.1f s each.",
                 new, entry, steps, each)

    def _spot_away_from_jill(self, room: int):
        """Jill walked into its room: it's already inside, somewhere she can see it. 2026-12-18
        (TessarionAM 12:40: "when I go into his room he doesn't appear"): the old rule, the door
        furthest from hers, put it out of sight - e.g. 12:11:13, West Wing Inner Stairway, 1300
        units away at the far end of the landing. Now: a door spot on HER floor (height within
        150), not her own door, the nearest that is at least WALK_IN_MIN away; the door it came in
        by if that one qualifies. Her position isn't reliable for a moment after a door, so her
        entry door spot stands for it."""
        spots = ARRIVALS.get(room, [])
        if not spots:
            return None
        entry = arrival(room, self.jill_prev)
        if entry is None:
            pick = spots[0]
        else:
            (ex, ey, ez), _a = entry
            others = [s for s in spots if s[0] != self.jill_prev]
            floor = [s for s in others if abs(s[2] - ey) < 150] or others or spots
            dist = lambda s: ((s[1] - ex) ** 2 + (s[3] - ez) ** 2) ** 0.5
            ok = [s for s in floor if dist(s) >= WALK_IN_MIN] or floor
            mine = [s for s in ok if s[0] == self.came_from]
            pick = mine[0] if mine else min(ok, key=dist)
        _frm, x, y, z, ang, _cut = pick
        return (x, y, z), ang

    def _can_appear(self, room: int) -> bool:
        _type, model, _cls, own_rooms = STALKERS[self.kind]
        return room not in SAFE_ROOMS and room not in own_rooms and model in self.loaded.get(room, [])

    # ---- appearing / going down
    def _request_spawn(self, type_id: int, spot, why: str) -> str:
        saver = self.get_saver()
        if saver is None:
            return "The game-thread routine isn't running (see the log)."
        if getattr(saver, "box_hook_error", None):
            return f"Can't wait for player control: {saver.box_hook_error}"
        if not saver.call_ready() or self.pending:
            return "Another game call is running; try again in a moment."
        mgr = self._u32(rebase(self.conn, ENEMY_MANAGER))
        if not mgr:
            return "No enemy manager yet."
        (x, y, z), ang = spot
        holder = self.spawner.prepare(type_id, (x, y, z), ang)
        index = 0                                 # kill number 0x7F -> the game uses kill index 0
        was_set = self._get_bit(index)
        if was_set:
            self._set_bit(index, False)           # else the game would think it's already dead
        saver.request_call("spawn_entry", holder, (0, 0), in_control=True)
        self.pending = {"type": type_id, "why": why, "index": index, "was_set": was_set,
                        "since": self.clock(), "room": self.jill_room}
        log.info("Spawn %s: type %d in room %#x at (%.0f, %.0f, %.0f).", why, type_id,
                 self.jill_room or 0, x, y, z)
        return f"Asking the game to create type {type_id} at the door spot ({x:.0f}, {y:.0f}, {z:.0f})."

    def _finish_spawn(self):
        p = self.pending
        saver = self.get_saver()
        if saver is None:
            self.pending = None
            return
        if not saver.call_done():
            if self.clock() - p["since"] > 25.0:
                log.warning("Spawn %s was never run by the game; withdrawn.", p["why"])
                self._set_bit(p["index"], p["was_set"])
                self.pending = None
            return
        self.pending = None
        obj = saver.call_result()
        name = self.class_of(obj) if obj else None
        if not obj or not name or not name.startswith("uEm"):
            self._set_bit(p["index"], p["was_set"])
            log.warning("Spawn %s: the game made nothing (result %#x).", p["why"], obj or 0)
            return
        try:
            index = self._u32(obj + KILL_INDEX)
        except Exception:
            index = p["index"]
        if index != p["index"]:
            self._set_bit(p["index"], p["was_set"])
            p["was_set"] = self._get_bit(index) if index < 0x400 else True
        else:
            self._set_bit(index, p["was_set"])           # put the bit back as it was
        try:
            hp = struct.unpack("<ii", self.conn.read_bytes(obj + HP, 8))
        except Exception:
            hp = (0, 0)
        log.info("Spawn %s: %s at %#x, HP %d/%d, kill index %d.", p["why"], name, obj, hp[0], hp[1], index)
        if p["why"] == "stalker":
            self.obj = obj
            self._collision_tick()                 # no push from its first frame
            self.guard = (index, p["was_set"]) if index < 0x400 else None

    def _release_guard(self):
        """The stalker is gone: whatever it did to its kill bit is undone."""
        if self.guard:
            index, was_set = self.guard
            try:
                if self._get_bit(index) != was_set:
                    self._set_bit(index, was_set)
                    log.info("Stalker: kill flag %d put back (it can't be killed for good).", index)
            except Exception:
                log.debug("Kill flag restore failed", exc_info=True)
        self.guard = None

    def _state(self) -> str:
        """'alive', 'down' (its object is still there with no HP left) or 'gone' (no object)."""
        cls = STALKERS[self.kind][2]
        try:
            if self.class_of(self.obj) != cls:
                return "gone"
            hp = struct.unpack("<i", self.conn.read_bytes(self.obj + HP, 4))[0]
        except Exception:
            return "gone"
        return "alive" if hp > 0 else "down"

    def _model_ready(self, now: float) -> bool:
        """Its model is loaded in Jill's room (resource_ready), and the room has been there
        MIN_SETTLE s. If the game's resource table can't be read: the old ARRIVE_SETTLE wait."""
        if not self.kind or now < self.room_since + MIN_SETTLE:
            return False
        state = resource_ready(self.conn, model_path(STALKERS[self.kind][1]))
        if state is None:
            return now >= self.room_since + ARRIVE_SETTLE
        if state and self._ready_logged != self.jill_room:
            self._ready_logged = self.jill_room
            log.debug("Stalker model loaded in room %#x after %.2f s.", self.jill_room or 0,
                      now - self.room_since)
        return state

    def set_collision(self, mode: str) -> str:
        """Collision test (TessarionAM 2026-12-18: it blocks corridors and doors). Held on every tick
        while the stalker is in the room (its AI sets these again as it changes state).
        The game's character-against-character push (bhd.exe 0x470CF0) skips a pair when either
        character's size at +0x1114 is 0, or when either lacks bit 0x08 of the dword at +0xFF4:
          /stalker col size0 - its push size held at 0 (only the push uses it there; walls should
                               still stop it)
          /stalker col push  - bit 0x08 of +0xFF4 held off (also skips its own pass, which may
                               include walls)
          /stalker col <bits> - bits of the flags word +0x111E held off (tests 2-3: no effect)
          /stalker col normal"""
        mode = (mode or "normal").lower()
        self._coll_logged = None
        if mode in ("normal", "0"):
            self.coll_mask, self.coll_mode = 0, "normal"
            return "Stalker collision: normal."
        if mode in ("size0", "push"):
            self.coll_mask, self.coll_mode = 0, mode
            return f"Stalker collision test '{mode}' on while it's in the room."
        try:
            mask = int(mode, 0)
        except ValueError:
            return "Use /stalker col size0, /stalker col push or /stalker col normal."
        if not 0 < mask <= 0xFFFF:
            return "Use a bit mask from 0x1 to 0xffff."
        self.coll_mask, self.coll_mode = mask, "bits"
        return f"Stalker collision: keeping flag bits {mask:#x} off while it's in the room."

    def _collision_tick(self):
        if self.coll_mode == "normal" or not self.obj:
            return
        try:
            o = self.obj
            word = struct.unpack("<H", self.conn.read_bytes(o + COLL_FLAGS, 2))[0]
            size = struct.unpack("<f", self.conn.read_bytes(o + PUSH_SIZE, 4))[0]
            pflags = struct.unpack("<I", self.conn.read_bytes(o + PUSH_FLAGS, 4))[0]
            state = (o, word, round(size, 1), pflags)
            if self._coll_logged != state:
                self._coll_logged = state
                log.info("Stalker collision (%s): flags %#06x, push size %.1f, push flags %#x.",
                         self.coll_mode, word, size, pflags)
            if self.coll_mode == "bits" and word & self.coll_mask:
                self.conn.write_bytes(o + COLL_FLAGS, struct.pack("<H", word & ~self.coll_mask & 0xFFFF))
            elif self.coll_mode == "size0" and 1.0 <= size < 1000.0:   # else not a size: never write
                self.conn.write_bytes(o + PUSH_SIZE, struct.pack("<f", 0.0))
            elif self.coll_mode == "push" and pflags & 0x08:
                self.conn.write_bytes(o + PUSH_FLAGS, struct.pack("<I", pflags & ~0x08))
        except Exception:
            log.debug("Stalker collision write failed", exc_info=True)

    # ---- sound
    def _sound_tick(self, now: float) -> bool:
        """The game has one enemy sound set per room, picked from the room's own enemies. While the
        stalker is in the room it gets the stalker's set (else it is silent); once it's gone the
        room gets its own back. True while a sound call is on its way."""
        saver = self.get_saver()
        if saver is None:
            return False
        if self.sound_pending:
            want, since = self.sound_pending
            if saver.call_done() or self.clock() - since > 25.0:
                self.sound_pending = None
                try:
                    snd = self._u32(rebase(self.conn, SOUND_PTR))
                    log.info("Enemy sounds now type %d (set loaded: %s).", self._u32(snd + ENEMY_SE_ID),
                             "yes" if self._u32(snd + ENEMY_SE_SLOT) else "no")
                except Exception:
                    pass
            return bool(self.sound_pending)
        here = bool(self.kind) and self.room == self.jill_room and now >= self.down_until \
            and self.jill_room not in SAFE_ROOMS
        if self.obj and self.kind and self._state() != "alive":
            # its object is going (a door, 2026-12-17 log: the game had already loaded the next
            # room's set and we switched it back for a moment) - leave the sounds alone
            return False
        if here and (self.obj or self._model_ready(now)):
            # its sounds come with its model as soon as the room has loaded, before its body
            # appears (TessarionAM 2026-12-18: "you can tell hes in the room by the SFX")
            want = STALKERS[self.kind][0]
        elif self.sound_touched:
            mgr = self._u32(rebase(self.conn, ENEMY_MANAGER))
            want = self._u32(mgr + ROOM_ENEMY) if mgr else 0xFF
            if self.room_enemy_map is not None and want != 0xFF \
                    and self.room_enemy_map(self.jill_room, want) != want:
                # a randomised room: no forced set (2026-12-18 20:24 crash, see enemy_rando._sound)
                self.sound_touched = False
                return False
            if se_bank(want) == 255:
                self.sound_touched = False          # the room has no enemy sounds of its own
                return False
        else:
            return False
        if not here and now < self.room_since + ARRIVE_SETTLE:
            return False
        snd = self._u32(rebase(self.conn, SOUND_PTR))
        if not snd or se_bank(want) == 255:
            return False
        if se_bank(self._u32(snd + ENEMY_SE_ID)) == se_bank(want):
            if not self.obj:
                self.sound_touched = False          # the room's own set is back
            return False
        if not saver.call_ready():
            return False
        self.conn.write_bytes(snd + ENEMY_SE_SLOT, struct.pack("<I", 0))    # the loader only fills an empty slot
        saver.request_call("load_enemy_se", snd, (want,), in_control=True)
        self.sound_touched = True
        self.sound_pending = (want, self.clock())
        log.info("Enemy sounds: switching to type %d.", want)
        return True

    # ---- every client tick
    def _now(self) -> float:
        """The stalker's own clock: it only runs while the game does (TessarionAM 2026-12-17 18:32:
        "pause the timer when opening inventory or pausing the game or using the map screen/item
        box"). Moving, getting up and the door wait all use it."""
        return self.game_t

    def _hold(self, held: bool):
        """The stalker stands still while Jill can't act (TessarionAM: "the Tyrant keeps moving and
        attacking while Jill has no control"). The game's unit "Move" switch, bit 0x400 of +0xC
        (property 0x7C4C80): off = it isn't updated, still drawn."""
        if not self.obj or (held and self._held == self.obj) or (not held and not self._held):
            return
        try:
            if self._state() != "alive":
                if not held:
                    self._held = 0
                return
            at = self.obj + UNIT_FLAGS
            f = struct.unpack("<I", self.conn.read_bytes(at, 4))[0]
            self.conn.write_bytes(at, struct.pack("<I", f & ~UNIT_MOVE if held else f | UNIT_MOVE))
            self._held = self.obj if held else 0
            log.debug("Stalker %s.", "holds still (Jill has no control)" if held else "moves again")
        except Exception:
            log.debug("Stalker hold failed", exc_info=True)

    def tick(self, jill_room: Optional[int], paused: bool = False, held: bool = False):
        real = self.clock()
        paused = paused or held
        if self._last_real is not None and not paused:
            self.game_t += max(0.0, min(real - self._last_real, 120.0))
        self._last_real = real
        now = self.game_t
        if jill_room != self.jill_room:
            if jill_room is not None:
                self.jill_prev, self.jill_room, self.room_since = self.jill_room, jill_room, now
                # Jill walked into the room it was already in (TessarionAM 18:41, Room 001): it is
                # there once the room has loaded - no doorway wait, away from her door
                self._walked_in = bool(self.kind) and self.room == jill_room
                try:
                    self.loaded[jill_room] = self.lists.room_models(jill_room)
                except Exception:
                    self.loaded[jill_room] = []
                self._gone_since = None
                if self.obj:                       # Jill left: the stalker's body went with the room
                    self.obj = 0
                    self._release_guard()
                    if self.kind and self.room != jill_room:
                        self.next_move = now + self._delay()     # chasing: 7.5 s behind her
                self._jill_moved(now, self.jill_prev)
            return
        if self.pending:
            self._finish_spawn()
            return
        self._hold(held)
        if self._sound_tick(now):
            return
        if not self.kind:
            return
        if self._tyrant_dead():
            return
        if self.obj:
            state = self._state()
            if state == "alive":
                self._gone_since = None
                self._collision_tick()
                return
            if state == "gone":
                # its object went away: Jill going through a door takes the room (and it) away a
                # moment before the room number changes. TessarionAM 18:59: walking back into its
                # room found it "down" for 30-60 s - every one of those downs came 0.1 s before a
                # room change. Only counts as down if no room change follows.
                real = self.clock()
                if self._gone_since is None:
                    self._gone_since = real
                if real - self._gone_since < GONE_WAIT:
                    return
            self._gone_since = None
            self.obj = 0
            self._release_guard()
            self.down_until = now + self.rng.uniform(*DOWN_TIME)
            log.info("Stalker down; it gets up in %.0f s.", self.down_until - now)
            return
        if now < self.down_until or held:          # nothing new appears while Jill can't act
            return
        if self.room != self.jill_room:
            if now >= self.next_move:
                self._move(now)
            return
        if self.mode != "chase":
            self._meet()                           # they're in the same room: that's a meeting
        # in Jill's room: appear, if this room can take it
        type_id, model, _cls, own_rooms = STALKERS[self.kind]
        room = self.jill_room
        if room in SAFE_ROOMS or room in own_rooms or model not in self.loaded.get(room, []):
            return
        walked_in = self._walked_in
        # it appears once its model has loaded, walking in too (2026-12-18 13:09:44, Forked
        # Passage: it appeared 0.2 s after Jill walked in, before its model had loaded - the game
        # tried the loose file ("Failed open file ... em0b.mod") and crashed)
        if not self._model_ready(now):
            return
        saver = self.get_saver()
        if saver is None or not saver.call_ready():
            return
        spot = self._spot_away_from_jill(room) if walked_in else self._appear_spot(room)
        if spot is None:
            return
        if walked_in:
            self._request_spawn(type_id, spot, "stalker")
            return
        # Jill standing in that doorway: it waits a moment for her to step away (up to NEAR_WAIT s)
        # rather than coming through another door or appearing on top of her.
        pos = self.jill_position()
        (x, _y, z), _ang = spot
        near = bool(pos) and (pos[0] - x) ** 2 + (pos[2] - z) ** 2 < NEAR ** 2
        if near:
            if self._near_since is None:
                self._near_since = now
            if now < self._near_since + NEAR_WAIT:
                return
        self._near_since = None
        self._request_spawn(type_id, spot, "stalker")

    def tyrant_flag(self) -> bool:
        """The real Tyrant's kill bit, as the game has it now."""
        try:
            flags = self._flags()
            # The game switches the kill bit off again in the Laboratory's last scene (0x666AC0): on 2026-12-24 13:16:41
            # the stalker came back. (1, 0xD9) stays on.
            return any(self.conn.read_bytes(flags + at, 1)[0] >> bit & 1 for at, bit in (TYRANT_KILL, TYRANT_OVER))
        except Exception:
            return False

    def _tyrant_dead(self) -> bool:
        """The real Tyrant has been beaten (kill bit +0x2AE.1, data.BOSSES "Tyrant Defeated"): the
        Tyrant stalker goes for good (TessarionAM, 2026-12-18)."""
        if self.kind != "tyrant":
            return False
        dead = self.tyrant_flag()
        if dead and self.obj and self._state() == "alive":
            return False            # never pull it out from in front of her mid-fight; next room
        if dead:
            self.stop()
            self.retired = True
            log.info("The Tyrant is dead: the stalker is gone for this game.")
        return dead

    def _appear_spot(self, room: int):
        """Always the door it came through, i.e. the side of the mansion it was on (TessarionAM
        2026-12-17 17:46). Before it has moved (it hasn't come through any door): the door furthest
        from Jill. (17:23 today it came from the Dining Room but appeared at the far end of the
        Northern Corridor, because the earlier rule skipped the door Jill had used.)"""
        spots = ARRIVALS.get(room, [])
        if not spots:
            return None
        mine = [s for s in spots if s[0] == self.came_from]
        if mine:
            pick = mine[0]
        else:
            pos = self.jill_position()
            if pos:
                pick = max(spots, key=lambda s: (s[1] - pos[0]) ** 2 + (s[3] - pos[2]) ** 2)
            else:
                others = [s for s in spots if s[0] != self.jill_prev]
                pick = (others or spots)[0]
        _frm, x, y, z, ang, _cut = pick
        return (x, y, z), ang
