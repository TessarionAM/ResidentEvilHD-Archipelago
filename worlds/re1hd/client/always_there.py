"""Pickups that a story choice could take away are always there (TessarionAM 2026-12-23: "are there other items like
this that we can make sure always spawn and then return their checks to normal?").

  * Main Laboratory - Master Key: the game only makes it when Barry has died (story flag 0x25), on Wesker's body.
    Its two places ask for that flag and jump past the body AND the key. Now they jump past the body only:
    0x4CCD3B when the room loads (je 0x4CCDAA -> 0x4CCD7D), 0x666220 at the end of the scene (jmp 0x666258 -> 0x66622B).
  * Bar - Gold Emblem: the wall's event stops at once when the Dining Room's fireplace is done (flag (1, 0x40),
    0x60B79A), so with a received Gold Emblem used there first, the Bar's own stayed stuck. That jump is now always taken.
What can't be put back (the Greenhouse's herbs once killed, the Gallery's spray, the gun Barry kept) sends its check when
it goes: data.LOST_CHECKS.
"""
import logging

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

SITES = {0x004CCD3B: (bytes.fromhex("746d8b0d"), bytes.fromhex("7440")),
         0x00666220: (bytes.fromhex("eb366a018bcf"), bytes.fromhex("eb09")),
         0x0060B79A: (bytes.fromhex("74088b068bce"), bytes.fromhex("eb08"))}


class AlwaysThere:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        todo = []
        for at, (old, new) in SITES.items():
            place = rebase(self.conn, at)
            now = self.conn.read_bytes(place, len(old))
            if now not in (old, new + old[2:]):
                raise RuntimeError(f"unexpected game code at {at:#x}")
            if now == old:
                todo.append((place, new))
        for place, new in todo:
            self.conn.write_code(place, new)
        log.info("The Master Key and the Bar's Gold Emblem are always there.")
