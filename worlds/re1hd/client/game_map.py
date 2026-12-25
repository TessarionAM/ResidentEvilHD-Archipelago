"""The game's own map: the doors in the Key Map's colours, and a skull where the Tyrant stalker is (TessarionAM 2026-12-25
14:20: "I want to be able to change the colours of the doors so function like our key map in the client ... and an icon
should appear where the stalker enemy is").

How the game draws it (bhd.exe):
  * 0x5542B0 goes through the rooms of the floor that is shown and draws each room's doors with 0x553F30(door number).
    135 doors, 0x18 bytes each at 0xCC78E8: x1, y1, x2, y2, unlock flag. A door is a black bar with a coloured one on it; the colour
    (red, green, blue, alpha) is in esi at 0x55401F: locked (red), used (blue) or not used yet (grey).
  * One place there now looks in our table first: 0 = the game's own colour.
  * 0x555060 draws Jill's arrow. Straight after it, our routine draws the stalker's skull with the same function for one
    rectangle (0x5561D0) and the same plain picture the doors use, and the key (map_key.py) with the words on the screen's own.
  * A room is 0x60 bytes at 0xCC8E00. Point on the map = x + left + 0.015 * scale * the point in the room. Checked against
    every door's arrival spot: 110 of 113 within 12 pixels.

Colours as on the Key Map (map_render.door_shapes): red = you can't open it yet, the key's colour once you have it, dark
green = one-way. Everything else keeps the game's own colours, so used (blue) and new (grey) doors still look different.
"""
import logging
import struct
from typing import Dict, Iterable, List, Optional, Tuple

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

COLOUR_SITE, COLOUR_BYTES = 0x0055401F, bytes.fromhex("8b078b5708")        # mov eax,[edi] / mov edx,[edi+8]
JILL_SITE, DRAW_JILL = 0x00553DA6, 0x00555060
CLEAR_SHAPE, DRAW_SHAPE = 0x0052E010, 0x005561D0
DOOR_TABLE, DOOR_COUNT, DOOR_STEP = 0x00CC78E8, 135, 0x18
ROOM_TABLE, ROOM_STEP, ROOM_COUNT, STAGES = 0x00CC8E00, 0x60, 0x9A, 0x00C30560
AREA, FLOOR, PLAIN = 0x6268, 0x626C, 0x40                                  # in the map screen: what is shown; the plain picture
WORDS = 0x44                                                               # the map screen's own picture (map_key.py)
FAMILY, MAGIC = b"RE1GMAP", b"RE1GMAP2"
SHAPE = struct.Struct("<7iI4i")                                            # area, floor, picture, x, y, w, h, colour, left, top, right, bottom of the picture
MOST, MOST_KEY = 12, 1200                                                  # shapes of the icon; of the key, all floors together
D_COLOURS, D_COUNTS, D_COLOUR_CODE, D_DRAW_CODE, D_ICON, D_KEY = 0x10, 0x230, 0x240, 0x280, 0x480, 0x6C0
SIZE = D_KEY + MOST_KEY * SHAPE.size

# door number -> the two rooms, as the Key Map names them (matched by unlock flag or room pair, then checked by place)
DOORS = {
    0: ('Mansion Drug Room', 'West Wing Inner Stairway'), 1: ('West Wing Inner Stairway', 'Small Storeroom'),
    2: ('Northern Corridor', 'West Wing Inner Stairway'), 3: ('Northern Corridor', 'Tea Room'),
    4: ('Greenhouse', 'Northern Corridor'), 5: ('Northern Corridor', 'Tiger Statue Room'),
    6: ('Northern Corridor', "Researcher's Bedroom"), 7: ('Dining Room', 'Tea Room'), 8: ('Bar', 'Tea Room'),
    9: ('Tea Room', 'West Wing Outer Stairway'), 10: ('Main Hall', 'Dining Room'), 12: ('Art Room', 'Main Hall'),
    13: ('Large Art Room', 'Main Hall'), 14: ('Main Hall', 'Graveyard'), 15: ("'L' Corridor", 'Art Room'),
    16: ('Art Room', 'Hidden Wardrobe'), 17: ('Winding Corridor', "'L' Corridor"), 18: ('Winding Corridor', 'Dark Corridor'),
    19: ('Winding Corridor', 'Bathroom'), 20: ('Winding Corridor', 'Outside Boiler'), 21: ('Marble Room', 'Winding Corridor'),
    22: ('Dark Corridor', 'Large Gallery'), 23: ('Dark Corridor', 'Courtyard Study'), 24: ('Roofed Passage', 'Dark Corridor'),
    25: ('Dark Corridor', 'East Wing Stairway'), 26: ('Graveyard', 'Large Gallery'), 28: ('Living Room', 'Marble Room'),
    29: ('East Wing Stairway', 'East Wing Storeroom'), 30: ('Garden Shed', 'Roofed Passage'),
    35: ('Dining Room 2F', 'Mirror Corridor'), 36: ('Dining Room 2F', 'West Wing Inner Stairway'),
    37: ('Dining Room 2F', 'Main Hall'), 38: ('West Wing Inner Stairway', 'Outside Balcony'),
    39: ('Main Hall', 'Outside Balcony'), 40: ("'C' Corridor", 'Armor Room'), 41: ("'C' Corridor", 'Small Library'),
    42: ("'C' Corridor", 'East Wing Stairway'), 43: ("'C' Corridor", 'Pillar Room'), 44: ('Main Hall', "'C' Corridor"),
    45: ('East Wing Stairway', 'Small Library'), 46: ('Deer Room', 'East Wing Stairway'),
    47: ('East Wing Stairway', 'Resting Room'), 48: ('Deer Room', 'Bedroom'), 49: ('Deer Room', 'Fish Tank Room'),
    50: ('Resting Room', 'Secret Passage'), 51: ('Pillar Room', 'Attic Entry'), 52: ('Attic Entry', 'Small Dining Room'),
    53: ('Attic', 'Attic Entry'), 54: ('Main Hall', 'Outside Patio'), 55: ('Elevator Corridor', 'Mirror Corridor'),
    56: ('Elevator Corridor', 'Library'), 57: ('Elevator Corridor', 'Materials Room'),
    58: ("'Death' Passage", 'Mirror Corridor'), 59: ('Mirror Corridor', 'West Wing Inner Stairway'),
    60: ('Mirror Corridor', 'West Wing Outer Stairway'), 61: ('West Wing Inner Stairway', 'Trophy Room'),
    62: ('Library', "'Death' Passage"), 63: ('Concrete Passage 2', 'Concrete Passage 1'),
    64: ('Kitchen', 'Concrete Passage 2'), 65: ('Tea Room', 'Kitchen'), 67: ('Main Garden', 'Water Pool'),
    69: ('Falls Area', 'Zigzag Path'), 72: ('Boulder Passage 2', 'Underground Statue Room'),
    73: ('Forked Passage', 'Mining Area'), 74: ('Boulder Passage 1', 'Mining Area'), 75: ('Forked Passage', 'Generator Room'),
    76: ('Enrico Room', 'Generator Room'), 77: ('Boulder Passage 1', 'Spider Room'), 78: ('Spider Room', 'Straight Passage'),
    79: ('Boulder Passage 2', 'Straight Passage'), 81: ('Small Headstone Area', 'Muddy Path'),
    82: ('Forest Pathway', 'Small Headstone Area'), 83: ('Forest Pathway', 'Cabin'),
    84: ('Winding Underground Passage', 'Garbage Compactor Room'),
    85: ('Winding Underground Passage', 'Underground Storage Room'), 86: ('Winding Underground Passage', "Lisa's Room"),
    90: ('Residence Entry Corridor', 'Room 001'), 91: ('Room 001', 'Room 001 Bathroom'),
    92: ('Residence Entry Corridor', 'Residence Storeroom'), 93: ('Residence Entry Corridor', 'Rec Room'),
    94: ('Residence Central Corridor', 'Residence Entry Corridor'), 95: ('Residence Central Corridor', 'Room 002'),
    96: ('Residence Central Corridor', 'Gallery'), 97: ('Room 002 Bathroom', 'Room 002'),
    98: ('Gallery', 'Residence Medical Room'), 99: ('Gallery', 'Room 003'), 100: ('Gallery', 'Plant 42 Room'),
    101: ('Room 003', 'Room 003 Bathroom'), 102: ('Room 003', 'Plant 42 Room'), 103: ('Aqua Ring Entry', 'Aqua Ring Walkway'),
    104: ('Aqua Ring Entry', 'Aqua Ring Exit'), 105: ('Aqua Ring Walkway', 'Guard Room'),
    106: ('Aqua Ring Walkway', 'Control Room'), 107: ('Aqua Ring Exit', 'Aqua Ring Storage'),
    108: ('Aqua Ring Water Tank', 'Aqua Ring Storage'), 109: ('Aqua Ring Storage', 'Control Room'),
    111: ('Lab Entrance', 'Passage to Heliport'), 113: ('Lab Item Box Room', 'Lab Stairway'),
    114: ('Lab Stairway', 'Visual Data Room'), 115: ('Operating Room', "'O' Room"), 116: ('Morgue', "'O' Room"),
    117: ("'O' Room", 'Pass Code Corridor'), 118: ("'O' Room", 'Lab Elevator Entry'), 119: ("'O' Room", 'Lab Stairway'),
    120: ('X-Ray Room B', 'Pass Code Corridor'), 121: ('Pass Code Corridor', 'X-Ray Room A'),
    122: ('Cell Entrance', 'Pass Code Corridor'), 123: ('Cell', 'Cell Entrance'), 124: ('Lab Elevator Entry', 'Lounge Room'),
    125: ('Power Maze A', 'Lab Elevator Entry'), 128: ('Power Maze B', 'Power Maze A'),
    129: ('Power Control Room', 'Power Maze B'), 130: ('Main Laboratory', 'Main Laboratory Entrance'),
}
# game rooms whose other floor is a room of its own on the game's map: room -> (floor there, that room)
OTHER_FLOOR = {0x106: (1, 0x222), 0x101: (1, 0x21D), 0x112: (1, 0x21E), 0x207: (2, 0x120)}
FLOOR_NUMBER = {"Mansion 2F": 1, "Mansion 1F": 2}
TURNED = (0x401, 0x402)                                                    # these two lie on their side

SKULL = 21, 18                                                             # the simple one's size; Jill's arrow is 24
ICON = 32                                                                  # the drawn one's, with its empty edge (28 high)
RED, GREY, BLACK = 0xFF2F3AD6, 0xFF6A6D8A, 0xFF000000                      # map_render.STALKER_ON / STALKER_DOWN


# The Key Map's colours, darker for the game's own map (TessarionAM 2026-12-25 16:00: "I still want a darker colour for each used.
# The Purple and baby pink are too similar"). Chosen one by one: an equal share off all of them brings some too close.
KEY_COLOURS = {"Book of Curses": 0xB39B00, "Armor Key": 0x2F76B4, "Shield Key": 0xD06A00, "Helmet Key": 0x5A1CB8,
               "Royal Insignia Key": 0x8C1040, "Closet Key": 0x7BA6AD, "Lock Pick": 0xD0687F, "Master Key": 0xB0B0B0,
               "Power Key": 0x0D7F74, "001 Key": 0x6F9C1F, "003 Key": 0x73491C, "Gallery Key": 0xA01462,
               "Control Room Key": 0x0098AB}
CANT_OPEN, ONE_WAY = 0xA81010, 0x1A6B34
USED_NOW = 0x6318                                                          # the screen's "used" colour


def packed(rgb: int) -> int:
    """0xRRGGBB as the game keeps a colour."""
    r, g, b = rgb >> 16, rgb >> 8 & 0xFF, rgb & 0xFF
    return r | g << 8 | b << 16 | 0xFF << 24


def door_colour(d: Optional[dict]) -> int:
    """The colour of one Key Map door (tracker.map_state), or 0 for the game's own."""
    if d is None or d["kind"] in ("open", "unlocked"):
        return 0
    if d["kind"] in ("key", "item") and not d["ok"]:
        return packed(CANT_OPEN)
    if d["kind"] == "key":
        return packed(KEY_COLOURS[d["key"]])
    return packed(ONE_WAY) if d["kind"] == "one_sided" else 0


def door_colours(state) -> List[int]:
    """All 135, from tracker.map_state()'s result."""
    _counts, floors, elsewhere = state
    known = {frozenset((a, b)): d for a, b, d in elsewhere}
    known.update({frozenset((d["a"], d["b"])): d for doors in floors for d in doors})
    return [door_colour(known.get(frozenset(DOORS[n]))) if n in DOORS else 0 for n in range(DOOR_COUNT)]


def skull(cx: int, cy: int, down: bool) -> List[Tuple[int, int, int, int, int]]:
    """Until the drawn one (skull.py) is on the map's picture: rectangles (x, y, width, height, colour), seven squares by six, three pixels each, with a black edge."""
    x, y, colour = cx - SKULL[0] // 2, cy - SKULL[1] // 2, GREY if down else RED
    box = lambda c, r, w, h, col: (x + 3 * c, y + 3 * r, 3 * w, 3 * h, col)
    return [(x - 2, y + 1, 25, 13, BLACK), (x + 1, y - 2, 19, 22, BLACK),                       # the edge
            box(0, 1, 7, 3, colour), box(1, 0, 5, 6, colour),                                    # head and jaw
            box(1, 2, 2, 1, BLACK), box(4, 2, 2, 1, BLACK), box(3, 4, 1, 1, BLACK),              # eyes and nose
            box(2, 5, 1, 1, BLACK), box(4, 5, 1, 1, BLACK)]                                      # teeth


def colour_code(colours: int, table: int) -> bytes:
    """edi = the door's entry, esi = the game's colour for it, edx = the map screen. A door Jill has been through (the game's
    own "used" colour) is never shown as one she can't open."""
    return (bytes.fromhex("52 8bc7 2d") + struct.pack("<I", table)               # eax = the door's number
            + bytes.fromhex("33d2 b918000000 f7f1 5a 3d87000000 731c 8b0485") + struct.pack("<I", colours)
            + bytes.fromhex("85c0 7411 3d") + struct.pack("<I", packed(CANT_OPEN)) + bytes.fromhex("7508 3bb2") + struct.pack("<I", USED_NOW)
            + bytes.fromhex("7402 8bf0") + COLOUR_BYTES + b"\xc3")


def draw_code(at: int, base: int, jill: int, clear: int, draw: int) -> bytes:
    """ecx = the map screen. Jill's arrow, then of both lists (the icon, the key) the shapes of the area and floor shown."""
    c = bytearray(bytes.fromhex("53 56 57 8bd9"))                                 # push ebx, esi, edi; ebx = the screen
    call = lambda to: c.extend(b"\xe8" + struct.pack("<i", to - (at + len(c) + 5)))

    def jump(when: bytes) -> int:                # always the long form: a short one reaches 127 bytes, and going round a shape is
        c.extend(when + bytes(4))                # further (crash 2026-12-25 15:04: it went backwards when another area was shown)
        return len(c)

    def lands(*spots, to=None):
        for spot in spots:
            struct.pack_into("<i", c, spot - 4, (len(c) if to is None else to) - spot)
    call(jill)
    for n, shapes in enumerate((D_ICON, D_KEY)):
        c += b"\x8b\x3d" + struct.pack("<I", base + D_COUNTS + 4 * n) + b"\xbe" + struct.pack("<I", base + shapes)   # edi = how many; esi
        loop = len(c)
        c += bytes.fromhex("85ff")
        done = jump(b"\x0f\x84")
        skips = []
        for at_shape, field in ((0, AREA), (4, FLOOR)):
            c += b"\x8b\x46" + bytes([at_shape]) + b"\x3b\x83" + struct.pack("<I", field)
            skips.append(jump(b"\x0f\x85"))
        c += bytes.fromhex("83ec60 0f57c0 0f11442430 660f13442448 8bcc")            # what the game clears first; ecx = the shape
        call(clear)
        c += bytes.fromhex("8b4608 8b0403 89442408")                               # the picture
        for k in range(4):                                                         # x, y, w, h
            c += b"\x8b\x46" + bytes([12 + 4 * k]) + b"\x89\x44\x24" + bytes([0x10 + 4 * k])
        for k in range(4):                                                         # which piece of the picture
            c += b"\x8b\x46" + bytes([32 + 4 * k]) + b"\x89\x44\x24" + bytes([0x30 + 4 * k])
        c += bytes.fromhex("33c0 890424 8b461c 89442440 8bc4 50 8bcb")              # its colour; push the shape; ecx = the screen
        call(draw)
        c += bytes.fromhex("83c460")
        lands(*skips)
        c += b"\x83\xc6" + bytes([SHAPE.size]) + b"\x4f"
        lands(jump(b"\xe9"), to=loop)
        lands(done)
    return bytes(c + bytes.fromhex("5f 5e 5b c3"))


# ------------------------------------------------------------------ the key
# Where it fits on each floor, on the finished 960 x 720 screen (every floor was drawn with the game's own code and looked at):
# (area, floor) -> left, top, columns, rows. Else on the left, under the compass.
PLACES = {(0, 2): (600, 599, 3, 4), (0, 1): (448, 220, 1, 11), (1, 2): (742, 528, 1, 7), (1, 3): (66, 298, 1, 9),
          (2, 2): (592, 216, 3, 5), (2, 3): (66, 468, 1, 10)}
ELSEWHERE = (66, 262, 1, 11)
LINE, LETTERS, BAR = 20, 0.6, 22                                           # a row; the words' size; the bar with a gap
OWN_COLOURS = 0x00CCC7D8                                                   # the game's: used, not used yet


def key_shapes(colours: List[int], doors_of: Dict[Tuple[int, int], set], widths: Dict[str, int], own=(0x808D080B, 0x80606060)) -> list:
    """The key of every floor: the colours its doors have now, as bars, with their names. colours: door_colours()."""
    from .map_key import CANT, NEW, ONE_WAY as ONE, USED, where
    states = [(CANT, packed(CANT_OPEN)), (ONE, packed(ONE_WAY)), (USED, own[0]), (NEW, own[1])]
    keys = [(k, packed(rgb)) for k, rgb in KEY_COLOURS.items()]
    out = []
    for (area, floor), doors in sorted(doors_of.items()):
        shown = {colours[n] for n in doors}
        rows = [r for r in keys + states[:2] if r[1] in shown] + states[2:]
        left, top, columns, deep = PLACES.get((area, floor), ELSEWHERE)
        deep = max(deep, -(-len(rows) // columns)) if columns > 1 else deep
        x = left
        for start in range(0, len(rows), deep):
            part = rows[start:start + deep]
            for n, (name, colour) in enumerate(part):
                y = top + n * LINE
                # the screen is drawn at nine tenths, from 48, 36
                spot = lambda px, py, w, h: (round((px - 48) / 0.9), round((py - 36) / 0.9), round(w / 0.9), round(h / 0.9))
                u, v = where(name)
                wide = (widths[name] + 1) // 2 * 2
                piece = (u // 2, v // 2, (u + wide) // 2, v // 2 + 16)
                out.append((area, floor, PLAIN, *spot(x, y + 4, 18, 11), BLACK, 0, 0, 32, 32))
                out.append((area, floor, PLAIN, *spot(x + 1, y + 6, 16, 6), colour, 0, 0, 32, 32))
                for shift, ink in ((1, BLACK), (0, 0xFFFFFFFF)):
                    out.append((area, floor, WORDS, *spot(x + BAR + shift, y + shift, wide * LETTERS, 32 * LETTERS), ink, *piece))
            x += round(BAR + max(widths[name] for name, _c in part) * LETTERS) + 10
    return out[:MOST_KEY]


class GameMap:
    def __init__(self, conn):
        self.conn, self.base, self.rooms, self.starts = conn, 0, b"", ()
        self.colours: Optional[list] = None
        self.icon: Optional[bytes] = None
        self.key: Optional[tuple] = None
        self.doors_of: Dict[Tuple[int, int], set] = {}
        self.own = (0x808D080B, 0x80606060)

    def install(self):
        conn = self.conn
        colour, jill = rebase(conn, COLOUR_SITE), rebase(conn, JILL_SITE)
        own = b"\xe8" + struct.pack("<i", rebase(conn, DRAW_JILL) - (jill + 5))
        now, there = conn.read_bytes(colour, 5), conn.read_bytes(jill, 5)
        self.rooms = conn.read_bytes(rebase(conn, ROOM_TABLE), ROOM_STEP * ROOM_COUNT)
        counts = struct.unpack("<7I", conn.read_bytes(rebase(conn, STAGES), 28))
        self.starts = tuple(sum(counts[:n + 1]) for n in range(7))               # the first map room of each stage
        self.counts = counts
        for n in range(ROOM_COUNT):
            area, floor, *doors = struct.unpack_from("<10I", self.rooms, n * ROOM_STEP + 0x18)
            if area < 5 and any(self.rooms[n * ROOM_STEP + 0x58:n * ROOM_STEP + 0x60]):
                self.doors_of.setdefault((area, floor), set()).update(d for d in doors if d < DOOR_COUNT)
        self.own = struct.unpack("<2I", conn.read_bytes(rebase(conn, OWN_COLOURS), 8))
        if now != COLOUR_BYTES or there != own:                                 # ours, from before the client restarted
            base = colour + 5 + struct.unpack("<i", now[1:])[0] if now[:1] == b"\xe8" else 0
            olds = [base - d for d in (D_COLOUR_CODE, 0x380) if base]           # (0x380: the first version's)
            old = next((b for b in olds if conn.read_bytes(b, 7) == FAMILY), None)
            if old is None:
                raise RuntimeError(f"unexpected game code at {COLOUR_SITE:#x}")
            if conn.read_bytes(old, 8) == MAGIC:
                self.base = old
                conn.write_bytes(old + D_COUNTS, bytes(8))
                self._write_code()                                              # the client may be newer than the one that made it
                if there == own:                                                # it stopped between the two writes
                    conn.write_code(jill, b"\xe8" + struct.pack("<i", old + D_DRAW_CODE - (jill + 5)))
                return
        base = self.base = conn.alloc_code(SIZE)
        conn.write_bytes(base, MAGIC + bytes(D_ICON - len(MAGIC)))
        self._write_code()
        conn.write_code(colour, b"\xe8" + struct.pack("<i", base + D_COLOUR_CODE - (colour + 5)))
        conn.write_code(jill, b"\xe8" + struct.pack("<i", base + D_DRAW_CODE - (jill + 5)))

    def _write_code(self):
        conn, base = self.conn, self.base
        for at, code in ((D_COLOUR_CODE, colour_code(base + D_COLOURS, rebase(conn, DOOR_TABLE))),
                         (D_DRAW_CODE, draw_code(base + D_DRAW_CODE, base, rebase(conn, DRAW_JILL), rebase(conn, CLEAR_SHAPE),
                                                 rebase(conn, DRAW_SHAPE)))):
            if conn.read_bytes(base + at, len(code)) != code:
                conn.write_bytes(base + at, code)

    # ------------------------------------------------------------------ doors
    def set_colours(self, colours: Iterable[int]):
        colours = list(colours)
        if colours != self.colours:
            self.conn.write_bytes(self.base + D_COLOURS, struct.pack(f"<{DOOR_COUNT}I", *colours))
            self.colours = colours

    # ------------------------------------------------------------------ the stalker
    def _row(self, room: int):
        """(left, top, dx, dy, x scale, y scale, area, floor), (width, height) of a game room on the map, or None."""
        stage, n = room >> 8, room & 0xFF
        if not 1 <= stage < 6 or n >= self.counts[stage + 1]:
            return None
        at = (self.starts[stage] + n) * ROOM_STEP
        row, size = struct.unpack_from("<4i2f2i", self.rooms, at), struct.unpack_from("<2i", self.rooms, at + 0x58)
        return (row, size) if size[0] and size[1] else None

    def place(self, room: int, pos=None) -> Optional[Tuple[int, int, int, int]]:
        """(area, floor, x, y) on the game's map of a point in a game room; without a point, the room's middle."""
        if pos is not None and room in OTHER_FLOOR:
            from ..map_layout import FLOORS
            from ..map_position import locate
            where = locate(room, pos)
            if where is not None and FLOOR_NUMBER.get(FLOORS[where.floor][0]) == OTHER_FLOOR[room][0]:
                room = OTHER_FLOOR[room][1]
        found = self._row(room)
        if found is None:
            return None
        (left, top, dx, dy, sx, sy, area, floor), (w, h) = found
        if pos is None:
            return area, floor, left + w // 2, top + h // 2
        x, z = (pos[2], -pos[0]) if room in TURNED else (pos[0], pos[2])
        x, y = left + dx + int(0.015 * sx * x), top - dy + int(0.015 * sy * z)
        # an arrival spot is at the door: keep the whole icon in the room
        inside = lambda v, lo, size, half: lo + size // 2 if size <= 2 * half else min(max(v, lo + half), lo + size - half)
        return area, floor, inside(x, left, w, 14), inside(y, top, h, 13)

    def set_stalker(self, at: Optional[Tuple[int, int, int, int]], down: bool = False, drawn: bool = False):
        """drawn: map_key's corner is on the map's picture, with the skull."""
        shapes = []
        if at and drawn:
            from .map_key import SKULL as SPOT
            u, v = SPOT[0] // 2, SPOT[1] // 2
            shapes = [(*at[:2], WORDS, at[2] - ICON // 2, at[3] - ICON // 2, ICON, ICON, GREY if down else RED, u, v, u + 32, v + 32)]
        elif at:
            shapes = [(*at[:2], PLAIN, x, y, w, h, c, 0, 0, 32, 32) for x, y, w, h, c in skull(at[2], at[3], down)][:MOST]
        data = b"".join(SHAPE.pack(*s) for s in shapes)
        if data != self.icon:
            self._list(0, D_ICON, data)
            self.icon = data

    # ------------------------------------------------------------------ the key
    def set_key(self, widths: Optional[Dict[str, int]]):
        """widths: map_key's, once its words are on the map's picture; None = no key."""
        now = (tuple(self.colours), True) if widths and self.colours and any(self.colours) else None
        if now != self.key:
            self._list(1, D_KEY, b"".join(SHAPE.pack(*s) for s in key_shapes(self.colours, self.doors_of, widths, self.own))
                       if now else b"")
            self.key = now

    def _list(self, n: int, at: int, data: bytes):
        count = self.base + D_COUNTS + 4 * n
        self.conn.write_bytes(count, bytes(4))                                  # nothing is drawn while it changes
        if data:
            self.conn.write_bytes(self.base + at, data)
            self.conn.write_bytes(count, struct.pack("<I", len(data) // SHAPE.size))
