"""The Items tracker outside the client's window (TessarionAM, 2026-12-22 18:42: "display the inventory screen as
shown or in the client have the Item tracker as a pop out menu like Ship of Harkinian does theirs"):
  * a pop-out window of its own: move it, resize it, keep it on a second screen or over the game;
  * beside the inventory: two strips at the left and right edge of the game while the menu is open.
Runs in the overlay's thread (overlay.py), with tkinter. compose() is pure Python and tested offline.
"""
import math
from typing import Dict, List, Tuple

from .. import item_tracker as it

DIM = 0.26
GRIP = 22                   # the corner that resizes the window, in pixels
EDGE = 0.125                # each strip's share of a 16:9 picture: what a 4:3 inventory leaves free


KEY = (4, 3, 4)              # this colour is see-through in the front windows (Windows "transparent colour")
KEY_NAME = "#%02x%02x%02x" % KEY
WHITE, GREY, BLACK = "#ffffff", "#7d7d7d", "#000000"


def _shape(icon: int, side: int) -> bytes:
    """Our own drawings (a soul's skull, a star) as RGBA, for a game whose pictures can't be read."""
    out = bytearray(side * side * 4)
    rgb = (89, 140, 242) if icon == it.STAR else (115, 191, 255)
    for y in range(side):
        for x in range(side):
            u, v = (x + 0.5) / side * 2.4 - 1.2, 1.2 - (y + 0.5) / side * 2.4
            if icon == it.STAR:
                a = (math.atan2(u, v) % (2 * math.pi / 5)) - math.pi / 5
                on = math.hypot(u, v) * math.cos(math.pi / 5 * 2 - abs(math.pi / 5 - abs(a))) < 0.34
            else:
                on = u * u + ((v - 0.25) / 0.8) ** 2 < 1 or (abs(u) < 0.55 and -1 < v < -0.2)
                hole = any(((u - s * 0.42) / 0.27) ** 2 + ((v - 0.16) / 0.28) ** 2 < 1 for s in (-1, 1))
                hole = hole or (-0.42 < v < -0.12 and abs(u) < (-0.12 - v) * 0.45)
                hole = hole or (v < -0.68 and min(abs(u - k) for k in (-0.22, 0, 0.22)) < 0.035)
                on = on and not hole
            if on:
                out[(y * side + x) * 4:(y * side + x) * 4 + 4] = bytes(rgb + (255,))
    return bytes(out)


def _scaled(rgba: bytes, size: int, bright: float) -> List[bytes]:
    """The picture at size x size: a list of RGB rows, KEY where there is nothing. Averages the pixels each
    one covers; edges blend to black, which is what lies behind them."""
    side = int((len(rgba) // 4) ** 0.5)
    edges = [int(side * i / size) for i in range(size + 1)]
    nothing, rows = bytes(KEY), []
    for y in range(size):
        y0, y1 = edges[y], max(edges[y + 1], edges[y] + 1)
        row = bytearray()
        for x in range(size):
            x0, x1 = edges[x], max(edges[x + 1], edges[x] + 1)
            r = g = b = t = n = 0
            for yy in range(y0, y1):
                for i in range((yy * side + x0) * 4, (yy * side + x1) * 4, 4):
                    a = rgba[i + 3]
                    r, g, b, t, n = r + rgba[i] * a, g + rgba[i + 1] * a, b + rgba[i + 2] * a, t + a, n + 255
            if t < n * 0.3:
                row += nothing
                continue
            k = bright / n
            pixel = bytes((int(r * k), int(g * k), int(b * k)))
            row += pixel if pixel != nothing else bytes(3)
        rows.append(bytes(row))
    return rows


def laid_out(parts, width, height, narrow):
    return max((it.arrange(parts, width, height, n, True) for n in ((3, 4, 5, 6) if narrow else (6,))), key=lambda a: a[0])


class Painter:
    """Keeps the pictures at the sizes in use, so a redraw only copies them."""
    def __init__(self):
        self.cache: Dict[tuple, List[bytes]] = {}

    def picture(self, pixels, icon, size, have):
        key = (icon, size, have, icon in pixels)
        if key not in self.cache:
            if len(self.cache) > 600:
                self.cache.clear()
            rgba = pixels.get(icon)
            if rgba is None and (icon == it.STAR or icon in it.SOUL_BOSS):
                rgba = _shape(icon, 64)
            self.cache[key] = None if rgba is None else _scaled(rgba, size, 1.0 if have else DIM)
        return self.cache[key]

    def compose(self, parts, pixels, width: int, height: int, narrow: bool = False, letters: float = 0) -> Tuple[bytes, list]:
        """(PPM picture, [(x, y, px, text, colour)]): KEY, the pictures drawn, the texts for later."""
        buf, texts = bytearray(bytes(KEY) * (width * height)), []
        if not parts:
            return b"P6 %d %d 255 " % (width, height) + bytes(buf), texts
        # beside the inventory: as many to a row as makes them biggest; the window: always six
        s, placed = laid_out(parts, width, height, narrow)
        size, letters = max(4, int(s * 0.94)), letters or max(7, s * it.LETTERS)     # one size for every caption
        shade = lambda cell: WHITE if cell.have else GREY
        for x, y, cell in placed:
            x0, y0 = int(x + s * 0.03), int(y + s * 0.03)
            rows = self.picture(pixels, cell.icon, size, cell.have)
            if rows is None:
                texts.append((x + s / 2, y + s / 2, letters, "\n".join(cell.name.split()[:3]), shade(cell)))
            else:
                for i, row in enumerate(rows):
                    if 0 <= y0 + i < height and x0 >= 0 and x0 + size <= width:
                        at = ((y0 + i) * width + x0) * 3
                        buf[at:at + len(row)] = row
            if cell.caption:
                texts.append((x + s / 2, y - s * it.CAPTION / 2, letters, cell.caption, shade(cell)))
            if cell.over:
                cx, cy, big = x + s / 2, y + s * (1 - it.OVER), max(10, s * it.NUMBER)
                e = max(1, big / 12)
                texts += [(cx + dx * e, cy + dy * e, big, cell.over, BLACK) for dx, dy in it.EDGE]
                texts.append((cx, cy, big, cell.over, WHITE))
        return b"P6 %d %d 255 " % (width, height) + bytes(buf), texts


def strips(rect) -> List[Tuple[int, int, int, int]]:
    """The two strips beside the inventory: (x, y, width, height) on the screen."""
    x, y, w, h = rect
    n = int(max(w * EDGE, 120))
    return [(x, y, n, h), (x + w - n, y, n, h)]


def halves(parts):
    """Story items, maps and files on the left; keys, weapons and souls on the right."""
    cut = next((i for i, p in enumerate(parts) if any(c.name == "Wooden Emblem" for c in p)), len(parts))
    left, right = parts[cut:], parts[:cut]
    if left and (left[-1][0].name in it.SOULS or left[-1][0].icon == it.JILL):             # the souls are the last section of all
        right, left = right + left[-1:], left[:-1]
    return left, right


class Pane:
    """One place on the screen, as two windows: a black one whose opacity can be set, and in front of it the
    pictures and letters, always solid (TessarionAM 2026-12-22 21:42: "the opacity should only affect the black
    background not the icons or text themselves")."""
    def __init__(self, tk, root, place: str, alpha: float, on_top=lambda: None):
        self.tk, self.image, self.on_top = tk, None, on_top
        self.back, self.front = tk.Toplevel(root), tk.Toplevel(root)
        for top, colour in ((self.back, "black"), (self.front, KEY_NAME)):
            top.overrideredirect(True)
            top.configure(bg=colour)
            top.geometry(place)
            top.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.front, bg=KEY_NAME, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        try:
            self.front.attributes("-transparentcolor", KEY_NAME)
        except tk.TclError:
            pass                                  # not Windows: the front stays solid
        self.opacity(alpha)
        self.tops = (self.back, self.front)
        self.raised()

    def opacity(self, alpha: float):
        self.back.attributes("-alpha", max(0.01, alpha))         # at 0 Windows would no longer let you grab it

    def raised(self):
        self.back.lift()
        self.front.lift()
        self.on_top()                             # the messages stay in front of both

    def place(self, geometry: str):
        for top in self.tops:
            top.geometry(geometry)

    def show(self, painter, parts, pixels, w, h, narrow=False, letters=0):
        ppm, texts = painter.compose(parts, pixels, w, h, narrow, letters)
        self.image = self.tk.PhotoImage(master=self.front, data=ppm, format="PPM")     # tkinter doesn't keep it alive
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.image, anchor="nw")
        for x, y, px, text, colour in texts:                     # a negative size = pixels
            self.canvas.create_text(x, y, text=text, justify="center", fill=colour,
                                    font=("Segoe UI", -int(px), "bold"))

    def close(self):
        for top in self.tops:
            top.destroy()


class TrackerWindows:
    """Made and used only in the overlay's thread."""
    def __init__(self, tk, root, click_through, moved, look, on_top=lambda: None, own=lambda _top: None):
        """moved(place): called when the window was moved or resized. look: {"opacity": %, "place": geometry}."""
        self.tk, self.root, self.click_through, self.moved = tk, root, click_through, moved
        self.alpha, self.place, self.on_top = look["opacity"] / 100, look["place"], on_top
        # own(window): it is one of ours, so it stays out of the picture that the Mirror and Upside Down Traps turn
        # (TessarionAM 2026-12-24: "right now its working on my overlays as well")
        self.own = own
        self.paint = Painter()
        self.parts, self.pixels = [], {}
        self.pop = None                      # the window of its own (a Pane)
        self.side = []                       # the two beside the inventory
        self.rect = None

    def panes(self):
        return [self.pop] * bool(self.pop) + self.side

    def _ours(self, pane):
        pane.back.update_idletasks()
        for top in pane.tops:
            self.own(top)

    def data(self, parts, pixels):
        if parts == self.parts and len(pixels) == len(self.pixels):
            return
        self.parts, self.pixels = parts, pixels
        self.redraw()

    def opacity(self, percent):
        self.alpha = percent / 100
        for pane in self.side + [self.pop] * bool(self.pop):
            pane.opacity(self.alpha)
        for pane in self.side:
            self.click_through(pane.back)        # tkinter writes the window's style again

    def _on_screen(self, place: str) -> str:
        """The saved place, or the first one if that screen isn't there any more."""
        size, x, y = place.split("+", 2)
        left, up = self.root.winfo_vrootx(), self.root.winfo_vrooty()
        wide = max(self.root.winfo_vrootwidth(), self.root.winfo_screenwidth())
        tall = max(self.root.winfo_vrootheight(), self.root.winfo_screenheight())
        ok = left - 40 <= int(x) <= left + wide - 60 and up - 10 <= int(y) <= up + tall - 60
        return place if ok else size + "+40+40"

    def redraw(self):
        if self.pop:
            w, h = (int(v) for v in self.place.split("+")[0].split("x"))
            self.pop.show(self.paint, self.parts, self.pixels, w, h)
        both = list(zip(self.side, halves(self.parts), strips(self.rect) if self.rect else ()))
        sizes = [laid_out(part, r[2], r[3], True)[0] for _pane, part, r in both if part]
        letters = max(7, min(sizes) * it.LETTERS) if sizes else 0              # the same on both sides
        for pane, part, r in both:
            pane.show(self.paint, part, self.pixels, r[2], r[3], True, letters)

    def popout(self, on: bool):
        if not on:
            if self.pop:
                self.pop.close()
                self.pop = None
            return
        if self.pop:
            self.pop.raised()
            return
        # no title bar (TessarionAM 2026-12-22 20:44): drag it anywhere; the bottom right corner resizes it
        self.place = self._on_screen(self.place)
        pane = self.pop = Pane(self.tk, self.root, self.place, self.alpha, self.on_top)
        self._ours(pane)
        held = {}

        def spot():
            size, x, y = self.place.split("+", 2)
            w, h = size.split("x")
            return int(w), int(h), int(x), int(y)

        def corner(e):
            w, h, x, y = spot()
            return e.x_root - x > w - GRIP and e.y_root - y > h - GRIP

        def press(e):
            w, h, x, y = spot()
            held.update(x=e.x_root, y=e.y_root, spot=(w, h, x, y), size=corner(e))
            pane.raised()

        def drag(e):
            if not held:
                return
            (w, h, x, y), dx, dy = held["spot"], e.x_root - held["x"], e.y_root - held["y"]
            if held["size"]:
                w, h = max(140, w + dx), max(200, h + dy)
            else:
                x, y = x + dx, y + dy
            self.place = f"{w}x{h}+{x}+{y}"
            pane.place(self.place)

        def release(_e):
            if held and held["size"]:
                self.redraw()
            held.clear()
            pane.raised()
            self.moved(self.place)

        def hover(e):
            for w in (pane.back, pane.canvas):
                w.configure(cursor="bottom_right_corner" if corner(e) else "fleur")
        for w in (pane.back, pane.canvas):       # between the pictures the click lands on the black window
            w.bind("<Button-1>", press)
            w.bind("<B1-Motion>", drag)
            w.bind("<ButtonRelease-1>", release)
            w.bind("<Motion>", hover)
        self.root.update_idletasks()
        self.redraw()

    def beside(self, rect):
        """rect = the game's picture on the screen while the inventory is open, else None."""
        if rect == self.rect:
            return
        self.rect = rect
        for pane in self.side:
            pane.close()
        self.side = []
        if rect is None:
            return
        for x, y, w, h in strips(rect):
            pane = Pane(self.tk, self.root, f"{w}x{h}+{x}+{y}", self.alpha, self.on_top)
            pane.back.update_idletasks()
            for top in pane.tops:
                self.click_through(top)
            self._ours(pane)
            self.side.append(pane)
        self.redraw()
