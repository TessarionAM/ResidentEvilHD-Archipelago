"""Strength Upgrade and Climbing Gear (options, TessarionAM 2026-12-22: "on top of the gun license I want you
to add climbing gear and strength upgrade").

Where the game starts a push or a climb:
  * push: uObject04's update, 0x68D67F "test eax, eax / je done" - the last tests before Jill starts to
    push (0x6A5340, its only caller). Turning the je into a jmp means no push ever starts. She still leans
    against the object, as she does in the game against one that can't move that way.
  * climb: the room areas' jump table (0x46BB30), entry 7. Pointing it at the table's own "nothing
    happens" answer (0x46B4BB, entry 2) means the action button does nothing at the spot.
  * climb by walking up to something (2026-12-22, TessarionAM climbed the Art Room's chest without the Gear):
    0x69F250 looks at what stands in front of Jill and answers 1 up a fixed ledge, 2 down one, 3 up onto a
    movable object, 4 down from it, 0 nothing. LEDGE_JUMP skips answer 1 the way the game does when the ledge
    is too far away. OBJECT_UP leaves with 0 before the game notes the object as the one Jill stands on; any
    later and the next step would start the climb down on flat ground. The ways down always work.
  * twice as fast (a second Strength Upgrade, TessarionAM 2026-12-24 23:55): while Jill pushes, the object moves by a
    table of distances that follows the frames of her movement (0x68D6E0). At 0x68D810 our code doubles the distance
    and has her movement play twice as fast (+0x1010, which every new movement sets back to 1), so both stay together.
Each is a single write, so the game never sees half a change. The ladders are doors: game_bridge._lock_tick
keeps those shut (data.ABILITY_LOCKS).
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

PUSH_JUMP = 0x0068D681                                  # 74 4D (je) <-> EB 4D (jmp)
CLIMB_ENTRY = 0x0046BB30 + 7 * 4
CLIMB, NOTHING = 0x0046B631, 0x0046B4BB
LEDGE_JUMP = 0x0069F6C9                                 # 74 49 (je) <-> EB 49 (jmp)
OBJECT_UP = 0x0069F744                                  # 8B 8A (mov ecx, [edx+0FC4h]) <-> EB 5E (jmp 0x69F7A4)

# Rooms with something to push / climb (the game's own lists, 2026-12-22): where Jill is told, once each.
PUSH_ROOMS = frozenset({0x107, 0x108, 0x10F, 0x117, 0x202, 0x205, 0x20C, 0x20F, 0x215, 0x217, 0x306, 0x400,
                        0x406, 0x40D, 0x507})
CLIMB_ROOMS = frozenset({0x107, 0x215, 0x216, 0x301, 0x302, 0x400, 0x406, 0x40D, 0x411, 0x500,
                         0x507})
PUSHED, PUSHED_CODE = 0x0068D810, bytes.fromhex("f30f594e1c")       # mulss xmm1,[esi+1Ch]: distance x time; edi = Jill
SPEED = 0x1010


def fast_code(at: int, back: int) -> bytes:
    c = PUSHED_CODE + b"\xf3\x0f\x58\xc9"                                  # addss xmm1, xmm1
    c += b"\xc7\x87" + struct.pack("<If", SPEED, 2.0)
    return c + b"\xe9" + struct.pack("<i", back - (at + len(c) + 5))


class FastPush:
    """Its own hook: it also works in a seed where Jill can push from the start."""
    def __init__(self, conn):
        self.conn, self.jump, self.on = conn, None, None

    def install(self):
        now = self.conn.read_bytes(rebase(self.conn, PUSHED), 5)
        if now == PUSHED_CODE:
            return
        if now[:1] != b"\xe9":
            raise RuntimeError(f"unexpected game code at {PUSHED:#x}")
        self.jump = now                                                       # an earlier client's

    def set(self, on: bool):
        if on == self.on:
            return
        at = rebase(self.conn, PUSHED)
        if on and self.jump is None:
            base = self.conn.alloc_code(0x40)
            self.conn.write_bytes(base, fast_code(base, at + 5))
            self.jump = b"\xe9" + struct.pack("<i", base - (at + 5))
        want = self.jump if on else PUSHED_CODE
        if self.conn.read_bytes(at, 5) != want:
            self.conn.write_code(at, want)
        if on:
            log.info("Jill pushes twice as fast.")
        self.on = on


class Abilities:
    def __init__(self, conn):
        self.conn = conn
        self.state = None

    def install(self):
        jump = self.conn.read_bytes(rebase(self.conn, PUSH_JUMP) - 2, 4)
        entry = struct.unpack("<I", self.conn.read_bytes(rebase(self.conn, CLIMB_ENTRY), 4))[0]
        if jump not in (b"\x85\xc0\x74\x4d", b"\x85\xc0\xeb\x4d"):
            raise RuntimeError(f"unexpected game code at {PUSH_JUMP:#x}")
        if entry not in (rebase(self.conn, CLIMB), rebase(self.conn, NOTHING)):
            raise RuntimeError(f"unexpected value at {CLIMB_ENTRY:#x}")
        for at, before, codes, after in ((LEDGE_JUMP, b"\x85\xc0", (b"\x74", b"\xeb"), b"\x49"),
                                         (OBJECT_UP, b"\x75\x46", (b"\x8b\x8a", b"\xeb\x5e"), b"\xc4\x0f")):
            size = len(before) + len(codes[0]) + len(after)
            if self.conn.read_bytes(rebase(self.conn, at) - len(before), size) not in [before + c + after for c in codes]:
                raise RuntimeError(f"unexpected game code at {at:#x}")

    def set(self, push: bool, climb: bool):
        """What Jill can do now."""
        if (push, climb) == self.state:
            return
        self._put(PUSH_JUMP, b"\x74" if push else b"\xeb")
        self._put(CLIMB_ENTRY, struct.pack("<I", rebase(self.conn, CLIMB if climb else NOTHING)))
        self._put(LEDGE_JUMP, b"\x74" if climb else b"\xeb")
        self._put(OBJECT_UP, b"\x8b\x8a" if climb else b"\xeb\x5e")
        self.state = (push, climb)
        log.info("Jill can push: %s, climb: %s.", "yes" if push else "no", "yes" if climb else "no")

    def _put(self, at: int, data: bytes):
        at = rebase(self.conn, at)
        if self.conn.read_bytes(at, len(data)) != data:
            self.conn.write_code(at, data)
