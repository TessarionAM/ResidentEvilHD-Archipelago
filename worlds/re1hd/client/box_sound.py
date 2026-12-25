"""The item box's own sounds where there is no item box (TessarionAM 2026-12-24 20:36: "Can you fix the item box sound now").

The lid opening, the lid closing and an item being moved are sounds 33h, 34h and 35h of bank 1 (0x6946C4, 0x69495A,
0x54CA44), and bank 1 is the room's own sound file ([0xD5971C] + 0x5C6F4): only the rooms with an item box have them.

So every room also loads the Mansion Drug Room's sounds (150 KB; r100, a box room), in the list the game makes of what a
room needs (0x48CA65), and it goes with the room like the rest. While a box opened by the client is open, those three
sounds are taken from there (0x4E0C48); every other sound stays the room's.

Only in the room the box was opened in (crash 2026-12-25 13:43: a shortcut with the box still open, then the lid's sound
from the file of the room Jill had left, 0x7C210E). The routine itself compares the room's own sound file.
"""
import logging
import struct

from .enemy_rando import rebase
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

LOAD_SITE, LOAD = 0x0048CA65, 0x00482330                         # call LOAD(path, class): one file for this room
PLAY_SITE, PLAY_BYTES = 0x004E0C48, bytes.fromhex("8bac83f0c60500")    # mov ebp,[ebx+eax*4+5C6F0h] (the bank)
BANK_DTI = 0x00D5A08C
BANK_PATHS = tuple(b"sound\\se\\r1\\r100\\" + lang + b"\\r100" for lang in (b"eng", b"jpn"))
OPEN, CLOSE = 0x33, 0x34
MAGIC = b"RE1BOXS2"
SOUND, ROOM_BANK = 0x00D5971C, 0x5C6F4                       # the sound system; the room's own bank in it
D_BANK, D_ROOM, D_LOAD, D_PLAY, SIZE = 0x08, 0x0C, 0x10, 0x80, 0x100


def load_code(at: int, load: int) -> bytes:
    """The room's own file, then the same path with its last part "\\\\rN\\\\rNNN" made "\\\\r1\\\\r100"."""
    c = bytearray(bytes.fromhex("53 56 57 8bd9 8b742410 8b7c2414 57 56"))   # push ebx,esi,edi; ebx = list; path; class
    call = lambda: c.extend(b"\xe8" + struct.pack("<i", load - (at + len(c) + 5)))
    call()
    c += bytes.fromhex("8bc6 803800 7403 40 ebf8")                          # eax = the end of the path
    c += b"\xc7\x40\xf8\\r1\\" + b"\xc7\x40\xfcr100"                        # mov [eax-8],"\r1\" / mov [eax-4],"r100"
    c += bytes.fromhex("57 56 8bcb")
    call()
    return bytes(c + bytes.fromhex("5f 5e 5b c20800"))


def play_code(bank: int, room: int) -> bytes:
    """What was there; then, for bank 1 and sounds 33h-35h, the bank at `bank` if there is one and the room's own
    bank (ebp) is still the one at `room`."""
    return (PLAY_BYTES + bytes.fromhex("83f801 751f 3b2d") + struct.pack("<I", room) + bytes.fromhex("7517 8b442414 83e833 83f802 770b a1") + struct.pack("<I", bank)
            + bytes.fromhex("85c0 7402 8be8 c3"))


class BoxSound:
    def __init__(self, conn):
        self.conn, self.base = conn, 0

    def install(self):
        conn = self.conn
        load_site, play_site = rebase(conn, LOAD_SITE), rebase(conn, PLAY_SITE)
        load = rebase(conn, LOAD)
        own = b"\xe8" + struct.pack("<i", load - (load_site + 5))
        now, play = conn.read_bytes(load_site, 5), conn.read_bytes(play_site, 7)
        if now != own:                                           # ours, from before the client restarted
            base = load_site + 5 + struct.unpack("<i", now[1:])[0] - D_LOAD if now[0] == 0xE8 else 0
            if not base or conn.read_bytes(base, 8) != MAGIC:
                raise RuntimeError(f"unexpected game code at {LOAD_SITE:#x}")
            self.base = base
        else:
            if play != PLAY_BYTES:
                raise RuntimeError(f"unexpected game code at {PLAY_SITE:#x}")
            self.base = base = conn.alloc_code(SIZE)
            conn.write_bytes(base, MAGIC + bytes(8))
            conn.write_bytes(base + D_LOAD, load_code(base + D_LOAD, load))
            conn.write_bytes(base + D_PLAY, play_code(base + D_BANK, base + D_ROOM))
            conn.write_code(play_site, b"\xe8" + struct.pack("<i", base + D_PLAY - (play_site + 5)) + b"\x66\x90")
            conn.write_code(load_site, b"\xe8" + struct.pack("<i", base + D_LOAD - (load_site + 5)))
        self.use(False)

    def use(self, on: bool) -> bool:
        """Take the box's sounds from the extra file. False: it isn't loaded (the room came before the client)."""
        bank = own = 0
        if on:
            sound = struct.unpack("<I", self.conn.read_bytes(rebase(self.conn, SOUND), 4))[0]
            own = struct.unpack("<I", self.conn.read_bytes(sound + ROOM_BANK, 4))[0] if sound else 0
            bank = next(filter(None, (find_resource(self.conn, p, BANK_DTI) for p in BANK_PATHS)), 0)
        self.conn.write_bytes(self.base + D_BANK, struct.pack("<II", bank, own))
        return bool(bank)
