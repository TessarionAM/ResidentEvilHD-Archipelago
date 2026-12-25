"""Four things about swapped enemies that the game's own code decides (TessarionAM 2026-12-24 23:55).

Chimera: "spawning on the wrong height". It keeps its floor at +0x1798 and its ceiling at +0x179C and is put on that floor
every frame it isn't on the ceiling or in a jump (0x59C7D9). The game sets them to 0 and 380 for every Chimera
(0x59D86E): all its Laboratory rooms have their floor at 0. Anywhere else it stood under the floor or in the air; the one
that could be heard but not seen in the Dining Room 2F (2026-12-21, floor 400) was this. Outside the Laboratory its floor
is now where it stands, so the game's own collision carries it over steps and slopes like a Hunter's.

Yawn: "can block Jill". Apart from the characters' push (game_bridge._boss_push_tick) his own code keeps Jill out of a row
of circles along his body (0x5D5B50, which does nothing else). It is skipped except in his own two rooms.

Black Tiger: "I still cant walk through Black Tiger outside of his room" (2026-12-25). While he is on the floor his own
code sets the switch that lets him push (bit 8 of +0xFF4) every frame (0x5CDAF5), so the client's switching it off held
for no time at all. Outside the Spider Room it is now cleared there instead.

Zigzag Path: "Can we give them a second before spawning": the two ambushes (0x62CAA0 six snakes, 0x62CAC0 four) are steps
of the room's event, set at 0x62FDB5 / 0x62FDC1. They wait a second first, with the event's own timer (+0xF8, 0x6AF170),
as the room does for its wind (0x62FD57). In frames of 1/30 second.
"""
import logging
import struct
from typing import Callable, Dict

from .enemy_rando import rebase

log = logging.getLogger("RE1HDClient")

ROOM_NUMBER, HEIGHT = 0x0047EEE0, 0x00C413CC                              # eax = the room (0x105); 380.0
LAB, YAWN_ROOMS, TIGER_ROOM = 0x500, (0x210, 0x216), 0x30C
AMBUSH_WAIT, WAIT = 30.0, 0x006AF170
AMBUSHES = {0x0062FDBB: 0x0062CAA0, 0x0062FDC7: 0x0062CAC0}               # where the event gets its step: the step


def rel(at: int, op: bytes, to: int) -> bytes:
    return op + struct.pack("<i", to - (at + len(op) + 4))


def chimera_stands(at: int, addr: Callable[[int], int]) -> bytes:
    own = bytes.fromhex("f30f108e98170000")                                                  # movss xmm1,[esi+1798h]
    ours = (bytes.fromhex("f30f104e44") + bytes.fromhex("f30f118e98170000")                 # its height is its floor
            + b"\xf3\x0f\x10\x05" + struct.pack("<I", addr(HEIGHT))                          # and the ceiling 380 more
            + bytes.fromhex("f30f58c1") + bytes.fromhex("f30f11869c170000"))
    c = rel(at, b"\xe8", addr(ROOM_NUMBER)) + b"\x3d" + struct.pack("<I", LAB)
    c += b"\x73" + bytes([len(ours) + 5]) + ours                                             # jae the game's own
    c += rel(at + len(c), b"\xe9", addr(0x0059C7E1)) + own
    return c + rel(at + len(c), b"\xe9", addr(0x0059C7E1))


def chimera_made(at: int, addr: Callable[[int], int]) -> bytes:
    c = b"\x50\x51\x52"                                                                      # push eax, ecx, edx
    c += rel(at + 3, b"\xe8", addr(ROOM_NUMBER)) + b"\x3d" + struct.pack("<I", LAB)
    c += b"\x89\xd8\x73\x03\x8b\x47\x44\x89\x87\x98\x17\x00\x00\x5a\x59\x58"                 # 0 in the Lab, else its height
    return c + rel(at + len(c), b"\xe9", addr(0x0059D874))


def yawn_body(at: int, addr: Callable[[int], int]) -> bytes:
    c = b"\x51" + rel(at + 1, b"\xe8", addr(ROOM_NUMBER)) + b"\x59"
    c += b"\x3d" + struct.pack("<I", YAWN_ROOMS[0]) + b"\x74\x08"
    c += b"\x3d" + struct.pack("<I", YAWN_ROOMS[1]) + b"\x74\x01\xc3"                        # not his room: nothing
    c += bytes.fromhex("558bec83e4f0")
    return c + rel(at + len(c), b"\xe9", addr(0x005D5B56))


def tiger_body(at: int, addr: Callable[[int], int]) -> bytes:
    """ecx = his switches; bits 4 and 8 on, as always, or only 4 and 8 off."""
    c = b"\x51" + rel(at + 1, b"\xe8", addr(ROOM_NUMBER)) + b"\x59"
    c += b"\x3d" + struct.pack("<I", TIGER_ROOM) + b"\x74\x08"
    c += b"\x83\x61\x04\xf7" + b"\x6a\x04" + b"\xeb\x02" + b"\x6a\x0c"                      # and [ecx+4],~8; push 4 / push 0Ch
    c += rel(at + len(c), b"\xe8", addr(0x00476160))
    return c + rel(at + len(c), b"\xe9", addr(0x005CDAFC))


def ambush(step: int) -> Callable:
    def code(at: int, addr: Callable[[int], int]) -> bytes:
        c = bytes.fromhex("83b95801000000") + b"\x75\x1b"                                    # waited already: the step
        c += bytes.fromhex("ff8158010000")
        c += b"\xc7\x81\xf8\x00\x00\x00" + struct.pack("<f", AMBUSH_WAIT)
        c += b"\xc7\x81\xfc\x00\x00\x00" + struct.pack("<I", addr(WAIT)) + b"\xc3"
        return c + rel(at + len(c), b"\xe9", addr(step))
    return code


# place -> what is there, what it goes to
JUMPS: Dict[int, tuple] = {0x0059C7D9: (bytes.fromhex("f30f108e98170000"), chimera_stands),
                           0x0059D86E: (bytes.fromhex("899f98170000"), chimera_made),
                           0x005D5B50: (bytes.fromhex("558bec83e4f0"), yawn_body),
                           0x005CDAF5: (bytes.fromhex("6a0ce86486eaff"), tiger_body)}
ROOM, SIZE = 0x60, 0x300                                                                     # bytes for each


class EnemyFixes:
    def __init__(self, conn):
        self.conn = conn

    def install(self):
        conn, addr = self.conn, lambda a: rebase(self.conn, a)
        jumps = {a: conn.read_bytes(addr(a), len(own)) for a, (own, _code) in JUMPS.items()}
        steps = {a: struct.unpack("<I", conn.read_bytes(addr(a), 4))[0] for a in AMBUSHES}
        if all(now[:1] == b"\xe9" for now in jumps.values()) and all(s != addr(AMBUSHES[a]) for a, s in steps.items()):
            return                                                                           # an earlier client's
        if (any(jumps[a] != own for a, (own, _code) in JUMPS.items())
                or any(s != addr(AMBUSHES[a]) for a, s in steps.items())):
            raise RuntimeError("unexpected game code for the enemies")
        base = conn.alloc_code(SIZE)
        todo = []
        for n, (a, code) in enumerate([(a, code) for a, (_own, code) in JUMPS.items()]
                                      + [(a, ambush(step)) for a, step in AMBUSHES.items()]):
            at = base + ROOM * n
            put = code(at, addr)
            assert len(put) <= ROOM
            conn.write_bytes(at, put)
            todo.append((a, rel(addr(a), b"\xe9", at).ljust(len(JUMPS[a][0]), b"\x90") if a in JUMPS
                         else struct.pack("<I", at)))
        for a, new in todo:
            conn.write_code(addr(a), new)
        log.info("Enemies: Chimeras on the floor of every room, Yawn and the Black Tiger can't block, a second before the Zigzag Path's ambushes.")
