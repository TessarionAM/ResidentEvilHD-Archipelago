"""Option manual_reload (TessarionAM 2026-12-25 01:27: "a YAML option that does not let the player reload from the
inventory. They have to manually reload").

What can be loaded into what is a list with each item (ammo_shown.py). The menu looks through it in three places: combining
in the inventory (0x54DA40) and an exchange in the item box, either way round (0x54D150; the gun is loaded there as well).
Those three ask for the item's data through our stub, which gives guns and ammo a copy without each other. Two stacks of
the same ammo still go together. The reload button (0x6AA730) asks for the real one, so it works as always.

The Grenade Launcher isn't changed: its own shooting code (0xC5B754) has no reloading, so combining is the only way to
load it or to change its shells.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

SITES, ITEM = (0x0054DA82, 0x0054D1C6, 0x0054D51A), 0x00549280          # call ITEM(number) -> its data
ITEM_DATA, ITEM_SIZE, LIST_COUNT, LIST = 0x00CC11D0, 144, 0x54, 0x58
GUNS = (3, 5, 6, 11, 13)               # Handgun, Samurai Edge, Shotgun, Magnum, Assault Shotgun
AMMO = (17, 18, 25)                    # Handgun Magazine, Shotgun Shells, Magnum Rounds
HIGHEST, STACK = 26, 255
MAGIC = b"RE1RELD1"
D_CODE, D_TABLE, D_STACKS, D_ITEMS = 0x08, 0x40, 0xC0, 0x100
SIZE = D_ITEMS + ITEM_SIZE * (len(GUNS) + len(AMMO))


def code(base: int, item: int) -> bytes:
    """The copy, if there is one for this number; else the game's own answer."""
    c = b"\x8b\x44\x24\x04" + b"\x83\xf8" + bytes([HIGHEST]) + b"\x73\x0e"             # mov eax,[esp+4]; cmp; jae own
    c += b"\x8b\x04\x85" + struct.pack("<I", base + D_TABLE) + b"\x85\xc0\x74\x03"       # mov eax,[eax*4+table]; test; jz own
    c += b"\xc2\x04\0"                                                                   # ret 4
    return c + b"\xe9" + struct.pack("<i", item - (base + D_CODE + len(c) + 5))


class ManualReload:
    def __init__(self, conn):
        self.conn, self.base, self.on = conn, 0, None

    def _call(self, site: int, to: int) -> bytes:
        return b"\xe8" + struct.pack("<i", to - (rebase(self.conn, site) + 5))

    def install(self):
        found = set()
        for site in SITES:
            now = self.conn.read_bytes(rebase(self.conn, site), 5)
            if now == self._call(site, rebase(self.conn, ITEM)):
                continue
            base = rebase(self.conn, site) + 5 + struct.unpack("<i", now[1:])[0] - D_CODE
            if now[:1] != b"\xe8" or self.conn.read_bytes(base, 8) != MAGIC:
                raise RuntimeError(f"unexpected game code at {site:#x}")
            found.add(base)                                       # an earlier client's
        self.base = found.pop() if len(found) == 1 else 0

    def _make(self):
        conn, base = self.conn, self.conn.alloc_code(SIZE)
        table, stacks, items = [0] * HIGHEST, b"", b""
        for n in GUNS + AMMO:
            data = bytearray(conn.read_bytes(rebase(conn, ITEM_DATA) + ITEM_SIZE * n, ITEM_SIZE))
            same = n in AMMO
            struct.pack_into("<II", data, LIST_COUNT, same, base + D_STACKS + len(stacks) if same else 0)
            if same:
                stacks += struct.pack("<4I", n, n, STACK, 0)
            table[n] = base + D_ITEMS + len(items)
            items += bytes(data)
        conn.write_bytes(base, MAGIC + code(base, rebase(conn, ITEM)))
        conn.write_bytes(base + D_TABLE, struct.pack(f"<{HIGHEST}I", *table))
        conn.write_bytes(base + D_STACKS, stacks)
        conn.write_bytes(base + D_ITEMS, items)
        self.base = base

    def set(self, on: bool):
        if on == self.on:
            return
        if on and not self.base:
            self._make()
        to = self.base + D_CODE if on else rebase(self.conn, ITEM)
        for site in SITES:
            if self.conn.read_bytes(rebase(self.conn, site), 5) != self._call(site, to):
                self.conn.write_code(rebase(self.conn, site), self._call(site, to))
        if on or self.on:
            log.info("Guns can be loaded in the inventory: %s.", "no" if on else "yes")
        self.on = on
