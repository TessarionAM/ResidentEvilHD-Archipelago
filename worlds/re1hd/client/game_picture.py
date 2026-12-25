"""The Mirror, Upside Down and 1996 Traps, drawn by the game itself (TessarionAM 2026-12-24 18:32: "My steam overlay was
also getting flipped causing my fps counter to be moved. If I was to have other overlays it would likely do the same").

Until then the client copied the screen and drew the copy turned (screen_warp.py), with everything that was on it. Now
the game turns its own picture: at 0x7BC598, where a frame is finished and about to be handed to Windows
(IDirect3DDevice9::Present, 0x7BC5A9), our code copies it into a texture and draws it back mirrored, upside down, or in
the 1996 look. The Steam overlay and the like draw inside Present, so after us; this client's windows aren't in the
picture at all. It costs no copy of the screen, so no frames either.

The code is compiled from client/game_picture.c, kept beside this file. It keeps nothing between two frames (a texture of
ours would make the game's own device reset fail) and puts every state back. It counts down once a frame, so if the
client closes the picture goes back by itself. If the game can't do it, the old way takes over.
"""
import logging
import struct
import time

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

SITE, SITE_BYTES = 0x007BC598, bytes.fromhex("8b8698000000")        # mov eax,[esi+98h] (the device)
LEFT_RIGHT, UP_DOWN, RETRO = 1, 2, 4
FRAMES = 90                                                          # how long one top-up lasts
MAGIC = b"RE1HPIC1"
D_LEFT, D_DRAWN, D_STUB, D_CODE, D_DATA, SIZE = 0x08, 0x10, 0x00, 0x40, 0x2000, 0x8000
WAIT = 3.0                                                           # seconds until the first frame must have been drawn
CODE = bytes.fromhex(
    "5531c0b90400000089e557568d7db85381ec9c0000008945948b5d0889459889459c8945a08945a48945a88945ac8945b08945b431c0f3ab"
    "8b450c8b400885c00f84380900008b4d0c488b790c89410885ff0f84260900008b0383ec0c8d5594c7411401000000526a006a006a0053ff"
    "504889c683c40c85c00f88d00700008b450c8d4dc8c74014020000008b459452528b105150ff523089c6595885f60f88ab0700008b45e083"
    "ec0c8d55a889857cffffff8b45e48945808b450cc74014030000008b036a00526a00ff75c86a016a01ff7580ffb57cffffff53ff505c89c6"
    "83c40c85c00f88640700008b450cc74014040000008b45a8518d4dac8b10516a0050ff524889c65885f60f883f0700008b450cc740140500"
    "000050508b036a006a00ff75ac6a00ff759453ff908800000089c6585a85f60f881207000083e7048b0389bd70ffffff752f8b450c8d55b0"
    "c7401409000000568b03526a0153ff90ec00000089c65f85c00f88e00600008d7db831f6e9220100008b4d0c83ec0c8d55a0c74114060000"
    "006a00526a00ff75c86a016a0168e0010000688002000053ff505c89c683c40c85c00f889f0600008b450c8d4da4c74014060000008b45a0"
    "528b10516a0050ff524889c65985c00f887a0600008b450cc740140600000056568b036a026a00ff75a46a00ff75ac53ff908800000089c6"
    "5f5885f60f884d0600008b450c83ec0c8d5598c74014070000008b036a00526a00ff75c86a016a0168f0000000684001000053ff505c89c6"
    "83c40c85c00f88140600008b450c8d4d9cc74014070000008b4598528b10516a0050ff524889c65985c00f88ef0500008b450cc740140800"
    "000051518b036a026a00ff759c6a00ff75a453ff908800000089c65f5885f60f89bdfeffffe9bd0500004683c70483fe047417508b035756"
    "53ff90980000005a85c079e631c08907ebe0518d55b4518b035253ff90a00000005e5f85c0790531d28955b4be01000000837cb5b800740e"
    "508b036a005653ff9094000000584683fe0475e58b450cc740140a000000508b03ff75946a0053ff909400000089c65885f60f8843050000"
    "57578b036a0053ff909c000000508b0353ff90a4000000898564ffffff8b0383ec0c6a0053ff90700100008b036a0053ff90ac0100008b03"
    "c70424010000006a0053ff90980100008b0383c40c684401000053ff90640100008b0383ec0c6a006a0753ff90e40000008b036a036a0853"
    "ff90e40000008b036a006a0f53ff90e40000008b036a016a1653ff90e40000008b036a006a1b53ff90e40000008b036a006a1c53ff90e400"
    "00008b036a006a1d53ff90e40000008b036a006a3453ff90e40000008b036a00688000000053ff90e40000008b036a00688900000053ff90"
    "e40000008b036a00689800000053ff90e40000008b036aff68a200000053ff90e40000008b036a0f68a800000053ff90e40000008b036a01"
    "68ab00000053ff90e40000008b036a0068ae00000053ff90e40000008b036a0068c200000053ff90e40000008b036a0068ce00000053ff90"
    "e40000008b0383c4146a026a016a0053ff900c0100008b036a026a026a0053ff900c0100008b036a026a046a0053ff900c0100008b036a02"
    "6a056a0053ff900c0100008b036a006a0b6a0053ff900c0100008b036a006a186a0053ff900c0100008b036a016a016a0153ff900c010000"
    "8b036a016a046a0153ff900c0100008b036a036a016a0053ff90140100008b036a036a026a0053ff90140100008b036a016a056a0053ff90"
    "140100008b036a016a066a0053ff90140100008b036a006a076a0053ff90140100008b036a006a0b6a0053ff90140100008b0383bd70ffff"
    "ff008b900401000074058b4598eb038b45a851506a0053ffd28b450c8b400c89c2d1e883e20183e00183bd70ffffff00895584db45848945"
    "84db4584d99d68ffffff5e0f84820000008b4580b903000000d99d78ffffffc1e00299f7f98b8d7cffffff39c80f4fc1b90400000089c68d"
    "044099f7f98b4d8039c80f4fc1b90200000089c78b857cffffff29f099f7f9898574ffffff8b458029f899f7f9894584508b036a006a0068"
    "000000ff6a016a006a0053ff90ac000000d98578ffffff5a897d8089b57cffffffeb0b31c0894584898574ffffffd9e8d98568ffffff8b45"
    "80baa40d00008b7d848b8d74ffffff01f8d8e9d9c9898578ffffff8b450cd8e2d9401c8b857cffffff01c831c9d9c0daad78ffffff894580"
    "db45808b450c8d7820d9956cffffff89f8d8e2d9c2da6d84db8574ffffffd99574ffffffdee489d6d9c1c7400800000000d3fec7400c0000"
    "803ff7c601000000c74010ffffffffdaccd918d9c4dacf83e602d95814d9c2dac9d95804d98568ffffffdbce83c10283c01cd958fc83f90c"
    "75b4ddd8ddd8ddd8ddd8ddd8ddd8ddd88b450c83ec0cc740140b0000008b036a1c576a026a0453ff904c01000089c683c40c85c00f883b01"
    "000083bd70ffffff000f84230100008b036a026a016a0053ff900c0100008b036a006a026a0053ff900c010000508b036a016a1b53ff90e4"
    "0000008b036a016a1353ff90e40000008b036a036a1453ff90e40000005831c089bd7cffffff894580817d808000000074118b4d84398d78"
    "ffffff7f3a837d800074258b45808b1383ec0c6a1c01c057506a0453ff924c01000031c989bd7cffffff894d8083c40c8b4d84398d78ffff"
    "ff0f8e830000008b450c8b957cffffff31c9d9401cdb4584d9c0d8c2d9856cffffffd8e3d9cad8e3d9cbd8ad74ffffffd9c2b8a40d0000c7"
    "420c0000803fd3f8c74210909090ffa801dac9a802d91ad9eed95214d9c2dacd83c10283c21cd95ae8d952fcd95aec83f90c75c4ddd8ddd8"
    "ddd8ddd881857cffffffa8000000ff458083458404e92fffffff8b450c31d2ff40108950148b8564ffffffbf01000000f7d0c1e81feb0b31"
    "ffeb05bf0100000031c08b4d0c89711885c0740f8b0383ec0c53ff90a800000083c40c85ff742d31f68b44b5b885c0740d578b13505653ff"
    "9294000000584683fe0475e550508b03ff75b453ff909c0000005a598b45b085c0740c8b1083ec0c50ff521483c40c8b45b485c0740c8b10"
    "83ec0c50ff520883c40c31db8b449db885c0740c8b1083ec0c50ff520883c40c4383fb0475e68b45b085c0740c8b1083ec0c50ff520883c4"
    "0c8b459c85c0740c8b1083ec0c50ff520883c40c8b459885c0740c8b1083ec0c50ff520883c40c8b45a485c0740c8b1083ec0c50ff520883"
    "c40c8b45a085c0740c8b1083ec0c50ff520883c40c8b45ac85c0740c8b1083ec0c50ff520883c40c8b45a885c0740c8b1083ec0c50ff5208"
    "83c40c8b459485c0740c8b1083ec0c50ff520883c40c8d65f45b5e5f5dc3")


def stub(base: int) -> bytes:
    """What the game calls instead of "mov eax,[esi+98h]"."""
    data = base + D_DATA
    head = b"\x60\x9c\x68" + struct.pack("<I", data) + bytes.fromhex("ffb698000000") + b"\xe8"
    head += struct.pack("<i", D_CODE - (len(head) + 4))
    return head + bytes.fromhex("83c408" "9d" "61") + SITE_BYTES + b"\xc3"


class GamePicture:
    def __init__(self, conn):
        self.conn, self.base, self.mode = conn, 0, 0
        self.asked = None                                            # when a trap began, until its first frame was seen
        self.drawn = 0

    def install(self):
        conn, site = self.conn, rebase(self.conn, SITE)
        now = conn.read_bytes(site, len(SITE_BYTES))
        if now == SITE_BYTES:
            base = conn.alloc_code(SIZE)
            conn.write_bytes(base + D_DATA, MAGIC + b"\0" * 20 + struct.pack("<f", 0.5))
            conn.write_bytes(base + D_CODE, CODE)
            conn.write_bytes(base + D_STUB, stub(base))
            conn.write_code(site, b"\xe8" + struct.pack("<i", base + D_STUB - (site + 5)) + b"\x90")
        elif now[0] == 0xE8:                                         # ours, from before the client restarted
            base = site + 5 + struct.unpack("<i", now[1:5])[0] - D_STUB
            if conn.read_bytes(base + D_DATA, len(MAGIC)) != MAGIC:
                raise RuntimeError("the picture was changed by something else")
        else:
            raise RuntimeError(f"unexpected game code at {SITE:#x}")
        self.base = base

    def _state(self):
        return struct.unpack("<5I", self.conn.read_bytes(self.base + D_DATA + D_LEFT, 20))   # left mode drawn step result

    def set(self, mode: int):
        if mode and not self.mode:
            self.asked, self.drawn = time.time(), self._state()[2]
        self.mode = mode
        self.conn.write_bytes(self.base + D_DATA + D_LEFT, struct.pack("<II", FRAMES if mode else 0, mode))

    def tick(self) -> bool:
        """Keep it on for another moment. False: the game isn't drawing it."""
        if not self.mode:
            return True
        self.conn.write_bytes(self.base + D_DATA + D_LEFT, struct.pack("<II", FRAMES, self.mode))
        if self.asked is None:
            return True
        _left, _mode, drawn, step, result = self._state()
        if drawn != self.drawn:
            self.asked = None
            log.info("Picture traps: drawn by the game.")
        elif time.time() - self.asked > WAIT:
            log.warning("Picture traps: the game doesn't draw it (step %d, 0x%08x).", step, result)
            return False
        return True


class PictureTrap:
    """One of the traps, as a screen_colour.RoomEffect wants it. picture() -> GamePicture or None; other: the old way."""

    def __init__(self, mode: int, picture, other):
        self.mode, self.picture, self.other = mode, picture, other
        self.shown = False                                           # by the game
        self.old_way = False                                         # by the other one, after all
        self.on = False

    def _tell(self, on: bool) -> bool:
        try:
            pic = self.picture()
            if pic is None:
                return False
            pic.set(self.mode if on else 0)
            self.shown = on
            return True
        except Exception:
            log.debug("Picture trap failed", exc_info=True)
            self.shown = False
            return False

    def apply(self) -> bool:
        self.on, self.old_way = True, False
        if self._tell(True):
            return True
        self.old_way = self.other.apply()
        self.on = self.old_way
        return self.old_way

    def tick(self):
        """Every pass of the client's loop."""
        if not (self.on and self.shown):
            return
        try:
            pic = self.picture()
            fine = pic is not None and pic.tick()
        except Exception:
            log.debug("Picture trap failed", exc_info=True)
            fine = False
        if not fine:
            self._tell(False)
            self.old_way = self.other.apply()

    def suspend(self):
        if self.old_way:
            self.other.suspend()
        else:
            self._tell(False)

    def resume(self):
        if self.old_way:
            self.other.resume()
        else:
            self._tell(True)

    def remove(self):
        if self.old_way:
            self.other.remove()
        else:
            self._tell(False)
        self.on = self.old_way = False
