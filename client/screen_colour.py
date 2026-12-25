"""
RoomEffect: one screen effect that lasts until Jill leaves the room (Upside Down, 1996, Mirror,
Motion Blur). The Black and White Trap that used to live here was scrapped (TessarionAM,
2026-12-20 17:47), with its Magnification API colour code.
"""

import ctypes
import logging
import sys
import time
from typing import Optional

log = logging.getLogger("RE1HDClient")

MAX_SECONDS = 300.0          # a room Jill never leaves still ends the effect after 5 minutes


def _foreground_pid() -> int:
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


class RoomEffect:
    """One screen effect that lasts until Jill leaves the room (Upside Down, 1996, Mirror, Motion Blur).
    tick() is called by the client's game loop every 0.1 s. The effect object has apply() -> bool,
    suspend(), resume() and remove().
    Ends: next room; Jill not in a room (death, title, game closed); MAX_SECONDS. While another
    program is in front (alt-tab) the effect is suspended. A second trap of the same kind while one
    runs restarts it in the current room."""

    def __init__(self, name: str, effect, foreground_pid=_foreground_pid, clock=time.time):
        self.name = name
        self.effect = effect
        self.foreground_pid = foreground_pid
        self.clock = clock
        self.room: Optional[int] = None      # the room the trap started in (None = not active)
        self.since = 0.0
        self.suspended = False
        self.on_end = None                   # called once when the effect ends (the client's message)

    @property
    def active(self) -> bool:
        return self.room is not None

    def start(self, room: Optional[int]) -> bool:
        """False = the effect can't run here (the caller shows a fallback)."""
        if room is None:
            return False
        if not self.active and not self.effect.apply():
            return False
        self.room, self.since, self.suspended = room, self.clock(), False
        log.info("%s: on until Jill leaves room 0x%x.", self.name, room)
        return True

    def stop(self, why: str):
        if self.room is not None:
            log.info("%s over (%s).", self.name, why)
            self.room = None
            self.effect.remove()
            done, self.on_end = self.on_end, None
            if done:
                done()

    def tick(self, room: Optional[int], game_pid: int):
        if self.room is None:
            return
        if room is None:
            self.stop("Jill isn't in a room")
        elif room != self.room:
            self.stop("new room")
        elif self.clock() - self.since > MAX_SECONDS:
            self.stop("time limit")
        else:
            behind = bool(game_pid) and self.foreground_pid() not in (0, game_pid)
            if behind and not self.suspended:
                self.effect.suspend()          # alt-tabbed: leave the desktop alone
            elif not behind and self.suspended:
                self.effect.resume()
            self.suspended = behind
