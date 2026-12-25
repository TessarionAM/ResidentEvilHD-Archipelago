"""
Heliport lift back down (TessarionAM, 2026-12-20: "Lets work on building the heliport lift").

The lift from the Passage to Heliport (0x501) through the Heliport Elevator (0x50D) takes Jill up to
the Heliport (0x303) once; after that the game only says the elevator isn't working (TessarionAM's
seed, 2026-12-16 20:18), so going up without the Signal Rockets stranded the player.

Same way as the Lab Entrance lift (client/lab_lift.py): when a message has been on screen
(game state +0x30 = 4) with Jill at the lift - near where the lift puts her down, door_data's
Heliport arrival from 0x50D at (-644, -516) - and it closes, the client takes her down to the
Passage to Heliport with a room jump (arrival from the Heliport Elevator). Only without the Signal
Rockets: with them, the Heliport is where the game ends.
"""
from typing import Optional, Tuple

HELIPORT, PASSAGE_TO_HELIPORT, HELIPORT_ELEVATOR = 0x303, 0x501, 0x50D
TALKING = 4
LIFT_SPOT = (-643.99, -515.91)   # (x, z): the Heliport's arrival spot from the lift (door_data)
LIFT_RADIUS = 200.0              # TessarionAM's test 2026-12-20 12:13:50: message at (-620, -530)
# 2026-12-20 12:16 (TessarionAM): "now I cant back up. We need this lift to go both ways." After the
# first ride the bottom lift only shows a message too - seen at (-1164, -517), (-1063, -422),
# (-1168, -496), all near the Passage's arrival spot from the lift (-1144, -494). The first ride
# showed no message there, so a message at the bottom lift always means "take her up".
# Not before the Fuse Unit is in, though (TessarionAM 2026-12-24: "the interact should only take you up if the fuse
# unit is installed"): the panel there has a message of its own. FUSE_IN = type 1 flag 0x146, which the game turns on
# when item 97 is used on it (0x65AF70), together with the lift's own lock.
FUSE_IN = (0x244, 6)             # (flag byte, bit)
BOTTOM_SPOT = (-1143.90, -493.51)
BOTTOM_RADIUS = 150.0
MIN_TALK = 0.4


def _near(pos, spot, radius) -> bool:
    if not pos:
        return False
    x, _, z = pos
    return (x - spot[0]) ** 2 + (z - spot[1]) ** 2 <= radius ** 2


def at_lift(pos: Optional[Tuple[float, float, float]]) -> bool:
    return _near(pos, LIFT_SPOT, LIFT_RADIUS)


def at_bottom_lift(pos: Optional[Tuple[float, float, float]]) -> bool:
    return _near(pos, BOTTOM_SPOT, BOTTOM_RADIUS)


class HeliportLiftWatch:
    """Fed every client tick; True once, when a message has just closed at the lift in `room`
    (the Heliport: going down; the Passage to Heliport: going up)."""

    def __init__(self, room: int = HELIPORT, near=at_lift):
        self.room, self.near = room, near
        self.since: Optional[float] = None

    def update(self, room: Optional[int], state: int, pos, now: float) -> bool:
        if room != self.room:
            self.since = None
            return False
        if state == TALKING:
            if self.since is None and self.near(pos):
                self.since = now
            return False
        started, self.since = self.since, None
        return started is not None and now - started >= MIN_TALK and self.near(pos)
