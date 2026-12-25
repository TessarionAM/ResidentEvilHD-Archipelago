"""
On-screen messages for the RE1 HD client.

A small always-on-top, click-through, see-through window that shows short lines over
the game, e.g.
    You found your Shotgun Shells (6).
    You sent Hookshot to Bob.
    Bob sent you Green Herb.
Lines fade after a few seconds. It never touches the game's memory: it is a separate
window drawn on top, so it works in windowed / borderless mode. (An exclusive
full-screen game can cover it.)

If tkinter isn't available, or anything fails, the overlay switches itself off and the
messages stay in the client's log as before - it can never stop the client.
"""
from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from typing import Callable, Optional

log = logging.getLogger("RE1HDClient")

SHOW_SECONDS = 7.0
MAX_LINES = 6
FONT = ("Segoe UI", 15, "bold")
TEXT_COLOUR = {"found": "#ffe08a", "sent": "#9fd3ff", "received": "#a6f0a6", "info": "#ffffff",
               "warning": "#ff9a8a"}
KEY = "#010203"            # this colour is made fully transparent
SCREEN = "__screen__"      # queue marker for show_screen
EXCLUDE = "__exclude__"    # queue marker for exclude_from_capture
FLASH = "__flash__"        # queue marker for show_flash
HUD = "__hud__"            # queue marker for set_hud
TRACKER = "__tracker__"    # queue marker for the Items tracker windows (tracker_window.py)
BANNER = "__banner__"      # queue marker for show_banner
BOARD = "__board__"        # queue marker for show_results
BANNER_FONT = ("Times New Roman", 72, "bold italic")
BANNER_SECONDS = 3.0
HUD_FONT = ("Segoe UI", 20, "bold")
SCREEN_FONT = ("Times New Roman", 54, "italic")
SCREEN_SMALL = ("Times New Roman", 22, "italic")
FADE_SECONDS = 0.8
RESULT_SECONDS = 16


# ---------- text (pure, tested) ----------
WRAP_WIDTH = 880           # px: lines longer than this wrap (TessarionAM, 2026-12-17: text was cut off)
MAX_ROWS = 10              # rows the window has room for (a wrapped message uses more than one)


def wrap_parts(parts, measure, width: int = WRAP_WIDTH):
    """Split a message's (text, colour) parts into rows no wider than width, breaking at spaces
    (a single word wider than a row stays whole). Returns [[(text, colour), ...], ...]."""
    rows, row, used = [], [], 0
    for text, colour in parts:
        words = text.split(" ")
        for n, word in enumerate(words):
            piece = word if n == len(words) - 1 else word + " "
            w = measure(piece)
            if row and used + measure(piece.rstrip()) > width:
                rows.append(row)
                row, used = [], 0
                piece = piece.lstrip()
                w = measure(piece)
            if not piece:
                continue
            if row and row[-1][1] == colour:
                row[-1] = (row[-1][0] + piece, colour)
            else:
                row.append((piece, colour))
            used += w
    if row:
        rows.append(row)
    return rows

def with_quantity(item: str, qty) -> str:
    """qty: an int (shown when above 1), or a str (always shown: a rolled ammo amount, 0.9.35)."""
    if isinstance(qty, str):
        return f"{item} ({qty})"
    return f"{item} ({qty})" if qty and qty > 1 else item


def _quantity(quantity, name: str, finder, location):
    """quantity(name, finder, location) - or quantity(name) for the older one-argument form."""
    try:
        return quantity(name, finder, location)
    except TypeError:
        return quantity(name)


# Archipelago's own item colours (its text client / Kivy client): progression = plum, useful =
# slate blue, trap = salmon, anything else = cyan. 2026-11-15 (TessarionAM): the item's name in
# our on-screen lines uses these; the rest of the line keeps its own colour.
ITEM_COLOUR = {"progression": "#af99ef", "useful": "#6d8be8", "trap": "#fa8072", "filler": "#00eeee"}


def item_colour(flags: Optional[int]) -> str:
    """NetworkItem flags: 1 = progression, 2 = useful, 4 = trap (Archipelago's order: trap,
    then progression, then useful)."""
    flags = flags or 0
    if flags & 4:
        return ITEM_COLOUR["trap"]
    if flags & 1:
        return ITEM_COLOUR["progression"]
    if flags & 2:
        return ITEM_COLOUR["useful"]
    return ITEM_COLOUR["filler"]


def message_parts(args: dict, my_slot: int,
                  item_name: Callable[[int, int], str],
                  player_name: Callable[[int], str],
                  quantity: Callable[[str], Optional[int]]) -> Optional[tuple]:
    """(kind, [(text, colour or None), ...]) for a PrintJSON ItemSend/ItemCheat that involves us,
    else None. None as colour = the line's own colour (by kind); the item's name gets
    item_colour(its flags).

    item_name(item_id, receiving_slot), player_name(slot), quantity(item name in OUR game).
    """
    if args.get("type") not in ("ItemSend", "ItemCheat"):
        return None
    receiving = args.get("receiving")
    net = args.get("item")
    if net is None or receiving is None:
        return None
    if isinstance(net, dict):
        item_id, finder, flags = net.get("item"), net.get("player"), net.get("flags", 0)
        location = net.get("location")
    else:                                   # NetworkItem(item, location, player, flags)
        item_id, finder, location = net[0], net[2], net[1]
        flags = net[3] if len(net) > 3 else 0
    name = item_name(item_id, receiving)
    colour = item_colour(flags)
    if receiving == my_slot and finder == my_slot:
        return "found", [("You found your ", None), (with_quantity(name, _quantity(quantity, name, finder, location)), colour), (".", None)]
    if finder == my_slot:
        return "sent", [("You sent ", None), (name, colour), (f" to {player_name(receiving)}.", None)]
    if receiving == my_slot:
        return "received", [(f"{player_name(finder)} sent you ", None),
                            (with_quantity(name, _quantity(quantity, name, finder, location)), colour), (".", None)]
    return None


def message_for(args: dict, my_slot: int,
                item_name: Callable[[int, int], str],
                player_name: Callable[[int], str],
                quantity: Callable[[str], Optional[int]]) -> Optional[tuple]:
    """(kind, text): message_parts as one plain string (logs, tests)."""
    parts = message_parts(args, my_slot, item_name, player_name, quantity)
    return None if parts is None else (parts[0], "".join(t for t, _c in parts[1]))


# ---------- window ----------

def _make_click_through(hwnd: int) -> None:
    try:
        import ctypes
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x80000, 0x20
        WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80, 0x8000000, 0x8
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT
                              | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
    except Exception:  # not Windows / no ctypes: still shows, just not click-through
        pass


def _look_file():
    from Utils import user_path
    return user_path("re1hd_tracker.json")


def _load_look() -> dict:
    """The Items tracker's own window: opacity in percent, place as tkinter writes it (WxH+X+Y)."""
    import json
    import re
    look = {"opacity": 100, "place": "290x800+40+40", "maps": True, "files": True}
    try:
        with open(_look_file(), encoding="utf-8") as f:
            saved = json.load(f)
        look["opacity"] = min(100, max(0, int(saved["opacity"])))
        if re.fullmatch(r"\d{2,4}x\d{2,4}\+-?\d{1,5}\+-?\d{1,5}", saved["place"]):
            look["place"] = saved["place"]
        for k in ("maps", "files"):
            look[k] = bool(saved.get(k, True))
    except Exception:
        pass
    return look


def _save_look(look: dict) -> None:
    import json
    try:
        with open(_look_file(), "w", encoding="utf-8") as f:
            json.dump(look, f)
    except Exception:
        pass


class Overlay:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.q: "queue.Queue[tuple]" = queue.Queue()
        self.thread: Optional[threading.Thread] = None
        self.failed = False
        self.popped_out = False                  # the Items tracker's own window is open
        self.tracker_look = _load_look()         # its opacity and place, kept between starts

    def start(self) -> None:
        if not self.enabled or self.thread or sys.platform != "win32":
            return
        self.thread = threading.Thread(target=self._run, name="RE1HD overlay", daemon=True)
        self.thread.start()

    def exclude_from_capture(self, on: bool) -> None:
        """While a screen-warp trap copies the screen (screen_warp.py), our message windows are kept
        out of that copy - otherwise their text is copied, flipped and drawn again under the real
        text (2026-12-16: TessarionAM saw the messages flicker)."""
        if self.enabled and not self.failed and on != getattr(self, "_excluded", False):
            self._excluded = on
            self.q.put((time.time(), EXCLUDE, on))

    def show(self, text, kind: str = "info") -> None:
        """text: a string, or [(text, colour or None), ...] (message_parts)."""
        if self.enabled and not self.failed:
            self.q.put((time.time(), kind, text))

    def show_screen(self, steps) -> None:
        """Full-screen black card over everything (To Be Continued Trap). steps: list of
        (seconds, big text, small text); fades in first and out at the end."""
        if self.enabled and not self.failed:
            self.q.put((time.time(), SCREEN, steps))

    def show_flash(self, kind: str) -> None:
        """Fallback for the Critical Damage Trap's danger flash (vignette.py is the real one): red frame pulsing ~5 s."""
        if self.enabled and not self.failed:
            self.q.put((time.time(), FLASH, kind))

    def set_hud(self, text: Optional[str]) -> None:
        """A line that stays on screen (top right) until changed or cleared with None - the Main
        Hall defence points (2026-12-18)."""
        if self.enabled and not self.failed and text != getattr(self, "_hud", None):
            self._hud = text
            self.q.put((time.time(), HUD, text))

    def show_results(self, title: str, rows) -> None:
        """The Main Hall defence's results, in the middle of the screen for a while."""
        if self.enabled and not self.failed:
            self.q.put((time.time(), BOARD, (title, rows)))

    def show_banner(self, text: str) -> None:
        """Big text in the middle of the screen for a few seconds, no background (Main Hall defence
        round number)."""
        if self.enabled and not self.failed:
            self.q.put((time.time(), BANNER, text))

    def tracker(self, what: str, *value) -> None:
        """The Items tracker outside the client: ("data", parts, pixels), ("popout", on), ("beside", rect)."""
        if not self.failed and (self.thread is not None or value[0]):
            if self.thread is None and sys.platform == "win32":     # /overlay off: the window still works
                self.thread = threading.Thread(target=self._run, name="RE1HD overlay", daemon=True)
                self.thread.start()
            self.q.put((time.time(), TRACKER, (what,) + value))

    def tracker_opacity(self, percent: int) -> None:
        """The black behind the Items tracker's windows: 100 = solid (the slider on the Items tab)."""
        self.tracker_look["opacity"] = percent
        _save_look(self.tracker_look)
        if self.thread is not None:
            self.tracker("opacity", percent)

    def tracker_show(self, what: str, on: bool) -> None:
        """what: "maps" or "files" on the Items tracker."""
        self.tracker_look[what] = on
        _save_look(self.tracker_look)

    def _tracker_moved(self, place: str) -> None:
        self.tracker_look["place"] = place
        _save_look(self.tracker_look)

    def stop(self) -> None:
        self.q.put(None)

    # all tkinter calls stay inside this thread
    def _run(self) -> None:
        try:
            import tkinter as tk
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-transparentcolor", KEY)
            root.configure(bg=KEY)
            width, height = 900, 38 * MAX_ROWS + 16
            root.geometry(f"{width}x{height}+30+30")
            canvas = tk.Canvas(root, width=width, height=height, bg=KEY, highlightthickness=0)
            canvas.pack()
            root.update_idletasks()
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            except Exception:
                hwnd = root.winfo_id()
            _make_click_through(hwnd)
            lines: list = []
            windows = [hwnd]                     # ours, for exclude_from_capture
            excluded = [False]
            drawn = [None]                       # what the canvas shows now (redraw only on change)
            last_lift = [0.0]

            def affinity(h, on):
                try:
                    import ctypes
                    ctypes.windll.user32.SetWindowDisplayAffinity(h, 0x11 if on else 0)
                except Exception:
                    pass

            def own(top):
                try:
                    import ctypes
                    h = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
                except Exception:
                    return
                windows[:] = windows[-60:] + [h]
                if excluded[0]:
                    affinity(h, True)
            import tkinter.font as tkfont
            measure = tkfont.Font(root=root, family=FONT[0], size=FONT[1], weight=FONT[2]).measure

            def screen(steps):
                """Black full-screen card: fade in, show each step, fade out (all in this thread)."""
                top = tk.Toplevel(root)
                top.overrideredirect(True)
                top.attributes("-topmost", True)
                w, h = root.winfo_screenwidth(), root.winfo_screenheight()
                top.geometry(f"{w}x{h}+0+0")
                top.configure(bg="black")
                top.attributes("-alpha", 0.0)
                c = tk.Canvas(top, width=w, height=h, bg="black", highlightthickness=0)
                c.pack()
                top.update_idletasks()
                own(top)
                try:
                    import ctypes
                    _make_click_through(ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id())
                except Exception:
                    pass
                plan, t = [], 0.0
                n = int(FADE_SECONDS / 0.04)
                for i in range(n + 1):                                  # fade in
                    plan.append((t + i * 0.04, ("alpha", i / n)))
                t += FADE_SECONDS
                for secs, big, small in steps:
                    plan.append((t, ("text", big, small)))
                    t += secs
                for i in range(n + 1):                                  # fade out
                    plan.append((t + i * 0.04, ("alpha", 1 - i / n)))
                plan.append((t + FADE_SECONDS + 0.05, ("close",)))

                def do(action):
                    try:
                        if action[0] == "alpha":
                            top.attributes("-alpha", max(0.0, min(1.0, action[1])))
                        elif action[0] == "text":
                            c.delete("all")
                            c.create_text(w // 2, h // 2, text=action[1], font=SCREEN_FONT, fill="#e8e8e8")
                            if action[2]:
                                c.create_text(w // 2, h // 2 + 80, text=action[2], font=SCREEN_SMALL, fill="#9a9a9a")
                        else:
                            top.destroy()
                    except tk.TclError:
                        pass                    # the window is already gone
                    except Exception:           # 2026-11-14 audit: don't hide a broken fun trap
                        log.warning("Fun trap screen step %s failed", action[0], exc_info=True)
                for when, action in plan:
                    top.after(int(when * 1000), do, action)

            def flash(kind):
                """Click-through full-screen window: red frame pulsing, or one white flash."""
                top = tk.Toplevel(root)
                top.overrideredirect(True)
                top.attributes("-topmost", True)
                w, h = root.winfo_screenwidth(), root.winfo_screenheight()
                top.geometry(f"{w}x{h}+0+0")
                top.update_idletasks()
                own(top)
                try:
                    import ctypes
                    _make_click_through(ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id())
                except Exception:
                    pass
                if True:
                    top.configure(bg=KEY)
                    top.attributes("-transparentcolor", KEY)
                    c = tk.Canvas(top, width=w, height=h, bg=KEY, highlightthickness=0)
                    c.pack()
                    t = max(24, w // 30)
                    for x0, y0, x1, y1 in ((0, 0, w, t), (0, h - t, w, h), (0, 0, t, h), (w - t, 0, w, h)):
                        c.create_rectangle(x0, y0, x1, y1, fill="#b00000", outline="")
                    steps = []
                    for beat in range(5):                      # 5 pulses, about one a second
                        for i in range(10):
                            a = 0.75 * (1 - abs(i - 5) / 5)
                            steps.append((beat * 1.0 + i * 0.1, a))
                    steps.append((5.0, 0.0))
                top.attributes("-alpha", steps[0][1])

                def set_alpha(a):
                    try:
                        top.attributes("-alpha", max(0.0, min(1.0, a)))
                    except Exception:
                        pass
                for when, a in steps:
                    top.after(int(when * 1000), set_alpha, a)
                top.after(int((steps[-1][0] + 0.2) * 1000), top.destroy)

            trackers = [None]

            def on_top():
                """The messages are always the front window (TessarionAM 2026-12-24: a line was behind the tracker). While
                a trap turns the picture, its window lies over the game: the trackers go in front of it first."""
                if excluded[0] and trackers[0] is not None:
                    for pane in trackers[0].panes():
                        for top in pane.tops:
                            top.lift()
                for top in (root, hud_win[0]):
                    if top is not None:
                        top.attributes("-topmost", True)
                        top.lift()

            def tracker_window(entry):
                if trackers[0] is None:
                    from .tracker_window import TrackerWindows

                    def through(top):
                        try:
                            import ctypes
                            _make_click_through(ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id())
                        except Exception:
                            pass
                    trackers[0] = TrackerWindows(tk, root, through, self._tracker_moved, dict(self.tracker_look),
                                                 on_top, own)
                getattr(trackers[0], entry[0])(*entry[1:])
                on_top()

            hud_win = [None, None]                # (Toplevel, Canvas)
            results = [None]                      # the results' two windows

            def board(title, rows):
                """The Main Hall defence's results: a dark panel with a title and rows (name left, value right)."""
                from .tracker_window import Pane
                if results[0] is not None:
                    results[0].close()
                wide, line = 560, 40
                tall = line * (len(rows) + 2)
                x, y = (root.winfo_screenwidth() - wide) // 2, (root.winfo_screenheight() - tall) // 2
                pane = results[0] = Pane(tk, root, f"{wide}x{tall}+{x}+{y}", 0.8, on_top)
                pane.back.update_idletasks()
                for top in pane.tops:
                    try:
                        import ctypes
                        _make_click_through(ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id())
                    except Exception:
                        pass
                    own(top)
                c = pane.canvas
                c.create_text(wide // 2, line * 0.8, text=title, font=("Segoe UI", -int(line * 0.72), "bold"),
                              fill="#ffe08a")
                for n, (name, value) in enumerate(rows):
                    at, font = line * (n + 2), ("Segoe UI", -int(line * 0.56), "bold")
                    c.create_text(14, at, text=name, anchor="w", font=font, fill="#ffffff")
                    c.create_text(wide - 14, at, text=value, anchor="e", font=font, fill="#ffffff")

                def over():
                    if results[0] is pane:
                        results[0] = None
                        pane.close()
                root.after(RESULT_SECONDS * 1000, over)

            banners = {}                          # row -> its window

            def banner(text):
                # one below the other (TessarionAM 2026-12-24: "some text that overlayed on top of each other ... as
                # round 5 started": Insta-Kill from the last zombie, and the new round's number)
                row = next(n for n in range(len(banners) + 1) if n not in banners)
                top = banners[row] = tk.Toplevel(root)
                top.overrideredirect(True)
                top.attributes("-topmost", True)
                top.attributes("-transparentcolor", KEY)
                top.configure(bg=KEY)
                w, h = 900, 140
                sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
                top.geometry(f"{w}x{h}+{(sw - w) // 2}+{sh // 3 - h // 2 + row * 110}")
                c = tk.Canvas(top, width=w, height=h, bg=KEY, highlightthickness=0)
                c.pack()
                top.update_idletasks()
                try:
                    import ctypes
                    hh = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
                    _make_click_through(hh)
                except Exception:
                    pass
                own(top)
                for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (3, 3)):
                    c.create_text(w // 2 + dx, h // 2 + dy, text=text, font=BANNER_FONT, fill="#000001")
                c.create_text(w // 2, h // 2, text=text, font=BANNER_FONT, fill="#b01010")
                def over():
                    banners.pop(row, None)
                    top.destroy()
                root.after(int(BANNER_SECONDS * 1000), over)

            def hud(text):
                """Persistent line, top right; None hides it."""
                if text is None:
                    if hud_win[0] is not None:
                        hud_win[0].destroy()
                        hud_win[0] = hud_win[1] = None
                    return
                if hud_win[0] is None:
                    top = tk.Toplevel(root)
                    top.overrideredirect(True)
                    top.attributes("-topmost", True)
                    top.attributes("-transparentcolor", KEY)
                    top.configure(bg=KEY)
                    w = 1000
                    top.geometry(f"{w}x56+{root.winfo_screenwidth() - w - 30}+30")
                    c = tk.Canvas(top, width=w, height=56, bg=KEY, highlightthickness=0)
                    c.pack()
                    top.update_idletasks()
                    try:
                        import ctypes
                        h = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
                        _make_click_through(h)
                    except Exception:
                        pass
                    own(top)
                    hud_win[0], hud_win[1] = top, c
                c = hud_win[1]
                c.delete("all")
                w = int(c.cget("width"))
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (2, 2)):
                    c.create_text(w - 10 + dx, 8 + dy, text=text, anchor="ne", font=HUD_FONT, fill="#000001")
                c.create_text(w - 10, 8, text=text, anchor="ne", font=HUD_FONT, fill="#ffe08a")

            def tick():
                now = time.time()
                try:
                    while True:
                        entry = self.q.get_nowait()
                        if entry is None:
                            root.destroy()
                            return
                        if entry[1] == SCREEN:
                            screen(entry[2])
                            continue
                        if entry[1] == FLASH:
                            flash(entry[2])
                            continue
                        if entry[1] == TRACKER:
                            try:
                                tracker_window(entry[2])
                            except Exception:      # never the messages' problem
                                log.warning("The Items window failed", exc_info=True)
                            continue
                        if entry[1] == BOARD:
                            try:
                                board(*entry[2])
                            except Exception:
                                log.warning("The Main Hall defence's board failed", exc_info=True)
                            continue
                        if entry[1] == BANNER:
                            banner(entry[2])
                            continue
                        if entry[1] == HUD:
                            hud(entry[2])
                            continue
                        if entry[1] == EXCLUDE:
                            excluded[0] = entry[2]
                            for h in windows:
                                affinity(h, entry[2])
                            on_top()
                            continue
                        lines.append(entry)
                except queue.Empty:
                    pass
                lines[:] = [e for e in lines if now - e[0] < SHOW_SECONDS][-MAX_LINES:]
                if now - last_lift[0] > 0.5:         # stay above other always-on-top windows
                    last_lift[0] = now
                    on_top()
                # 2026-12-16 (TessarionAM: messages flickered): the canvas was cleared and redrawn
                # 10 times a second; now only when the lines shown change.
                key = [(e[0], e[1]) for e in lines]
                wait = 15 if trackers[0] is not None and trackers[0].side else 100     # quick to go, beside the inventory
                if key == drawn[0]:
                    root.after(wait, tick)
                    return
                if len(key) > len(drawn[0] or ()):
                    on_top()
                drawn[0] = key
                canvas.delete("all")
                rows = []
                for _, kind, text in lines:        # long messages wrap onto more rows
                    parts = [(text, None)] if isinstance(text, str) else text
                    rows += [(kind, r) for r in wrap_parts(parts, measure)]
                for row, (kind, parts) in enumerate(rows[-MAX_ROWS:]):
                    y = 8 + row * 38
                    x = 10
                    for part, colour in parts:     # coloured item names (message_parts)
                        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (2, 2)):   # dark outline
                            canvas.create_text(x + dx, y + dy, text=part, anchor="nw", font=FONT, fill="#000001")
                        canvas.create_text(x, y, text=part, anchor="nw", font=FONT,
                                           fill=colour or TEXT_COLOUR.get(kind, "#ffffff"))
                        x += measure(part)
                root.after(wait, tick)

            tick()
            root.mainloop()
        except Exception:
            self.failed = True
            log.warning("On-screen messages are unavailable (the log still shows everything).", exc_info=True)
