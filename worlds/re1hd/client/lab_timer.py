"""The Laboratory's self-destruct never happens (TessarionAM 2026-12-25 17:30: "We need to make sure the timer goes and labs
does not self destruct"). His seed had the lab's door passwords on the Heliport, with bosses left to beat.

The game's clock is the float at [0xCF2FC8] + 0x664, thirtieths of a second, taken down in one place (0x48AD0B) wherever Jill
is. The scene in the Passage to Heliport sets it to 5400 (three minutes: 0x659D20 and four more), and so does riding the
Heliport Elevator (0x4CB2B0). At 0 the Heliport's event kills her (0x62E3D8).

So it stands still: the jump at 0x48ACF6 (over the taking down, while the game waits) is made to always be taken. That holds
without the client too. A save with less than HOLD on it is put back to three minutes. Only after the Signal Rockets it runs,
down to FLOOR: in the last fight Brad drops the rocket
launcher once it is under 900 (0x62F878), and over 900 when they are fired is what brings the Tyrant (0x62E794).
It isn't shown: 0x4F9A50(1) turns the display on, and its jump at 0x4F9A7D is made to always take the "off" side.
"""
import struct

from .enemy_rando import rebase

OWNER, CLOCK = 0x00CF2FC8, 0x664
FULL, HOLD, FLOOR = 5400.0, 4500.0, 400.0
SHOW_SITE, SHOWN, HIDDEN = 0x004F9A7D, b"\x74\x18", b"\xeb\x18"
RUN_SITE, RUNS, STOPPED = 0x0048ACF6, b"\x75\x29", b"\xeb\x29"
SCREENS, DISPLAY, DISPLAY_BITS = 0x00CF30D8, 0x3C, 0xC00               # [[SCREENS] + DISPLAY] + 0xC: drawn, updated
ROOMS = frozenset({0x500, 0x501, 0x50D, 0x303})                        # where a clock at 0 counts too


def held(now: float, room, fired: bool):
    """What the clock is to be set to, or None to leave it."""
    if now <= 0 and room not in ROOMS:                                 # never started: it goes down from 0 all game
        return None
    if fired:
        return FLOOR if now < FLOOR else None
    return FULL if now < HOLD else None


class LabTimer:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        for site, known in ((SHOW_SITE, (SHOWN, HIDDEN)), (RUN_SITE, (RUNS, STOPPED))):
            if self.conn.read_bytes(rebase(self.conn, site), 2) not in known:
                raise RuntimeError(f"unexpected game code at {site:#x}")

    def run(self, on: bool):
        site, want = rebase(self.conn, RUN_SITE), RUNS if on else STOPPED
        if self.conn.read_bytes(site, 2) != want:
            self.conn.write_code(site, want)

    def normal(self):
        """As the game has it (another game's save)."""
        self.run(True)
        self.show(True)

    def _ptr(self, at: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(at, 4))[0]

    def show(self, on: bool):
        site, want = rebase(self.conn, SHOW_SITE), SHOWN if on else HIDDEN
        if self.conn.read_bytes(site, 2) == want:
            return
        self.conn.write_code(site, want)
        screens = 0 if on else self._ptr(rebase(self.conn, SCREENS))
        display = self._ptr(screens + DISPLAY) if screens else 0
        if display:                                                    # it was up already
            bits = self._ptr(display + 0xC)
            if bits & DISPLAY_BITS:
                self.conn.write_bytes(display + 0xC, struct.pack("<I", bits & ~DISPLAY_BITS))

    def tick(self, room, fired: bool):
        self.show(False)
        self.run(fired)
        owner = self._ptr(rebase(self.conn, OWNER))
        if not owner:
            return None
        to = held(struct.unpack("<f", self.conn.read_bytes(owner + CLOCK, 4))[0], room, fired)
        if to is not None:
            self.conn.write_bytes(owner + CLOCK, struct.pack("<f", to))
        return to
