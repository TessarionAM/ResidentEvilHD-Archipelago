"""
Lab Entrance lift after the Tyrant (v0.9.36, 2026-12-17).

After the Tyrant fight the Lab Entrance (0x500) lift no longer goes up to the Fountain (0x305):
the game shows "There's no need to go back." instead. In a randomiser the player may still need
the mansion, so the client takes Jill to Jessica's Tomb with a room jump (client/room_jump.py) once she
has read that message at the lift.

How the client sees the message (TessarionAM's test, log 21_01_36, 2026-12-17 21:01):
  * Jill at the lift: (182, 4, 306).
  * While the message was on screen (21:01:52.5 - 21:01:55.0), the game state ([0xCF2F28])
    showed +0x30 = 4 and +0x28 = 2 (both 0 otherwise), and +0x2C bit 0x20 was cleared.
  * Opening the inventory changes only +0x34 (to 3); walking past things only flickers +0x2C.
So "+0x30 is 4 with Jill at the lift" is the lift message. When it goes back to 0 with Jill still
in the Lab Entrance at the lift, the room jump is armed; it fires once Jill can move again.

Not used: uEventR500's two message events (0x659A10, events 100/101). A hook on them (20:43
build) never fired at the lift - they belong to other spots in the room.
"""
from typing import Optional, Tuple

LAB_ENTRANCE, FOUNTAIN, TOMB = 0x500, 0x305, 0x315
# TessarionAM 2026-12-24: the Fountain is a dead end by then (its way up is down), so the lift now takes Jill to the
# other end, the lift in Jessica's Tomb, and that one takes her straight back to the Lab Entrance. Only while the game
# itself keeps the Lab Entrance's lift shut: flag (1, 0xD7), on from the Main Laboratory's first scene (0x4C7014,
# 0x4C736B). Before that the tomb's lift goes to the Fountain, so the two medals are still needed.
LIFT_SHUT = (0x236, 7)
TOMB_LIFT = {"305-315@315": ["305-500", "500"]}          # like a shuffled door (client/door_shuffle_client.py)
TALK_STATE = 0x30            # game state +0x30: 4 while a message is on screen (21:01 test)
TALKING = 4
LIFT_SPOT = (182.0, 306.0)   # (x, z) where Jill stood to use the lift (21:01 test)
LIFT_RADIUS = 80.0           # around the lift's front; nothing else to use this close
MIN_TALK = 0.4               # seconds the message must have been up (not a one-tick flicker)


def at_lift(pos: Optional[Tuple[float, float, float]]) -> bool:
    if not pos:
        return False
    x, _, z = pos
    return (x - LIFT_SPOT[0]) ** 2 + (z - LIFT_SPOT[1]) ** 2 <= LIFT_RADIUS ** 2


class LiftWatch:
    """Fed every client tick; True once, when the lift message has just closed at the lift."""

    def __init__(self):
        self.since: Optional[float] = None       # when the message came up at the lift

    def update(self, room: Optional[int], state: int, pos, now: float) -> bool:
        if room != LAB_ENTRANCE:
            self.since = None
            return False
        if state == TALKING:
            if self.since is None and at_lift(pos):
                self.since = now
            return False
        started, self.since = self.since, None
        return started is not None and now - started >= MIN_TALK and at_lift(pos)
