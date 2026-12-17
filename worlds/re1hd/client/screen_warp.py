"""
Screen-warp fun traps (TessarionAM, 2026-12-16), each for one room (see screen_colour.RoomEffect):
  * Upside Down Trap: the picture is turned upside down (rotated 180 degrees, like a camera
    mounted the wrong way up).
  * Mirror Trap: the picture is mirrored left to right.
  * 1996 Trap: the picture is squeezed to 4:3 with black bars, drops to a 320x240 look, and gets
    CRT scanlines.

How: the client puts a click-through, always-on-top window exactly over the game's picture.
About 30 times a second it copies the game's picture from the screen (GDI BitBlt) and draws it
back changed (StretchBlt can mirror and rescale). The window is excluded from screen capture
(SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE, Windows 10 2004+), so the copy never contains
the window itself; where that isn't supported the trap doesn't run. Input still goes to the game:
the window never takes focus and lets clicks through. The game itself isn't touched.

Needs a windowed or borderless game (an overlay can't cover exclusive fullscreen).
Pure ctypes; off Windows start() returns False. geometry helpers are pure and tested.
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("RE1HDClient")

FPS = 30
RETRO_W, RETRO_H = 320, 240              # the "1996" resolution
SCANLINE_PERIOD = 4                      # px: 1 dark line in every 4 (on the final picture)
SCANLINE_LEVEL = 0x90                    # brightness kept on a dark line (of 0xFF)
UPSIDE_DOWN, RETRO_1996, MIRROR = "upside_down", "1996", "mirror"
CAPTURE_EXCLUSION_BUILD = 19041          # Windows 10 2004: first with WDA_EXCLUDEFROMCAPTURE


def supported() -> bool:
    """These traps need Windows 10 2004 (build 19041) or newer; older PCs get a substitute trap."""
    import sys
    if sys.platform != "win32":
        return False
    try:
        return sys.getwindowsversion().build >= CAPTURE_EXCLUSION_BUILD
    except Exception:
        return False


def box_4_3(w: int, h: int):
    """(x, y, bw, bh): the biggest 4:3 box centred in a w x h picture."""
    bw = min(w, h * 4 // 3)
    bh = min(h, bw * 3 // 4)
    return (w - bw) // 2, (h - bh) // 2, bw, bh


def _prototypes(ctypes, wintypes, user32, gdi32):
    """64-bit safe signatures (handles as pointers; see vignette.py for why)."""
    H = wintypes.HANDLE
    I = ctypes.c_int
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       I, I, I, I, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE,
                                       wintypes.LPVOID]
    user32.GetDC.restype, user32.GetDC.argtypes = wintypes.HDC, [wintypes.HWND]
    user32.ReleaseDC.restype, user32.ReleaseDC.argtypes = I, [wintypes.HWND, wintypes.HDC]
    user32.ShowWindow.restype, user32.ShowWindow.argtypes = wintypes.BOOL, [wintypes.HWND, I]
    user32.DestroyWindow.restype, user32.DestroyWindow.argtypes = wintypes.BOOL, [wintypes.HWND]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, I, I, I, I, wintypes.UINT]
    user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
    user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.IsWindow.restype, user32.IsWindow.argtypes = wintypes.BOOL, [wintypes.HWND]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.restype, user32.TranslateMessage.argtypes = wintypes.BOOL, [ctypes.c_void_p]
    user32.DispatchMessageW.restype, user32.DispatchMessageW.argtypes = ctypes.c_ssize_t, [ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = wintypes.HDC, [wintypes.HDC]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, I, I]
    gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = H, [wintypes.HDC, H]
    gdi32.DeleteObject.restype, gdi32.DeleteObject.argtypes = wintypes.BOOL, [H]
    gdi32.DeleteDC.restype, gdi32.DeleteDC.argtypes = wintypes.BOOL, [wintypes.HDC]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [wintypes.HDC, I, I, I, I, wintypes.HDC, I, I, wintypes.DWORD]
    gdi32.StretchBlt.restype = wintypes.BOOL
    gdi32.StretchBlt.argtypes = [wintypes.HDC, I, I, I, I, wintypes.HDC, I, I, I, I, wintypes.DWORD]
    gdi32.SetStretchBltMode.restype, gdi32.SetStretchBltMode.argtypes = I, [wintypes.HDC, I]
    gdi32.PatBlt.restype = wintypes.BOOL
    gdi32.PatBlt.argtypes = [wintypes.HDC, I, I, I, I, wintypes.DWORD]
    gdi32.CreateSolidBrush.restype, gdi32.CreateSolidBrush.argtypes = H, [wintypes.DWORD]


SRCCOPY, BLACKNESS, DEST_AND_BRUSH = 0x00CC0020, 0x00000042, 0x00A000C9   # DPa
COLORONCOLOR, HALFTONE = 3, 4


class ScreenWarp:
    """The overlay for one mode. apply/suspend/resume/remove = the RoomEffect interface."""

    def __init__(self, mode: str, get_pid):
        self.mode = mode
        self.get_pid = get_pid
        self._thread = None
        self._stop = threading.Event()
        self._visible = threading.Event()
        self._started = threading.Event()
        self._ok = False

    # --- RoomEffect interface ---
    def apply(self) -> bool:
        if not supported():
            return False
        try:
            import ctypes  # noqa: F401
            from .window_mode import find_game_window
        except Exception:
            return False
        hwnd = find_game_window(self.get_pid() or 0)
        if not hwnd:
            return False
        self._stop.clear()
        self._visible.set()
        self._started.clear()
        self._thread = threading.Thread(target=self._run, args=(hwnd,), name=f"RE1HD {self.mode}", daemon=True)
        self._thread.start()
        self._started.wait(2.0)              # the window is up (or failed) before we answer
        return self._ok

    def suspend(self):
        self._visible.clear()

    def resume(self):
        self._visible.set()

    def remove(self):
        self._stop.set()

    # --- Windows part ---
    def _run(self, game_hwnd):
        import ctypes
        from ctypes import wintypes
        self._ok = False
        try:
            user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
            _prototypes(ctypes, wintypes, user32, gdi32)
            try:                                  # real pixels, whatever Windows' scaling is
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                pass

            def game_rect():
                r = wintypes.RECT()
                user32.GetClientRect(game_hwnd, ctypes.byref(r))
                p = wintypes.POINT(0, 0)
                user32.ClientToScreen(game_hwnd, ctypes.byref(p))
                return p.x, p.y, r.right - r.left, r.bottom - r.top

            gx, gy, w, h = game_rect()
            if w <= 0 or h <= 0:
                raise OSError("game window has no picture")
            WS_EX = 0x80000 | 0x20 | 0x8 | 0x80 | 0x8000000     # LAYERED|TRANSPARENT|TOPMOST|TOOLWINDOW|NOACTIVATE
            hwnd = user32.CreateWindowExW(WS_EX, "STATIC", f"RE1HD {self.mode}", 0x80000000,
                                          gx, gy, w, h, None, None, None, None)
            if not hwnd:
                raise OSError("CreateWindowEx failed")
            try:
                user32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)      # LWA_ALPHA, fully opaque
                if not user32.SetWindowDisplayAffinity(hwnd, 0x11):     # WDA_EXCLUDEFROMCAPTURE
                    raise OSError("this Windows can't keep the overlay out of the screen copy")
                screen = user32.GetDC(None)
                mem = gdi32.CreateCompatibleDC(screen)
                bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
                old = gdi32.SelectObject(mem, bmp)
                small = gdi32.CreateCompatibleDC(screen)
                sbmp = gdi32.CreateCompatibleBitmap(screen, RETRO_W, RETRO_H)
                sold = gdi32.SelectObject(small, sbmp)
                dark = gdi32.CreateSolidBrush(SCANLINE_LEVEL * 0x010101)
                self._ok = True
                self._started.set()
                shown = False
                msg = wintypes.MSG()
                while not self._stop.is_set() and user32.IsWindow(game_hwnd):
                    if self._visible.is_set() != shown:
                        shown = self._visible.is_set()
                        user32.ShowWindow(hwnd, 4 if shown else 0)      # SW_SHOWNOACTIVATE / SW_HIDE
                    if shown:
                        nx, ny, nw, nh = game_rect()
                        if (nw, nh) == (w, h):
                            if (nx, ny) != (gx, gy):           # follow the game; never touch the z-order
                                gx, gy = nx, ny                 # (raising it every frame fought the
                                user32.SetWindowPos(hwnd, None, gx, gy, w, h, 0x0014)   # messages: flicker)
                            gdi32.BitBlt(mem, 0, 0, w, h, screen, gx, gy, SRCCOPY)
                            dc = user32.GetDC(hwnd)
                            self._draw(gdi32, dc, mem, small, dark, w, h)
                            user32.ReleaseDC(hwnd, dc)
                    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                        user32.TranslateMessage(ctypes.byref(msg))
                        user32.DispatchMessageW(ctypes.byref(msg))
                    time.sleep(1.0 / FPS)
                gdi32.DeleteObject(dark)
                gdi32.SelectObject(small, sold)
                gdi32.DeleteObject(sbmp)
                gdi32.DeleteDC(small)
                gdi32.SelectObject(mem, old)
                gdi32.DeleteObject(bmp)
                gdi32.DeleteDC(mem)
                user32.ReleaseDC(None, screen)
            finally:
                user32.DestroyWindow(hwnd)
        except Exception:
            log.warning("%s overlay failed", self.mode, exc_info=True)
        finally:
            self._started.set()

    def _draw(self, gdi32, dc, mem, small, dark, w, h):
        if self.mode == UPSIDE_DOWN:
            # negative width and height = turned 180 degrees
            gdi32.StretchBlt(dc, w - 1, h - 1, -w, -h, mem, 0, 0, w, h, SRCCOPY)
            return
        if self.mode == MIRROR:
            gdi32.StretchBlt(dc, w - 1, 0, -w, h, mem, 0, 0, w, h, SRCCOPY)     # left <-> right
            return
        # 1996: shrink to 320x240 (blocky), grow back into a 4:3 box, black bars, scanlines
        x, y, bw, bh = box_4_3(w, h)
        gdi32.SetStretchBltMode(small, HALFTONE)
        gdi32.StretchBlt(small, 0, 0, RETRO_W, RETRO_H, mem, 0, 0, w, h, SRCCOPY)
        gdi32.SetStretchBltMode(mem, COLORONCOLOR)
        gdi32.PatBlt(mem, 0, 0, w, h, BLACKNESS)
        gdi32.StretchBlt(mem, x, y, bw, bh, small, 0, 0, RETRO_W, RETRO_H, SRCCOPY)
        old = gdi32.SelectObject(mem, dark)
        for line in range(y, y + bh, SCANLINE_PERIOD):
            gdi32.PatBlt(mem, x, line, bw, 1, DEST_AND_BRUSH)          # darken one line
        gdi32.SelectObject(mem, old)
        gdi32.BitBlt(dc, 0, 0, w, h, mem, 0, 0, SRCCOPY)
