"""The two dog statues of the Muddy Path (option dog_statues, TessarionAM 2026-12-23: "change the directions of the
dogs puzzle to be random and have a file beforehand telling you direction").

How the game does it (room 0x311): each statue turns; its switch stops it at 0, 90, 180 or 270 degrees, kept in the
event at +0x160. The gate opens when both comparisons hold:
  * 0x63B615  cmp dword [esi+160h], 0      the blue-eyed dog (model ido040), by the gate
  * 0x63BC14  cmp dword [esi+160h], 5Ah    the red-eyed dog (model ido039)
The signpost says Destruction (blue) is north and Revenge (red) west, so 0 = north, 90 = west, 180 = south, 270 = east;
both models are the same mesh the same way round. The last bytes of the four angles differ (00, 5A, B4, 0E), so the
same instruction comparing one byte (80 /7 instead of 83 /7) can ask for any of them, without a stub.
With the gate open the room puts both dogs in their right place as it loads: 0x4BBEFA and 0x4BBF3A, in radians.

The answer is in the Keeper's Diary (data.DOG_FILE), written over its text like the laboratory's codes; the signpost,
which gives the normal answer away, gets words of our own: which room the diary is in, or who has it (TessarionAM
2026-12-24 16:33; slot data "dog_sign"). They can be longer than the game's, so the text's pointer is turned to a buffer.
"""
import logging
import math
import struct
from typing import Dict

from .enemy_rando import rebase
from .lab_codes import LANGUAGES, MESSAGE_DTI, TEXT_COUNT, TEXT_POINTERS
from .note_box import LINE
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

ANGLE = {"North": 0, "West": 90, "South": 180, "East": 270}
VANILLA = {"blue": "North", "red": "West"}
CHECK = {"blue": 0x0063B615, "red": 0x0063BC14}
STAND = {"blue": 0x004BBEFA, "red": 0x004BBF3A}         # mov dword [esp], angle
DIARY, SIGN = 7, 1                                      # text numbers in FileMes / RoomMes_r311
ROOM = 0x311


def check_code(way: str) -> bytes:
    return b"\x80\xbe\x60\x01\x00\x00" + bytes([ANGLE[way] & 0xFF])


def game_code(dog: str) -> bytes:
    return b"\x83\xbe\x60\x01\x00\x00" + bytes([ANGLE[VANILLA[dog]]])


def stand_code(way: str) -> bytes:
    return b"\xc7\x04\x24" + struct.pack("<f", math.radians(ANGLE[way]))


def diary(ways: Dict[str, str]) -> bytes:
    return ("\r\n\r\n\r\n\r\n<CNTR>Dog Statues Hint\r\n<PAGE>\r\n\r\n\r\nThe gate past the garden shed only\r\n"
            "opens when both dogs look the\r\nright way. I keep forgetting.\r\n\r\n"
            f"Blue eyes:  {ways['blue'].upper()}\r\nRed eyes:  {ways['red'].upper()}\r\n").encode("ascii")


SIGN_SIZE = 0x400


def sign_text(where=()) -> bytes:
    """where: (whose game, "" = this one; the room or the place there), () when the diary isn't lying anywhere."""
    said = "It seems to be some kind of signpost. The destinations have been scratched out."
    pages = [wrapped(said)]
    if where and where[1]:
        pages.append(wrapped("Under them someone wrote:"))
        whose, place = where
        pages.append(wrapped(f"\"The Keeper's Diary is in {whose}'s world: {place}.\"" if whose else
                             f"\"I left the Keeper's Diary here: {place}.\""))
    else:
        pages.append(wrapped("Whoever kept the dogs must have known the way."))
    return "<PAGE>\r\n".join(page for lines in pages for page in lines).encode("ascii")


def wrapped(words: str) -> list:
    """The message box's pages: two lines of up to LINE letters each."""
    words = "".join(c if " " <= c <= "~" and c not in "<>" else "?" for c in words)
    lines, line = [], ""
    for word in words.split():
        while len(word) > LINE:
            lines += [line] * bool(line) + [word[:LINE]]
            line, word = "", word[LINE:]
        if line and len(line) + 1 + len(word) > LINE:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines += [line] * bool(line)
    return ["\r\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]


class DogStatues:
    def __init__(self, conn):
        self.conn, self.written, self.buffer, self.said = conn, None, 0, None

    def _u32(self, a):
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def set_ways(self, ways: Dict[str, str]):
        """ways: this seed's, or VANILLA for the game's own. All or nothing."""
        if ways == self.written:
            return
        todo = []
        for dog, way in ways.items():
            at = rebase(self.conn, CHECK[dog])
            now = self.conn.read_bytes(at, 7)
            if now != game_code(dog) and now not in [check_code(w) for w in ANGLE]:
                raise RuntimeError(f"unexpected game code at {CHECK[dog]:#x}")
            todo.append((at, now, game_code(dog) if way == VANILLA[dog] else check_code(way)))
            at = rebase(self.conn, STAND[dog])
            now = self.conn.read_bytes(at, 7)
            if now not in [stand_code(w) for w in ANGLE]:
                raise RuntimeError(f"unexpected game code at {STAND[dog]:#x}")
            todo.append((at, now, stand_code(way)))
        for at, now, new in todo:
            if now != new:
                self.conn.write_code(at, new)
        self.written = dict(ways)
        log.info("Dog statues: %s.", "the game's own directions" if ways == VANILLA else "this seed's directions")

    def _write(self, folder: bytes, number: int, new: bytes) -> bool:
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + folder + lang, MESSAGE_DTI)
            if not res:
                continue
            count, table = self._u32(res + TEXT_COUNT), self._u32(res + TEXT_POINTERS)
            if not table or not number < count <= 500:
                return False
            at = self._u32(table + 4 * number)
            new += b"\0"
            if self.conn.read_bytes(at, len(new)) != new:
                if self.conn.read_bytes(at, 4096).find(b"\0") + 1 < len(new):
                    log.warning("Dog statues: a text is too short to change.")
                    return False
                self.conn.write_bytes(at, new)
                log.info("Dog statues: %s written.", "the diary")
            return True
        return False

    def write_diary(self) -> bool:
        return self._write(b"\\FileMes_", DIARY, diary(self.written))

    def write_sign(self, where=()) -> bool:
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + b"\\RoomMes_r311_" + lang, MESSAGE_DTI)
            if not res:
                continue
            count, table = self._u32(res + TEXT_COUNT), self._u32(res + TEXT_POINTERS)
            if not table or not SIGN < count <= 500:
                return False
            if self.said == where and self._u32(table + 4 * SIGN) == self.buffer:
                return True
            if not self.buffer:
                self.buffer = self.conn.alloc_code(SIGN_SIZE)
            if self.said != where:
                self.conn.write_bytes(self.buffer, sign_text(where)[:SIGN_SIZE - 1] + b"\0")
                self.said = where
            self.conn.write_bytes(table + 4 * SIGN, struct.pack("<I", self.buffer))
            log.info("Dog statues: the signpost written.")
            return True
        return False
