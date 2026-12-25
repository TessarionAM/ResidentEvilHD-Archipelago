"""
Crimson Head Trap (TessarionAM, 2026-12-20 14:49): "should spawn 1 crimson head on every door in the
room Jill is in" and "should appear the moment it lands".

Built from parts that already work:
  * the game's own "make one enemy from a list" (spawn_entry, autosave CALLABLE) on a one-entry list
    of our own (stalker.Spawner) - as the stalker and the Main Hall defence do;
  * a Crimson Head is type 20 (zombie), variant 0, enemy set 10 (horde.KINDS["crimson"]), model em10;
  * em10 is added to EVERY room's model list (stalker.shared_lists, owner "crimson"), so the model is
    already loaded wherever the trap lands - no waiting for the next door;
  * where Jill appears through each door of the room (door_data.ARRIVALS): one Crimson Head per door,
    a little further into the room than Jill's own arrival spot, facing in;
  * the "come for Jill" values from the Main Hall defence (horde.ZSTATE ...), 0.5 s after each spawn.
Kill index 0x7F (unused by the game, as in the Main Hall defence); its kill bit is cleared before each
spawn and put back as it was when Jill leaves the room.
THEY STAY (TessarionAM 2026-12-20 15:16: "the crimson heads should stay in the room after the trap"):
the game doesn't keep enemies it didn't place, so the client does - when Jill leaves, every one still
alive is remembered where it stood (state file, crimson_rooms), and it is made again there each time
she comes back, until it is killed.
TEST BUILD: not seen in play yet.
"""
from __future__ import annotations

import logging
import math
import struct
import time
from typing import List, Optional, Tuple

log = logging.getLogger("RE1HDClient")

MODEL = b"em10"
ZOMBIE, CRIMSON_SET = 20, 10
INWARD = 120.0               # units further into the room than Jill's arrival spot (Claude's guess)
WAKE_AFTER = 0.5
SPAWN_TIMEOUT = 20.0


def door_spots(room: int) -> List[Tuple[Tuple[float, float, float], float]]:
    """One spot per door of the room: ((x, y, z), facing in degrees), INWARD units from Jill's arrival
    spot towards the middle of the room's doors (with one door: along Jill's arrival facing)."""
    from .door_data import ARRIVALS
    spots, seen = [], set()
    for frm, x, y, z, ang, _cut in ARRIVALS.get(room, []):
        if frm not in seen:
            seen.add(frm)
            spots.append((x, y, z, ang))
    if not spots:
        return []
    cx = sum(s[0] for s in spots) / len(spots)
    cz = sum(s[2] for s in spots) / len(spots)
    out = []
    for x, y, z, ang in spots:
        dx, dz = cx - x, cz - z
        d = math.hypot(dx, dz)
        if d < 1.0:                             # one door: Jill's arrival facing (game yaw 0 = +z)
            rad = math.radians(ang)
            dx, dz, d = math.sin(rad), math.cos(rad), 1.0
        step = min(INWARD, d * 0.5) if d > 1.0 else INWARD
        nx, nz = x + dx / d * step, z + dz / d * step
        face = math.degrees(math.atan2(dx, dz))
        out.append(((nx, y, nz), face))
    return out


class CrimsonTrap:
    def __init__(self, bridge):
        self.b = bridge
        self.room: Optional[int] = None          # the room whose Crimson Heads are being made / watched
        self.queue: List[Tuple[Tuple[float, float, float], float]] = []
        self.pending: Optional[float] = None
        self.spawned: List[list] = []            # [enemy, when, last (x, y, z), yaw]
        self.woken: set = set()
        self.kill_bit_was: Optional[bool] = None
        self.spawner = None
        self.models_on = False
        self.last_room: Optional[int] = None

    @property
    def active(self) -> bool:
        return self.room is not None

    def _saved(self) -> dict:
        return self.b.state.crimson_rooms

    def ensure_models(self) -> None:
        """em10 in every room's model list (loaded from the next room on)."""
        if self.models_on or self.b.conn is None:
            return
        try:
            from .stalker import shared_lists
            from .door_data import DOOR_PAIRS
            rooms = set(DOOR_PAIRS)
            shared_lists(self.b.conn).set_owner_extra("crimson", {r: [MODEL] for r in rooms})
            self.models_on = True
        except Exception as exc:
            log.warning("Crimson Head Trap: models not added (%s).", exc)

    def _model_ready(self, room: int) -> bool:
        from .stalker import model_path, resource_ready
        if resource_ready(self.b.conn, model_path(MODEL)) is False:
            if getattr(self, "_told", None) != room:
                self._told = room
                log.info("Crimson Head Trap: the model isn't loaded in room %#x yet - after the next door.", room)
            return False
        return True

    def _begin(self, room: int, spots) -> None:
        self.room, self.queue, self.spawned, self.woken, self.pending = room, list(spots), [], set(), None
        try:
            self.kill_bit_was = self._kill_bit(self.b._ptr(self.b.flags_ptr))
        except Exception:
            self.kill_bit_was = None

    def start(self, room: Optional[int]) -> bool:
        """The trap: one at every door, now. False = not now (the caller keeps the trap queued)."""
        if room is None or self.queue or self.pending is not None:
            return False
        spots = door_spots(room)
        if not spots:
            log.info("Crimson Head Trap: no door spots known for room %#x.", room)
            return False
        self.ensure_models()
        if not self._model_ready(room):
            return False
        if self.room == room:                    # some already here: more join them
            self.queue = list(spots)
        else:
            self._begin(room, spots)
        log.info("Crimson Head Trap: %d in room %#x.", len(spots), room)
        return True

    def _kill_bit(self, flags: int, on: Optional[bool] = None) -> bool:
        from .stalker import KILL_FLAGS
        a = flags + KILL_FLAGS
        v = self.b.conn.read_bytes(a, 1)[0]
        if on is not None:
            new = v | 1 if on else v & ~1
            if new != v:
                self.b.conn.write_bytes(a, bytes([new]))
        return bool(v & 1)

    def _state(self, obj: int) -> str:
        """"alive", "dead" (still an enemy, no health left) or "gone" (not an enemy any more)."""
        from .stalker import HP
        try:
            cls = self.b.enemy_class_of(obj)
            if not cls or not cls.startswith("uEm"):
                return "gone"
            hp = struct.unpack("<i", self.b.conn.read_bytes(obj + HP, 4))[0]
            return "alive" if hp > 0 else "dead"
        except Exception:
            return "gone"

    def _leave(self, why: str):
        """Jill left (or the game reloaded): remember the ones still standing."""
        room = self.room
        keep = [[*e[2], e[3]] for e in self.spawned if e[2] is not None]
        keep += [[*pos, ang] for pos, ang in self.queue]           # not made yet: still owed
        saved = self._saved()
        if keep:
            saved[str(room)] = keep
        else:
            saved.pop(str(room), None)
        self.b.state_file.save(self.b.state)
        log.info("Crimson Heads in room %#x: %d stay (%s).", room, len(keep), why)
        try:
            if self.kill_bit_was is not None:
                self._kill_bit(self.b._ptr(self.b.flags_ptr), self.kill_bit_was)
        except Exception:
            pass
        self.room, self.queue, self.pending, self.kill_bit_was, self.spawned = None, [], None, None, []

    def tick(self, number: Optional[int], now: float):
        if self.b.horde_active():
            return                               # the Main Hall defence has the room to itself
        # a room with Crimson Heads left in it: make them again when Jill walks back in
        if number != self.last_room:
            if self.active and number != self.room:
                self._leave("Jill left the room")
            self.last_room = number
            if number is not None and str(number) in self._saved() and not self.active:
                spots = [((x, y, z), a) for x, y, z, a in self._saved()[str(number)]]
                self.ensure_models()
                self._begin(number, spots)
                self._saved().pop(str(number), None)
                self._returning = True
                log.info("Crimson Head Trap: %d still in room %#x.", len(spots), number)
        if not self.active:
            return
        if self.queue and not self._model_ready(self.room):
            return
        # who is still standing, and where. Only while Jill is really in the room: at a death or a
        # load the game frees every enemy (2026-12-20 15:34: 8 of 9 were wrongly counted as killed
        # while the game was reloading), so a vanished one is NOT a killed one.
        if self.b._jill_present():
            standing = False
            for e in self.spawned:
                if e[2] is None:
                    continue
                state = self._state(e[0])
                if state == "dead":
                    e[2] = None                  # killed: it doesn't come back
                    log.info("Crimson Head Trap: one killed in room %#x.", self.room)
                elif state == "alive":
                    standing = True
                    try:
                        e[2] = struct.unpack("<3f", self.b.conn.read_bytes(e[0] + 0x40, 12))
                    except Exception:
                        pass
            if standing:
                # 2026-12-20 15:35 ("the Crimson heads seemed to despawn"): they all share kill index
                # 0x7F, and the first one killed sets its kill bit - the game then removes every
                # enemy with that index. The Main Hall defence clears it after each kill; so do we.
                try:
                    if self._kill_bit(self.b._ptr(self.b.flags_ptr)):
                        self._kill_bit(self.b._ptr(self.b.flags_ptr), False)
                except Exception:
                    pass
        saver = self.b.autosaver
        if saver is None:
            return
        if self.pending is not None:
            if saver.call_done() and getattr(saver, "last_func", None) == saver.address("spawn_entry"):
                obj = saver.call_result()
                self.pending = None
                cls = self.b.enemy_class_of(obj) if obj else None
                if cls and cls.startswith("uEm"):
                    pos, ang = self.queue.pop(0)
                    self.spawned.append([obj, now, pos, ang])
                    log.info("Crimson Head Trap: one up (%d to go).", len(self.queue))
                else:
                    log.warning("Crimson Head Trap: the game made nothing (%r) - stopping.", cls)
                    self.queue = []
            elif now - self.pending > SPAWN_TIMEOUT:
                self.pending, self.queue = None, []
                log.warning("Crimson Head Trap: no answer from the game thread - stopping.")
        elif self.queue and saver.call_ready():
            from .stalker import Spawner
            if self.spawner is None or self.spawner.conn is not self.b.conn:
                self.spawner = Spawner(self.b.conn)
            pos, ang = self.queue[0]
            holder = self.spawner.prepare(ZOMBIE, pos, ang, variant=0, set_no=CRIMSON_SET)
            try:
                self._kill_bit(self.b._ptr(self.b.flags_ptr), False)
                saver.request_call("spawn_entry", holder, (0, 0), in_control=True)
                self.pending = now
            except Exception as exc:
                log.warning("Crimson Head Trap: spawn not possible (%s).", exc)
                self.queue = []
        self._wake(now)

    def _wake(self, now: float):
        from .horde import ZSTATE, ZSUB, ZFLAGS, ZAWARE, ZMOVE, ZWALK
        conn = self.b.conn
        for e in self.spawned:
            obj, when = e[0], e[1]
            if obj in self.woken or now - when < WAKE_AFTER or e[2] is None or self._state(obj) != "alive":
                continue                             # gone with its room: that memory isn't ours to write
            self.woken.add(obj)
            try:
                if struct.unpack("<i", conn.read_bytes(obj + ZSTATE, 4))[0] != 0:
                    continue
                fl = struct.unpack("<I", conn.read_bytes(obj + ZFLAGS, 4))[0]
                conn.write_bytes(obj + ZSUB, struct.pack("<i", 1))
                if struct.unpack("<i", conn.read_bytes(obj + ZMOVE, 4))[0] == 0:
                    conn.write_bytes(obj + ZMOVE, struct.pack("<i", ZWALK))
                conn.write_bytes(obj + ZFLAGS, struct.pack("<I", fl | ZAWARE))
                conn.write_bytes(obj + ZSTATE, struct.pack("<i", 1))
            except Exception:
                pass
