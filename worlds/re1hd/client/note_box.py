"""The game's own message box after a map or file was picked up (TessarionAM 2026-12-22 21:42: "can we have the in
game text pop up, the same kind that comes up when you try and open a locked door"): what was hidden there.

0x4F64E0 (thiscall on the message manager [0xCF30D8], one argument) opens a message of cDoor, the locked doors'
texts. That list has unused "Invalid Message" places; one of them is pointed at our own text, and the game
function is called on the game's thread the next time Jill can move. The game does the rest (pause, letters, sound,
button).

Not over another message (TessarionAM 2026-12-23: frozen and invisible after the Wooden Emblem and the Dining Room
2F Dagger, which come with a file). The game's own "taken" message is the same box: opening it resets +0xAC, the
game's note to show Jill and let her move once the message closes (0x5105F3 -> 0x4F1BB0, 0x6A4C40), and remembers in
+0xAF that she was held, so she stays held. While a message is up the game state +0x30 has bit 2. So: the moment
nothing holds Jill, no timed wait ("1.5 seconds is way too long"). If she is still held after ours has gone, the
client lets go.

Never together with the item box (TessarionAM 2026-12-25 00:39: frozen after the Wooden Emblem). The box, opened from
anywhere, came up over our message 0.2 s after it; the message then never went through its own end (0x5105B2), which
lets unit group 4 move again (0x4E4390). So the client opens no box while busy() and no message while a box is on its
way, and letting go of Jill also lets that group go.

The text pointers are a table of their own (rGUIMessage +0x98), so nothing of the game's is overwritten.
"""
import struct
import time
from typing import List

from .enemy_rando import rebase

MANAGER = 0x00CF30D8
DOOR_TEXTS = 0x74                   # manager: +4 the rGUIMessage, +8 how many texts
POINTERS = 0x98
PLACE = 75                          # "Invalid Message" in every language file
SIZE, KEEP = 0x200, 30.0
STATE = 0x00CF2F28                  # game state: +0x2C control word, +0x30 what holds Jill, +0x34 the screen
CONTROL, REACHING, MENU_OR_SCENE, HELD = 0x20, 0x2000, 0x21000, 4
UNITS, PAUSED, GROUP = 0x00D59380, 0x33D8C8, 4          # [unit manager] + this: a bit for each group held still
LET_GO = 0.5                        # seconds
WINDOW, SHOWN = 0x20, 0xC00         # manager: +20h the box's window, whose +0Ch has these bits while it shows
LINE = 28                           # letters that fit on a line of the box
ITEM, PLAIN = "<COL 70A040FF>", "<COL DFDFBFFF>"        # the colours the game's own texts use


def text(name: str, mine: bool) -> bytes:
    """name: the item, or "Sam's Hookshot"."""
    name = "".join(c if " " <= c <= "~" and c not in "<>" else "?" for c in name).strip() or "something"
    lines, line = [], ""
    for word in name.split():
        while len(word) > LINE:
            lines += [line] * bool(line) + [word[:LINE]]
            line, word = "", word[LINE:]
        if line and len(line) + 1 + len(word) > LINE - 1:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines = (lines + [line] * bool(line))[:3]
    out = ("You found your" if mine else "You found") + "\r\n" + ITEM + lines[0]
    for n, more in enumerate(lines[1:]):                 # two lines to a page
        out += ("<PAGE>\r\n" if n % 2 == 0 else "\r\n") + ITEM + more
    return (out + PLAIN + ".").encode("ascii") + b"\0"


MAP_PLACE = 87                      # the game's own "You got the map of the ..."


class NoteBox:
    def __init__(self, conn):
        self.conn, self.buffer = conn, 0
        self.map_buffer, self.map_old, self.map_said = 0, 0, None
        self.waiting: List[tuple] = []
        self.watching = False               # our box was asked for and hasn't been seen through yet
        self.seen = False
        self.asked = 0.0
        self.held_since = None

    def add(self, name: str, mine: bool):
        self.waiting.append((time.time(), text(name, mine)))

    def _u32(self, at: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(at, 4))[0]

    def _free(self) -> bool:
        word, held, screen = struct.unpack("<III", self.conn.read_bytes(self._u32(rebase(self.conn, STATE)) + 0x2C, 12))
        return bool(word & CONTROL) and not word & (REACHING | MENU_OR_SCENE) and not held and not screen

    def busy(self) -> bool:
        """A message is up, or ours is on its way: nothing else may open."""
        if self.watching and not self.seen:
            return True
        window = self._u32(self._u32(rebase(self.conn, MANAGER)) + WINDOW)
        held = self._u32(self._u32(rebase(self.conn, STATE)) + 0x30)
        return bool(held & HELD or window and self._u32(window + 0x0C) & SHOWN)

    def watch(self, saver=None) -> str:
        """After our box: "closed" once Jill is free again, "let go" if the client had to free her."""
        if not self.watching:
            return ""
        state = self._u32(rebase(self.conn, STATE))
        window = self._u32(self._u32(rebase(self.conn, MANAGER)) + WINDOW)
        if window and self._u32(window + 0x0C) & SHOWN:
            self.seen, self.held_since = True, None
            return ""
        if not self.seen:
            self.watching = time.time() - self.asked < KEEP     # the game never took the request
            return ""
        held = self._u32(state + 0x30)
        if not held & HELD:
            self.watching = False
            return "closed"
        if held != HELD or self._u32(state + 0x2C) & MENU_OR_SCENE:      # a real scene has her now
            self.held_since = None
            return ""
        self.held_since = self.held_since or time.time()
        if time.time() - self.held_since < LET_GO:
            return ""
        units = self._u32(rebase(self.conn, UNITS))
        if units and self._u32(units + PAUSED) >> GROUP & 1:
            if saver is None or not saver.call_ready():
                return ""                               # next tick
            saver.request_call("unit_pause", units, (GROUP, 0))
        self.conn.write_bytes(state + 0x30, struct.pack("<I", held & ~HELD))
        self.watching = False
        return "let go"

    def _table(self, place: int) -> int:
        manager = self._u32(rebase(self.conn, MANAGER))
        texts = manager and self._u32(manager + DOOR_TEXTS + 4)
        if not texts or self._u32(manager + DOOR_TEXTS + 8) <= place or self._u32(texts + 0x88) <= place:
            return 0
        return self._u32(texts + POINTERS)

    def map_text(self, said) -> bool:
        """In a room with a map that is a check: the game's own message after taking it says what was there
        (TessarionAM 2026-12-23: "ours should overwrite the initial message for maps"). said: text(), or None
        to give the game its own words back. True: the message is ours."""
        table = self._table(MAP_PLACE)
        now = table and self._u32(table + 4 * MAP_PLACE)
        if not now:
            return False
        if now != self.map_buffer:
            start = self.conn.read_bytes(now, 7)
            if start == b"You fou":                     # an earlier client's, the game's own words are gone
                self.map_buffer, self.map_said = now, None
            elif start == b"You got":
                self.map_old, self.map_said = now, None
            else:
                return False                            # another language: leave it alone
        if said is None:
            if now == self.map_buffer and self.map_old:
                self.conn.write_bytes(table + 4 * MAP_PLACE, struct.pack("<I", self.map_old))
            self.map_said = None
            return False
        if not self.map_buffer:
            self.map_buffer = self.conn.alloc_code(SIZE)
        if said != self.map_said:
            self.conn.write_bytes(self.map_buffer, said.ljust(SIZE, b"\0")[:SIZE])
            self.conn.write_bytes(table + 4 * MAP_PLACE, struct.pack("<I", self.map_buffer))
            self.map_said = said
        return True

    def tick(self, saver) -> bool:
        """Show the oldest one if the game can take it now. True if it was handed to the game."""
        self.waiting = [w for w in self.waiting if time.time() - w[0] < KEEP]
        if not self.waiting or self.watching:
            return False
        if not self._free() or saver is None or not saver.call_ready():
            return False
        manager = self._u32(rebase(self.conn, MANAGER))
        texts = manager and self._u32(manager + DOOR_TEXTS + 4)
        if not texts or self._u32(manager + DOOR_TEXTS + 8) <= PLACE or self._u32(texts + 0x88) <= PLACE:
            return False
        table = self._u32(texts + POINTERS)
        old = table and self._u32(table + 4 * PLACE)
        if not old or (old != self.buffer and self.conn.read_bytes(old, 7) not in (b"Invalid", b"You fou")):
            return False                                # not the list we know: leave it alone
        if not self.buffer:
            self.buffer = self.conn.alloc_code(SIZE)
        said = self.waiting[0][1]
        self.conn.write_bytes(self.buffer, said.ljust(SIZE, b"\0")[:SIZE])
        self.conn.write_bytes(table + 4 * PLACE, struct.pack("<I", self.buffer))
        saver.request_call("door_message", manager, (PLACE,), in_control=True)
        self.waiting.pop(0)
        self.watching, self.seen, self.held_since = True, False, None
        self.asked = time.time()
        return True
