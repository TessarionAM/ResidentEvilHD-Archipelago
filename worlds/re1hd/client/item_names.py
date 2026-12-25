"""Other names for items, for a while (the Main Hall defence's shop: Max Ammo and the upgrades are box items). An item's
name is a text of ItemMes, its number the first word of the item's data (0xCC11D0, 144 bytes each). As in
hint_titles.py the text's pointer is turned to a buffer of ours, and back."""
import struct
from typing import Dict

from .enemy_rando import rebase
from .lab_codes import LANGUAGES, MESSAGE_DTI, TEXT_COUNT, TEXT_POINTERS
from .stalker import find_resource

ITEM_DATA, ITEM_SIZE, ROOM = 0x00CC11D0, 144, 0x40


class ItemNames:
    def __init__(self, conn):
        self.conn = conn
        self.buffers: Dict[int, int] = {}               # item -> our text
        self.texts: Dict[int, str] = {}                 # item -> what the buffer says
        self.own: Dict[int, tuple] = {}                 # item -> (place of the pointer, the game's own pointer)

    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def set(self, names: Dict[int, str]):
        """names: item -> name; an item that isn't in it gets its own back."""
        for item in [i for i in self.own if i not in names]:
            place, old = self.own.pop(item)
            if self._u32(place) == self.buffers.get(item):
                self.conn.write_bytes(place, struct.pack("<I", old))
        if not names:
            return
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + b"\\ItemMes_" + lang, MESSAGE_DTI)
            if res:
                break
        else:
            return
        count, table = self._u32(res + TEXT_COUNT), self._u32(res + TEXT_POINTERS)
        for item, name in names.items():
            number = self._u32(rebase(self.conn, ITEM_DATA) + item * ITEM_SIZE)
            if not table or not 0 < number < count <= 2000:
                return
            place = table + 4 * number
            now = self._u32(place)
            if item not in self.buffers:
                self.buffers[item] = self.conn.alloc_code(ROOM)
            if self.texts.get(item) != name:
                self.conn.write_bytes(self.buffers[item], name.encode("ascii")[:ROOM - 1].ljust(ROOM, b"\0"))
                self.texts[item] = name
            if now != self.buffers[item]:
                self.conn.write_bytes(place, struct.pack("<I", self.buffers[item]))
                self.own[item] = (place, now)
