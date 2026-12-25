"""Files whose text is a hint in this seed get a name that says so in the Files screen (TessarionAM 2026-12-24: "The
ones that get turned into hints should also say X Hint"). The names are texts of ItemMes, which is always loaded; the
new ones are longer, so the text's pointer is turned to a buffer of ours."""
import logging
import struct
from typing import Dict

from .file_hints import FILE_TEXT
from .lab_codes import LANGUAGES, MESSAGE_DTI, TEXT_COUNT, TEXT_POINTERS
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

ITEM_TEXT = {file: 35 + texts[0] for file, texts in FILE_TEXT.items()}      # file n is ItemMes 35 + n
ROOM = 0x40                                             # bytes for one name


class HintTitles:
    def __init__(self, conn):
        self.conn, self.buffer = conn, 0
        self.own: Dict[int, int] = {}                   # place of the pointer -> the game's own pointer

    def _u32(self, a):
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def set_titles(self, titles: Dict[str, str]):
        """titles: file -> its name in this seed; {} = all the game's own."""
        if not titles and not self.own:
            return
        table = 0
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + b"\\ItemMes_" + lang, MESSAGE_DTI)
            if res:
                table = self._u32(res + TEXT_POINTERS)
                if not table or not max(ITEM_TEXT.values()) < self._u32(res + TEXT_COUNT) <= 2000:
                    return
                break
        if not table:
            return
        if titles and not self.buffer:
            self.buffer = self.conn.alloc_code(ROOM * len(ITEM_TEXT))
        for n, (file, number) in enumerate(ITEM_TEXT.items()):
            place, ours = table + 4 * number, self.buffer + ROOM * n
            now = self._u32(place)
            title = titles.get(file)
            if title and now != ours:
                self.conn.write_bytes(ours, title.encode("ascii")[:ROOM - 1].ljust(ROOM, b"\0"))
                self.conn.write_bytes(place, struct.pack("<I", ours))
                self.own[place] = now
                log.info("Files screen: %s is called %s.", file, title)
            elif not title and self.buffer and now == ours and place in self.own:
                self.conn.write_bytes(place, struct.pack("<I", self.own.pop(place)))
