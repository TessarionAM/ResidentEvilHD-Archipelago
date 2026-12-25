"""Random laboratory codes (random_puzzles: laboratory_codes, TessarionAM 2026-12-22: "build keypad and the computer
code with answers in the files").

The game has its solutions as plain numbers inside its code ("mov dword [esp+n], value"):
  * the Visual Data Room's keypad: four digits (0x53EBBA.., compared at 0x53EC07; the game's own: 8462);
  * the laboratory computer: name and password (0x53A8B9.., A = 1), and the password for the doors (0x53A9D3.., the
    game's own: CELL). There is a second one (0x53AA19.., MOLE), but it is a joke: 0x53AAE8 answers it with the wrong-
    password sound and state 10, the same as any wrong word. It opens nothing, so no file mentions it
    (TessarionAM 2026-12-23: "I never had to use the password Anchor").
Only those values are changed, in memory. The answers go into three files the same way: the game's loaded
text (rGUIMessage: +0x88 how many, +0x98 a pointer per text), written over the old text, never longer.
"""
import logging
import struct
from typing import Dict, List

from .enemy_rando import rebase
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

MESSAGE_DTI = 0x00D59F00
LANGUAGES = (b"eng", b"fre", b"ger", b"ita", b"spa", b"jpn", b"chT", b"chS")
TEXT_COUNT, TEXT_POINTERS = 0x88, 0x98
MAIL, MEMO, PROTOCOLS = 9, 4, 18                       # text numbers in FileMes


def _short(addresses) -> List[int]:
    return [a + 4 for a in addresses]                  # c7 44 24 xx VALUE


KEYPAD = _short((0x53EBBA, 0x53EBC2, 0x53EBCA, 0x53EBD2))
NAME = _short((0x53A8B9, 0x53A8C7, 0x53A8D1, 0x53A8D9, 0x53A8E1, 0x53A8E9, 0x53A8F1, 0x53A8F9))
PASSWORD = _short((0x53A901, 0x53A909, 0x53A911, 0x53A919, 0x53A921, 0x53A929, 0x53A931, 0x53A939))
DOOR1 = _short((0x53A9D3, 0x53A9DB, 0x53A9E3, 0x53A9EB, 0x53A9F3, 0x53A9FB)) + [0x53AA03 + 7, 0x53AA0E + 7]
DOOR2 = [a + 7 for a in (0x53AA19, 0x53AA24, 0x53AA2F, 0x53AA3A, 0x53AA45, 0x53AA50, 0x53AA5B, 0x53AA66)]
VANILLA = {"keypad": "8462", "name": "JOHN", "password": "ADA", "door1": "CELL", "door2": "MOLE"}
PLACES = {"keypad": KEYPAD, "name": NAME, "password": PASSWORD, "door1": DOOR1, "door2": DOOR2}


def typeable(codes: Dict[str, str]) -> Dict[str, str]:
    """The keypad has the numbers 1 to 9 (0x53EA06: the button's place + 1), and seeds made before 0.9.37 can have a 0 in
    their code (TessarionAM 2026-12-25 17:35: "has no number 0 on it"): it is a 9 then, on the keypad and in the file."""
    return {**codes, "keypad": codes["keypad"].replace("0", "9")} if codes.get("keypad") else dict(codes)


def numbers(kind: str, value: str) -> List[int]:
    if kind == "keypad":
        return [int(c) for c in value]
    return ([ord(c) - 64 for c in value] + [0] * 8)[:8]


def texts(codes: Dict[str, str]) -> Dict[int, bytes]:
    """The three files' new texts (our own words)."""
    top = "\r\n\r\n\r\n\r\n<CNTR>"
    out = {
        MAIL: f"{top}Lab Login Hint\r\n<PAGE>\r\n\r\n\r\nThe laboratory computer has a new\r\n"
              f"login. Learn it, then burn this.\r\n\r\nName:  {codes['name']}\r\nPassword:  {codes['password']}\r\n",
        MEMO: f"{top}Lab Password Hint\r\n<PAGE>\r\n\r\n\r\nLab computer, password for the\r\ndoors:\r\n\r\n"
              f"{codes['door1']}\r\n\r\nThey keep changing it.\r\n",
        PROTOCOLS: f"{top}Visual Data Room Hint\r\n<PAGE>\r\n\r\n\r\nVisual Data Room\r\n\r\n"
                   f"The code for the keypad is now\r\n\r\n{' '.join(codes['keypad'])}\r\n",
    }
    return {n: t.encode("ascii") for n, t in out.items()}


class LabCodes:
    def __init__(self, conn):
        self.conn = conn
        self.written = None
        self.lengths: Dict[int, int] = {}             # text number -> room the game's own text had

    def _u32(self, a):
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def set_codes(self, codes: Dict[str, str]):
        """codes: this seed's, or VANILLA to put the game's own back. All or nothing."""
        if codes == self.written:
            return
        for places in PLACES.values():
            for a in places:                           # each must be the value of its mov instruction
                wide = a in DOOR1[6:] or a in DOOR2
                head = self.conn.read_bytes(rebase(self.conn, a) - (7 if wide else 4), 3)
                if head != (b"\xc7\x84\x24" if wide else b"\xc7\x44\x24") or self._u32(rebase(self.conn, a)) > 26:
                    raise RuntimeError(f"unexpected game code at {a:#x}")
        for kind, places in PLACES.items():
            for a, v in zip(places, numbers(kind, codes[kind])):
                if self._u32(rebase(self.conn, a)) != v:
                    self.conn.write_code(rebase(self.conn, a), struct.pack("<I", v))
        self.written = dict(codes)
        log.info("Laboratory codes: %s.", "the game's own" if codes == VANILLA else "this seed's")

    def write_texts(self, codes: Dict[str, str]) -> bool:
        """While the files are loaded (the menu is open): put the answers in. True once done."""
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + b"\\FileMes_" + lang, MESSAGE_DTI)
            if not res:
                continue
            count, table = self._u32(res + TEXT_COUNT), self._u32(res + TEXT_POINTERS)
            if not table or count <= max(MAIL, MEMO, PROTOCOLS) or count > 500:
                return False
            for n, new in texts(codes).items():
                at = self._u32(table + 4 * n)
                new += b"\0"
                if self.conn.read_bytes(at, len(new)) == new:
                    continue
                room = self.conn.read_bytes(at, 4096).find(b"\0") + 1
                if room < len(new):
                    log.warning("Laboratory codes: file text %d is too short to change.", n)
                    continue
                self.conn.write_bytes(at, new)
                log.info("Laboratory codes: file text %d written.", n)
            return True
        return False
