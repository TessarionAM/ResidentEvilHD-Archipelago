"""Controls that go with a turned picture (TessarionAM 2026-12-24: "Find out how to get the controls working on mirror
mode and flipped. (The controls for flipped should flip on well.)").

The Mirror and Upside Down Traps change the picture on the screen; here the game's own directions are changed to match,
where the game puts its input together once a frame. Everything reads it from there, so walking, aiming and the menus
all follow, on a controller and on the keyboard:
  * controller: sBhdPad's update (0x4DF2C0) has just copied the four pads and the one in use. Before it returns (0x4DF390)
    our stub changes the D-pad and stick bits in each copy's six button words and turns the stick values round.
  * keyboard: sKeyboard's update (0x7865A0) has just read which keys are down. At 0x786678, before it works out what is
    new, the stub swaps the keys the player has set for the directions, and the arrow keys.
Mirror swaps left and right. Upside Down swaps those and up and down.

If the client closes while it is on, the controls go back by themselves: the stub counts down once a frame and the
client keeps topping it up.

The code below was assembled from (GNU as, Intel syntax) client/turned_controls.s, which is kept beside this file.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

PAD, PAD_BYTES = 0x004DF390, bytes.fromhex("833f005f5e5b")            # cmp [edi],0 / pop edi, esi, ebx
KEYS, KEYS_BYTES = 0x00786678, b"\xa1\x04\x94\xd5\x00"                # mov eax,[0D59404h]
KEYS_READS = 0x00D59404
LEFT_RIGHT, UP_DOWN = 1, 2
FRAMES = 90                                                           # how long one top-up lasts
MAGIC, D_LEFT, D_MODE, D_CODE, D_KEYS, SIZE = b"RE1HTRN1", 0x08, 0x0C, 0x10, 0xa0, 0x200
CODE = bytes.fromhex(
    "60833d11111111007421ff0d111111118db3fc0c0000bd04000000e81500000083c62c4d75f5e80a0000006158833f005f5e"
    "5bffe0f6052222222201740dba200022008d7e18e817000000f6052222222202740dba100011008d7e1ce801000000c3f71f"
    "f75f086a05598b048e89c7c1ef0231c721d731f8c1e70231f889048e4979e7c32e8db426000000008d74260060833d111111"
    "11007448f6052222222201741b8b87480a00008b974c0a0000b925000000be27000000e82b000000f6052222222202741b8b"
    "87400a00008b97440a0000b926000000be28000000e80700000061a133333333c339c8741939f0741539ca741139f2740d50"
    "5289c889f2e8020000005a583dff000000772181faff000000771931c90fa30383d1000fa31383d10083f90175060fbb030f"
    "bb13c3")


def code(base: int, mod: int) -> bytes:
    out = CODE
    for mark, value in ((0x11111111, base + D_LEFT), (0x22222222, base + D_MODE), (0x33333333, KEYS_READS + mod)):
        out = out.replace(struct.pack("<I", mark), struct.pack("<I", value))
    return out


class TurnedControls:
    def __init__(self, conn):
        self.conn, self.base = conn, 0

    def install(self):
        conn, mod = self.conn, rebase(self.conn, 0)
        pad, keys = rebase(conn, PAD), rebase(conn, KEYS)
        now_pad, now_keys = conn.read_bytes(pad, len(PAD_BYTES)), conn.read_bytes(keys, len(KEYS_BYTES))
        own_keys = b"\xa1" + struct.pack("<I", KEYS_READS + mod)
        if now_pad == PAD_BYTES and now_keys == own_keys:
            base = conn.alloc_code(SIZE)
            conn.write_bytes(base, MAGIC + b"\0" * 8)
            conn.write_bytes(base + D_CODE, code(base, mod))
            conn.write_code(pad, b"\xe8" + struct.pack("<i", base + D_CODE - (pad + 5)) + b"\x90")
            conn.write_code(keys, b"\xe8" + struct.pack("<i", base + D_KEYS - (keys + 5)))
        elif now_pad[0] == 0xE8:                                      # ours, from before the client restarted
            base = pad + 5 + struct.unpack("<i", now_pad[1:5])[0] - D_CODE
            if conn.read_bytes(base, len(MAGIC)) != MAGIC:
                raise RuntimeError("the controls were changed by something else")
        else:
            raise RuntimeError(f"unexpected game code at {PAD:#x} / {KEYS:#x}")
        self.base = base

    def hold(self, mode: int):
        """Keep it on for another moment (mode: LEFT_RIGHT | UP_DOWN), or 0 = off now."""
        self.conn.write_bytes(self.base + D_LEFT, struct.pack("<II", FRAMES if mode else 0, mode))
