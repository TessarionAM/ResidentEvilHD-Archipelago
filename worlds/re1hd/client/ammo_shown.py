"""The Samurai Edge shows its rounds (TessarionAM 2026-12-23: "is there a way to show the actual bullet count").

The game draws a gun's rounds by a small table, one byte per item from number 5 on: 0 = the endless sign, 1 / 2 =
acid / incendiary, 3 = the flamethrower's fuel, 4 = a plain number. Only the Samurai Edge (5) and the unlimited
Rocket Launcher (14) have 0. The table is in the game three times.

It also holds 30 ("can we raise the bullet count to 30"). A gun's object has its capacity at +0x1000: reloading
fills up to it (0x6AA757) and 0x6B6DF0 cuts anything above it, so 30 in the box alone would come out as 15. The
Samurai Edge (class uWep1b) gets its 15 when the object is made, at 0x6BD037.

The Bonus Rocket Launcher (item 14, class uWep17, made at 0x6BBED2) is the normal one (uWep16, 0x6BBDA2) with no
end to its rockets: capacity and rounds -1, 0 rounds a shot and the "unlimited" bit. LAUNCHER gives it the normal
one's numbers, so it holds 4 and uses them up (TessarionAM 2026-12-24: "the 4 shots we was supposed to give it").

TessarionAM 2026-12-24 16:33: the slot counted down, but it went on firing past 0, and the Weapon panel still had the
endless sign for both guns.
  * The panel has a table of its own (0x546F40), by weapon kind from 5 on: kinds 7 (item 14) and 13 (item 5) get the
    endless sign. PANEL points them at the plain number.
  * "Can this gun fire?" is one function (0x6B6AD0): yes for the unlimited bit, else rounds > 0. CAN_FIRE asks for
    rounds whenever a shot costs any, bit or no bit; only what costs nothing (the knives) is always ready.
  * MADE_BIT: the Samurai Edge isn't made with the unlimited bit any more (client/filters.LimitedAmmo took it away
    half a second later).

TessarionAM 2026-12-24 18:07: "still has infinite ammo even though the ammo count shows 0". The log had the gun at 0 of 4,
1 a shot, so 0x6B6AD0 must have said no; which way the shot came is still not known. But every shot of Jill's ends in one
call (0x6AC090) of the gun's own "fire" (+0x90 in its class), which makes the rocket. FIRE puts our stub in there: at 0 it
does nothing. And an empty one is thrown away (game_bridge._empty_launcher_tick), as he suggested.

RELOADING. What can be loaded into what is a list per item (item data 0xCC11D0, 144 bytes each: +54h count, +58h
list; an entry is other item, this item, most rounds, 0). Reloading by button (0x6AA730) and combining in the inventory
both read it. The Samurai Edge has none, so it couldn't be reloaded at all. It and the Handgun Magazine now have each
other, up to 30 rounds, like the Handgun up to its 15.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

TABLES = (0x00546770, 0x00546F78, 0x0051AC34)
BEFORE = bytes.fromhex("0004040102040403040004")          # items 5 to 15
AFTER = b"\x04" + BEFORE[1:9] + b"\x04" + BEFORE[10:]          # 5 and 14: a number
OLD_AFTER = b"\x04" + BEFORE[1:]
CAPACITY, GUN_CLASS, ROUNDS = 0x1000, "uWep1b", 30
LAUNCHER_CLASS = "uWep17"
MADE = 0x006BD037                                       # mov [edi+1000h], 15
MADE_BEFORE = b"\xc7\x87" + struct.pack("<II", CAPACITY, 15)
MADE_AFTER = MADE_BEFORE[:6] + struct.pack("<I", ROUNDS)
LAUNCHER = (                                            # (address, before, after)
    (0x006BBF05, "c78600100000ffffffff", "c7860010000004000000"),      # capacity
    (0x006BBF0F, "c786fc0f0000ffffffff", "c786fc0f000004000000"),      # rounds
    (0x006BBF23, "c7860410000000000000", "c7860410000001000000"),      # rounds a shot
    (0x006BBF2D, "838ed011000002", "838ed011000000"),                  # the unlimited bit
    (0x006BD3C1, "838fd011000002", "838fd011000000"),                  # the Samurai Edge's
    (0x006B6AD0, "8b81d0110000d1e8a8017403b001c383b9fc0f0000000f9fc0c3",       # can it fire?
                 "8b810410000085c07f03b001c383b9fc0f0000000f9fc0c39090"),
)
PANEL, ENDLESS, NUMBER = 0x00546F40, 0x00546BB9, 0x00546BC0      # jump table by kind - 5
PANEL_KINDS = (7, 13)
ITEM_DATA, ITEM_SIZE, LIST_COUNT, LIST = 0x00CC11D0, 144, 0x54, 0x58
FIRE, FIRE_CODE = 0x00C5DB00, 0x006B9590                  # uWep17's own "fire", in its class; thiscall (aim)
FIRE_MAGIC, FIRE_SIZE = b"RE1HLNC1", 0x40
SAMURAI, HANDGUN, MAGAZINE, NONE = 5, 3, 17, 255
LOADS = {SAMURAI: ((MAGAZINE, SAMURAI, ROUNDS, 0),),
         MAGAZINE: ((HANDGUN, MAGAZINE, 15, 0), (SAMURAI, MAGAZINE, ROUNDS, 0), (MAGAZINE, MAGAZINE, NONE, 0))}
LOADS_BEFORE = {SAMURAI: (), MAGAZINE: ((HANDGUN, MAGAZINE, 15, 0), (MAGAZINE, MAGAZINE, NONE, 0))}


def fire_code(base: int, own: int) -> bytes:
    """ecx = the launcher: at 0 rounds no rocket, else the game's own."""
    c = b"\x83\xb9\x04\x10\0\0\0\x7e\x0d"                              # cmp [ecx+1004h], 0 (a shot costs nothing); jle own
    c += b"\x83\xb9\xfc\x0f\0\0\0\x7f\x04"                              # cmp [ecx+0FFCh], 0; jg own
    c += b"\x90\xc2\x04\0"                                             # ret 4
    return c + b"\xe9" + struct.pack("<i", own - (base + len(c) + 5))


class AmmoShown:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        places = [rebase(self.conn, t) for t in TABLES]
        now = [self.conn.read_bytes(p, len(BEFORE)) for p in places]
        made = rebase(self.conn, MADE)
        gun = self.conn.read_bytes(made, len(MADE_BEFORE))
        launcher = [(rebase(self.conn, at), bytes.fromhex(old), bytes.fromhex(new)) for at, old, new in LAUNCHER]
        if (any(n not in (BEFORE, OLD_AFTER, AFTER) for n in now) or gun[:6] != MADE_BEFORE[:6]
                or any(self.conn.read_bytes(at, len(old)) not in (old, new) for at, old, new in launcher)):
            raise RuntimeError("unexpected game code where the rounds are drawn")
        for place, n in zip(places, now):
            for i in (0, 9):
                if n[i] != AFTER[i]:
                    self.conn.write_code(place + i, AFTER[i:i + 1])
        if gun == MADE_BEFORE:
            self.conn.write_code(made, MADE_AFTER)
        for at, old, new in launcher:
            if self.conn.read_bytes(at, len(old)) != new:
                self.conn.write_code(at, new)
        self._panel()
        self._fire()
        self._loads()
        log.info("Samurai Edge: its rounds are shown, it holds %d and takes Handgun Magazines. "
                 "Bonus Rocket Launcher: 4 rockets.", ROUNDS)

    def _u32(self, at: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(at, 4))[0]

    def _panel(self):
        endless, number = rebase(self.conn, ENDLESS), rebase(self.conn, NUMBER)
        for kind in PANEL_KINDS:
            at = rebase(self.conn, PANEL) + (kind - 5) * 4
            now = self._u32(at)
            if now == endless:
                self.conn.write_code(at, struct.pack("<I", number))
            elif now != number:
                raise RuntimeError(f"unexpected game code at {PANEL:#x}")

    def _fire(self):
        at, own = rebase(self.conn, FIRE), rebase(self.conn, FIRE_CODE)
        now = self._u32(at)
        if now == own:
            base = self.conn.alloc_code(FIRE_SIZE)
            self.conn.write_bytes(base, FIRE_MAGIC)
            self.conn.write_bytes(base + 16, fire_code(base + 16, own))
            self.conn.write_code(at, struct.pack("<I", base + 16))
        elif self.conn.read_bytes(now - 16, 8) != FIRE_MAGIC:
            raise RuntimeError(f"unexpected game data at {FIRE:#x}")

    def _entries(self, item: int) -> tuple:
        at = rebase(self.conn, ITEM_DATA) + item * ITEM_SIZE
        count, where = self._u32(at + LIST_COUNT), self._u32(at + LIST)
        if not count or not where or count > 8:
            return ()
        data = self.conn.read_bytes(where, 16 * count)
        return tuple(struct.unpack_from("<4I", data, 16 * i) for i in range(count))

    def _loads(self):
        """The Samurai Edge and the Handgun Magazine go together."""
        now = {item: self._entries(item) for item in LOADS}
        kinds = lambda lists: {item: [e[:2] for e in entries] for item, entries in lists.items()}
        if kinds(now) == kinds(LOADS):                                 # (the most rounds may be gun_stats.py's)
            return
        if now != LOADS_BEFORE:
            raise RuntimeError(f"unexpected item data: {now}")
        base = self.conn.alloc_code(16 * sum(len(v) for v in LOADS.values()))
        for item, entries in LOADS.items():
            self.conn.write_bytes(base, b"".join(struct.pack("<4I", *e) for e in entries))
            at = rebase(self.conn, ITEM_DATA) + item * ITEM_SIZE
            self.conn.write_bytes(at + LIST, struct.pack("<I", base))      # the list first: a longer count is never
            self.conn.write_bytes(at + LIST_COUNT, struct.pack("<I", len(entries)))    # used with the old one
            base += 16 * len(entries)

    def tick(self, units, still_there):
        """The gun Jill already had in her hands when the client started. And each change of the launcher's rounds goes
        into the log, so a shot at 0 (never explained: every way to fire asks 0x6B6AD0) would show."""
        for _line, obj, name, state in units:
            if name == LAUNCHER_CLASS and state not in (3, 4):
                fields = struct.unpack("<3I", self.conn.read_bytes(obj + 0xFFC, 12)) + (self._u32(obj + 0x11D0),)
                if fields != getattr(self, "_seen", None):
                    self._seen = fields
                    log.debug("Bonus Rocket Launcher: rounds %d of %d, %d a shot, flags %#x.",
                              *(v - (1 << 32) if v >> 31 else v for v in fields[:3]), fields[3])
            if name == GUN_CLASS and state not in (3, 4):
                cap = struct.unpack("<I", self.conn.read_bytes(obj + CAPACITY, 4))[0]
                if cap == 15 and still_there(obj, name) and self._u32(rebase(self.conn, MADE) + 6) == ROUNDS:
                    self.conn.write_bytes(obj + CAPACITY, struct.pack("<I", ROUNDS))
