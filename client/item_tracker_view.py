"""The Items tab: draws item_tracker.arrange() with Kivy. The pictures come from the player's own game
(game_icons.py), read on a second thread; until they're there (the game never seen on this PC) a cell shows
the item's name. Point at a cell for its name."""
import logging
import threading
from pathlib import Path

from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Mesh, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.uix.widget import Widget

from .. import item_tracker as it
from . import boss_pictures, game_icons, gear_pictures, key_map_view

log = logging.getLogger("RE1HDClient")
DIM, FOOT = 0.26, 26


class ItemTrackerView(Widget):
    def __init__(self, remember=None, **kw):
        super().__init__(**kw)
        self.parts, self.cells, self.cell_size = [], [], 0.0
        self.pixels = {}
        self.textures, self.raw, self.loading, self.failed = {}, None, False, set()
        self.words = {}
        self.hover = None
        self.remember = Path(remember) if remember else None      # a text file with the icon archive's path
        self._hint = self._hint_colour = None
        self.bind(pos=lambda *_a: self.redraw(), size=lambda *_a: self.redraw())
        Window.bind(mouse_pos=self._mouse)
        if self.remember is not None:
            try:
                self.load_icons(Path(self.remember.read_text(encoding="utf-8").strip()))
            except Exception:
                pass

    # ------------------------------------------------------------------ pictures
    def found_game(self, exe_path):
        """The game's exe path is known (the client is attached to it)."""
        if not self.textures and not self.loading:
            path = game_icons.icon_file(exe_path)
            if path is not None:
                self.load_icons(path)

    def load_icons(self, path: Path):
        if self.loading or self.textures or str(path) in self.failed or not path.is_file():
            return
        self.loading = True
        wanted = [c.icon for part in it.sections((), it_documents(), None) for c in part if c.icon > 0]

        def work():
            try:
                raw = {n: game_icons.fitted(game_icons.decode_dxt5(d, half=False)) for n, d in game_icons.read_icons(path, wanted).items()}
                try:
                    medal = game_icons.read_medal(path)
                    if medal:
                        raw[it.STAR] = medal
                except Exception as exc:                  # our own star is drawn instead
                    log.debug("Stars Emblem picture: %s", exc)
                if it.PAPER in raw:
                    raw[it.GREEN_PAPER] = gear_pictures.green(raw[it.PAPER])
                try:
                    gear = gear_pictures.pictures(path.parents[3])
                    raw.update({icon: gear[name] for icon, name in it.GEAR.items()})
                except Exception as exc:                  # their names are shown instead
                    log.debug("Gloves and boots: %s", exc)
                try:
                    raw[it.JILL] = boss_pictures.jill(path.parents[3])
                except Exception as exc:
                    log.debug("Picture of Jill: %s", exc)
                for boss in boss_pictures.BOSSES:         # a skull is drawn instead of one that can't be read
                    try:
                        raw[boss] = boss_pictures.picture(path.parents[3], boss)
                    except Exception as exc:
                        log.debug("Picture of %s: %s", boss, exc)
                for icon, boss in it.SOUL_BOSS.items():
                    if boss in raw:
                        raw[icon] = raw[boss]
                self.raw = raw
                if self.remember is not None:
                    self.remember.parent.mkdir(parents=True, exist_ok=True)
                    self.remember.write_text(str(path), encoding="utf-8")
            except Exception as exc:
                self.failed.add(str(path))
                log.debug("Item pictures: %s", exc)
            Clock.schedule_once(self._icons_ready, 0)
        threading.Thread(target=work, daemon=True, name="RE1HD item pictures").start()

    def _icons_ready(self, _dt):
        self.pixels = {n: p for n, p in (self.raw or {}).items() if not isinstance(n, str)}            # for the pop-out window (tracker_window.py)
        for n, rgba in (self.raw or {}).items():
            side = int((len(rgba) // 4) ** 0.5)
            tex = Texture.create(size=(side, side), colorfmt="rgba", mipmap=True)
            tex.blit_buffer(rgba, colorfmt="rgba", bufferfmt="ubyte")
            tex.flip_vertical()
            if isinstance(n, str):                 # a boss: for the Key Map
                key_map_view.PICTURES[n] = tex
            else:
                self.textures[n] = tex
        self.raw, self.loading = None, False
        self.redraw()

    def _word(self, text, size, bold=False):
        key = (text, int(size), bold)
        if key not in self.words:
            if len(self.words) > 400:
                self.words.clear()
            label = CoreLabel(text=text, font_size=int(size), bold=bold, halign="center")
            label.refresh()
            self.words[key] = label.texture
        return self.words[key]

    # ------------------------------------------------------------------ drawing
    def update(self, received, documents, emblems, license=False, souls=(), maps=True, files=True, hints=(), deaths=None):
        parts = it.sections(received, documents, emblems, license, souls, maps, files, hints, deaths)
        if parts != self.parts:
            self.parts = parts
            self.redraw()

    def redraw(self):
        self.canvas.clear()
        self._hint = None
        if self.width < 50 or self.height < 80:
            return
        with self.canvas:
            Color(0, 0, 0, 1)
            Rectangle(pos=self.pos, size=self.size)
            if not self.parts:
                self._centre(self._word("Connect to see your items.", 16), self.center_x, self.center_y, 0.6)
                return
            s, placed = it.arrange(self.parts, self.width - 12, self.height - FOOT - 8)
            self.cell_size, self.cells = s, []
            top = self.top - 4
            for x, y, cell in placed:
                px, py = self.x + 6 + x, top - y - s
                self.cells.append((px, py, cell))
                self._cell(px, py, s, cell)
                if cell.caption:
                    word = self._word(cell.caption, max(8, s * it.LETTERS), True)
                    self._centre(word, px + s / 2, py + s * (1 + it.CAPTION / 2), 1 if cell.have else 0.55)
                if cell.over:
                    word, e = self._word(cell.over, max(10, s * it.NUMBER), True), max(1, s * it.NUMBER / 12)
                    for dx, dy in it.EDGE:
                        self._centre(word, px + s / 2 + dx * e, py + s * it.OVER + dy * e, rgb=0)
                    self._centre(word, px + s / 2, py + s * it.OVER)
            self._hint_colour = Color(1, 1, 1, 0)
            self._hint = Rectangle(pos=self.pos, size=(0, 0))
        self._show_hint()

    def _centre(self, tex, x, y, alpha=1.0, max_width=None, rgb=1):
        w, h = tex.size
        k = min(1.0, max_width / w) if max_width and w else 1.0
        Color(rgb, rgb, rgb, alpha)
        Rectangle(texture=tex, pos=(round(x - w * k / 2), round(y - h * k / 2)), size=(w * k, h * k))

    def _cell(self, x, y, s, cell):
        alpha, pad = (1.0 if cell.have else DIM), s * 0.03
        if cell.icon in it.SOUL_BOSS and cell.icon not in self.textures:
            self._skull(x + s / 2, y + s / 2, s * 0.40, alpha, (0.45, 0.75, 1.0))
        elif cell.icon == it.STAR and it.STAR not in self.textures:
            self._star(x + s / 2, y + s / 2, s * 0.40, alpha)
        elif cell.icon in self.textures:
            Color(1, 1, 1, alpha)
            Rectangle(texture=self.textures[cell.icon], pos=(x + pad, y + pad), size=(s - 2 * pad, s - 2 * pad))
        else:                                       # no pictures on this PC yet: the name
            Color(0.55, 0.12, 0.12, alpha)
            RoundedRectangle(pos=(x + pad, y + pad), size=(s - 2 * pad, s - 2 * pad), radius=[s * 0.1])
            if not cell.caption:
                word = self._word("\n".join(cell.name.replace(",", "").split()[:3]), max(8, s * 0.17))
                self._centre(word, x + s / 2, y + s / 2, 1 if cell.have else 0.5, s * 0.84)

    @staticmethod
    def _skull(cx, cy, r, a, rgb):
        Color(*(v * a for v in rgb), 1)      # (its two shapes overlap: no see-through)
        Ellipse(pos=(cx - r, cy - r * 0.55), size=(2 * r, 1.6 * r))
        RoundedRectangle(pos=(cx - r * 0.55, cy - r), size=(1.1 * r, 0.8 * r), radius=[r * 0.18])
        Color(0, 0, 0, 1)
        for side in (-1, 1):
            Ellipse(pos=(cx + side * r * 0.42 - r * 0.27, cy - r * 0.12), size=(r * 0.54, r * 0.56))
        Mesh(vertices=[cx, cy - r * 0.12, 0, 0, cx - r * 0.13, cy - r * 0.42, 0, 0, cx + r * 0.13, cy - r * 0.42, 0, 0],
             indices=[0, 1, 2], mode="triangles")
        for k in (-0.22, 0, 0.22):
            Rectangle(pos=(cx + k * r - r * 0.03, cy - r), size=(r * 0.06, r * 0.32))

    @staticmethod
    def _star(cx, cy, r, a):
        from math import cos, pi, sin
        Color(0.35, 0.55, 0.95, a)
        v = [cx, cy, 0, 0]
        for i in range(11):
            q = r if i % 2 == 0 else r * 0.42
            v += [cx + q * cos(pi / 2 + i * pi / 5), cy + q * sin(pi / 2 + i * pi / 5), 0, 0]
        Mesh(vertices=v, indices=list(range(12)), mode="triangle_fan")

    # ------------------------------------------------------------------ the name under the pointer
    def _mouse(self, _window, pos):
        if not self.get_root_window():
            return
        x, y = self.to_widget(*pos)
        s = self.cell_size
        cell = next((c for px, py, c in self.cells if px <= x < px + s and py <= y < py + s * (1 + it.CAPTION / 2)), None)
        if cell != self.hover:
            self.hover = cell
            self._show_hint()

    def _show_hint(self):
        if self._hint is None:
            return
        c = self.hover
        if c is None:
            self._hint_colour.a = 0
            return
        state = c.note or ("Received" if c.have else "Not found yet")
        tex = self._word(f"{'Sword Key (Book of Curses)' if c.name == 'Book of Curses' else c.name}  -  {state}", 15)
        self._hint_colour.a = 1
        self._hint.texture, self._hint.size = tex, tex.size
        self._hint.pos = (round(self.center_x - tex.width / 2), round(self.y + (FOOT - tex.height) / 2))


def it_documents():
    from ..data import DOCUMENTS
    return DOCUMENTS
