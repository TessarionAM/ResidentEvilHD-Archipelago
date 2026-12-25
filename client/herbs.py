"""Herbs (TessarionAM 2026-12-24 23:55).

"Can we make blue herbs heal yawns poison like the serum": Jill's poisons are bits of one word (+0x1584): 1 the ordinary
one, 4 Yawn's. Using a Blue Herb or any mix with one ends in the same call that clears bit 1 (0x54E2F3 push 1); it clears
both now (push 5). The Serum still works.

"First Aid Training (Can give the ability to combine herbs)" (option first_aid_training): what can be combined with what is
a table of 16-byte rows (the other item, the result, ...). Until she has it, the 15 rows of the herbs name an item there
isn't, so the game says they can't be combined, as it does for any other two things. Nothing else in the table changes.
"""
import logging
import struct

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

CURE, CURE_ROOM = 0x0054E2F3, b"\x6a\x00\x6a"           # push 0; push which poisons
ONE, BOTH = b"\x01", b"\x05"
ROWS = 0x00CC0D10
HERBS = (34, 35, 36, 37, 41, 34, 41, 34, 37, 39, 34, 36, 36, 34, 35)       # the other item of each row
RESULTS = (37, 39, 41, 38, 42, 39, 40, 41, 42, 40, 38, 42, 40, 42, 40)
NOTHING = 0x4000                                        # added to the other item: no such item


class Herbs:
    def __init__(self, conn):
        self.conn, self.mix = conn, None

    def install(self):
        conn = self.conn
        at = rebase(conn, CURE)
        now = conn.read_bytes(at - 2, 4)
        if now[:3] != CURE_ROOM or now[3:] not in (ONE, BOTH):
            raise RuntimeError(f"unexpected game code at {CURE:#x}")
        rows = self._rows()
        if [(a & ~NOTHING, b) for a, b in rows] != list(zip(HERBS, RESULTS)):
            raise RuntimeError("unexpected combining table")
        if now[3:] != BOTH:
            conn.write_code(at + 1, BOTH)
            log.info("Blue Herbs also cure Yawn's poison.")

    def _rows(self):
        raw = self.conn.read_bytes(rebase(self.conn, ROWS), 16 * len(HERBS))
        return [struct.unpack_from("<2I", raw, 16 * n) for n in range(len(HERBS))]

    def set_mix(self, mix: bool):
        """Can Jill combine herbs?"""
        if mix == self.mix:
            return
        for n, ((other, _result), herb) in enumerate(zip(self._rows(), HERBS)):
            want = herb if mix else herb | NOTHING
            if other != want:
                self.conn.write_bytes(rebase(self.conn, ROWS) + 16 * n, struct.pack("<I", want))
        if self.mix is not None or not mix:
            log.info("Jill can combine herbs: %s.", "yes" if mix else "no")
        self.mix = mix
