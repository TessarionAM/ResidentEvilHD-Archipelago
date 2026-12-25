"""The one place where the game reads a picture before the graphics card gets it (`call read(buffer, size)`, 0x88FAFB).

Three of our features sit there: the Files screen's names (file_names.py), the Large Gallery's portrait (gallery.py) and the
map's key (map_key.py).
Each has a block of code memory with its MAGIC at the start and its stub at +0x10, and each stub starts by calling the
read for the game, so they can stand in a row: site -> names -> portrait -> read. The names' stub must stay first: it finds
the texture through the stack (play test 2026-12-24 22:25: with both on, the second one refused to start).
"""
import struct
from typing import List, Tuple

from .enemy_rando import rebase

SITE, READ = 0x0088FAFB, 0x006D9990
D_STUB = 0x10
START = b"\xff\x74\x24\x08\xff\x74\x24\x08\xe8"          # push size; push buffer; call (the next one)
NAMES, PORTRAIT, MAP_KEY = b"RE1FILE2", b"RE1PORT2", b"RE1MKEY1"


def _target(conn, call: int) -> int:
    code = conn.read_bytes(call, 5)
    if code[:1] != b"\xe8":
        raise RuntimeError(f"unexpected game code at {SITE:#x}")
    return (call + 5 + struct.unpack("<i", code[1:])[0]) & 0xFFFFFFFF


def chain(conn) -> List[Tuple[bytes, int]]:
    """Our blocks on the way to the game's read, first to last: [(magic, base)]."""
    out, call, read = [], rebase(conn, SITE), rebase(conn, READ)
    for _ in range(5):
        to = _target(conn, call)
        if to == read:
            return out
        magic = conn.read_bytes(to - D_STUB, 8)
        if magic not in (NAMES, PORTRAIT, MAP_KEY) or conn.read_bytes(to, len(START)) != START:
            break
        out.append((magic, to - D_STUB))
        call = to + len(START) - 1
    raise RuntimeError(f"unexpected game code at {SITE:#x}")


def place(conn, magic: bytes) -> Tuple[int, int]:
    """For a new block: (the call to turn to it, what its own stub must call)."""
    call = rebase(conn, SITE)
    if magic != NAMES:
        for _magic, base in chain(conn):
            call = base + D_STUB + len(START) - 1
    return call, _target(conn, call)


def turn(conn, call: int, base: int):
    conn.write_code(call + 1, struct.pack("<i", base + D_STUB - (call + 5)))
