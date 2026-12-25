"""The Large Gallery's three glass pictures with a new answer, and the woman's portrait in the colours to match (option
random_puzzles: large_gallery, TessarionAM 2026-12-24 21:27: "if you can change the womans portrait to the correct solution we will keep
it in but if not then we scrap the idea").

Room 0x117. Two lamps for each picture (flags 1-2 the valiant, 3-4 the sage, 5-6 the saint); 0x61051D wants 2, 3 and 5 on
and the others off: orange, purple, green, as the portrait's bracelet, necklace and crown are. Which of the six must be on
is the kind of jump after each test. The solved room is built from fixed models and lamps (0x4AC1E3...), changed as well.

The portrait is in four pictures: until the puzzle is solved she is part of the room's own background pictures 4, 5 and 7
(the close-up), and only the wall that opens at the end is a model (ido030). Play test 2026-12-24 22:40: with the model
alone painted she looked as always, while the game wanted the seed's answer. The game reads a picture into memory and hands
it to the graphics card; in between (read_hook.py) our code turns the three jewels' colours (portrait.c). It knows the
pictures by a checksum. Until a background has been painted, the normal answer counts: the portrait is always right, also
with other textures (a mod's) or when the game had them loaded before the client started.

White isn't used for the necklace: on her white dress nobody would see it.
"""
import logging
import struct
from typing import Dict, Sequence

from ..data import GALLERY_COLOURS, GALLERY_VANILLA
from . import read_hook
from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

ROOM = 0x117
VANILLA, COLOURS = GALLERY_VANILLA, GALLERY_COLOURS                  # bracelet / valiant, necklace / sage, crown / saint
# colour -> (its two lamps' flags, model of the picture, the light that still burns: None for white)
LOOK = ({"green": ((1, 0), 0x6F, 3), "orange": ((0, 1), 0x6E, 0), "white": ((1, 1), 0x70, None)},
        {"purple": ((1, 0), 0x6B, 4), "red": ((0, 1), 0x6A, 1)},
        {"green": ((1, 0), 0x73, 5), "orange": ((0, 1), 0x72, 2), "white": ((1, 1), 0x74, None)})
JUMPS = ((0x00610528, 0x77), (0x00610535, 0x6A), (0x00610542, 0x5D), (0x0061054F, 0x50), (0x0061055C, 0x43), (0x00610569, 0x36))
MODEL = (0x004AC1E3, 0x004AC25A, 0x004AC2D1)
LIGHT = ((0x004AC339, 0x004AC344, 0x004AC346), (0x004AC351, 0x004AC35C, 0x004AC35E), (0x004AC369, 0x004AC374, 0x004AC376))
LIGHT_ON = 0x004D6EC0
HASHES = (0x49163DB5, 0x7D49796C, 0x4625AE71, 0xD847B441)               # the picture from its largest, second... size on
IS = {"green": 0, "purple": 1, "orange": 2, "red": 3, "white": 4}
PLACES = (("green", (218, 222, 292, 248)), ("purple", (254, 330, 304, 416)), ("orange", (252, 498, 292, 546)))
# the backgrounds: checksum, where crown, necklace and bracelet are
BACKS = ((0xB4CFFC2E, (586, 556, 636, 572), (606, 606, 648, 656), (606, 684, 640, 712)),
         (0xEDAFA50D, (686, 278, 780, 302), (744, 380, 816, 456), (748, 520, 800, 562)),
         (0xBBA8BE09, (860, 325, 1160, 405), (1010, 590, 1250, 790), (1010, 1065, 1240, 1205)))
BACK_PAINTED = 2 | 4 | 8
MAGIC = read_hook.PORTRAIT
D_STUB, D_TABLE, D_CODE, SIZE = read_hook.D_STUB, 0x80, 0x180, 0x1000
ENTRY = 0x20d
CODE = bytes.fromhex(
    "5589e55789c756be1f0000005389c366c1e80b0fb7c05169c0ff0000008955f099f7febe3f00000089c189d883e31f66c1e80583e03f69c0"
    "ff00000099f7fe89c669c3ff000000bb1f00000099f7fb8b55f08b521085d275178d590a39de0f8e190100008d580439de7f37e90d010000"
    "83fa0175178d5e0a39d80f8efd0000008d5ee939d97d1be9f10000008d582239d90f8ee60000008d592739de0f8fdb00000039c189c70f4d"
    "f939f70f4cfe39c10f4fc88b45f039f18b58140f4fce4a751383fb04740e01c9be0300000089c899f7fe89c189f829c883fb047511b9fbff"
    "ffff99f7f98d0c3889cb89cfeb6185db750dbb0400000099f7fb8d1c08eb5083fb02752001c0bb0500000099f7fb8d572889cbd1fb8d3c08"
    "b9ff00000039ca0f4ecaeb2b83fb037515bb050000009989cef7fbd1fe8d1c0889f989f7eb116bc007bb0a00000099f7fb89fb89cf01c16b"
    "c11fbeff00000083c07f99f7fe89c16bc73fc1e10b89cf83c07f99f7fec1e00509c76bc31f83c07f99f7fe09c75a89f85b5e5f5dc35589e5"
    "575689c65383ec0c8b48040fb7008955ec668b7e02894de8668945f2e857feffff8b55ec89c30fb7c7e84afeffff8b4de86639c775066639"
    "5df27441663b7df2731c6639c3750df6c31f74058d43ffeb2243eb1f731d81f155555555eb136639d8731089cad1eaf7d281e25555555531"
    "d1669366891e66894602894e0483c40c5b5e5f5dc35589e557565383ec20817d0c001815008b5d100f85cb00000031d2b8c59d1c818b4d08"
    "33041183c20469c09301000181fa0018150075e931c93b4360741bb9010000003b437c7411b9020000003983980000000f85c80100006bf1"
    "1c8d43608945ec8d531801de8b4214394210751983c60883c2183955ec75edb802000000d3e00903e999010000668b466666c1f802988945"
    "f0668b466a66c1f802983945f07fcd6945f0000f00008b7e640345088945e866c1ff020fbfff8b466866c1f8029839c77f1a8b45e8894de0"
    "8955e48d04f847e8a1feffff8b4de08b55e4ebdaff45f0ebb031c0c745e8000400008945f0c745ec000200008b75e88b55ec31c98d42038d"
    "7e03c1e802c1ef020fafc78d0cc183fa017406d1ead1eeebe3394d0c7414ff45f0d16decd16de8837df00475c7e9ec0000008b45f08b7483"
    "0885f60f84dd000000ff43048b4508bac59d1c818b7d08037d0c39f8740e0fb6084031d169d193010001ebee39d60f85b2000000837dec1f"
    "0f86a50000008d43608b7dec8d53188945d8c1ef028b421439421075278b45d883c21839c275ee8b45e88b7508d16decff45f0c1e802d16d"
    "e80fafc78d04c6894508ebb88b42048a4df0d3f8c1f8028945e40fafc78945e08b420c8a4df08b75e4d3f8c1f80239f07cb38a4df08b328b"
    "4508d3fe8b4de0c1fe028d04c88945dc8b42088a4df0d3f8c1f80239f07c148b45dc8955d48d04f046e867fdffff8b55d4ebddff45e4017d"
    "e0ebad830b0183c4205b5e5f5dc39090")


def table(colours: Sequence[str]) -> bytes:
    bracelet, necklace, crown = colours
    return struct.pack("<6I", 0, 0, *HASHES) + b"".join(
        struct.pack("<6i", *place, IS[own], IS[new]) for (own, place), new in zip(PLACES, (crown, necklace, bracelet))) + b"".join(
        struct.pack("<I12h", crc, *(v for box in boxes for v in box)) for crc, *boxes in BACKS)


def stub(base: int, read: int) -> bytes:
    """For `call read(buffer, size)`: the read, then paint(buffer, size, table)."""
    at = base + D_STUB
    out = read_hook.START + struct.pack("<i", read - (at + len(read_hook.START) + 4))
    out += b"\x60\x68" + struct.pack("<I", base + D_TABLE)           # pushad; push table; push size; push buffer
    out += b"\xff\x74\x24\x2c\xff\x74\x24\x2c\xe8"
    out += struct.pack("<i", base + D_CODE + ENTRY - (at + len(out) + 4))
    return out + b"\x83\xc4\x0c\x61\xc2\x08\x00"                     # add esp,0Ch; popad; ret 8


def code(conn, colours: Sequence[str]) -> Dict[int, bytes]:
    """The instructions for this answer: {address: bytes}."""
    looks = [LOOK[n][c] for n, c in enumerate(colours)]
    out = {}
    for (site, far), on in zip(JUMPS, [f for look in looks for f in look[0]]):
        out[site] = bytes([0x74 if on else 0x75, far])               # on: leave if it is off, and the other way round
    for site, (_flags, model, _light) in zip(MODEL, looks):
        out[site] = bytes([0x6A, model])
    for (lea, push, call), (_flags, _model, light) in zip(LIGHT, looks):
        n = light or 0
        out[lea] = b"\x8d\x83" + struct.pack("<I", 0x188 + 8 * n)
        out[push] = bytes([0x6A, n])
        out[call] = (b"\x83\xc4\x10\x90\x90" if light is None        # no light: only take the four numbers back
                     else b"\xe8" + struct.pack("<i", LIGHT_ON - (call + 5)))
    return out


class Gallery:
    def __init__(self, conn):
        self.conn, self.base, self.colours, self.answer, self.sites = conn, 0, None, None, None

    def _write(self, colours: Sequence[str]):
        if colours == self.answer:
            return
        conn, new = self.conn, code(self.conn, colours)
        if self.sites is None:                                       # is it this version of the game, or ours already
            now = {a: conn.read_bytes(rebase(conn, a), len(b)) for a, b in new.items()}
            known = [(a, b, c) for a in COLOURS[0] for b in COLOURS[1] for c in COLOURS[2]]
            if now not in [code(conn, k) for k in known]:
                raise RuntimeError("unexpected game code in the Large Gallery")
            self.sites = now
        for a, b in new.items():
            if self.sites[a] != b:
                conn.write_code(rebase(conn, a), b)
                self.sites[a] = b
        self.answer = colours

    def _install(self, wanted: bool):
        conn = self.conn
        self.base = dict(read_hook.chain(conn)).get(MAGIC, 0)        # ours, from before the client restarted
        if self.base or not wanted:
            return
        call, read = read_hook.place(conn, MAGIC)
        base = conn.alloc_code(SIZE)
        conn.write_bytes(base, MAGIC)
        conn.write_bytes(base + D_CODE, CODE)
        conn.write_bytes(base + D_TABLE, table(VANILLA))
        conn.write_bytes(base + D_STUB, stub(base, read))
        read_hook.turn(conn, call, base)
        self.base = base

    def set_colours(self, colours: Sequence[str]):
        """Every tick. colours: (bracelet, necklace, crown) of this seed, or VANILLA."""
        colours = tuple(colours)
        if colours != self.colours:
            if not self.base:
                self._install(colours != VANILLA)
            if self.base:
                want = table(colours)
                if self.conn.read_bytes(self.base + D_TABLE + 8, len(want) - 8) != want[8:]:
                    self.conn.write_bytes(self.base + D_TABLE, want)
            self.colours = colours
            log.info("Large Gallery: %s.", "the game's own colours" if colours == VANILLA else "this seed's colours")
        painted = bool(self.base) and struct.unpack("<I", self.conn.read_bytes(self.base + D_TABLE, 4))[0] & BACK_PAINTED
        want = colours if painted or colours == VANILLA else VANILLA
        if want != self.answer:
            if want != VANILLA:
                log.info("Large Gallery: the portrait is painted, its answer counts.")
            self._write(want)
