"""
Enemy randomiser - v1 (TessarionAM, 2026-12-18: "get the enemies you want to shuffle and build it").

Per room, each ordinary enemy type is swapped for another ordinary type, chosen from the seed (so
the same room always has the same enemies in one seed). Bosses, story NPCs and rooms with a
scripted story enemy are left alone. Kill flags are untouched: an enemy keeps its kill number,
so kill/boss checks don't move.

How (research: claude/research-2026-12-17-enemy-system.md, -loading-enemy-models-anywhere.md):
  * The game creates a room enemy in 0x47F340 (spawn one entry). It reads the enemy's type from
    the pattern at 0x47F3FD ("mov ebp,[ebp]"). That instruction (and the "cmp ebp,0FFh" after it)
    is replaced by a jump to a small stub that looks the type up in a table for the CURRENT room
    (stage/room from the game state, flags - 0x3E0 / - 0x3DC) and swaps it. A swapped enemy gets
    variant 0 (zombie skins are variants; other types only know variant 0).
  * Crows, Chimeras and spiders start in the air / on ceilings; whatever replaces one is put on
    the floor (TessarionAM: "the crows in the gallery should spawn on the ground and not above
    the player"): the stub writes the room's floor height into the spot (FLOORS).
  * The replacement's model archives are added to that room's model list (shared with the
    stalker, stalker.ModelLists), so it loads with the room.
  * The game has one enemy sound set per room, picked from the room's own type; the client
    switches it to the replacement's (same call the stalker uses).
The game's bytes are checked before anything is written; a client restart reuses its stub.
"""
import logging
import random
import struct
import zlib
from typing import Dict, List, Optional

from .enemy_rooms import ROOM_TYPES

log = logging.getLogger("RE1HDClient")

IMAGE_BASE = 0x00400000
SITE = 0x0047F3FD
SITE_BYTES = bytes.fromhex("8b6d0081fdff000000")          # mov ebp,[ebp] / cmp ebp,0FFh
BACK = 0x0047F406                                         # je 0x47f44d (uses our cmp)
FLAGS_PTR = 0x00CF2FC8
STAGE_OFF, ROOM_OFF = -0x3E0, -0x3DC
TARGET_STAGE_OFF, TARGET_ROOM_OFF = -0x404, -0x400   # the door's target room (hd_versions)
MAGIC = b"RE1ERND6"                 # 2: per-enemy map; 3: per-enemy floors; 5: model check; 6: by kill number. Older blocks are replaced
OLD_MAGICS = (b"RE1ERND1", b"RE1ERND2", b"RE1ERND3", b"RE1ERND4", b"RE1ERND5")
D_CODE, D_FLOOR, D_FLY, D_MAP = 0x20, 0x200, 0x300, 0x800
# 2026-12-20 16:25 (TessarionAM: "a lot of my enemies are just not randomised ... the art room zombie
# was a dog when it played the cutscene but now he is back to being a zombie"): the room's own
# enemies are made by a SECOND function, 0x47F180 ("make the whole pattern", picked by the game mode
# at 0x47EC9D), which reads the type itself at 0x47F26E: "mov ebp,[eax]" / "cmp ebp,0FFh". Only
# 0x47F340 (one entry - cutscene and scripted spawns) was hooked. The same stub now sits there too.
SITE2 = 0x0047F26E
SITE2_BYTES = bytes.fromhex("8b2881fdff000000")          # mov ebp,[eax] / cmp ebp,0FFh
BACK2 = 0x0047F276                                        # je 0x47f30d (uses our cmp)
D_CODE2 = 0x400                                           # (0x120 until 2026-12-20 16:45)
# 2026-12-20 19:17 (TessarionAM: "Loaded a run and the enemies were not randomised"): his 19:09 log's
# spawn lines showed no enemy of the rooms he walked through passing either hook - only Barry
# (type 45, not shuffled). The room's enemies are made by a THIRD function, 0x47EFE0 (callers of the
# create call 0x4E5BA0: 0x47F110, 0x47F2CE, 0x47F442 - three functions, two were hooked). It reads the
# type at 0x47F0B0 into edi ("mov edi,[eax]" / "cmp edi,0FFh"), with the entry in esi.
SITE3 = 0x0047F0B0
SITE3_BYTES = bytes.fromhex("8b3881ffff000000")          # mov edi,[eax] / cmp edi,0FFh
BACK3 = 0x0047F0B8                                        # je 0x47f144 (uses our cmp)
D_CODE3 = 0x600                                           # (0x500 until 2026-12-20 21:38)
# 2026-12-21 (TessarionAM: "I would like each individual enemy in a room to be able to become
# anything"): the map is per enemy - 4 picks per (room, type), the one used chosen by the enemy's
# spot (a hash of its x and z) - so the same enemy is always the same thing, and enemies of one
# type in one room can become different things. 160 rooms x 4 slots x 64 types.
# 2026-12-21 16:41 (TessarionAM: "most rooms are using grouped enemies ... the snakes became all
# hunters"): 4 slots, each an independent roll from a pool of 4-6, often came out alike. Now 16 slots
# filled by going round a shuffled pool, so every kind in the pool appears ~equally among a room's
# enemies; the spot hash picks the slot. (MAGIC 4: bigger map.)
SLOTS = 16
MAP_SIZE = 160 * SLOTS * 64
D_LOGI = D_MAP + MAP_SIZE                                 # log: index, 64 entries of 4 bytes
D_LOG = D_LOGI + 0x10
D_SPOTS = D_LOG + 0x100                                   # per-enemy floors: (room index, x, z, y) x n, then -1
SPOTS_MAX = 120
D_CRC = D_SPOTS + SPOTS_MAX * 16 + 16                      # per pick: the key (CRC) of the model it needs, 0 = none known
D_CHECK = D_CRC + 0x100                                   # check_code
D_BYNUM = D_CHECK + 0x100                                 # per room index: 1 = the kill number picks the slot
SIZE = (D_BYNUM + 160 + 0xFFF) & ~0xFFF
NO_FLOOR = 0xFFFFFFFF

ZOMBIES = (20, 21, 22, 23, 31, 32, 33, 34)
CERBERUS, CROW, HUNTER, CHIMERA, SPIDER = 9, 10, 15, 16, 24
# types that may be swapped, and what they may become ("keep" = the original type)
SNAKE = 11
# 2026-12-21 15:12 (TessarionAM: "the snakes were not randomised"): snakes swap too - the Zigzag Path's
# ordinary ground snakes. The Tiger Statue Room's (they drop in, set 2), the Water Pool's (y 500) and
# Lisa's Room's (parked at y -10001) are scripted and kept.
# 2026-12-22 12:40: Hunters are never swapped away. Every time a Hunter was made into something else
# the game closed within 12 s - 6 of 6 (Forked Passage 0x308 x2, Enrico Room 0x30A x3, and the
# Dark Corridor 0x10A Hunter cutscene 2026-12-22 12:36). Other enemies can still become Hunters.
# 2026-12-24 16:33 (TessarionAM: "I think its safe to remove the enemy swap limits"): that and the other limits
# (certain pairs, Chimeras only in eight rooms, no climbers outdoors, three new models a room, no Hunter from a
# scripted spawn) all came from crashes with one cause, models the loader skipped, fixed on 12-22 (stalker.py).
# There hasn't been one since, so they are gone. What stays is in KEEP and NO_CHIMERA.
SHUFFLED = frozenset(ZOMBIES) | {CERBERUS, CROW, CHIMERA, SPIDER, SNAKE, HUNTER}
CRIMSON_SET = 10                  # behaviour set of a Crimson Head (crimson_trap.py)
CRIMSON_TYPE = 20                 # a Crimson Head is this zombie type with CRIMSON_SET
CRIMSON = 62                      # the pick "Crimson Head" in the plan and the stub's map (no real type is 62)
POOL = ("keep", HUNTER, CERBERUS, CHIMERA, SPIDER, CROW, CRIMSON)
# A swapped enemy is always variant 0 and set 0: a Cerberus then uses em00 (em002 is variants 1-2, 0x57CD35),
# a Hunter em06a (em06b is variant 1, 0x595872) - so only those archives (2026-12-22 review).
MODELS = {CERBERUS: [b"em00"], CROW: [b"em01"], HUNTER: [b"em06a"],
          CHIMERA: [b"em07"], SPIDER: [b"em20"], CRIMSON: [b"em10"]}
# NPCs (43-48), Lisa (19, 47), Plant 42 (17), Yawn (26), Neptune (27, 28), Black Tiger (25), the
# Tyrant (49), em09 (2, 18): a room with any of these keeps all its enemies (scripted scenes)
STORY_TYPES = frozenset({2, 17, 18, 19, 25, 26, 27, 28, 43, 44, 45, 46, 47, 48, 49})
# Crows, Chimeras and spiders start in the air or on ceilings and walls (room\ems, 2026-12-18:
# crows 250-408 high, Chimeras up to 316, spiders up to 550). Whatever replaces one is put on the
# floor (TessarionAM: "should spawn on the ground and not above the player"): the height all the
# room's doors arrive at (door_data.ARRIVALS). Rooms with one of them and floors at different
# heights keep them as they are.
FLYERS = frozenset({CROW, CHIMERA, SPIDER})
FLOORS = {0x117: 4.0, 0x312: -18.0, 0x21A: 0.0, 0x404: 150.0, 0x50F: 0.0, 0x510: 0.0,
          0x505: 0.0, 0x507: 0.0}
# kept as they are (design decisions, 2026-12-18): the stairway's crows (0x112) and the falls
# area's (0x302) - floors at two heights; the West Wing Inner Stairway's Hunters (0x101) - some
# wait 220 below the floor for their entrance; the balcony's Cerberus (0x203) - they wait 100
# below the balcony for theirs
# (2026-12-21 15:24: the West Wing Stairway / Falls Area crows swap again - each replacement goes on
# the floor under its own spot, enemy_spots.SPOTS.)
# 2026-12-21 16:35: the Enrico Room's Hunters (they jump in after Enrico's scene, pattern spawn) - one
# became a Cerberus and the game closed 2.7 s later: kept.
# 2026-12-21 20:17 (TessarionAM): all the caves' Hunters stay vanilla - Forked Passage, Enrico Room,
# Boulder Passage 1 (each swapped one closed the game 3-4 s later).
# 0x10A (Dark Corridor): its Hunter is the one of the cutscene, which moves it as a Hunter (2026-12-24).
KEEP = {0x101: {HUNTER}, 0x10A: {HUNTER}, 0x203: {CERBERUS}, 0x308: {HUNTER}, 0x30A: {HUNTER}, 0x30B: {HUNTER},
        0x10D: {SNAKE}, 0x301: {SNAKE}, 0x319: {SNAKE}}
# (2026-12-20 21:29 the Dark Corridor's zombie 32 was kept after it crashed as a Hunter; the 21:38
# research found the cause - the zombie's flags, now cleared on every swap - so it swaps again.)


def rebase(conn, a: int) -> int:
    return a - IMAGE_BASE + conn.module_base


# Rooms where a Chimera doesn't work. (Until 2026-12-25 the Dining Room 2F: heard but not seen, as it stood at height 0
# under the balcony. enemy_fixes.py gives a Chimera the floor of any room.)
NO_CHIMERA = frozenset()


def pool_for(room: int, old: Optional[int] = None) -> tuple:
    """What an enemy (of kind old) in this room can become."""
    return tuple(x for x in POOL if x != CHIMERA or room not in NO_CHIMERA)


# YAML enemy_randomiser (2026-12-21, TessarionAM): grouped = one pick per kind of enemy per room;
# ungrouped = every enemy its own pick; ungrouped_bosses = as ungrouped, and now and then a boss.
GROUPED, UNGROUPED, UNGROUPED_BOSSES = "grouped", "ungrouped", "ungrouped_bosses"
MODES = (GROUPED, UNGROUPED, UNGROUPED_BOSSES)
LISA, TYRANT = 19, 49
YAWN, BLACK_TIGER, HELI_TYRANT = 26, 25, 18
# Bosses that can be ADDED in ungrouped_bosses (TessarionAM 2026-12-22 13:31: "I want Yawn, Black Tiger,
# Crypt Crimson Head, Lisa Trevor and both versions of the Tyrant included"). These are extra copies:
# the real bosses stay where the game has them, and only those count for Boss Rush. Types and
# model archives from bhd.exe's room model lists: Yawn 26 = em30 (Library / Attic), Black Tiger 25 =
# em21 (Spider Room), the Heliport Tyrant 18 = em09 (Heliport), Lisa 19 = em0a, the Laboratory
# Tyrant 49 = em0b; the Crimson Head is the CRIMSON pick (zombie 20, set 10, em10). Plant 42 and
# Neptune are part of their rooms and are left out (his answer, 2026-12-22).
# Yawn, the Black Tiger and the Heliport Tyrant had never been made outside their rooms before this.
BOSSES = (LISA, TYRANT, YAWN, BLACK_TIGER, HELI_TYRANT)      # (Crimson Heads are an ordinary pick, see POOL)
BOSS_CLASSES = {LISA: "uEm0a", TYRANT: "uEm0b", YAWN: "uEm30", BLACK_TIGER: "uEm21", HELI_TYRANT: "uEm09"}
# One room in three of each part of the game has a boss (Claude's value). 2026-12-24, TessarionAM: "When bosses are
# turned on in the randomiser it should do more than switch one enemy". Until then the boss went on one of the 16
# spots at random, and most spots belong to no enemy: he met two in a whole seed. Now it takes the place of an enemy
# that is really there (enemy_groups.GROUPS), one in every group of the room, and the five take turns.
BOSS_ROOMS = 1 / 3
MODELS.update({LISA: [b"em0a"], TYRANT: [b"em0b"], YAWN: [b"em30"], BLACK_TIGER: [b"em21"],
               HELI_TYRANT: [b"em09"]})


def needed_model(pick: int) -> Optional[bytes]:
    """The model file the game asks for when it makes this pick (variant 0); each is in the pick's archive."""
    names = MODELS.get(pick)
    if not names:
        return None
    folder = b"em06" if pick == HUNTER else names[0]
    return b"model\\em\\" + folder + b"\\" + names[0]


def plan_slots(seed: str, mode: str = UNGROUPED) -> Dict[int, Dict[int, List[int]]]:
    """room -> {original type: [the new type for each of the SLOTS spots]} (the type itself = kept).
    Only rooms where something changes. Same seed and mode, same picks."""
    out: Dict[int, Dict[int, List[int]]] = {}
    for room, types in sorted(ROOM_TYPES.items()):
        if STORY_TYPES & set(types):
            continue
        rng = random.Random(zlib.crc32(f"{seed}/{room:#x}/each".encode()))
        picks = {}
        for t in types:
            if t not in SHUFFLED or t in KEEP.get(room, ()):
                continue
            if t in FLYERS and room not in FLOORS and room not in _spot_rooms():
                continue
            if mode == GROUPED:
                pick = rng.choice(pool_for(room, t))
                row = [t if pick == "keep" else pick] * SLOTS
            else:
                pool = [x for x in pool_for(room, t) if x != t]     # its own kind = "keep"
                rng.shuffle(pool)
                row = [t if pool[i % len(pool)] == "keep" else pool[i % len(pool)] for i in range(SLOTS)]
                rng.shuffle(row)
            if any(x != t for x in row):
                picks[t] = row
            elif mode == UNGROUPED_BOSSES:
                picks[t] = row
        if mode != GROUPED:
            _same_enemy(room, picks)
        out[room] = picks
    if mode == UNGROUPED_BOSSES:
        for room, (boss, cells) in place_bosses(seed, out).items():
            for t, slot in cells:
                out[room][t][slot] = boss
    for room in list(out):
        out[room] = {t: row for t, row in out[room].items() if any(x != t for x in row)}
        if not out[room]:
            del out[room]
    return out


def _same_enemy(room: int, picks) -> None:
    """Later in the story the game makes some enemies of another kind (a zombie of the other sex, a Hunter): one that
    was changed stays what it was changed to."""
    from .enemy_groups import BY_NUMBER, GROUPS
    if room not in BY_NUMBER:
        return
    kinds: Dict[int, set] = {}
    for t, slot in sorted({divmod(c, SLOTS) for g in GROUPS.get(room, ()) for c in g}):
        if t in picks:
            kinds.setdefault(slot, set()).add(t)
    for slot, types in kinds.items():
        first = picks[min(types, key=lambda t: (t not in ZOMBIES, t))][slot]
        for t in types:
            if first in pool_for(room, t):
                picks[t][slot] = first


def place_bosses(seed: str, picks) -> Dict[int, tuple]:
    """room -> (the boss, [(type, slot) of the enemies it stands in for]): at most one boss at a time.
    2026-12-24 (TessarionAM: "I seem to be missing random bosses. I have yet to see Black Tiger"): each part of the
    game (Mansion, Courtyard, Residence, Laboratory) deals from a full deck, so the Mansion has all five."""
    from .enemy_groups import BY_NUMBER, GROUPS
    rng = random.Random(zlib.crc32(f"{seed}/bosses".encode()))
    parts: Dict[int, list] = {}
    for room in sorted(picks):
        groups = [[divmod(c, SLOTS) for c in g if c // SLOTS in picks[room]] for g in GROUPS.get(room, ())]
        if room in BY_NUMBER:                             # one enemy = one number, whatever kind the game makes it
            kinds = sorted({c for g in groups for c in g})
            slots = _boss_cells(rng, [[(0, slot) for _t, slot in g] for g in groups if g])
            cells = [c for c in kinds if (0, c[1]) in slots]
        else:
            cells = _boss_cells(rng, [g for g in groups if g])
        if cells:
            parts.setdefault(max(room >> 8, 2), []).append((room, cells))      # stages 1 and 2: the Mansion
    out = {}
    for _stage, rooms in sorted(parts.items()):
        chosen = rng.sample(rooms, max(1, round(len(rooms) * BOSS_ROOMS)))
        deck = rng.sample(BOSSES, len(BOSSES))
        out.update({room: (deck[i % len(deck)], cells) for i, (room, cells) in enumerate(chosen)})
    return out


def _boss_cells(rng, groups) -> list:
    """One enemy of each group, never two of the same group."""
    left, chosen, done = list(groups), [], []
    rng.shuffle(left)
    while left:
        group = left.pop()
        fits = [c for c in dict.fromkeys(group) if all(g.count(c) <= 1 for g in groups)
                and not any(c in g for g in done)]
        if not fits:
            continue
        cell = rng.choice(fits)
        chosen.append(cell)
        done += [g for g in groups if cell in g]
        left = [g for g in left if cell not in g]
    return chosen


def _spot_rooms():
    from .enemy_spots import SPOTS
    return SPOTS


def plan(seed: str, mode: str = UNGROUPED) -> Dict[int, Dict[int, int]]:
    """room -> {original type: the type most of its enemies become} - for the sound set and the logs."""
    out: Dict[int, Dict[int, int]] = {}
    for room, picks in plan_slots(seed, mode).items():
        main = {}
        for t, row in picks.items():
            common = max(sorted(set(row)), key=row.count)
            if common != t:
                main[t] = common
        if main:
            out[room] = main
    return out


def slot_of(x_bits: int, z_bits: int) -> int:
    """Which of the SLOTS picks an enemy at this spot uses (the stub does the same)."""
    h = (x_bits ^ z_bits) & 0xFFFFFFFF
    h ^= h >> 13
    h ^= h >> 7
    return (h >> 10) & (SLOTS - 1)


def slots_from(p: Dict[int, Dict[int, int]]) -> Dict[int, Dict[int, List[int]]]:
    return {room: {t: [new] * SLOTS for t, new in swaps.items()} for room, swaps in p.items()}


def models_for(p) -> Dict[int, List[bytes]]:
    """Models every room needs for what its enemies become (p: plan or plan_slots)."""
    out = {}
    for room, swaps in p.items():
        news = set()
        for v in swaps.values():
            news.update(v if isinstance(v, list) else [v])
        out[room] = sorted({m for new in news for m in MODELS.get(new, [])})
    return out


def room_index(room: int) -> Optional[int]:
    stage, r = room >> 8, room & 0xFF
    if 1 <= stage <= 5 and r < 32:
        return (stage - 1) * 32 + r
    return None


def stub_code(base: int, conn_base: int, second: bool = False, site_no: Optional[int] = None) -> bytes:
    """See the module text. conn_base = where bhd.exe is loaded. site_no: 1 = SITE (one entry),
    2 = SITE2 (pattern), 3 = SITE3 (room); second=True is site 2."""
    if site_no is None:
        site_no = 2 if second else 1
    flags_ptr = FLAGS_PTR - IMAGE_BASE + conn_base
    back = {1: BACK, 2: BACK2, 3: BACK3}[site_no] - IMAGE_BASE + conn_base
    at = {1: D_CODE, 2: D_CODE2, 3: D_CODE3}[site_no]
    c, fix = bytearray(), {}

    def emit(b):
        c.extend(b)

    def jcc(op, label):                       # near jump to a label (rel32), patched below
        emit(b"\xe9\0\0\0\0" if op == 0xEB else bytes([0x0F, op + 0x10]) + b"\0\0\0\0")
        fix.setdefault(label, []).append(len(c) - 4)

    labels = {}
    # the body works on: ebp = type, edi = the entry
    if site_no == 3:                          # there: edi = type (to come), esi = entry, ebp is live
        emit(b"\x55\x57")                     # push ebp / push edi
        emit(b"\x8b\x28")                     # mov ebp,[eax]
        emit(b"\x89\xf7")                     # mov edi,esi
    else:
        emit(b"\x8b\x28" if site_no == 2 else b"\x8b\x6d\x00")   # mov ebp,[eax]  /  mov ebp,[ebp]
    emit(b"\x83\xfd\x3f")                     # cmp ebp,3Fh
    jcc(0x77, "done")                         # ja done
    emit(b"\x50\x51\x55")                     # push eax / push ecx / push ebp (the type as read)
    emit(b"\x31\xc9")                         # xor ecx,ecx            (room index unknown = 0)
    emit(b"\xa1" + struct.pack("<I", flags_ptr))            # mov eax,[flags_ptr]
    emit(b"\x85\xc0")                         # test eax,eax
    jcc(0x74, "restore")                      # jz restore
    # Which room: the DOOR TARGET room while it's a real room, else the current room - for every
    # spawn path. Evidence (TessarionAM's logs, 2026-12-20): enemies made while a room loads are
    # made before the current-room number changes (19:14:35: Barry, made for the Main Hall, logged
    # as the Dining Room's); the target is the room being entered. Mid-room scripted spawns: the
    # target is the room Jill came in by, i.e. the current room.
    emit(b"\x8b\x88" + struct.pack("<i", TARGET_STAGE_OFF))  # mov ecx,[eax-404h]  target stage
    emit(b"\x49")                             # dec ecx
    emit(b"\x83\xf9\x04")                     # cmp ecx,4
    jcc(0x77, "current")                      # ja current
    emit(b"\x83\xb8" + struct.pack("<i", TARGET_ROOM_OFF) + b"\x1f")   # cmp dword [eax-400h],1Fh
    jcc(0x77, "current")                      # ja current
    emit(b"\xc1\xe1\x05")                     # shl ecx,5
    emit(b"\x8b\x80" + struct.pack("<i", TARGET_ROOM_OFF))  # mov eax,[eax-400h]   target room
    jcc(0xEB, "have")                         # jmp have
    labels["current"] = len(c)
    emit(b"\x8b\x88" + struct.pack("<i", STAGE_OFF))        # mov ecx,[eax-3E0h]   stage
    emit(b"\x49")                             # dec ecx
    emit(b"\x83\xf9\x04")                     # cmp ecx,4
    jcc(0x77, "unknown")                      # ja unknown
    emit(b"\xc1\xe1\x05")                     # shl ecx,5
    emit(b"\x8b\x80" + struct.pack("<i", ROOM_OFF))         # mov eax,[eax-3DCh]   room
    emit(b"\x83\xf8\x1f")                     # cmp eax,1Fh
    jcc(0x77, "unknown")                      # ja unknown
    labels["have"] = len(c)
    emit(b"\x01\xc1")                         # add ecx,eax          room index
    # the slot from the enemy's spot (slot_of): h = x ^ z; h ^= h>>13; h ^= h>>7; (h>>10) & 3
    emit(b"\x52")                             # push edx
    # its kill number where the room gives every enemy its own (enemy_groups.BY_NUMBER), else its spot
    emit(b"\x0f\xb6\x57\x32")                 # movzx edx,byte [edi+32h]   kill number
    emit(b"\x80\xb9" + struct.pack("<I", base + D_BYNUM) + b"\x00")     # cmp byte [ecx+bynum],0
    jcc(0x75, "slot")                         # jne slot
    emit(b"\x8b\x57\x10")                     # mov edx,[edi+10h]     x
    emit(b"\x33\x57\x18")                     # xor edx,[edi+18h]     z
    emit(b"\x89\xd0")                         # mov eax,edx
    emit(b"\xc1\xe8\x0d")                     # shr eax,13
    emit(b"\x31\xc2")                         # xor edx,eax
    emit(b"\x89\xd0")                         # mov eax,edx
    emit(b"\xc1\xe8\x07")                     # shr eax,7
    emit(b"\x31\xc2")                         # xor edx,eax
    emit(b"\xc1\xea\x0a")                     # shr edx,10
    labels["slot"] = len(c)
    emit(b"\x83\xe2" + bytes([SLOTS - 1]))   # and edx,SLOTS-1
    emit(b"\x89\xc8")                         # mov eax,ecx
    emit(b"\xc1\xe0" + bytes([SLOTS.bit_length() - 1]))   # shl eax,log2(SLOTS)
    emit(b"\x01\xd0")                         # add eax,edx           room*SLOTS + slot
    emit(b"\x5a")                             # pop edx
    emit(b"\xc1\xe0\x06")                     # shl eax,6
    emit(b"\x01\xe8")                         # add eax,ebp          (room*4+slot)*64 + type
    emit(b"\x0f\xb6\x80" + struct.pack("<I", base + D_MAP))  # movzx eax,byte [eax+map]
    emit(b"\x39\xe8")                         # cmp eax,ebp
    jcc(0x74, "restore")                      # je restore (not swapped)
    # 2026-12-22 12:40 (TessarionAM: "The Crypt Crimson head was randomised ... No crimson heads were
    # ever in the randomiser"): a Crimson Head is a zombie with behaviour set 10 (crimson_trap.py).
    # Any entry with set 10 stays as it is.
    emit(b"\x80\x7f\x33" + bytes([CRIMSON_SET]))   # cmp byte [edi+33h],CRIMSON_SET
    jcc(0x74, "restore")                      # je restore (a Crimson Head)
    # The new enemy's model must be loaded, or the game shows "Failed open file" and exits (2026-12-22):
    # check_code looks it up the way the game does. Not there: the enemy stays what it was, and the
    # log says so (the wanted pick goes in the saved type's second byte, see the log below).
    emit(b"\xe8" + struct.pack("<i", (base + D_CHECK) - (base + at + len(c) + 5)))   # call check
    jcc(0x74, "blocked")                      # je blocked (not loaded)
    emit(b"\xc6\x47\x31\x00")                 # mov byte [edi+31h],0   variant 0
    # behaviour set 0 (2026-12-20 16:12: swapped enemies "look at me but don't move" until hit - they
    # kept the old type's set, e.g. a zombie's eating / lying pose, which the new type can't use)
    emit(b"\xc6\x47\x33\x00")                 # mov byte [edi+33h],0   set 0
    # flags 0 and no patrol areas (2026-12-20 21:38, research after the Dark Corridor crash): the game
    # copies the entry's mFlag (+0x34) into the new enemy at +0x1444 and walks its mAreas (+0x38) with
    # 0x5E2D10 (0x47F6C1..0x47F71C). In the rooms' enemy lists only zombies use flags (1024, 2048,
    # 16384, 0x80000000 ...) and only Cerberus use areas, so a zombie's flags on a Hunter is
    # zombie-only state in another class's object.
    emit(b"\xc7\x47\x34\x00\x00\x00\x00")     # mov dword [edi+34h],0  flags 0
    emit(b"\x66\xc7\x47\x38\x00\x00")         # mov word [edi+38h],0   no areas
    emit(b"\x80\xbd" + struct.pack("<I", base + D_FLY) + b"\x00")   # cmp byte [ebp+fly],0
    jcc(0x74, "setnew")                       # je setnew (not a flyer)
    emit(b"\x52\x56")                         # push edx / push esi
    # its own spot first (enemy_spots: x and z to within 1, as whole numbers)
    emit(b"\xbe" + struct.pack("<I", base + D_SPOTS))       # mov esi,spots
    labels["spot"] = len(c)
    emit(b"\x8b\x16")                         # mov edx,[esi]
    emit(b"\x83\xfa\xff")                     # cmp edx,-1
    jcc(0x74, "roomfloor")                    # je roomfloor (end of the list)
    emit(b"\x39\xca")                         # cmp edx,ecx
    jcc(0x75, "nextspot")                     # jne nextspot
    emit(b"\xf3\x0f\x2c\x57\x10")             # cvttss2si edx,[edi+10h]   x
    emit(b"\x2b\x56\x04")                     # sub edx,[esi+4]
    emit(b"\x42")                             # inc edx
    emit(b"\x83\xfa\x02")                     # cmp edx,2
    jcc(0x77, "nextspot")                     # ja nextspot
    emit(b"\xf3\x0f\x2c\x57\x18")             # cvttss2si edx,[edi+18h]   z
    emit(b"\x2b\x56\x08")                     # sub edx,[esi+8]
    emit(b"\x42")                             # inc edx
    emit(b"\x83\xfa\x02")                     # cmp edx,2
    jcc(0x77, "nextspot")                     # ja nextspot
    emit(b"\x8b\x56\x0c")                     # mov edx,[esi+0Ch]
    emit(b"\x89\x57\x14")                     # mov [edi+14h],edx     y = its floor
    jcc(0xEB, "nofloor")
    labels["nextspot"] = len(c)
    emit(b"\x83\xc6\x10")                     # add esi,16
    jcc(0xEB, "spot")
    labels["roomfloor"] = len(c)
    emit(b"\x8b\x14\x8d" + struct.pack("<I", base + D_FLOOR))  # mov edx,[ecx*4+floor]
    emit(b"\x83\xfa\xff")                     # cmp edx,-1
    jcc(0x74, "nofloor")                      # je nofloor
    emit(b"\x89\x57\x14")                     # mov [edi+14h],edx     y = floor
    labels["nofloor"] = len(c)
    emit(b"\x5e\x5a")                         # pop esi / pop edx
    labels["setnew"] = len(c)
    # 2026-12-22 (TessarionAM: Crimson Heads "should be randomised into the enemy pool like any other
    # enemy"): the pick CRIMSON is made as the game makes a Crimson Head - a zombie (type 20) with
    # behaviour set 10 (crimson_trap.py; model em10)
    emit(b"\x83\xf8" + bytes([CRIMSON]))      # cmp eax,CRIMSON
    jcc(0x75, "notcrimson")                   # jne notcrimson
    emit(b"\xc6\x47\x33" + bytes([CRIMSON_SET]))   # mov byte [edi+33h],CRIMSON_SET
    emit(b"\xb8" + struct.pack("<I", CRIMSON_TYPE))  # mov eax,20
    labels["notcrimson"] = len(c)
    emit(b"\x89\xc5")                         # mov ebp,eax
    jcc(0xEB, "restore")                      # jmp restore
    labels["blocked"] = len(c)
    emit(b"\x88\x44\x24\x01")                 # mov [esp+1],al       the pick that couldn't be made
    jcc(0xEB, "restore")                      # jmp restore
    labels["unknown"] = len(c)
    emit(b"\x31\xc9")                         # xor ecx,ecx
    labels["restore"] = len(c)
    # the log (2026-12-20 16:45): every enemy the game makes - site, room index, type read, type made
    emit(b"\x52")                             # push edx
    emit(b"\x8b\x15" + struct.pack("<I", base + D_LOGI))    # mov edx,[log index]
    emit(b"\x83\xe2\x3f")                     # and edx,3Fh
    emit(b"\x8d\x14\x95" + struct.pack("<I", base + D_LOG))  # lea edx,[edx*4+log]
    emit(b"\x88\x0a")                         # mov [edx],cl          room index
    emit(b"\x8b\x44\x24\x04")                 # mov eax,[esp+4]       type as read
    emit(b"\x88\x42\x01")                     # mov [edx+1],al
    emit(b"\xc1\xe8\x06")                     # shr eax,6             (blocked pick << 2; types are < 40h)
    emit(b"\x83\xe0\xfc")                     # and eax,-4
    emit(b"\x83\xc8" + bytes([site_no]))      # or eax,site
    emit(b"\x88\x42\x03")                     # mov [edx+3],al        site, and the pick that was blocked
    emit(b"\x89\xe8")                         # mov eax,ebp
    emit(b"\x88\x42\x02")                     # mov [edx+2],al        type made
    emit(b"\xff\x05" + struct.pack("<I", base + D_LOGI))    # inc dword [log index]
    emit(b"\x5a")                             # pop edx
    emit(b"\x83\xc4\x04")                     # add esp,4             (drop the saved type)
    emit(b"\x59\x58")                         # pop ecx / pop eax
    labels["done"] = len(c)
    if site_no == 3:
        emit(b"\x89\x2c\x24")                 # mov [esp],ebp   (the type, for edi)
        emit(b"\x5f\x5d")                     # pop edi / pop ebp
        emit(b"\x81\xff\xff\x00\x00\x00")     # cmp edi,0FFh
    else:
        emit(b"\x81\xfd\xff\x00\x00\x00")     # cmp ebp,0FFh
    emit(b"\xe9" + struct.pack("<i", back - (base + at + len(c) + 5)))   # jmp back
    for label, sites in fix.items():
        for s in sites:
            c[s:s + 4] = struct.pack("<i", labels[label] - (s + 4))
    assert len(c) <= 0x1E0, len(c)
    return bytes(c)


def crc_table() -> bytes:
    from .stalker import path_crc
    return b"".join(struct.pack("<I", path_crc(needed_model(t)) if needed_model(t) else 0) for t in range(64))


def check_code(base: int, conn_base: int) -> bytes:
    """Is the model of pick eax loaded? Returns ZF = 1 when it is NOT (every register kept). The same
    lookup as the game's getResource (0x7658F0; stalker.find_resource is the client's copy), done
    here with plain integer code because a call into the game could change the xmm registers."""
    from .stalker import RES_TABLE, RESOURCE_MANAGER, RMODEL_DTI
    fix = lambda a: a - IMAGE_BASE + conn_base
    c, jumps, labels = bytearray(), {}, {}

    def emit(b):
        c.extend(b)

    def jump(op, label):
        emit(b"\xe9\0\0\0\0" if op == 0xEB else bytes([0x0F, op + 0x10]) + b"\0\0\0\0")
        jumps.setdefault(label, []).append(len(c) - 4)
    emit(b"\x50\x51\x52\x53\x56\x57\x55")                  # push eax ecx edx ebx esi edi ebp
    emit(b"\x8b\x1c\x85" + struct.pack("<I", base + D_CRC))  # mov ebx,[eax*4+crc]     path key
    emit(b"\x85\xdb")                                     # test ebx,ebx
    jump(0x74, "yes")                                     # jz yes   (no model known: nothing to check)
    emit(b"\x8b\x35" + struct.pack("<I", fix(RESOURCE_MANAGER)))   # mov esi,[sResource]
    emit(b"\x85\xf6")                                     # test esi,esi
    jump(0x74, "no")
    emit(b"\x8b\x3d" + struct.pack("<I", fix(RMODEL_DTI) + 0x1C))  # mov edi,[rModel class id]
    emit(b"\x89\xda")                                     # mov edx,ebx             key, low half
    emit(b"\x31\xed")                                     # xor ebp,ebp             n = 0
    labels["round"] = len(c)
    emit(b"\x89\xd0")                                     # mov eax,edx
    emit(b"\x25\xff\x07\x00\x00")                         # and eax,7FFh
    emit(b"\xc1\xe0\x04")                                 # shl eax,4
    emit(b"\x01\xf0")                                     # add eax,esi
    for k in range(4):
        emit(b"\x8b\x88" + struct.pack("<I", RES_TABLE + k * 4))   # mov ecx,[eax+4038h+k*4]
        emit(b"\x85\xc9")                                 # test ecx,ecx
        jump(0x74, f"n{k}")
        emit(b"\x39\x59\x58")                             # cmp [ecx+58h],ebx
        jump(0x75, f"n{k}")
        emit(b"\x3b\x79\x5c")                             # cmp edi,[ecx+5Ch]
        jump(0x74, "found")
        labels[f"n{k}"] = len(c)
    emit(b"\xd1\xea")                                     # shr edx,1               key >> 1 (64 bits)
    emit(b"\x0f\xa3\xef")                                 # bt edi,ebp              next bit of the high half
    emit(b"\x0f\x92\xc1")                                 # setb cl
    emit(b"\x0f\xb6\xc9")                                 # movzx ecx,cl
    emit(b"\xc1\xe1\x1f")                                 # shl ecx,31
    emit(b"\x09\xca")                                     # or edx,ecx
    emit(b"\x45")                                         # inc ebp
    emit(b"\x83\xfd\x11")                                 # cmp ebp,17
    jump(0x75, "round")
    labels["no"] = len(c)
    emit(b"\x31\xc0")                                     # xor eax,eax             ZF = 1
    jump(0xEB, "out")
    labels["found"] = len(c)
    emit(b"\xf6\x41\x50\x50")                             # test byte [ecx+50h],50h
    jump(0x75, "no")                                      # being thrown away: the game wouldn't use it
    labels["yes"] = len(c)
    emit(b"\x83\xc8\x01")                                 # or eax,1                ZF = 0
    labels["out"] = len(c)
    emit(b"\x5d\x5f\x5e\x5b\x5a\x59\x58\xc3")            # pop ebp edi esi ebx edx ecx eax / ret
    for label, at in jumps.items():
        for x in at:
            c[x:x + 4] = struct.pack("<i", labels[label] - (x + 4))
    assert len(c) <= 0x100, len(c)
    return bytes(c)


def tables(p):
    """(floor table bytes, map table bytes) for the stub. p: plan_slots (or a plan: every slot alike)."""
    floors = [NO_FLOOR] * 160
    for room, y in FLOORS.items():
        i = room_index(room)
        if i is not None:
            floors[i] = struct.unpack("<I", struct.pack("<f", y))[0]
    m = bytearray(range(64)) * (160 * SLOTS)
    for room, swaps in p.items():
        i = room_index(room)
        if i is None:
            continue
        for old, new in swaps.items():
            row = new if isinstance(new, list) else [new] * SLOTS
            for slot, n in enumerate(row):
                m[(i * SLOTS + slot) * 64 + old] = n
    return struct.pack("<160I", *floors), bytes(m)


def by_number_table() -> bytes:
    from .enemy_groups import BY_NUMBER
    return bytes(int(((i // 32 + 1) << 8 | i % 32) in BY_NUMBER) for i in range(160))


def spots_table() -> bytes:
    from .enemy_spots import SPOTS
    out = b""
    for room, spots in sorted(SPOTS.items()):
        i = room_index(room)
        if i is None:
            continue
        for x, z, y in spots:
            out += struct.pack("<iiif", i, x, z, y)
    assert len(out) <= SPOTS_MAX * 16
    return out + struct.pack("<iiii", -1, 0, 0, 0)


def fly_table() -> bytes:
    return bytes(1 if t in FLYERS else 0 for t in range(64))


SOUND_PTR = 0x00D5971C                         # see stalker.py (sound set switching)
ENEMY_SE_SLOT, ENEMY_SE_ID = 0x5C6F8, 0x5C700
ENEMY_MANAGER = 0x00CF2DF4
ROOM_ENEMY = 0xC0C0
SOUND_SETTLE = 2.0


class EnemyRandomiser:
    """Installed once per game start. The room Jill is in while it installs keeps its own enemies
    until she leaves it (its models were loaded without the replacement's)."""

    def __init__(self, conn, seed: str, lists, mode: str = UNGROUPED):
        self.conn, self.seed, self.lists = conn, seed, lists
        self.mode = mode if mode in MODES else UNGROUPED
        self.plan = plan(seed, self.mode)
        self.slots: Optional[Dict[int, Dict[int, List[int]]]] = plan_slots(seed, self.mode)
        self._seed_plan = self.plan
        self.base = 0
        self.held_room: Optional[int] = None
        self.sound_pending: Optional[float] = None
        self.logged_room: Optional[int] = None

    def _all_slots(self):
        # .plan set by hand (tests, /commands): every enemy of a type becomes the same thing
        if self.slots is None or self.plan is not self._seed_plan:
            return slots_from(self.plan)
        return self.slots

    def _map_bytes(self, hold: Optional[int]) -> bytes:
        p = {r: s for r, s in self._all_slots().items() if r != hold}
        return tables(p)[1]

    def install(self, jill_room: Optional[int]) -> int:
        """Write the tables, the stub and the model lists; returns how many rooms change."""
        site = rebase(self.conn, SITE)
        cur = self.conn.read_bytes(site, len(SITE_BYTES))
        floors, _maps = tables({})
        repoint, old_base = False, None
        if cur == SITE_BYTES:
            base = self.conn.alloc_code(SIZE)
        elif cur[0] == 0xE9:
            base = (site + 5 + struct.unpack("<i", cur[1:5])[0]) - D_CODE
            magic = self.conn.read_bytes(base, len(MAGIC))
            if magic in OLD_MAGICS:          # an older build's (smaller) block: a new one, jumps moved
                old_base = base
                base, repoint = self.conn.alloc_code(SIZE), True
            elif magic != MAGIC:
                raise RuntimeError("Another mod has hooked the enemy spawn; the randomiser stays off.")
        else:
            raise RuntimeError(f"Unexpected game code at {SITE:#x}; the randomiser stays off.")
        self.held_room = jill_room if jill_room in self.plan else None
        # models first, then tables, then the stub, then the jump (the game never sees half of it)
        self.lists.set_room_extra(models_for(self._all_slots()))
        self.conn.write_bytes(base + D_FLOOR, floors)
        self.conn.write_bytes(base + D_FLY, fly_table())
        self.conn.write_bytes(base + D_SPOTS, spots_table())
        self.conn.write_bytes(base + D_CRC, crc_table())
        self.conn.write_bytes(base + D_CHECK, check_code(base, self.conn.module_base))
        self.conn.write_bytes(base + D_BYNUM, by_number_table())
        self.conn.write_bytes(base + D_MAP, self._map_bytes(self.held_room))
        self.conn.write_bytes(base + D_CODE, stub_code(base, self.conn.module_base))
        self.conn.write_bytes(base + D_CODE2, stub_code(base, self.conn.module_base, site_no=2))
        self.conn.write_bytes(base + D_CODE3, stub_code(base, self.conn.module_base, site_no=3))
        self.conn.write_bytes(base, MAGIC)
        for site_at, site_bytes, code_at in ((SITE2, SITE2_BYTES, D_CODE2), (SITE3, SITE3_BYTES, D_CODE3)):
            here = rebase(self.conn, site_at)
            got = self.conn.read_bytes(here, len(site_bytes))
            jump = b"\xe9" + struct.pack("<i", (base + code_at) - (here + 5)) + b"\x90" * 3
            if got == site_bytes:
                self.conn.write_code(here, jump)
            elif got[0] == 0xE9 and any(b is not None and b <= here + 5 + struct.unpack("<i", got[1:5])[0] < b + SIZE
                                        for b in (base, old_base)):
                self.conn.write_code(here, jump)      # ours (maybe an older build's stub spot)
            else:
                log.warning("Enemy randomiser: unexpected game code at %#x - some enemies stay as they are.",
                            site_at)
        if cur == SITE_BYTES or repoint:
            jump = b"\xe9" + struct.pack("<i", (base + D_CODE) - (site + 5)) + b"\x90" * 4
            self.conn.write_code(site, jump)
        self.base = base
        log.info("Enemy randomiser on: %d rooms have different enemies.", len(self.plan))
        return len(self.plan)

    def swaps(self, room: Optional[int]) -> Dict[int, int]:
        if room is None or room == self.held_room:
            return {}
        return self.plan.get(room, {})

    def room_type(self, room: Optional[int], t: int) -> int:
        return self.swaps(room).get(t, t)

    def read_log(self) -> None:
        """Log every enemy the game made since the last look (the stub's log, D_LOG): which spawn
        function, the room the stub used, the type it read and the type it made. Test build."""
        if not self.base:
            return
        try:
            n = struct.unpack("<I", self.conn.read_bytes(self.base + D_LOGI, 4))[0]
            seen = getattr(self, "log_seen", None)
            if seen is None or n < seen:
                seen = n
            if n - seen > 64:
                seen = n - 64
            raw = self.conn.read_bytes(self.base + D_LOG, 256)
            for i in range(seen, n):
                idx, t_in, t_out, site = raw[(i % 64) * 4:(i % 64) * 4 + 4]
                room = ((idx // 32 + 1) << 8) | (idx % 32)
                where = {1: "single spawn", 2: "pattern spawn", 3: "room spawn"}.get(site & 3, "spawn")
                if site >> 2:
                    log.warning("Enemy randomiser: %s kept type %d in room %#x - type %d's model isn't loaded.",
                                where, t_out, room, site >> 2)
                    continue
                log.info("Enemy randomiser: %s made type %d%s in room %#x.", where, t_out,
                         f" (was {t_in})" if t_in != t_out else " (unchanged)", room)
            self.log_seen = n
        except Exception:
            pass

    def tick(self, room: Optional[int], room_since: float, now: float, saver, stalker_here: bool):
        self.read_log()
        if self.held_room is not None and room != self.held_room:
            self.held_room = None                       # she left it: it changes next time
            self.conn.write_bytes(self.base + D_MAP, self._map_bytes(None))
        if room != self.logged_room:
            self.logged_room = room
            sw = self.swaps(room)
            if sw:
                log.debug("Enemy randomiser, room %#x: %s", room,
                          ", ".join(f"{a}->{b}" for a, b in sorted(sw.items())))
        self._sound(room, room_since, now, saver, stalker_here)

    SWITCH_SOUNDS = False   # see _sound

    def _sound(self, room, room_since, now, saver, stalker_here):
        """The room's one enemy sound set goes to its replacement's (the stalker does its own).

        OFF since 2026-12-18 20:24: the first time this ever ran in play (Forked Passage, Hunters ->
        Chimeras, right after the Tyrant stalker's set had been loaded next door) the game crashed
        3.6 s later. Until then it had never fired (the game had already loaded the replacement's set
        itself, because 0x4EA6D0 registers the spawned type). claude/v0.9.36-enemy-rando-crash-*."""
        from .stalker import se_bank
        if not self.SWITCH_SOUNDS or saver is None or stalker_here:
            return
        if self.sound_pending is not None:
            if saver.call_done() or now - self.sound_pending > 25.0:
                self.sound_pending = None
            return
        sw = self.swaps(room)
        if not sw or now < room_since + SOUND_SETTLE:
            return
        u32 = lambda a: struct.unpack("<I", self.conn.read_bytes(a, 4))[0]
        mgr = u32(rebase(self.conn, ENEMY_MANAGER))
        if not mgr:
            return
        own = u32(mgr + ROOM_ENEMY)
        want = sw.get(own, own)
        snd = u32(rebase(self.conn, SOUND_PTR))
        if not snd or se_bank(want) == 255 or se_bank(u32(snd + ENEMY_SE_ID)) == se_bank(want):
            return
        if not saver.call_ready():
            return
        self.conn.write_bytes(snd + ENEMY_SE_SLOT, struct.pack("<I", 0))
        saver.request_call("load_enemy_se", snd, (want,), in_control=True)
        self.sound_pending = now
        log.debug("Enemy randomiser: sounds switched to type %d.", want)
