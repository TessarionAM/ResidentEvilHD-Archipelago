"""The Armor Room's knights, with their parts dealt out anew (random_puzzles: armor_room, TessarionAM 2026-12-24 20:36:
"Build the randomised puzzles for the Armor push trap puzzle").

Room 0x205. Four knights (objects 0-3) are pushed onto their vents, then the switch opens the case if all four are in
(0x616350: flags 1-4 on, 5 off). When a knight reaches its vent the game runs that knight's own function:
  * 0x617270  knight 0  pushes the other three out
  * 0x617960  knight 1  pulls knight 0 in
  * 0x617D10  knight 2  pushes 0 and 1 out
  * 0x618220  knight 3  pushes 0 and 2 out
so the one answer is 3, 2, 1, and 0 comes by itself. armor_room.c is one function that does all of this for any knight by
a table; the table is the game's own with the knights swapped. The four places where the game picks the functions
(0x61719D...) are pointed at ours, or back.
"""
import logging
import struct
from typing import Dict, Sequence, Tuple

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

ROOM = 0x205
# where the game takes the function for a knight (mov [ecx+0F4h], function), and that function
PICK = {0: (0x0061719D, 0x00617270), 1: (0x006171A9, 0x00617960), 2: (0x006171B5, 0x00617D10), 3: (0x006171C1, 0x00618220)}
PICK_HEAD = bytes.fromhex("c781f4000000")
VANILLA = (3, 2, 1, 0)                                   # the order they go in; the last comes by itself
FUNCTIONS = (0x004F2150, 0x006AF060, 0x006AF430, 0x006AF3C0, 0x0047DDA0, 0x0047E090, 0x0068CB50, 0x004E0D10, 0x0046BB80,
             0x004919A0, 0x004EE3B0, 0x004EE390, 0x004EE130, 0x004EE110)
POINTERS, WAIT, ORIGIN = (0x00CF2FC8, 0x00CF2F28, 0x00D5971C), 0x006AF170, 0x00D58DF0
HOMES = (0x00CD30A8, 0x00CD30C8, 0x00CD30E8, 0x00CD3108)
FREE_AREA, IN_AREA, VENT = (10, 8, 11, 9), (14, 12, 15, 13), (4, 2, 5, 3)
MAGIC = b"RE1ARMR1"
D_TABLE, D_STUB, D_CODE, SIZE = 0x10, 0x90, 0x100, 0x1000
ENTRY = 0xa8
CODE = bytes.fromhex(
    "5589e5575689d65389c383ec288b50508b78308b40088955e4518b08ff531489c18b431052526a018b55e4526aff518b53088b12ffb29c03"
    "0000566a018b08ffd783c4148d65f45b5e5f5dc35589d189e55689d65389c383ec0c6a01ff501883c40c84c0750431c0eb3783ec0c89f16a"
    "02ff531883c40c84c074eb83ec0c89f16a03ff531883c40c84c074da83ec0c89f16a04ff531883c40c84c00f95c00fb6c08d65f85b5e5dc3"
    "5589e557565383ec3c8b450c8b7d088b5d108945d48b875801000085c0753831c08b4dd4ba1800000089876001000089d8e822ffffffd943"
    "548b434cc78758010000010000008987fc000000d99ff8000000e9c1040000480f850c0200008b45d483ec0c89f98d700156ff531883c40c"
    "84c00f85a004000083ec0c89f956ff531c8b43088b088b45d40fb644036c81c1a003000050ff53248b43088b088b45d40fb644037081c1a0"
    "03000050ff53288b4308ff75d48b08ff531489c183c40c85c0740b83ec0c6a01ff532c83c40c31f68b45d489f18975d0460fb60403d3f8a8"
    "01742083ec0c89f956ff531883c40c84c074108a4dd0b801000000d3e00987600100008b45d48b55d00fb64403040fa3d0732083ec0c89f9"
    "56ff531883c40c84c075108a4dd0b810000000d3e009876001000083fe04759883bf6001000000750ab803000000e91901000031f68b8760"
    "01000089f18975d046d3e8a801740c83ec0c89f956ff532083c40c8b87600100008a4dd0d3e8a810744883ec0c89f956ff531c8b43088b08"
    "0fb644336b81c1a003000050ff53248b43088b080fb644336f81c1a003000050ff53288b43088b080fb644337381c1a003000050ff532483"
    "c40c83fe0475868b8760010000c1e804742789fa89d8e8c9fdffff85c0741a8b430c83ec0c6a088b08ff533c8b430c6a118b08ff534083c4"
    "0c83ec0c89f931f66a05ff531c83c40c3975d474208b430883ec0c568b08ff531489c183c40c85c0740b83ec0c6a01ff532c83c40cb81100"
    "000089f1d3e0238760010000740e89f1ba1400000089d8e80cfdffff4683fe0475b683bf60010000000f84e2feffffb80200000089875801"
    "00008b875801000083f8020f85eb01000031f6d9471c8b44b35c89f1d95dd0d94358d95dc4d900b811000000d3e08945c8238760010000d9"
    "5dc00f84990100008b430883ec0c568b08ff53148945cc83c40c85c00f847f01000089f0d945d0d84dc483e0018945d08b45ccd940488b87"
    "600100000fa3f0d9ee7346837dd000d945c07418dbf20f86c0000000ddd8d9cadec131c08945d0e9b4000000d9cadbf27714ddd8dddad9c9"
    "d9c9c745d001000000e99a000000dddad9c9dee2e9870000008b43080fb64c337431d28b003b887404000073098b90800400008b148a8b4d"
    "ccd94140d95dd8d94144d95ddcd9c9d955e0d9c9d955e485d27513d9c9d9ca837dd000743831c9deea894dd0eb3addd8d9c9d95dc08d88a0"
    "030000d95dc4505089d083c008508d45d850ff5334d945c484c05a59d9ee7509d945c0ebc2dec2eb07c745d001000000d9c9eb04dddaddda"
    "8b45cc837dd000d95848d9584c8b8760010000747489f1d3e8a810741089f1ba1800000089d8e875fbffffeb518b430883ec0c8b080fb644"
    "336c81c1a003000050ff53288b43088b080fb644337081c1a003000050ff53248b430889f1bafeffffffd3c28b0021906c0600008d88a003"
    "00000fb644337450ff532883c40c8b45c8f7d02187600100004683fe040f8530feffff83bf60010000000f85c0000000c787580100000300"
    "0000eb0983f8030f85ab0000008b45d4807c030400743c89fa89d8e824fbffff85c0742f8b43088b08505081c1f801000068970000006a01"
    "ff53388b430c526a088b08ff53448b430c6a118b08ff534883c40c83ec0c89f931f66a05ff532083c40c89f0463945d474398b530883ec0c"
    "508b0aff53148945d083c40c85c074238b532c83ec0c89f98955cc56ff531884c00f95c00fb6c0508b4dd08b55ccffd283c40c83fe0475ba"
    "8b0789f98b403c8d65f45b5e5f5dffe08d65f45b5e5f5dc3")


def parts(order: Sequence[int]) -> Tuple[Tuple[int, ...], Tuple[int, ...]]:
    """(whom each knight pushes out, whom it pulls in), a bit for every knight, so that `order` is the answer. As in the
    game: the last one pushes everybody out and is pulled in by the third; the second pushes out the third and the
    last, the first the second and the last."""
    first, second, third, last = order
    pops, pulls = [0] * 4, [0] * 4
    pops[last] = 15 & ~(1 << last)
    pops[second] = 1 << third | 1 << last
    pops[first] = 1 << second | 1 << last
    pulls[third] = 1 << last
    return tuple(pops), tuple(pulls)


def table(conn, order: Sequence[int]) -> bytes:
    at = lambda *a: struct.pack(f"<{len(a)}I", *(rebase(conn, x) for x in a))
    pops, pulls = parts(order)
    return (bytes(pops) + bytes(pulls) + at(*POINTERS) + at(*FUNCTIONS) + at(WAIT, ORIGIN) + struct.pack("<2f", 20.0, 0.6)
            + at(*HOMES) + bytes(FREE_AREA) + bytes(IN_AREA) + bytes(VENT))


def stubs(base: int) -> Dict[int, bytes]:
    """What the game calls for each knight (ecx = its event): knight(event, which one, table)."""
    out = {}
    for n in PICK:
        at = base + D_STUB + 0x18 * n
        head = b"\x68" + struct.pack("<I", base + D_TABLE) + bytes([0x6A, n]) + b"\x51\xe8"
        out[n] = head + struct.pack("<i", base + D_CODE + ENTRY - (at + len(head) + 4)) + b"\x83\xc4\x0c\xc3"
    return out


class ArmorRoom:
    def __init__(self, conn):
        self.conn, self.base, self.order = conn, 0, None

    def set_order(self, order: Sequence[int]):
        """order: this seed's, or VANILLA for the game's own functions."""
        order = tuple(order)
        if order == self.order:
            return
        conn, now = self.conn, {}
        for n, (site, own) in PICK.items():
            code = conn.read_bytes(rebase(conn, site), 10)
            now[n] = struct.unpack("<I", code[6:])[0]
            if code[:6] != PICK_HEAD:
                raise RuntimeError(f"unexpected game code at {site:#x}")
        if not self.base:
            game = {n: rebase(conn, own) for n, (_s, own) in PICK.items()}
            if now != game:                              # ours, from before the client restarted
                base = now[0] - D_STUB
                if conn.read_bytes(base, len(MAGIC)) != MAGIC or any(now[n] != base + D_STUB + 0x18 * n for n in PICK):
                    raise RuntimeError("the knights were changed by something else")
                self.base = base
            elif order != VANILLA:
                self.base = conn.alloc_code(SIZE)
                conn.write_bytes(self.base, MAGIC)
                conn.write_bytes(self.base + D_CODE, CODE)
                for n, code in stubs(self.base).items():
                    conn.write_bytes(self.base + D_STUB + 0x18 * n, code)
        if self.base:
            if order != VANILLA:
                conn.write_bytes(self.base + D_TABLE, table(conn, order))
            for n, (site, own) in PICK.items():
                want = rebase(conn, own) if order == VANILLA else self.base + D_STUB + 0x18 * n
                if now[n] != want:
                    conn.write_code(rebase(conn, site) + 6, struct.pack("<I", want))
        self.order = order
        log.info("Armor Room: %s.", "the game's own order" if order == VANILLA else "this seed's order")
