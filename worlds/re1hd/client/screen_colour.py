"""
Black and White Trap (TessarionAM, 2026-12-16): the screen goes black and white until Jill leaves
the room. It replaces the Danger Flash fun trap; the red flash now plays with the Critical Damage Trap.

How: Windows' Magnification API (Magnification.dll, Windows 8+) applies a colour matrix to the whole
screen - nothing to install, and it works in borderless and windowed mode. The game itself isn't
touched.

Safety (Claude's choices, recorded in the project docs):
  * the colour is put back when Jill reaches another room, when the game closes or loses Jill, after
    MAX_SECONDS at most, and when the client exits (atexit);
  * while another window is in front (alt-tab), the screen is normal; it goes grey again when the
    game is back in front;
  * the client resets the screen colour when it starts, in case it was closed while grey.
"""

import atexit
import ctypes
import logging
import sys
import time
from typing import Optional

log = logging.getLogger("RE1HDClient")

MAX_SECONDS = 300.0          # a room Jill never leaves still ends the effect after 5 minutes

# 5x5 colour matrices, row-vector form [r g b a 1] x M (Magnification API layout).
IDENTITY = (1, 0, 0, 0, 0,
            0, 1, 0, 0, 0,
            0, 0, 1, 0, 0,
            0, 0, 0, 1, 0,
            0, 0, 0, 0, 1)
# Rec. 601 luma weights: every channel gets the same brightness.
GREYSCALE = (0.299, 0.299, 0.299, 0, 0,
             0.587, 0.587, 0.587, 0, 0,
             0.114, 0.114, 0.114, 0, 0,
             0, 0, 0, 1, 0,
             0, 0, 0, 0, 1)


class _MagColorEffect(ctypes.Structure):
    _fields_ = [("transform", ctypes.c_float * 25)]


class ScreenColour:
    """The one place that changes the screen's colour."""

    def __init__(self):
        self._mag = None
        self._ready = False
        self._applied = IDENTITY

    def _load(self) -> bool:
        if self._ready:
            return True
        if sys.platform != "win32":
            return False
        try:
            self._mag = ctypes.WinDLL("Magnification.dll")
            self._mag.MagInitialize.restype = ctypes.c_bool
            self._mag.MagSetFullscreenColorEffect.restype = ctypes.c_bool
            self._mag.MagSetFullscreenColorEffect.argtypes = [ctypes.POINTER(_MagColorEffect)]
            self._ready = bool(self._mag.MagInitialize())
        except (OSError, AttributeError):
            log.debug("Magnification API not available.", exc_info=True)
            self._ready = False
        return self._ready

    def set(self, matrix) -> bool:
        if matrix == self._applied:
            return True
        if not self._load():
            return False
        effect = _MagColorEffect((ctypes.c_float * 25)(*matrix))
        ok = bool(self._mag.MagSetFullscreenColorEffect(ctypes.byref(effect)))
        if ok:
            self._applied = matrix
        return ok

    def reset(self, force: bool = False):
        if force:
            self._applied = None            # write the identity even if we think it's there
        try:
            self.set(IDENTITY)
        except Exception:
            log.debug("Screen colour reset failed.", exc_info=True)


def _foreground_pid() -> int:
    if sys.platform != "win32":
        return 0
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


class GreyEffect:
    """The Black and White Trap's effect, in the RoomEffect interface."""

    def __init__(self, colour: Optional[ScreenColour] = None):
        self.colour = colour or ScreenColour()
        atexit.register(self.colour.reset)

    def apply(self) -> bool:
        return self.colour.set(GREYSCALE)

    def suspend(self):
        self.colour.set(IDENTITY)

    def resume(self):
        self.colour.set(GREYSCALE)

    def remove(self):
        self.colour.reset()


class RoomEffect:
    """One screen effect that lasts until Jill leaves the room (Black and White, Upside Down, 1996).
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


def BlackAndWhiteRoom(colour: Optional[ScreenColour] = None, foreground_pid=_foreground_pid, clock=time.time):
    return RoomEffect("Black and White Trap", GreyEffect(colour), foreground_pid, clock)
