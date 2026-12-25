"""
In-game screen traps (TessarionAM, 2026-12-20 14:49: "Ok activate these traps and build a test trap
for them"): the game's OWN post-process filters instead of copying the user's screen.

FOUND IN THE CODE DUMP (2026-12-20, research-2026-12-20-in-game-traps-and-closet-key.md):
  * The game is Capcom's MT Framework. Every filter is a unit class with type info (DTI); the DTI's
    vtable[1] is newInstance (allocates and constructs one), e.g. uTVNoiseFilter 0x82C8A0.
  * sUnit, the unit manager: its instance is [0xD59380] (set by its newInstance at 0x753632).
    sUnit::add (0x753BB0, thiscall, args (line, unit, 0, 0), ret 0x10) puts a unit on a move line;
    146 call sites. The line count is [sUnit+0x620]; line i's first unit is [sUnit + i*0x18 + 0x2C];
    a unit's next is [unit+0x14]. A unit's state is [unit+0xC] & 7 (3 / 4 = dying / dead) and its
    line ([unit+0xC] >> 3) & 0x7F (0x754580).
  * A unit's vtable+0x3C is its kill (0x754630 calls it on every unit of a line).
  * Each class's property list (vtable+0xC) names its fields: name, type, offset - read from the
    dump by client research (props.py); the ones used here are listed with each effect below.

HOW IT RUNS: a small routine of our own (two stubs, written into memory we allocate) is called on
the game's own thread through the autosave routine's call request (autosave.request_call_at):
  NEW_ADD (ecx = DTI, arg = line): unit = DTI->newInstance(); sUnit::add(line, unit, 0, 0); eax = unit
  KILL    (ecx = unit): unit->kill()
The line is the one the room's own filters are on (found by walking sUnit's lines). Every class
name is checked against the DTI's own name in memory before anything is called.
TEST BUILD: nothing here was seen running yet. /filtertest runs one by hand; every step is logged.
"""
from __future__ import annotations

import logging
import struct
import weakref
import time
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("RE1HDClient")
probe_log = logging.getLogger("re_ap.filters")      # research lines (not for players)

IMAGE_BASE = 0x400000
SUNIT_PTR = 0x00D59380
SUNIT_ADD = 0x00753BB0
SUNIT_ADD_BYTES = bytes.fromhex("568b74240c578bf985f6")
UFILTER_DTI = 0x00D5A7B0
LINES_AT, LINE_SIZE, LINE_HEAD, LINE_COUNT = 0x2C, 0x18, 0x00, 0x620
UNIT_NEXT, UNIT_FLAGS = 0x14, 0x0C
MAX_LINES, MAX_UNITS = 64, 2000

# class -> (DTI, object vtable): from the dump (each newInstance's "mov [esi], vtable")
CLASSES: Dict[str, Tuple[int, int]] = {
    "uMotionBlurFilter": (0x00D5A510, 0x00C87450),
    "uRadialBlurFilter": (0x00D5A590, 0x00C87494),
}

# NEW_ADD stub (ret 4: one stack argument, the line); the sUnit pointer and add address are patched in
def _stub_new_add(sunit_ptr: int, add_fn: int) -> bytes:
    return (b"\x56"                                   # push esi
            b"\x8b\x01"                               # mov eax,[ecx]      (DTI vtable)
            b"\xff\x50\x04"                           # call [eax+4]       (newInstance)
            b"\x8b\xf0"                               # mov esi,eax
            b"\x85\xf6"                               # test esi,esi
            b"\x74\x16"                               # jz done (+0x16)
            b"\x6a\x00\x6a\x00"                       # push 0; push 0
            b"\x56"                                   # push esi           (unit)
            b"\xff\x74\x24\x14"                       # push [esp+0x14]    (line)
            b"\x8b\x0d" + struct.pack("<I", sunit_ptr) +   # mov ecx,[sUnit]
            b"\xb8" + struct.pack("<I", add_fn) +     # mov eax, sUnit::add
            b"\xff\xd0"                               # call eax           (ret 0x10)
            b"\x8b\xc6"                               # done: mov eax,esi
            b"\x5e"                                   # pop esi
            b"\xc2\x04\x00")                          # ret 4


STUB_KILL = (b"\x8b\x01"                              # mov eax,[ecx]
             b"\xff\x50\x3c"                          # call [eax+0x3c]   (kill)
             b"\xc3")                                 # ret


def f32(v: float) -> bytes:
    return struct.pack("<f", v)


# What each trap sets once its filter exists: (offset, bytes). From the property lists (offsets
# checked in props.py output, 2026-12-20). Values are Claude's first guesses - to tune in play.
EFFECTS: Dict[str, Tuple[str, List[Tuple[int, bytes]]]] = {
    # Motion Blur: the filter's defaults (its property list is logged on creation for tuning)
    "motionblur": ("uMotionBlurFilter", []),
}
# Scrapped (TessarionAM, 2026-12-20 17:47): Fish Eye, Black and White, and the game's own 1996
# (ours is kept). Their research tools (/filtertest lines, the filter dump) went with them.


def rebase(conn, address: int) -> int:
    return address - IMAGE_BASE + conn.module_base


_CLASSES: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()   # game connection -> {vtable: (class, DTI)}


def live_units(conn) -> List[Tuple[int, int, str, int]]:
    """Every unit in the game now, for anything that only looks (no filter set-up needed)."""
    view = Filters.__new__(Filters)
    view.conn = conn
    return view.walk()


class Filters:
    """The game's filters, made and removed on the game thread (see the module notes)."""

    def __init__(self, bridge):
        self.b = bridge
        self.conn = None
        self.stubs: Optional[int] = None
        self.new_add_bytes = b""
        self.units: Dict[str, int] = {}         # effect -> live unit
        self.pending: Optional[Tuple[str, float]] = None   # (effect, since)
        self.kill_queue: List[int] = []
        self.borrowed: Dict[str, tuple] = {}   # effect -> (room's own filter, saved bytes, room)
        self.error: Optional[str] = None

    # ------------------------------------------------------------------ memory helpers
    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def _cstr(self, a: int, n: int = 48) -> str:
        raw = self.conn.read_bytes(a, n)
        return raw.split(b"\0", 1)[0].decode("latin-1", "replace")

    def class_of(self, unit: int, vtable: Optional[int] = None) -> Tuple[Optional[str], Optional[int]]:
        """(class name, DTI) of an MT object: [vtable+0x10] is "mov eax, <DTI>; ret". Remembered per
        vtable - a class never changes while the game runs."""
        try:
            vt = self._u32(unit) if vtable is None else vtable
        except Exception:
            return None, None
        known = _CLASSES.setdefault(self.conn, {})
        if vt in known:
            return known[vt]
        try:
            getdti = self._u32(vt + 0x10)
            code = self.conn.read_bytes(getdti, 6)
            if code[0] != 0xB8 or code[5] != 0xC3:
                return None, None
            dti = struct.unpack_from("<I", code, 1)[0]
            known[vt] = (self._cstr(self._u32(dti + 4)), dti)
            return known[vt]
        except Exception:
            return None, None

    def _is_filter(self, dti: Optional[int]) -> bool:
        want = rebase(self.conn, UFILTER_DTI)
        for _ in range(8):
            if not dti:
                return False
            if dti == want:
                return True
            try:
                dti = self._u32(dti + 0x10)
            except Exception:
                return False
        return False

    def walk(self) -> List[Tuple[int, int, str, int]]:
        """Every unit: (line, unit, class name, state)."""
        out = []
        sunit = self._u32(rebase(self.conn, SUNIT_PTR))
        if not sunit:
            return out
        lines = min(self._u32(sunit + LINE_COUNT), MAX_LINES)
        table = self.conn.read_bytes(sunit + LINES_AT, lines * LINE_SIZE) if lines else b""
        for i in range(lines):
            u = struct.unpack_from("<I", table, i * LINE_SIZE + LINE_HEAD)[0]
            n = 0
            while u and n < MAX_UNITS:
                head = self.conn.read_bytes(u, UNIT_NEXT + 4)      # vtable, flags and next in one read
                name, _dti = self.class_of(u, struct.unpack_from("<I", head)[0])
                out.append((i, u, name or "?", struct.unpack_from("<I", head, UNIT_FLAGS)[0] & 7))
                u = struct.unpack_from("<I", head, UNIT_NEXT)[0]
                n += 1
        return out

    def filter_line(self) -> Optional[int]:
        """The line the room's own filters are on."""
        for line, u, _name, state in self.walk():
            if state in (3, 4):
                continue
            _n, dti = self.class_of(u)
            if self._is_filter(dti):
                return line
        return None

    # ------------------------------------------------------------------ setup
    def _ready(self) -> bool:
        b = self.b
        if self.conn is not b.conn:
            self.conn, self.stubs, self.units, self.pending, self.kill_queue = b.conn, None, {}, None, []
        if self.conn is None:
            return False
        saver = b._ensure_hook()
        if saver is None:
            self.error = "the game-thread routine isn't ready"
            return False
        if self.stubs is None:
            add = rebase(self.conn, SUNIT_ADD)
            if self.conn.read_bytes(add, len(SUNIT_ADD_BYTES)) != SUNIT_ADD_BYTES:
                self.error = "unexpected game code at sUnit::add"
                return False
            for name, (dti, _vt) in CLASSES.items():
                got = self._cstr(self._u32(rebase(self.conn, dti) + 4))
                if got != name:
                    self.error = f"unexpected class at {dti:#x}: {got!r}"
                    return False
            self.stubs = self.conn.alloc_code(0x80)
            self.new_add_bytes = _stub_new_add(rebase(self.conn, SUNIT_PTR), add)
            self.conn.write_code(self.stubs, self.new_add_bytes)
            self.conn.write_code(self.stubs + 0x40, STUB_KILL)
            probe_log.info("Filters: stubs at %#x.", self.stubs)
        return True

    # ------------------------------------------------------------------ requests
    def start(self, effect: str) -> bool:
        """Ask for an effect's filter. False = can't (self.error says why)."""
        if effect not in EFFECTS:
            self.error = f"no such effect {effect}"
            return False
        if not self._ready():
            return False
        if effect in self.units or effect in self.borrowed or self.pending:
            self.error = "already running"
            return False
        # 2026-12-20 16:24 (his /filtertest lines, Trophy Room): the room's own filter line already
        # holds a uFishEyeFilter, a uTVNoiseFilter, a uColorCorrectFilter and a uColorFog, all drawn by
        # the game; ours (made new) were never drawn (their unit flags kept bit 31). So the room's own
        # filter is used when there is one: its values are changed, and put back afterwards.
        cls = EFFECTS[effect][0]
        own = self.room_filter(cls)
        if own:
            saved = []
            writes = list(EFFECTS[effect][1])
            for off, data in writes:
                saved.append((off, self.conn.read_bytes(own + off, len(data))))
                self.conn.write_bytes(own + off, data)
            self.borrowed[effect] = (own, saved, self.b.current_room)
            probe_log.info("Filters: %s on the room's own %s at %#x (was %s).", effect, cls, own,
                           " ".join(f"+{o:x}={d.hex()}" for o, d in saved))
            return True
        line = self.filter_line()
        if line is None:
            self.error = "no filter line in this room"
            return False
        saver = self.b.autosaver
        if not saver.call_ready():
            # (2026-12-20 15:12: a finished call of another part counts as free - it stays "done"
            # after it was read, so asking for "done and ours" made it always busy)
            self.error = "the game thread is busy"
            return False
        dti = rebase(self.conn, CLASSES[cls][0])
        saver.request_call_at(self.stubs, self.new_add_bytes, dti, (line,))
        self.pending = (effect, time.time())
        probe_log.info("Filters: %s requested (%s on line %d).", effect, cls, line)
        return True

    def room_filter(self, cls: str) -> Optional[int]:
        """The room's own live filter of this class (not one of ours)."""
        mine = set(self.units.values())
        for _line, u, name, state in self.walk():
            if name == cls and state == 2 and u not in mine:
                return u
        return None

    def stop(self, effect: Optional[str] = None):
        """Remove one effect's filter (or all); a borrowed room filter gets its values back."""
        for e in [effect] if effect else list(self.borrowed):
            own, saved, room = self.borrowed.pop(e, (None, [], None))
            if own:
                try:
                    # only in the same room: a new room makes its filters again with its own values
                    if room == self.b.current_room and self.class_of(own)[0] == EFFECTS[e][0]:
                        for off, data in saved:
                            self.conn.write_bytes(own + off, data)
                except Exception:
                    pass
        for e in [effect] if effect else list(self.units):
            unit = self.units.pop(e, None)
            if unit:
                self.kill_queue.append(unit)

    def active(self, effect: str) -> bool:
        return (effect in self.units or effect in self.borrowed
                or (self.pending is not None and self.pending[0] == effect))

    def tick(self):
        """Called every bridge tick: finishes a creation, sets its values, runs queued kills."""
        if self.conn is None or self.conn is not self.b.conn or self.stubs is None:
            return
        saver = self.b.autosaver
        if saver is None:
            return
        if self.pending is not None:
            effect, since = self.pending
            if saver.call_done() and getattr(saver, "last_func", None) == self.stubs:
                unit = saver.call_result()
                self.pending = None
                name, _dti = self.class_of(unit) if unit else (None, None)
                if not unit or name != EFFECTS[effect][0]:
                    log.warning("In-game %s: the filter wasn't made (got %r).", effect, name)
                    return
                self.units[effect] = unit
                for off, data in EFFECTS[effect][1]:
                    self.conn.write_bytes(unit + off, data)
                probe_log.info("Filters: %s made at %#x: %s", effect, unit,
                               self.conn.read_bytes(unit, 0xD0).hex())
            elif time.time() - since > 10:
                self.pending = None
                log.warning("In-game %s: no answer from the game thread.", effect)
            return
        if self.kill_queue and saver.call_ready():
            unit = self.kill_queue.pop(0)
            try:
                saver.request_call_at(self.stubs + 0x40, STUB_KILL, unit, ())
                probe_log.info("Filters: removing %#x.", unit)
            except Exception as exc:
                log.warning("In-game filter couldn't be removed (%s).", exc)


class GameFilterEffect:
    """A room trap shown with the game's own filter (RoomEffect interface: apply / suspend /
    resume / remove). apply() is False when the game can't do it here; the caller then uses the
    screen version."""

    def __init__(self, bridge_getter, effect: str):
        self.bridge_getter = bridge_getter
        self.effect = effect

    def _filters(self) -> Optional[Filters]:
        b = self.bridge_getter()
        return b.filters() if b is not None else None

    def apply(self) -> bool:
        f = self._filters()
        if f is None:
            return False
        ok = f.start(self.effect)
        if not ok:
            log.info("In-game %s not possible here (%s).", self.effect, f.error)
        return ok

    def suspend(self):
        pass                                  # in the game itself: nothing to hide when alt-tabbed

    def resume(self):
        pass

    def remove(self):
        f = self._filters()
        if f is not None:
            f.stop(self.effect)


class FallbackEffect:
    """The in-game filter when it works, else the screen version (logged which one ran)."""

    def __init__(self, game: GameFilterEffect, screen):
        self.game, self.screen = game, screen
        self.using = None

    def apply(self) -> bool:
        if self.game.apply():
            self.using = self.game
            return True
        if self.screen is not None and self.screen.apply():
            self.using = self.screen
            return True
        return False

    def suspend(self):
        if self.using is not None:
            self.using.suspend()

    def resume(self):
        if self.using is not None:
            self.using.resume()

    def remove(self):
        if self.using is not None:
            self.using.remove()
        self.using = None


class UnitWatch:
    """Research (2026-12-20: the Crypt's blood-on-the-camera moment): logs which unit classes appear
    and go, line by line, once a second while on (/unitwatch on)."""

    def __init__(self, filters: Filters):
        self.f = filters
        self.on = False
        self.last: Optional[Dict[Tuple[int, str], int]] = None
        self.t = 0.0

    def tick(self, now: float):
        if not self.on or self.f.conn is None or now - self.t < 1.0:
            return
        self.t = now
        try:
            counts: Dict[Tuple[int, str], int] = {}
            for line, _u, name, state in self.f.walk():
                if state not in (3, 4):
                    counts[(line, name)] = counts.get((line, name), 0) + 1
        except Exception:
            return
        if self.last is not None:
            changes = []
            for key in sorted(set(counts) | set(self.last)):
                a, b = self.last.get(key, 0), counts.get(key, 0)
                if a != b:
                    changes.append(f"line {key[0]} {key[1]} {a}->{b}")
            if changes:
                probe_log.info("Units: %s", "; ".join(changes[:40]))
        self.last = counts


GAME_PTR = 0x00CF2F28          # the game object (state words at +0x20..+0x30)
WEAPON_FIELDS = (0xFF8, 0xFFC, 0x1004, 0x11D0)   # kind?, ammo, ammo per shot, flags (bit 1 = unlimited)


class GameProbe:
    """Research (2026-12-21, test build): /probe on - for 3 minutes, every 0.2 s, logs changes in
    - every weapon unit (class name has "Wep"/"wep"): +0xFF8, +0xFFC ammo, +0x1004 per shot,
      +0x11D0 flags (0x6B6F40 skips the ammo subtract while bit 1 is set) - for the Samurai Edge
      and the bonus launcher's unlimited ammo;
    - the Tyrant / Lisa units (uEm0b / uEm0a): line and unit flags (+0xC);
    - the game object's state words (+0x20..+0x30) - to find "Jill has no control".
    Also logs every unit class once at the start."""

    def __init__(self, filters: Filters):
        self.f = filters
        self.until = 0.0
        self.t = 0.0
        self.last: Dict[str, str] = {}
        self.listed = False

    def start(self, seconds: float = 180.0):
        self.until = time.time() + seconds
        self.last = {}
        self.listed = False

    def stop(self):
        self.until = 0.0

    def tick(self, now: float):
        if now > self.until or self.f.conn is None or now - self.t < 0.2:
            return
        self.t = now
        try:
            units = self.f.walk()
        except Exception:
            return
        if not self.listed:
            self.listed = True
            names: Dict[str, int] = {}
            for _line, _u, name, state in units:
                if state not in (3, 4):
                    names[name] = names.get(name, 0) + 1
            probe_log.info("Probe: units %s", ", ".join(f"{n}x{c}" for n, c in sorted(names.items())))
        seen = {}
        for line, u, name, state in units:
            low = name.lower()
            try:
                if "wep" in low or "weapon" in low:
                    vals = [self.f._u32(u + off) for off in WEAPON_FIELDS]
                    seen[f"{name}@{u:#x}"] = "ff8=%d ammo=%d per_shot=%d flags=%#x" % tuple(
                        v if i != 1 else struct.unpack("<i", struct.pack("<I", v))[0] for i, v in enumerate(vals))
                elif name == "uBhdGUI_CountDownTimer":
                    # 2026-12-21: the self-destruct countdown - which words of the countdown's
                    # screen object change while it runs (to find the timer and its switch)
                    raw = self.f.conn.read_bytes(u + 0x30, 0x200)
                    words = struct.unpack("<128I", raw)
                    prev = getattr(self, "_cd_prev", None)
                    if prev is not None and prev[0] == u:
                        changed = [f"+{0x30 + i * 4:#x}={w:#x}" for i, (w, o) in enumerate(zip(words, prev[1])) if w != o]
                        if changed:
                            seen[f"{name}@{u:#x} changed"] = " ".join(changed[:24])
                    self._cd_prev = (u, words)
                elif name in ("uEm0b", "uEm0a"):
                    seen[f"{name}@{u:#x}"] = "line=%d state=%d flags=%#x" % (line, state, self.f._u32(u + UNIT_FLAGS))
            except Exception:
                continue
        try:
            game = self.f._u32(rebase(self.f.conn, GAME_PTR))
            if game:
                words = struct.unpack("<5I", self.f.conn.read_bytes(game + 0x20, 20))
                seen["game+20..30"] = " ".join(f"{w:#x}" for w in words)
        except Exception:
            pass
        for key, val in seen.items():
            if self.last.get(key) != val:
                probe_log.info("Probe: %s %s", key, val)
        for key in set(self.last) - set(seen):
            probe_log.info("Probe: %s gone", key)
        self.last = seen


class LimitedAmmo:
    """2026-12-21 (TessarionAM: the Samurai Edge "with 15 bullets not infinite"): the game's bonus guns
    are unlimited by bit 1 of the weapon's flags (+0x11D0) - the shot code at 0x6B6F40 skips the
    ammo subtract while it's set. /probe at 15:01:56: the Samurai Edge is uWep1b, flags 0xA, ammo 4
    (= the 4 the client gave), 1 round per shot; the Handgun (uWep12) has 0x8 and counted down.
    Every half second, a weapon with that bit and a real per-shot cost gets the bit cleared, so it
    uses its rounds like any gun. (Knives cost 0 per use and are left alone.)"""
    UNLIMITED = 0x2

    def __init__(self, filters: Filters):
        self.f = filters
        self.t = 0.0
        self.done = set()

    def tick(self, now: float):
        bridge = self.f.b
        conn = bridge.conn
        if conn is None or now - self.t < 0.5:
            return
        self.t = now
        units = bridge.game_units()
        for _line, u, name, state in units:
            if state in (3, 4) or "wep" not in name.lower():
                continue
            try:
                flags = struct.unpack("<I", conn.read_bytes(u + 0x11D0, 4))[0]
                per_shot = struct.unpack("<I", conn.read_bytes(u + 0x1004, 4))[0]
                if flags & self.UNLIMITED and 1 <= per_shot < 100:
                    conn.write_bytes(u + 0x11D0, struct.pack("<I", flags & ~self.UNLIMITED))
                    if u not in self.done:
                        self.done.add(u)
                        probe_log.info("Limited ammo: %s@%#x flags %#x -> %#x", name, u, flags,
                                       flags & ~self.UNLIMITED)
            except Exception:
                continue
