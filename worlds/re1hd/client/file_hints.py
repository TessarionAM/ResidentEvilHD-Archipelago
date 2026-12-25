"""The hint files' texts (option hint_files, world side: hints.py), and noticing that one is read.

A file's text is FileMes number n, its name in the Files screen ItemMes number 35 + n. Two files have more than one text
for the same place, by which parts Jill owns (Family Picture & Notes 13 / 23 / 24 / 29, Researcher's Will 8 / 28). The
new texts can be longer than the game's, so the pointers are turned to buffers of ours while the menu has the files
loaded, like the signpost's (dog_statues.py); nothing of the game's is overwritten. Enrico, Kenneth, Forest and Richard
keep what their rooms' texts say about them, and a page is added (PEOPLE).

Read: every message the game opens notes its kind at [0xCF30D8]+0xA4 (1 the room's, 0x4F6AF7; 4 a file, 0x4F6D18) and its
number at +0xA8.
"""
import logging
import struct
from typing import Dict, Iterable, List, Set

from ..hints import TOGETHER, sentence, the, titles
from .dog_statues import wrapped
from .enemy_rando import rebase
from .lab_codes import LANGUAGES, MESSAGE_DTI, TEXT_COUNT, TEXT_POINTERS
from .note_box import MANAGER, SHOWN, WINDOW
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

FILE_TEXT: Dict[str, tuple] = {
    "Kenneth's Film": (1,), "Trevor's Diary": (3,), "Crumpled Memo": (4,), "Botany Book": (5,), "Body Disposal": (6,),
    "Keeper's Diary": (7,), "Researcher's Will": (8, 28), "Mail to the Chief of Security": (9,), "Suicide Note": (10,),
    "Plant 42 Report": (11,), "Organic Chemistry Lab Experiment": (12,), "Family Picture & Notes": (13, 23, 24, 29),
    "Barry's Photograph": (14,), "V-ACT": (16,), "Fax": (17,), "Security Protocols": (18,), "Observation Note": (19,),
}
PICTURE = ("Family Picture & Notes", "Barry's Photograph")          # their second page is the photograph
SIGN_ROOM, SIGN_TEXT = 0x311, 1
SIGNS = {(SIGN_ROOM, SIGN_TEXT): "sign", (0x105, 1): "picture"}      # the picture by the clock: clock.py
# who -> room, its texts about them, what comes before the hint. Kenneth 5 = with the film still in his hand. Richard:
# 1 and 2 alive, 3 and 4 dead, 5 after the serum. (Forest 4, "let Barry investigate", stays.)
PEOPLE: Dict[str, tuple] = {
    "enrico": (0x30A, (0,), "There's a note in his hand:"),
    "kenneth": (0x103, (0, 5), "There's a note in his pocket:"),
    "forest": (0x212, (0,), "There's a note in his hand:"),
    "richard": (0x20D, (1, 2, 3, 4, 5), "There's a note beside him:"),
}
ROOMS = {room: who for who, (room, _texts, _words) in PEOPLE.items()}
KIND, NUMBER, ROOM_MESSAGE, FILE_MESSAGE = 0xA4, 0xA8, 1, 4
WIDE = 32                                                            # letters on a file's line (the game's own: 42)
SIZE = 0x600


def lines(words: str, wide: int = WIDE) -> List[str]:
    words = "".join(c if " " <= c <= "~" and c not in "<>" else "?" for c in words)
    out, line = [], ""
    for word in words.split():
        while len(word) > wide:
            out += [line] * bool(line) + [word[:wide]]
            line, word = "", word[wide:]
        if line and len(line) + 1 + len(word) > wide:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return out + [line] * bool(line)


def file_text(file: str, title: str, hints: Iterable[list]) -> bytes:
    """The title page, the photograph where there is one, and a page for every hint."""
    out = "\r\n" * 4 + "\r\n".join("<CNTR>" + part for part in lines(title)) + "\r\n"
    out += "<PAGE>" * (file in PICTURE)
    for item, whose, place, *_rest in hints:
        said = the(item)
        said = f"{said[0].upper()}{said[1:]} is " + (f"in {whose}'s world:" if whose else "here:")
        out += "<PAGE>\r\n\r\n\r\n" + "\r\n".join(lines(said)) + "\r\n\r\n" + "\r\n".join(lines(place)) + "\r\n"
    return out.encode("ascii")


def person_text(own: bytes, words: str, hint: list) -> bytes:
    """own: what the game says there. An earlier client's page after it is dropped."""
    first = wrapped(words)[0].encode("ascii")
    own = own.split(b"<PAGE>\r\n" + first)[0]
    return b"<PAGE>\r\n".join([own, *(p.encode("ascii") for p in (*wrapped(words), *wrapped(f'"{sentence(*hint[:3])}"')))])


KNIGHT_SPOTS = ("far left", "near right", "near left", "far right")     # objects 0-3, seen from the door


def knights_text(order) -> bytes:
    first, second, third, last = (KNIGHT_SPOTS[n].upper() for n in order)
    return ("\r\n\r\n\r\n\r\n<CNTR>Armor Room Hint\r\n<PAGE>\r\n\r\n\r\nPush the four sleeping knights\r\n"
            "onto their vents. As you walk in:\r\n\r\n"
            f"First:   {first}\r\nSecond:  {second}\r\nThird:   {third}\r\n\r\n"
            f"The {last} one follows by itself.\r\nThen press the switch.\r\n").encode("ascii")


def clock_text(hands) -> bytes:
    return ("\r\n\r\n\r\n\r\n<CNTR>Clock Hint\r\n<PAGE>\r\n\r\n\r\nThe Dining Room clock opens at\r\nthis time:\r\n\r\n"
            f"Long sword:   {hands[0]}\r\nShort sword:  {hands[1]}\r\n").encode("ascii")


class FileHints:
    def __init__(self, conn):
        self.conn = conn
        self.buffers: Dict[str, int] = {}
        self.said: Dict[str, bytes] = {}

    def _u32(self, a):
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def _table(self, name: bytes, last: int) -> int:
        """The text pointers of the message list `name`; 0: it isn't loaded, or has no text number `last`."""
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + name + lang, MESSAGE_DTI)
            if res:
                return self._u32(res + TEXT_POINTERS) if last < self._u32(res + TEXT_COUNT) <= 500 else 0
        return 0

    def _point(self, table: int, numbers: Iterable[int], key: str, text: bytes):
        """The texts `numbers` say `text`."""
        if key not in self.buffers:
            self.buffers[key] = self.conn.alloc_code(SIZE)
        if self.said.get(key) != text:
            self.conn.write_bytes(self.buffers[key], text[:SIZE - 1] + b"\0")
            self.said[key] = text
            log.info("Hint files: %s written.", key)
        for n in numbers:
            if self._u32(table + 4 * n) != self.buffers[key]:
                self.conn.write_bytes(table + 4 * n, struct.pack("<I", self.buffers[key]))

    def write_files(self, hints: Dict[str, list], owned: Set[str]):
        """While the files are loaded (the menu is open)."""
        names = titles(hints)
        entries: Dict[str, list] = {}
        for file in sorted(hints):
            if file in owned:
                entries.setdefault(TOGETHER.get(file, file), []).append(hints[file])
        table = self._table(b"\\FileMes_", max(max(t) for t in FILE_TEXT.values())) if entries else 0
        for entry, parts in entries.items() if table else ():
            self._point(table, FILE_TEXT[entry], entry, file_text(entry, names[entry], parts))

    def write_answers(self, texts: Dict[str, bytes]):
        """The files with a puzzle's answer, while the menu has the files loaded."""
        table = self._table(b"\\FileMes_", max(max(FILE_TEXT[f]) for f in texts))
        for file, text in texts.items() if table else ():
            self._point(table, FILE_TEXT[file], file, text)

    def write_room(self, room: int, number: int, key: str, text: bytes):
        table = self._table(b"\\RoomMes_r%03x_" % room, number)
        if table:
            self._point(table, (number,), key, text)

    def write_person(self, who: str, hint: list):
        """In their room: each of its texts about them, with the hint after it."""
        room, numbers, words = PEOPLE[who]
        table = self._table(b"\\RoomMes_r%03x_" % room, max(numbers))
        for n in numbers if table else ():
            key, at = f"{who} {n}", self._u32(table + 4 * n)
            if at != self.buffers.get(key):
                own = self.conn.read_bytes(at, SIZE).split(b"\0")[0]
                self._point(table, (n,), key, person_text(own, words, hint))

    def reading(self, room, in_menu: bool) -> str:
        """What Jill is reading right now: a file as the Files screen has it, one of PEOPLE, "sign", "picture", or ""."""
        manager = self._u32(rebase(self.conn, MANAGER))
        if not manager:
            return ""
        kind, number = struct.unpack("<II", self.conn.read_bytes(manager + KIND, 8))
        if kind == FILE_MESSAGE and in_menu:
            return next((f for f, texts in FILE_TEXT.items() if texts[0] == number), "")
        who = ROOMS.get(room)
        if kind == ROOM_MESSAGE and (number in PEOPLE[who][1] if who else (room, number) in SIGNS):
            window = self._u32(manager + WINDOW)
            if window and self._u32(window + 0x0C) & SHOWN:
                return who or SIGNS[(room, number)]
        return ""
