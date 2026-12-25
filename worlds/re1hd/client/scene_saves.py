"""Saves made in the middle of a scene (TessarionAM 2026-12-25: a black screen with the loading sign, Jill moving behind it).

The game's state word (inventory struct +0x2C) says a scene is playing: 0x20000 the scene, 0x8000 the scene has the picture,
0x200000 with them. A scene sets them when it starts (0x5073A0) and clears them when it is over (0x507750). A save keeps the
word. With 0x8000 on, the room loader puts up its sign and leaves the fade-in to the scene (0x48BEEE); after a load there is
no scene, so the screen stays black.

His save: Yawn's poison makes Jill pass out in the Attic Entry and wake up in the Drug Room (0x4B3090). She could already
move, so the autosave came 2 seconds after the room, before the scene was over: 0x28000 in the file, 0 in every healthy one.

Two things: the autosave waits until none of them is on (autosave.py), and a save that has them loads without them, so saves
like his work again. A room that starts a scene on its own does that after the load, and sets them itself.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

STATE, SCENE = 0x2C, 0x228000
LOAD = 0x004900BB                                       # LoadFromSlot: the word from the save into the game
GAME = bytes.fromhex("a1282fcf00" "8b8ec4000000" "89482c" "a1282fcf00")      # eax = the struct (it already is), twice
OURS = b"\x8b\x8e\xc4\0\0\0" + b"\x81\xe1" + struct.pack("<I", ~SCENE & 0xFFFFFFFF) + b"\x89\x48\x2c" + b"\x90" * 4


def install(conn) -> bool:
    """Before a save is loaded: at the title screen or any time after. False: not this game's code, or not
    yet: Steam's copy is still unpacking itself when the client finds the game early (his logs 2026-12-25 15:03, 15:11)."""
    at = rebase(conn, LOAD)
    game = bytearray(GAME)
    for k in (1, 15):                                   # the two addresses in it, where the game really is
        struct.pack_into("<I", game, k, rebase(conn, struct.unpack_from("<I", GAME, k)[0]))
    now = conn.read_bytes(at, len(OURS))
    if now == OURS:
        return True
    if now != bytes(game):
        return False
    conn.write_code(at, OURS)
    log.info("Saves made during a scene load normally.")
    return True
