"""
The part of the Archipelago client that talks to the GAME (no networking here,
so it can be tested offline with a fake memory).

Each tick():
  1. reads the pickup flags; any detected pickup that is "on" counts as checked
     (a pickup taken while the client was closed still counts - the game itself
     remembers it in the save);
  2. when a flag turns on WHILE we're watching, takes the vanilla item back out
     of the inventory (the Milestone 7 pickup guard), unless the player is
     re-taking an item they put back (e.g. the Wooden Emblem on the fireplace);
  3. delivers received items, one at a time, into the item box (Milestone 6).
     The Lock Pick goes into its hidden slot instead, like in the real game,
     and daggers / battery packs raise their counters (defensive items are
     counts, not inventory slots - found 2026-11-10).

Never lose / never duplicate:
  * The number of received items already delivered is saved in a small JSON
    file per seed + slot ("delivered"). Before each write we also save what we
    are about to do ("pending"). If the client stops between writing and
    saving, the next start sees the pending entry, looks at that box slot, and
    counts it as delivered only if our item is really there.
  * Reloading an OLDER save in the game loses items delivered after that save
    (the game puts the box back how it was). The save marker in box slot 256
    (see _check_save_marker) tells us how many that save has, and we re-send the
    rest automatically. Traps are never re-applied.
"""

import hashlib
import json
import logging
import math
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from .autoload import AutoLoader
from .room_jump import ARMED, JUMPED, RoomJumper
from .lab_lift import FOUNTAIN, LAB_ENTRANCE, LIFT_SHUT, TALK_STATE, TOMB, TOMB_LIFT, LiftWatch
from .heliport_lift import FUSE_IN, HELIPORT, HELIPORT_ELEVATOR, HeliportLiftWatch, at_bottom_lift
from .autosave import SAVE_ROOMS, AutosaveError, Autosaver
from .box_sort import sorted_box
from .door_skip import DoorSkipError, set_door_skip
from .wrong_door import CELL, UNLOCK_FLAGS, WrongDoor
from .shortcuts import SHORTCUTS, Shortcut
from .door_shuffle_client import DoorShuffler
from .window_mode import Borderless, VK_CODES, key_held, game_has_focus
from .gamepad import BUTTONS, COMBOS, button_down
from typing import Callable, Dict, List, Optional, Set, Tuple

from . import hd_versions as hv
from .hd_delivery import (EMPTY, SLOT, DeliveryError, InventoryFull, Journal, deliver_to_box,
                          deliver_to_inventory)
from .hd_pickups import GUARDED_SLOTS, parse_slots, plan_removal, player_put_back
from .pc_process import error_box_text, ProcessConnection, ProcessError
from .pickup_mapper import LearnedFile, PickupMapper, virtual_slots
from ..game_data import ammo_amount
from ..game_data import ALT_FLAGS
from ..game_data import (AMMO_IDS, DEFENCE_BUNDLE, DEFENCE_BUNDLE_CONTENTS, GUN_CAPACITY,
                         INFINITE_AMMO_SECONDS, CRIMSON_TRIGGER, DETECTED_PICKUPS, DIRECT_INVENTORY_ITEMS, EQUIPPED_SLOT_OFFSET, HIDDEN_SLOT_ITEMS,
                         SAVE_MARKER_SLOT, SEED_TAG_SLOT, START_ROOM_NUMBER, STACK_LIMITS,
                         VANILLA_BOX_RIBBON, VANILLA_BOX_SPRAY, VANILLA_START, ROOM_NUMBERS, ROOM_VISITED_VERIFIED,
                         delivery_quantity, room_visited_flag)

log = logging.getLogger("RE1HDClient")

ITEM_BOX, INVENTORY_THEN_BOX = 0, 1          # option received_item_destination
LOAD_BURST = 3                               # this many pickup flags turning on in one tick = a load
ZONE = (0x2C0, 0x33C)          # where all detected pickup flags live
VISITED = (0x33C, 0x352)       # the game's saved "room visited" flags (see game_data)
NO_TAKE_BACK = {130, 9001}     # maps and files (FILE_MARKER): the check counts, nothing is taken back
# Barry's Magnum (15) and the Assault Shotgun (13) are taken back at pickup like every other check
# (TessarionAM, 2026-12-16 19:58: the Jessica's Tomb gun is a ground pickup after the scene; the
# old "leave it alone" choice let him equip it before the slower extra-copy sweep took it).
# The Rocket Launcher (10) Brad drops is how you beat the Tyrant at the end - never take it back.
NO_TAKE_BACK |= {10}
# 0.9.35 (players' report, 2026-12-15: two Barry's Magnums): a safety net behind the normal take-back -
# any copy beyond the ones the multiworld sent is taken back quietly (_excess_weapon_tick), so you
# never hold more than you received.
EXCESS_TAKE_BACK = {15: "Barry's Magnum", 13: "Assault Shotgun",
                    # 2026-12-17 (TessarionAM: duplicate Lock Pick and Master Key): safety net for
                    # the story handovers below, the Lock Pick counted in its hidden slot too
                    43: "Lock Pick", 55: "Master Key"}
# Story handovers: the check's flag turns on when the scene starts and the item only arrives when it
# ends - later than WAIT_FOR_VANILLA, even skipped (his log, 2026-12-17: Barry's Lock Pick 09:57:48,
# Wesker's Master Key 11:50:52, both "no item seen"). Watch these for HANDOVER_WAIT seconds and take
# back the copy wherever it appears, whatever else moves in the inventory meanwhile.
SCENE_HANDOVERS = frozenset({"Main Hall - Lock Pick (Barry)", "Main Laboratory - Master Key"})
HANDOVER_WAIT = 90.0
# 2026-12-15 (TessarionAM, 11:18): no longer waits until Jill leaves Jessica's Tomb - that let the
# extra gun be used there. An extra copy is taken back as soon as it has been seen for EXCESS_WAIT
# seconds with the menu closed, in any room.
EXCESS_WAIT = 1.0              # s an extra copy must be seen before it's taken (the pickup settles)
WAIT_FOR_VANILLA = 5.0         # seconds to wait for the vanilla item after its flag


FOREIGN_SETTLE = 3.0      # seconds a save must keep looking like another seed's before the client says so


@dataclass
class Incoming:
    index: int                 # position in the server's received-items list
    game_id: Optional[int]
    label: str                 # e.g. "Golden Arrow from TessarionAM"
    starting: bool = False     # starting inventory (start_with_sword_key etc.): straight to Jill
    trap: Optional[str] = None # a name in EFFECT_ITEMS: an effect on Jill, not an item
    key: str = ""              # game_data.ammo_key: the item's identity (rolls its ammo amount)
    message: str = ""          # Stars Emblem: the "x of y" line shown once when it arrives


# Received "items" that are effects applied once (never re-applied after loading a save): the
# traps, and Infinite Ammo (a timed effect). The Defence Bundle is a real delivery, not here.
# Fun traps (2026-11-12): pranks done on the PC by the client (fun_effects.py, overlay.py, screen_warp.py).
FUN_TRAPS = frozenset({"Fake Crash Trap", "To Be Continued Trap", "Fake Item Trap",
                       "Fake Death Link Trap",
                       "Upside Down Trap", "1996 Trap", "Mirror Trap"})
# Scrapped (TessarionAM): Black and White, Fish Eye (2026-12-20), Motion Blur (2026-12-25). Nothing places them any more;
# one sent by an older seed is taken as received and does nothing.
from ..items import RETIRED_ITEMS, is_document, no_inventory_item
CRIMSON_TRAP = "Crimson Head Trap"             # 2026-12-20: one Crimson Head at every door (crimson_trap.py)
SWORD_KEY_ID = 45                              # the Sword Key (inside the Book of Curses)
TYRANT_KILL = (0x2AE, 1)                       # kill bit: +0x2AE bit 1 (data.BOSSES "Tyrant Defeated")
BOSS_RED = "#ff4a4a"                           # Boss Rush message: the boss's name
CRITICAL_FLASH = "Critical Damage Flash"       # client-side effect of the Critical Damage Trap (not an item)
from ..data import FILE_CHECKS as _FILE_CHECKS

FILE_BITS = 0x318                               # flags + this: 4 bytes, one bit per file taken (data.FILE_CHECKS)
FILE_BY_BIT = {1 << ((off - FILE_BITS) * 8 + bit): name for _room, name, off, bit in _FILE_CHECKS}
WRONG_DOOR = "Wrong Door Trap"                 # fun trap handled here (wrong_door.py), not by FUN_TRAPS
# Key items a Fake Item Trap may pretend to send (never one Jill already received).
FAKE_ITEM_CHOICES = ("Master Key", "Helmet Key", "Armor Key", "Shield Key", "Book of Curses",
                     "Power Key", "Control Room Key", "Square Crank", "Hexagonal Crank", "Battery",
                     "Magnum", "Gold Emblem", "Golden Arrow", "MO Disk 1", "Fuel Capsule")
# Shortcut rooms with a story scene still to play on arrival: the jump puts Jill where the scene
# starts, and the scene then hangs with no control (TessarionAM, 2026-12-16 19:38: +0x249 bit 3 = Barry's
# lift is down after the ride from the Generator Room; the scene of him going back up clears it - the
# 11-10 recording, 17:41:52 on / 17:45:37 off). (flag offset, bit) -> message.
SCENE_PENDING = {"Garbage Compactor Room": ((0x249, 3), "Not yet: Barry's scene in the Garbage Compactor "
                                            "Room hasn't played. Walk back in through the Winding Underground "
                                            "Passage door once to see it.")}
from ..data import ABILITY_FREE_ROOMS, ABILITY_LOCK_FLAG, ABILITY_LOCKS, CLIMB, FIRST_AID, GUN_LICENSE, SECOND_STRENGTH, STRENGTH
STARS_EMBLEM = "Stars Emblem"                  # counted by the client, no game item (2026-12-16)
# Trap pacing (TessarionAM, 2026-12-16): traps wait in BridgeState.trap_queue. A room trap plays only
# when Jill has walked into a new room since the last one (they end when she leaves a room) and that
# room has settled; every trap is at least TRAP_GAP seconds after the one before.
ROOM_TRAPS = frozenset({"Upside Down Trap", "1996 Trap", "Mirror Trap"})
TRAP_GAP = 10.0
ROOM_SETTLE = 1.5
EFFECT_ITEMS = frozenset({"Damage Trap", "Poison Trap", "Critical Damage Trap", "Ammo Leak Trap",
                          "Infinite Ammo (60s)", WRONG_DOOR, STARS_EMBLEM, CRIMSON_TRAP} | FUN_TRAPS)


@dataclass
class BridgeState:
    delivered: int = 0
    pending: Optional[dict] = None
    undeliverable: List[dict] = field(default_factory=list)
    start_swapped: bool = False        # random starting inventory already applied this seed
    applied_traps: List[int] = field(default_factory=list)   # trap item indices already applied
    box_unseen: List[str] = field(default_factory=list)      # put in the box since you last stood by one
    wrong_door: dict = field(default_factory=dict)           # Wrong Door Trap in progress (wrong_door.py)
    sword_uses_set: bool = False       # door lock randomiser: the Sword Key got the seed's number of uses
    shortcut: dict = field(default_factory=dict)             # Key Map shortcut in progress (shortcuts.py)
    door_shuffle: dict = field(default_factory=dict)         # door randomiser: changed table entries, used doors
    autosave_made: bool = False        # the client autosaved at least once in this seed (autoload needs it)
    autoload_choice: Optional[bool] = None   # /autoload on|off for this seed; None = the YAML option
    start_room_done: bool = False      # random_start_room: Jill has been moved to the start room
    trap_queue: List[dict] = field(default_factory=list)     # received traps waiting their turn (pacing)
    rooms_seen: List[int] = field(default_factory=list)      # shortcut rooms Jill has been seen in
    sm_gate_hold: bool = False         # the Stone & Metal Object was taken back off the gate: keep it filled
    horde: Optional[dict] = None       # Main Hall defence running: Jill's inventory + box as they were
    put_back: List[str] = field(default_factory=list)        # spots the player put their own item back on
    restored: List[str] = field(default_factory=list)        # wrong take-backs given back (journal keys)
    restore_topped: bool = False       # the first restore's 1-round guns filled up (once)
    horde_backups: List[dict] = field(default_factory=list)  # last Main Hall defence copies, never dropped
    recovered: List[str] = field(default_factory=list)       # one-time box recoveries already done
    map_seen: List[int] = field(default_factory=list)        # every room Jill has been in (any save)
    crimson_rooms: dict = field(default_factory=dict)        # room -> Crimson Heads still there [[x,y,z,yaw]]
    deaths: int = 0                    # how often Jill died in this seed (the tracker shows it)


PUT_BACK_WINDOW = 10.0       # seconds: a spot's flag and the inventory may change a few reads apart


def _count(slots, item_id: int) -> int:
    """How many inventory slots hold item_id (key items are one per slot)."""
    return sum(1 for iid, _q in slots if iid == item_id)


class StateFile:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> BridgeState:
        if not self.path.exists():
            return BridgeState()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return BridgeState(data.get("delivered", 0), data.get("pending"), data.get("undeliverable", []),
                           data.get("start_swapped", False), data.get("applied_traps", []),
                           data.get("box_unseen", []), data.get("wrong_door", {}),
                           data.get("sword_uses_set", False), data.get("shortcut", {}),
                           data.get("door_shuffle", {}), data.get("autosave_made", False),
                           data.get("autoload_choice"), data.get("start_room_done", False),
                           data.get("trap_queue", []), data.get("rooms_seen", []),
                           data.get("sm_gate_hold", False), data.get("horde"), data.get("put_back", []),
                           data.get("restored", []), data.get("restore_topped", False),
                           data.get("horde_backups", []), data.get("recovered", []),
                           data.get("map_seen", []), data.get("crimson_rooms", {}), int(data.get("deaths", 0)))

    def save(self, st: BridgeState):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"delivered": st.delivered, "pending": st.pending,
                                   "undeliverable": st.undeliverable, "start_swapped": st.start_swapped,
                                   "applied_traps": st.applied_traps, "box_unseen": st.box_unseen,
                                   "wrong_door": st.wrong_door, "sword_uses_set": st.sword_uses_set,
                                   "shortcut": st.shortcut, "door_shuffle": st.door_shuffle,
                                   "autosave_made": st.autosave_made, "autoload_choice": st.autoload_choice,
                                   "start_room_done": st.start_room_done, "trap_queue": st.trap_queue,
                                   "rooms_seen": st.rooms_seen, "sm_gate_hold": st.sm_gate_hold,
                                   "horde": st.horde, "put_back": st.put_back,
                                   "restored": st.restored, "restore_topped": st.restore_topped,
                                   "horde_backups": st.horde_backups, "recovered": st.recovered,
                                   "map_seen": st.map_seen, "crimson_rooms": st.crimson_rooms,
                                   "deaths": st.deaths},
                              indent=1), encoding="utf-8")
        tmp.replace(self.path)          # atomic: never a half-written state file


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


from ..data import BOX_ROOMS as _BOX_ROOMS
INSECTICIDE_ID, FLAMETHROWER_ID = 100, 107        # game item ids (items.py)
GARBAGE_COMPACTOR_ROOM = 0x316
BOX_ROOM_NUMBERS = {ROOM_NUMBERS[r] for r in _BOX_ROOMS if ROOM_NUMBERS.get(r)}
JILL_HELD_WEAPON = 0x15D0     # Jill's held weapon type (item id - 1), 0 = nothing (equip watch)
JILL_VARIANT = 0x1580         # which column of the weapon tables (0x4FB600; the menu passes it to 0x48D190)
# Jill's equipped defensive item (code dump 2026-12-15): 0 none, 1 dagger (count at inv +0x5088),
# 2 / 3 stun gun (battery count at inv +0x508C) - the defence routine 0x6A9E80 picks the count with
# "type == 1 ? +0x5088 : +0x508C". Set by the game's equip request 0x6AC0D0, cleared by 0x4FB2A0.
JILL_DEFENSE = 0x15DC
DEFENSE_STUCK_AFTER = 1.0     # s an equipped item must show a count of 0 before we put it away
UNARM_TIMEOUT = 20.0          # seconds for the whole menu-style unequip
# East Wing Stairway doorknob (TessarionAM, test 06, 2026-11-15). The door that breaks is East Wing
# Stairway (207) <-> Dark Corridor (10a): two trips through it from the stairway, and on the way back
# into the stairway the game says "The doorknob is broken. You can't pass through." The event
# recorder (13:01-13:03, the same pattern twice) shows the game counting the trips in +0x248 bit 3
# (1st) and bit 4 (2nd), and breaking it with +0x23A bit 0 on entering the stairway (unlock flag 14
# clears at the same moment; before the 1st trip it is off too). The door records never change -
# the old guard on the 'C' Corridor door (207 -> 204, flag 16) watched the wrong door.
# 0.9.26 cleared the bits right after the break, but the stairway had already loaded the door as
# broken (TessarionAM's re-test, 13:14). 0.9.27 un-counts the 2nd trip as soon as it's counted (Jill is
# then in the Dark Corridor), so the game never reaches the break; the state stays as after the 1st trip.
KNOB_BROKEN_BYTE, KNOB_BROKEN_BIT = 0x23A, 1 << 0
KNOB_USES_BYTE, KNOB_FIRST_USE, KNOB_SECOND_USE = 0x248, 1 << 3, 1 << 4
# Courtyard lifts follow Jill (TessarionAM, 2026-11-14: a lift left on the other floor nearly
# soft-locked a run). Mapping run 2026-11-10: +0x249 bit 1 turned on as the pool lift went DOWN
# (Water Pool -> Falls Area, 14:59:34 / 17:22:11) and off as it went UP (16:12:38, 16:33:50, 16:42:27);
# bit 2 turned on as the Battery lift went UP (Falls Area -> Main Garden, 17:22:33) and off as it
# went DOWN (17:28:52). On entering a room on one floor the client puts both lifts on that floor.
# The rooms next to the lift rooms count too, so the lift is already there when the room loads.
# Stone & Metal gate holder (TessarionAM, 2026-11-14, test 07). The gate in the Roofed Passage only
# blocks the way INTO the Garden Shed. +0x22D bit 3 opens it (and makes the game draw the object in
# it); +0x326 bit 1 is set with it when the player really puts the object in; taking the object
# back clears both (and sets +0x304 bit 0) - which shut the Courtyard off for good after the Altar,
# where the object is used up. Test 07: setting only bit 3 opens the gate; taking the drawn object
# then gives a Stone & Metal Object and shuts it again (no crash). Setting +0x304 bit 0 too CRASHES
# on pickup ("itemv\v.arc"), so the client never touches it.
# The holder: once the object has been received from the multiworld, or taken back off the gate,
# bit 3 is kept on. An object picked up from a gate the CLIENT opened (bit 3 on, +0x326 bit 1 off)
# is a free copy and is taken away again. One the player put in themselves is theirs to take.
SM_GATE_BYTE, SM_GATE_BIT = 0x22D, 1 << 3
# Aqua Ring Exit (TessarionAM, 2026-12-15): the one-sided door inside the Aqua Ring Entry (unlock
# flag 44) normally opens only when Jill leaves through Aqua Ring Storage. Draining the water sinks
# the boxes, so a Key Map shortcut out before that left the Walkway side cut off for good. The client
# sets the flag as soon as Jill is in the Control Room or Storage (the drain is in the Control Room).
# Ceiling trap (TessarionAM 2026-12-17 17:46: "we should turn the flag off when taking the shotgun").
# Taking the Living Room's Shotgun pickup (+0x2F5.7) arms the Marble Room's ceiling trap: walking in
# then starts the scene (+0x208.1 on), the exit is locked (+0x326.3 off), and when Barry's rescue is
# over +0x208.0 and +0x23A.6 come on. Seen the same way twice in the 11-10 recordings (17:52:43-48 and
# 20:00:34-39). If Jill leaves before the scene ends (17:21:43 -> 17:21:46 today) Barry never comes and
# she's locked in. So once the Shotgun spot is taken, the client marks the trap as already over (the
# three bits the game itself sets) - before Jill walks into the Marble Room.
# 2026-12-18 11:19 (TessarionAM: the scene still played at 11:18:13, after those bits were set at
# 11:18:10): those bits don't stop it. What does (11-10 recording, the 14:20 run with no scene): the
# Broken Shotgun put on the rack, +0x229.6 (14:20:31; taking the Shotgun clears +0x229.5 "Shotgun on
# the rack" every time). In the two runs where the scene played, +0x229.6 was never set. So the
# client also sets +0x229.6 (the vanilla way out of the trap), and keeps the Marble Room's exit
# unlock flag (+0x326.3, which the scene turns off) on while Jill is outside the Marble Room, so a
# save where the trap already ran can't stay locked in.
# Tyrant Stalker: guns whose loaded rounds (equipped slot +0x84) go down when Jill fires
# (GUN_CAPACITY's guns + the Rocket Launcher 10 and Assault Shotgun 13; knives have no rounds)
SHOT_GUNS = frozenset(GUN_CAPACITY) | {10, 13, 5, 14}       # 5 = Samurai Edge (2026-12-21), 14 = Bonus Rocket Launcher
# item id -> the weapon kind Jill holds (the game's own table, 0xC30520)
WEAPON_KIND = (0, 1, 1, 2, 12, 13, 4, 9, 11, 10, 6, 3, 5, 8, 7, 14)
BONUS_LAUNCHER, THROWN_AFTER = 14, 1.5
CEILING_SHOTGUN = (0x2F5, 7)
CEILING_DONE = ((0x229, 6), (0x208, 1), (0x208, 0), (0x23A, 6), (0x326, 3))
MARBLE_ROOM = 0x115
PLAY_TIME = 0xE474C          # game state ([0xCF2F28]) "mPlayTime" (property table 0x4ED3AA), 2026-12-17
AQUA_EXIT_FLAG = 44
AQUA_EXIT_ROOMS = frozenset({0x410, 0x411})       # Aqua Ring Storage, Control Room
# Lab Entrance -> Passage to Heliport (TessarionAM, 2026-12-18 17:42: Master Key held, door won't open).
# Its records are type 10 (Master Key, item 55) AND type 19, which 0x4ECE20 only passes once event
# 0xDA (flags +0x237 bit 2) is on - the self-destruct. In vanilla the Master Key is the manual way
# through (Evil Resource), and the logic gives it that job, so with the key on her the client turns on
# the door's unlock flag 45 - the same "open" state the game writes once the door has been used.
HELI_DOOR_ROOM = 0x500
HELI_DOOR_FLAG = 45
MASTER_KEY_ID = 55
SM_PLACED_BYTE, SM_PLACED_BIT = 0x326, 1 << 1
SM_TAKEN_BYTE, SM_TAKEN_BIT = 0x304, 1 << 0
SM_OBJECT_ID = 53
ROOFED_PASSAGE = 0x11A
SM_COPY_WAIT = 4.0                               # seconds to see the copy arrive in the inventory
# 2026-12-18 (a player's report, replicated by TessarionAM 12:14-12:15): after taking their own object
# back off the gate, the client drew a second one in it (+0x304.0 "taken back" -> kept open), and
# the copy taken from it stayed when anything else in the inventory moved at the same time ("the
# inventory changed unexpectedly - left it alone", 12:15:18). Each trip made another object. Now:
#  * a copy taken from a client-filled gate is always taken away: one Stone & Metal Object more
#    than before is removed, whatever else moved.
#  The gate is still filled again after the player takes their own object back: once +0x304.0
#  ("taken back") is on, the game never accepts the object in the slot again (TessarionAM 12:26,
#  replicating the player's "used it on the slot and the door never opened") - a 12:20 build that
#  skipped the refill while Jill held the object locked the Garden Shed.

# Second arrival spots seen in play for a door pair our door data has one spot for (the position
# check logged them): (from room, x, y, z). 0x20A from 0x208: 222 units off our spot three times
# (same distance each time; the coordinates were logged on 2026-11-15) - most likely the Fish Tank
# Room's other door from the same corridor.
SEEN_ARRIVALS = {0x20A: [(0x208, 265.4, 0.0, -143.5)],
                 # where the opening scenes put her (the same in 15 / 13 logs, 2026-12-22)
                 0x105: [(0x106, 693.8, 0.0, 17.3)], 0x106: [(0x105, -256.9, 200.0, 393.0)]}
SIGNAL_ROCKETS_ID = 106
PASSAGE_TO_HELIPORT = 0x501
# The electronic locks (type 19) of the Passage to Heliport and the Cell let Jill through without the Master Key once flag
# (0, 0xC0) is on (0x4ECED5; Jill is [state + 0x5110] = 1), set when she comes back from the Tyrant (0x4CD1A9). His log
# 2026-12-25: into the Cell at 17:00:43, the Master Key at 17:14:28, and the map had both doors red.
ELECTRIC_OPEN, ELECTRIC_DOORS = (0x214, 0), frozenset({45, 47})
BLUE_HERB_ID = 36
SHORTCUT_ROOMS = frozenset(room for room, _from in SHORTCUTS.values())
from ..data import EXTRA_CHECKS
MAP_ROOMS = {name: ROOM_NUMBERS.get(room) for category, room, name, _q in EXTRA_CHECKS if category == "map"}
# Shortcuts the game's "visited" flag can't unlock (TessarionAM, 2026-12-17: meeting Richard marks the
# Drug Room visited - it shows on the map - so its shortcut opened before Jill had been inside).
# These need Jill seen in the room by the client.
SEEN_ONLY_SHORTCUTS = frozenset({0x100})                    # the Heliport lift's room (lift warning)
LIFT_FLAGS_BYTE = 0x249
POOL_LIFT_DOWN, BATTERY_LIFT_UP = 1 << 1, 1 << 2
LIFT_UPPER_ROOMS = {0x11B, 0x300, 0x301}        # Garden Shed, Main Garden, Water Pool
LIFT_LOWER_ROOMS = {0x302, 0x304, 0x307}        # Falls Area, Zigzag Path, Mining Area
# 2026-11-15 (TessarionAM's seed): a lift is only moved once the game has made it usable - the pool
# lift after the Square Crank drained the pool, the Falls Area lift once the Battery is in it.
# Moving the pool lift down before that let Jill ride up from the Falls Area without the crank,
# which the logic doesn't allow (Water Pool <-> Falls Area needs the pool drained).
POOL_DRAINED_BYTE, POOL_DRAINED_BIT = 0x221, 1 << 4
BATTERY_IN_BYTE, BATTERY_IN_BIT = 0x22A, 1 << 6
# [[0xCF30D8]+0x40]+0x60A0: the status screen's mode (0x544DA0), 0 = closed. With the item pictures: 1, 2
# (picking something up), 4, 5 (item box). The rest: 7 reads a file, 9 looks at a map, 3 / 6 / 8 scripted.
# +0x60A4: its step (0x548DF0): 0-2 loading, 3 and 4 fading in, 6 open, from 7 on fading out and tidying up.
STATUS_SCREENS, STATUS_INVENTORY, STATUS_STEPS = 0x00CF30D8, (1, 2, 4, 5), range(3, 7)
MENU_FLAGS, MENU_SCREEN = 0x2C, 0x34   # inventory struct: bit 0x1000 / value 3 while the menu is open

# Jill's health states, from the game's own status code (0x0054E170, 2026-11-11): health below
# 25 % of max = Danger, below 50 % = Caution (orange), below 75 % = Caution (yellow), else Fine.
HEALTH_STATE_LIMITS = (0.75, 0.5, 0.25)


def below_next_state(hp: int, mx: int) -> int:
    """Highest health that is one health state lower than `hp` (1 if already in Danger)."""
    for frac in HEALTH_STATE_LIMITS:
        limit = -(-int(mx * frac * 1000) // 1000)          # ceil(mx * frac)
        if hp >= limit:
            return limit - 1
    return 1


def box_summary(names: List[str], limit: int = 6) -> str:
    """'Armor Key, Shotgun Shells (6) x2, ... and 3 more'"""
    counts: Dict[str, int] = {}
    for n in names:
        counts[n] = counts.get(n, 0) + 1
    parts = [n + (f" x{c}" if c > 1 else "") for n, c in counts.items()]
    more = len(parts) - limit
    return ", ".join(parts[:limit]) + (f" and {more} more" if more > 0 else "")


def room_entry_checks() -> Dict[int, str]:
    """game room number -> its "First Visit" location name."""
    from ..data import EXTRA_CHECKS
    return {ROOM_NUMBERS[room]: name for category, room, name, _ in EXTRA_CHECKS
            if category == "room" and ROOM_NUMBERS.get(room)}


def world_rooms_for_number(number: int) -> set:
    """Our world's room name(s) for a game room number (0x103 is both Tea Room and Northern Corridor)."""
    return {name for name, nb in ROOM_NUMBERS.items() if nb == number}


def pickups_by_room() -> Dict[int, List[Tuple[str, int, int]]]:
    """game room number -> [(location name, flag offset, bit)] of its detected pickups / maps / files
    (the Wrong Door Trap hides these while Jill is in a room she was sent to)."""
    from ..data import EXTRA_CHECKS, FILE_CHECKS, PICKUPS
    room_of = {name: room for room, name, _item, _req in PICKUPS}
    room_of.update({name: room for _cat, room, name, _req in EXTRA_CHECKS})
    room_of.update({name: room for room, name, _off, _bit in FILE_CHECKS})
    out: Dict[int, List[Tuple[str, int, int]]] = {}
    for name, (off, bit, _vanilla) in DETECTED_PICKUPS.items():
        number = ROOM_NUMBERS.get(room_of.get(name))
        if number:
            out.setdefault(number, []).append((name, off, bit))
    return out


def pickup_catalogue() -> dict:
    """Every pickup and extra check (maps...) with its in-game item id and known flag bit (for the mapper)."""
    from ..data import EXTRA_CATEGORY_GAME_ID, EXTRA_CHECKS, PICKUPS
    from ..items import item_table
    cat = {}
    for room, name, item, _req in PICKUPS:
        known = DETECTED_PICKUPS.get(name)
        cat[name] = {"room": room, "room_nb": ROOM_NUMBERS.get(room), "item": item,
                     "item_id": item_table[item].game_id, "known": [known[0], known[1]] if known else None}
    for category, room, name, _req in EXTRA_CHECKS:
        if category not in EXTRA_CATEGORY_GAME_ID:
            continue                     # room entries etc. aren't pickups - nothing to map
        known = DETECTED_PICKUPS.get(name)
        cat[name] = {"room": room, "room_nb": ROOM_NUMBERS.get(room), "item": category,
                     "item_id": EXTRA_CATEGORY_GAME_ID.get(category), "known": [known[0], known[1]] if known else None}
    return cat


def _pickup_room_of() -> Dict[str, int]:
    """location name -> game room number, for every detected pickup (cached)."""
    global _PICKUP_ROOM_CACHE
    if _PICKUP_ROOM_CACHE is None:
        _PICKUP_ROOM_CACHE = {name: number for number, lst in pickups_by_room().items() for name, _o, _b in lst}
    return _PICKUP_ROOM_CACHE


_PICKUP_ROOM_CACHE = None

# Rooms with a story scene around their pickups: already-collected items there are left as they are
# after loading a save (TessarionAM 2026-12-18 13:42: marking the Hexagonal Crank taken froze the
# game in the Enrico Room - its scene ends with Jill getting the crank). Enrico Room, Outside
# Balcony (Forest), Outside Patio, Attic and Library (Yawn / Richard), Spider Room, Cabin, Jessica's
# Tomb, Heliport, Plant 42 Room, Aqua Ring Water Tank, Main Laboratory (Tyrant).
SCENE_ROOMS = frozenset({0x30A, 0x203, 0x212, 0x210, 0x216, 0x30C, 0x314, 0x315, 0x303, 0x40C, 0x412,
                         0x513})
# Pickups in a scene room that are safe to mark as taken all the same (TessarionAM, 2026-12-21: "I
# know a cutscene plays in this room but these items are safe"): the Cabin's (Lisa's scene).
SCENE_SAFE_PICKUPS = frozenset({"Cabin - Map of the Courtyard", "Cabin - File", "Cabin - Square Crank"})


def _hide_skip() -> frozenset:
    from ..data import EVENT_SPOT_CHECK, STORY_PICKUPS
    return frozenset(SCENE_HANDOVERS) | frozenset(EVENT_SPOT_CHECK.values()) | STORY_PICKUPS


HIDE_SKIP = _hide_skip()


def sm_copy_removal(before, after):
    """Slot writes that take away ONE Stone & Metal Object more than `before` had, whatever else
    moved. [] = no extra one (yet); never None."""
    had = sum(q or 1 for i, q in before[:8] if i == SM_OBJECT_ID)
    has = sum(q or 1 for i, q in after[:8] if i == SM_OBJECT_ID)
    if has <= had:
        return []
    slots = [k for k, (i, _q) in enumerate(after[:8]) if i == SM_OBJECT_ID]
    new = [k for k in slots if tuple(before[k]) != tuple(after[k])] or slots
    k = new[0]
    qty = after[k][1]
    return [(k, (SM_OBJECT_ID, qty - 1) if qty > 1 else (0, 0))]


class GameBridge:
    def __init__(self, state_file: StateFile, journal: Journal,
                 connect: Optional[Callable[[], Tuple[object, int, int]]] = None,
                 learned_file: Optional[Path] = None):
        """connect() -> (connection, inventory pointer address, flags pointer address);
        the default connects to the real bhd.exe. Tests pass a fake."""
        self.state_file = state_file
        self.state = state_file.load()
        self.infinite_until, self.infinite_floor = 0.0, {}   # Infinite Ammo: end time, gun id -> rounds
        self.rng = __import__("random").Random()
        self.journal = journal
        self._connect = connect or connect_to_game
        self.conn = None
        self.inv_ptr = self.flags_ptr = 0
        self.file_holds: dict = {}               # file check -> (what it holds, is it ours) (quick_note)
        self._notes_said: set = set()
        self._note_ready, self._file_bits = 0.0, None
        self._note_ctl = None                    # client/note_box.py
        self.last_bits: Optional[Dict[str, bool]] = None
        self.last_inv = None
        self.last_start = None                   # (items delivered, inventory, counts) when the last tick's flags were read
        self.last_def: Optional[Dict[int, int]] = None
        self.pending_removals: List[Tuple[str, list, dict, float]] = []
        self.put_back = set(self.state.put_back)
        # (time, {item id: count in Jill's inventory}) for the last PUT_BACK_WINDOW seconds, and spots
        # whose flag went off with no item seen leaving yet: TessarionAM 2026-12-20 - the Armor Key
        # put on the 'Death' Passage spot (and a Bee Specimen put back in the Fish Tank Room) vanished
        # when taken again, because the flag and the inventory change came in different reads.
        self.inv_hist: List[Tuple[float, Dict[int, int]]] = []
        self.maybe_put_back: Dict[str, Tuple[float, int]] = {}
        self._restore_checked = False
        self.server_checked: set = set()         # location names the server has as checked (client)
        self.next_delivery_try = 0.0
        self.current_room: Optional[int] = None       # game room number, e.g. 0x106 = Main Hall
        self.room_checks = room_entry_checks()
        self.room_entries_on = False             # option first_room_entries (Wrong Door Trap's room list)
        self.wrong_door = WrongDoor(self.state.wrong_door, save=self._save_wrong_door)
        self.wrong_door_restart_checked = False  # put back what a previous client session left
        self.shortcut = Shortcut(self.state.shortcut, save=self._save_shortcut, scanner=self.wrong_door)
        self.shortcuts_on = False                # YAML key_map_shortcuts
        self.door_shuffler = DoorShuffler(None, self.state.door_shuffle, self._save_door_shuffle, self.wrong_door)
        self.door_shuffle_checked = False        # an earlier session's table changes put back
        self.shortcuts_unlocked: frozenset = frozenset()   # names whose room Jill has been in
        self._lift_room = None                           # last room the lifts were set for
        self._gate_last = None                           # (gate bit, placed bit) last tick
        self._last_gate_slots = None
        self._gate_copy = None                           # (inventory before, since) - a free copy to take away
        self._gate_logged = False
        self._locks_logged = None                        # room whose door locks were last logged
        self.session_token = self.rng.getrandbits(48)
        self.pickups_by_room = pickups_by_room()
        # door lock randomiser (slot_data "door_locks" / "key_uses", set by the client)
        self.lock_sides: Dict[str, Tuple[int, int]] = {}   # "from->to" (hex room numbers) -> (key type, flag)
        self.key_qty: Dict[int, int] = {}                   # game item id -> uses (= doors it opens)
        self.sword_uses: Optional[int] = None
        self.locks_written = 0
        self.unlocked_flags: frozenset = frozenset()   # door unlock flags set in the game (Key Map)
        self.timer_rockets = RocketGoalWatcher()       # the Signal Rockets were fired (client/lab_timer.py)
        self.jill_pos = None                           # (x, y, z) in the room's coordinates (Key Map)
        self.destination = ITEM_BOX              # set from slot_data by the client
        self.random_start = False                # option random_starting_inventory
        self.boss_rush = False                   # option boss_rush (2026-11-14)
        self.bosses_dead: Dict[str, bool] = {}   # boss event name -> kill bit on (last read)
        self.trap_damage_percent = 25            # options damage_trap_amount / _can_kill
        self.trap_can_kill = False
        self.death_link_kill = False             # option death_link_effect (False = lose a state)
        self.deaths_to_apply = 0                 # Death Links received, not yet applied
        self.jill_died = False                   # set when Jill's health reaches 0 (client sends)
        self.last_hp: Optional[int] = None
        self.ignore_death_until = 0.0
        self.notices: list = []                  # overlay messages: text, or (text, kind)
        self.timed_notices: list = []            # (due time, text, kind) - shown when due
        self.fun_done: list = []                 # (due time, trap name): prank over, announce it now
        self.fun_requests: list = []             # (fun trap name, sender) for the client to do
        self.last_received: list = []            # the received list from the last tick
        self.start_box: List[Tuple[int, int]] = []   # slot_data: [spray replacement, ribbon replacement]
        self.autosave_slot: Optional[int] = None  # option autosave: slot index 0-7, None = off
        self.autosaver = None
        self.autosaver_pid = None
        self.autosaver_factory = Autosaver       # tests replace this
        self.autoload = False                    # option autoload_after_death (needs autosave)
        self.start_room = 0                      # random_start_room: stage*0x100+room, 0 = Main Hall
        self.start_room_name = ""
        self.jumper_factory = RoomJumper         # tests replace this
        self.jumper = None
        self.jumper_pid = None
        self.lab_lift = LiftWatch()
        self.lab_lift_jump = False
        self.heli_lift = HeliportLiftWatch()
        self.heli_up = HeliportLiftWatch(PASSAGE_TO_HELIPORT, at_bottom_lift)
        self.heli_lift_jump = False
        self.start_jump_armed_at: Optional[float] = None
        self.shortcut_jump: Optional[tuple] = None   # (name, room, armed at): an instant shortcut
        self.gate_open = False                   # random start beyond the S&M gate (slot data gate_open)
        self.gun_license = False                   # slot data (options of 2026-12-22)
        self.souls: tuple = ()                      # slot data: the bosses that need their soul
        self.missing_souls: frozenset = frozenset()         # of those, not received yet
        self.abilities: tuple = ()                  # slot data: the abilities this seed uses
        self.manual_reload = False                  # slot data: guns aren't loaded in the inventory
        self.extras: tuple = ()                     # slot data: data.EXTRAS this seed uses (nothing needs them)
        self.missing_abilities: frozenset = frozenset()     # of those, not received yet
        self._ability_told: set = set()
        self.lab_codes: dict = {}
        self.hints: dict = {}                    # hint_files (slot data): {"files": {file: hint}, "enrico": hint, ...}
        self._hints_told: Set[tuple] = set()
        self._hint_open: tuple = ("", [])        # what is being read, and its hints the server doesn't know yet
        self.hints_read: List[tuple] = []        # (player, location id) read just now, for the server's hint list
        self.guns: dict = {}                     # random_gun_stats: {item: {"damage": 130, "clip": 11, ..., "bonus": name}}
        self.clock_picture: tuple = ()           # the same: the Researcher's Will, for the picture by the clock
        self.dog_sign: tuple = ()                # (whose game, where): the Keeper's Diary, for the signpost
        self.puzzles: dict = {}                  # {"knights": [order], "clock": [long, short], "gallery": .., "books": ..}; {} = the game's own
        self.dog_statues: dict = {}              # {"blue": "South", "red": "East"}; {} = the game's own
        self.documents: set = set()              # slot data documents: this seed's map / file items
        self.crimson_trigger = False             # slot data crimson_trigger (0.9.36): see _crimson_tick
        self.tyrant_stalker = False              # slot data tyrant_stalker (0.9.36): see _stalker_auto_tick
        self.stalker_off_by_hand = False         # /stalker off: don't switch it back on by itself
        self.enemy_seed = ""                     # slot data enemy_seed (0.9.36): see _enemy_rando_tick
        self._sm_expected = None                 # Stone & Metal Objects Jill brought into the Roofed Passage
        self.horde_enabled = False               # slot data main_hall_defence / /horde on (client/horde.py)
        self.horde = None
        self.horde_locks: Dict[str, tuple] = {}  # Main Hall defence: door sides it locks
        self.enemy_rando = None
        self._enemy_rando_failed = None
        self._last_shot_slot = None              # (equipped id, loaded rounds) for gunshot detection
        self.autoloader: Optional[AutoLoader] = None
        self.autoloader_pid = None
        self.as_room: Optional[int] = None       # room Jill is in, for "just walked into a save room"
        self.as_since = 0.0
        self.as_armed = False                    # walked in through a door (not a load) -> may save
        self.last_load_time = 0.0                # last time a save load / death was seen
        self.next_drop_try = 0.0                 # held-weapon fix rate limit
        self.unarmed_once = False                # random start: empty hands confirmed this run
        self.swapped_this_run = False            # the random start swap happened in THIS client run
        self._in_tick, self._jill_cache = False, None   # Jill's object: looked up once per tick
        self.visited_block: Optional[bytes] = None       # the game's "room visited" flags, last tick
        self._room_flags, self._room_flags_for = [], None
        self.seed_checks: frozenset = frozenset()   # the names of this seed's checks (client)
        self.extra_checked: set = set()          # checks the client sends itself (data.LOST_CHECKS)
        self.unarm: Optional[dict] = None        # the menu's unequip in progress (_unarm_step)
        self.room_since = 0.0
        self.fresh_handled = False               # this new game has already been reset
        self.ammo_mode = 0                       # option ammo_amounts (0 vanilla; seeds before 0.9.35)
        self.ammo_custom: dict = {}              # ammo_amounts custom: {game id: [lowest, highest]}
        self.defense_zero_since = None           # _defense_tick: equipped defensive item with count 0
        self.excess_seen: Dict[int, float] = {}   # _excess_weapon_tick: when an extra copy was first seen
        self.defense_refused: Optional[int] = None   # equipped by us, not seen on her yet
        self.last_defense_kind = 0               # _defense_tick: what was equipped last (1 dagger, 2/3 stun gun)
        self.defense_retry_at = 0.0
        self.as_deadline: Optional[float] = None # a save is running until this time
        self.door_skip = False                   # option door_skip / command /doorskip
        self.borderless = False                  # option borderless_fullscreen / command /borderless
        self.alone = False                       # the only player of this multiworld
        self.box_anywhere = 0                    # option item_box_anywhere: 0 off, 1 save rooms, 2 anywhere
        self.box_hotkey = "F7"                   # key that opens the item box anywhere (/itembox key)
        self.box_button: Optional[str] = None    # option item_box_button (controller)
        self.box_key_was_down = False
        self.window = Borderless()
        self.next_window_check = 0.0
        self.door_skip_pid = None                # game process door skip was last set for
        self.door_skip_retry = 0.0
        self.last_game_error: Optional[str] = None
        self.box_room_seen: Optional[int] = None
        self.box_sort_due: Optional[float] = None   # when to (re)try the automatic sort
        self.box_open_deadline: Optional[float] = None   # item box anywhere request in flight
        self.box_opened = False                          # ... and the game took it
        self.game_map_on, self.key_map_state, self._game_map_seen = True, None, None   # client/game_map.py; the state: see RE1HDClient
        self.box_sound_room: Optional[int] = None        # the room the client opened the box in
        self.box_sound_until: Optional[float] = None     # when the room gets its own sounds back
        self.seed_tag = 0                        # this seed's tag (client sets it); 0 = don't check
        self.adopt_save = False                  # /adopt: tag the loaded save as this seed's
        self.foreign_save = False
        self.foreign_notice_at = 0.0
        self.foreign_since = 0.0                 # when the loaded save first looked like another seed's
        self.save_known_ours = False             # the loaded save passed the seed check
        self.box_ui_was_open = False
        self.box_debug = False                   # research log (see _box_debug); /boxdebug on
        self.box_debug_last = None
        self.box_debug_lines = 0                 # cap, so a busy value can't flood the log
        self.box_debug_triggers_due: Optional[float] = None
        self.box_auto_sort = False               # option item_box_auto_sort / command /sortbox
        self.door_skip_warned = False
        self.flag_confirmed: set = set()
        self.marker_warned = False
        self.cur_inv = 0
        self.force_marker = False      # unverified rooms whose predicted flag was seen ON
        # Learns new pickup flags while you play (read-only). See pickup_mapper.py.
        self.mapper = PickupMapper(pickup_catalogue(), LearnedFile(learned_file), log=log.info) \
            if learned_file else None

    # ---------------------------------------------------------------- game link
    def set_door_shuffle(self, layout: dict):
        """Door randomiser: the seed's layout (slot data "door_shuffle"; {} = off)."""
        self.door_shuffler = DoorShuffler(layout or {}, self.state.door_shuffle,
                                          self._save_door_shuffle, self.wrong_door)
        if layout:
            log.info("Door randomiser on (%s, experimental - keep a spare save): %d door sides "
                     "lead somewhere new.", layout.get("mode", "?"), len(layout.get("targets", {})))

    def _save_door_shuffle(self):
        self.state.door_shuffle = self.door_shuffler.s
        self.state_file.save(self.state)

    def _door_shuffle_tick(self, flags: int, number: Optional[int]):
        ds = self.door_shuffler
        if not self.save_known_ours or not self._jill_present():
            return
        pid = getattr(self.conn, "pid", None)
        if not self.door_shuffle_checked:
            self.door_shuffle_checked = True
            if ds.s.get("session") != self.session_token:
                ds.cleanup_after_restart(self.conn, flags, pid, number)
                ds.s["session"] = self.session_token
        self._tomb_lift(ds, flags, pid)
        if not ds.on:
            return
        self.wrong_door.warm_up(self.conn, pid)
        busy = self.wrong_door.active or bool(self.shortcut.s) or self.shortcut_jump is not None
        ds.update(self.conn, flags, number, pid, busy=busy)

    def _tomb_lift(self, ds, flags: int, pid):
        """Jessica's Tomb's lift: to the Lab Entrance while the game keeps the way up from there shut (lab_lift.py)."""
        shut = bool(self.conn.read_bytes(flags + LIFT_SHUT[0], 1)[0] >> LIFT_SHUT[1] & 1)
        has = all(ds.targets.get(k) == v for k, v in TOMB_LIFT.items())
        if shut == has:
            return
        if shut:
            ds.targets.update(TOMB_LIFT)
        else:                                               # an earlier save
            for k in TOMB_LIFT:
                ds.targets.pop(k, None)
            if ds.recs:
                ds.release(self.conn, pid)
        ds.__dict__.pop("_from", None)
        log.info("Jessica's Tomb: the lift leads to the %s.", "Lab Entrance" if shut else "Fountain")

    def _door_list_check(self, number: Optional[int]):
        """Door randomiser / Wrong Door Trap / shortcut: make sure the door data the client found is
        still the game's (after loading a save it may not be - wrong_door.watch_list)."""
        wd, ds, sc = self.wrong_door, self.door_shuffler, self.shortcut
        if not (ds.on or wd.s or sc.s) or not self.save_known_ours or not self._jill_present():
            return
        allowed = set(ds.targets_from(number)) if ds.on and number is not None else set()
        allowed |= {room for room, _from in SHORTCUTS.values()} | {CELL}
        if wd.s.get("home"):
            allowed.add(wd.s["home"])
        wd.watch_list(self.conn, getattr(self.conn, "pid", None), number, allowed)

    def _save_shortcut(self):
        self.state.shortcut = self.shortcut.s
        self.state_file.save(self.state)

    def request_shortcut(self, name: str) -> str:
        """Key Map button: arm (or, pressed again, cancel) a shortcut. Returns the message to show."""
        if not self.shortcuts_on:
            return "Shortcuts are off in your YAML (key_map_shortcuts: true)."
        if name not in SHORTCUTS:
            return f"No shortcut called {name}."
        if self.conn is None or not self._jill_present() or self.current_room is None:
            return "Jill isn't in the game right now."
        if not self.save_known_ours:
            return "Load this seed's save first."
        if name not in self.shortcuts_unlocked:
            return f"Visit the {name} first to unlock that shortcut."
        if self.wrong_door.active:
            return "Not during a Wrong Door Trap."
        pid = getattr(self.conn, "pid", None)
        if self.shortcut_jump is not None:
            jumping = self.shortcut_jump[0]
            self._cancel_shortcut_jump()
            if jumping == name:
                return f"Shortcut to the {name} cancelled."
        if self.start_jump_armed_at is not None:
            return "Wait until Jill is in her start room."
        if self.current_room == SHORTCUTS[name][0]:
            return f"Jill is already in the {name}."
        if name in SCENE_PENDING and self._flag_on(*SCENE_PENDING[name][0]):
            return SCENE_PENDING[name][1]
        # 2026-11-15 (TessarionAM): instant, like the random start room - the room jump (fade to
        # black, then the room). The old "next door you go through" way is the fallback.
        if not self.shortcut.s:
            message = self._jump_shortcut(name)
            if message:
                return message
        if self.shortcut.target_name == name:
            self.shortcut.cancel(self.conn, pid)
            return f"Shortcut to the {name} cancelled."
        if self.shortcut.s:
            self.shortcut.cancel(self.conn, pid)
        if self.current_room == SHORTCUTS[name][0]:
            return f"Jill is already in the {name}."
        if not self.shortcut.start(name, self.current_room):
            return f"The shortcut to the {name} can't be used from here."
        self.shortcut.s["session"] = self.session_token
        self._save_shortcut()
        return f"Shortcut: the next door Jill goes through takes her to the {name}. (Press it again to cancel.)"

    def _get_jumper(self):
        """The room jump stub (client/room_jump.py), installed once per game process."""
        pid = getattr(self.conn, "pid", None)
        if self.jumper is None or self.jumper_pid != pid:
            jumper = self.jumper_factory(self.conn, log)
            jumper.install()
            self.jumper, self.jumper_pid = jumper, pid
        return self.jumper

    def _jump_shortcut(self, name: str) -> Optional[str]:
        """Arm the room jump to a shortcut room. None = it couldn't (use the door way instead)."""
        room, came_from = SHORTCUTS[name]
        try:
            if not self._get_jumper().arm(room, came_from):
                return None
        except ProcessError as exc:
            log.warning("Shortcut: the room jump couldn't be set up (%s) - using the next door instead.", exc)
            return None
        self.shortcut_jump = (name, room, time.time())
        log.info("Shortcut: jumping Jill to the %s (%#x).", name, room)
        return f"Shortcut: taking Jill to the {name}. (Press it again to cancel.)"

    def _cancel_shortcut_jump(self):
        if self.shortcut_jump is not None and self.jumper is not None:
            try:
                if self.jumper.flag() != JUMPED:
                    self.jumper.cancel()
            except Exception:
                pass
        self.shortcut_jump = None

    def _shortcut_jump_tick(self, number: Optional[int]):
        if self.shortcut_jump is None:
            return
        name, room, since = self.shortcut_jump
        if self.jumper is None or self.jumper_pid != getattr(self.conn, "pid", None):
            self.shortcut_jump = None                # the game restarted
            return
        if self.jumper.flag() == JUMPED and number == room:
            self.jumper.cancel()
            self.shortcut_jump = None
            log.info("Shortcut: Jill is in the %s.", name)
        elif self.jumper.flag() != JUMPED and time.time() - since > 30:
            self._cancel_shortcut_jump()
            log.info("Shortcut to the %s: Jill wasn't free to move for 30 s - cancelled.", name)
            self.notices.append(f"Shortcut to the {name} cancelled: Jill wasn't free to move.")

    def _shortcut_seen(self, number: Optional[int]):
        """A save room Jill has really been in. Not at the title screen or in another game's save: on
        2026-12-23 10:26:06 the Lab showed there before the seed's save was loaded, and its shortcut opened."""
        if (number in SHORTCUT_ROOMS and number not in self.state.rooms_seen and self.save_known_ours
                and self._jill_present() and not self.wrong_door.active):
            self.state.rooms_seen.append(number)
            self.state_file.save(self.state)

    ATTIC, STORY = 0x210, 0x1FC               # story flags (type 0): number n = bit n % 8 of flags + STORY + n // 8

    def _attic_shotgun_tick(self, flags: int, number: Optional[int]):
        """The Attic's Assault Shotgun is there whether Richard was saved or not (TessarionAM 2026-12-23).
        The Attic places it when story flag 7 is on (0x4B4129); only the end of Richard's scene turns that on, and
        nothing else asks for it but the map's "room cleared" colour (0x484A14). The game starts his scene there
        when flag 99 is on and 1 is off (0x4B409F; it first turns on 6 itself, 0x621972), whatever else happened:
        then the flag stays off and his own scene brings the gun. In every other case he isn't coming."""
        if number is None or number == self.ATTIC or not self._jill_present():
            return
        block = self.conn.read_bytes(flags + self.STORY, 13)
        coming = bool(block[12] >> 3 & 1) and not block[0] >> 1 & 1
        there = bool(block[0] >> 7 & 1)
        if there == coming:
            self.conn.write_bytes(flags + self.STORY, bytes([block[0] & 0x7F | (0 if coming else 0x80)]))
            log.info("Attic: the Assault Shotgun %s.", "comes with Richard" if coming else "is there")

    def _always_there_tick(self):
        from .always_there import AlwaysThere
        self._hook("Always there", AlwaysThere, True)
        from .altar_pickups import AltarPickups
        self._hook("Altar pickups", AltarPickups, True)
        from .fresh_spawn import FreshSpawn
        self._hook("Enemies the client makes", FreshSpawn, True)
        from .yawn_view import YawnView
        self._hook("Yawn in other rooms", YawnView, True)
        from .barry_shells import BarryShells
        from .stalker import shared_lists
        shells = self._hook("Barry's Acid Shells", BarryShells, self.BARRY in self.seed_checks)
        if shells is not None:
            try:
                shells.set_on(self.BARRY in self.seed_checks and self.BARRY not in self.extra_checked, self.current_room,
                              shared_lists(self.conn))
            except Exception:
                log.debug("Barry's Acid Shells failed", exc_info=True)

    def turn_controls(self, mode: int):
        """The directions go with the Mirror and Upside Down Traps' picture (client/turned_controls.py)."""
        from .turned_controls import TurnedControls
        if self.conn is None or not (mode or getattr(self, "_turned", 0)):
            return
        controls = self._hook("Turned controls", TurnedControls, True)
        try:
            if controls is not None:
                controls.hold(mode)
                self._turned = mode
        except Exception:
            log.debug("Turned controls failed", exc_info=True)

    def file_titles(self) -> Dict[str, str]:
        """The files that are hints in this seed -> what they are called."""
        from ..data import hint_names
        from ..hints import titles
        return {**titles(self.hints.get("files") or {}), **hint_names(self.lab_codes, self.dog_statues, self.puzzles)}

    def _hints_tick(self, inv: int, received: List[Incoming], room):
        """hint_files: the texts, and a hint on the server for what Jill reads (client/file_hints.py)."""
        from ..hints import TOGETHER
        from .file_hints import ROOMS, FileHints
        hook = self._hook("Hint files", FileHints, bool(self.hints))
        if hook is None or not self.hints:
            return
        files, menu = self.hints.get("files") or {}, self._menu_open(inv)
        try:
            owned = self._names(received) & set(files)
            if menu:
                hook.write_files(files, owned)
            elif self.hints.get(ROOMS.get(room)):
                hook.write_person(ROOMS[room], self.hints[ROOMS[room]])
            what = hook.reading(room, menu)
            if what in ("sign", "picture") or what in ROOMS.values():
                read = [self.hints.get(what)]
            else:
                read = [files[f] for f in owned if TOGETHER.get(f, f) == what]
            # the server is told once the page is put away: a file opens on its title, the hint is on the next page
            # (TessarionAM 2026-12-24 23:55: "Hints are auto showing in the client before I actually get the hint")
            if what != self._hint_open[0]:
                for hint in self._hint_open[1]:
                    self._hints_told.add(tuple(hint[3:5]))
                    self.hints_read.append(tuple(hint[3:5]))
                    log.info("Hint read: %s (%s).", hint[0], self._hint_open[0])
                self._hint_open = (what, [])
            for hint in read:
                if hint and tuple(hint[3:5]) not in self._hints_told and hint not in self._hint_open[1]:
                    self._hint_open[1].append(hint)
        except Exception:
            log.debug("Hint files failed", exc_info=True)

    def picture(self):
        """The game's own picture, for the traps that turn it (client/game_picture.py). None: it can't be done here."""
        from .game_picture import GamePicture
        return None if self.conn is None else self._hook("Picture traps", GamePicture, True)

    def _titles_tick(self, ours: bool = True):
        """Files that are hints in this seed say so in the Files screen (client/hint_titles.py)."""
        from .hint_titles import HintTitles
        names = self.file_titles() if ours else {}
        titles = self._hook("Hint titles", HintTitles, bool(names))
        try:
            if titles is not None:
                titles.set_titles(names)
        except Exception:
            log.debug("Hint titles failed", exc_info=True)
        from .file_names import FileNames
        index = self._hook("File names", FileNames, bool(names))
        try:
            if index is not None:
                index.set_names(names)
        except Exception:
            log.debug("File names failed", exc_info=True)

    def _ammo_shown_tick(self):
        """The Samurai Edge shows its rounds, not the endless sign (client/ammo_shown.py)."""
        from .ammo_shown import AmmoShown
        gun = self._hook("Samurai Edge ammo", AmmoShown, True)
        if gun is None:
            return
        try:
            gun.tick(self.game_units(), self.still_there)
        except Exception:
            log.debug("Samurai Edge rounds failed", exc_info=True)

    def _guns_tick(self, ours: bool = True):
        """random_gun_stats (client/gun_stats.py), after _ammo_shown_tick, which sets up the Samurai Edge."""
        from .gun_stats import GunStats
        hook = self._hook("Gun stats", GunStats, True)
        if hook is None or getattr(self, "_guns_failed", None) is self.conn:
            return
        try:
            hook.set_stats(self.guns if ours else {})
            if hook.base:
                hook.tick(self.game_units(), self.still_there)
        except Exception as exc:
            self._guns_failed = self.conn
            log.log(logging.WARNING if self.guns else logging.DEBUG, "Gun stats couldn't be set: %s", exc)

    def _empty_launcher_tick(self, inv: int):
        """TessarionAM 2026-12-24 18:07: "If we can not find a fix we could have her "discard" the item." An empty Bonus
        Rocket Launcher can't be loaded again, so it leaves the inventory; _unequip_missing then puts it out of her
        hands. Not in a menu, and only after it has been empty for a moment (the last rocket is on its way)."""
        slot = next((i for i, (sid, qty) in enumerate(self._slots(inv)[:8]) if sid == BONUS_LAUNCHER and qty <= 0), None)
        if slot is None or not self._jill_present() or self._menu_open(inv):
            self._empty_since = None
            return
        now = time.time()
        if getattr(self, "_empty_since", None) is None:
            self._empty_since = now
        elif now - self._empty_since >= THROWN_AFTER:
            self._empty_since = None
            self.conn.write_bytes(inv + hv.INVENTORY_SLOTS_OFFSET + slot * SLOT.size, SLOT.pack(*EMPTY))
            self.notices.append("The Bonus Rocket Launcher is empty. Jill throws it away.")
            log.info("Bonus Rocket Launcher: empty, out of the inventory.")

    FLYING = ("uEm01",)                       # the crow
    OWN_HEIGHTS = {"uEm07": (0x505, 0x507, 0x50F, 0x510, 0x511), "uEm20": (0x21A, 0x30C, 0x404)}

    def _on_the_floor_tick(self, rando):
        """Large Gallery, 2026-12-23: two crows had become Crimson Heads, and they were up in the rafters. The room's
        own code puts its six crows there after they are made. A Crimson Head lies still and never comes down. So
        whatever can't fly and is far above the floor under its spot is set down as it is first seen. 2026-12-24:
        also Chimeras and spiders outside the rooms where the game has them on the ceiling."""
        room, now = self.current_room, time.time()
        if room is None or now < getattr(self, "_floor_at", 0.0) or room == rando.held_room:
            return
        self._floor_at = now + 0.3
        from .enemy_spots import SPOTS
        spots = SPOTS.get(room, ())
        if not spots or room not in rando._all_slots():
            return
        if getattr(self, "_floor_room", None) != (room, self.room_since):
            self._floor_room, self._floor_done = (room, self.room_since), {}
        try:
            for _line, obj, name, state in self.game_units():
                if (not name.startswith("uEm") or name in self.FLYING or room in self.OWN_HEIGHTS.get(name, ())
                        or state in (3, 4)):
                    continue
                times, first = self._floor_done.get(obj, (0, now))
                self._floor_done[obj] = (times, first)
                if times >= 3 or now - first > 3.0:             # later it may be on a stairway of its own accord
                    continue
                x, y, z = struct.unpack("<3f", self.conn.read_bytes(obj + 0x40, 12))
                floor = min(spots, key=lambda s: (s[0] - x) ** 2 + (s[1] - z) ** 2)[2]
                if not 60 < y - floor < 2000 or not self.still_there(obj, name):
                    continue
                self._floor_done[obj] = (times + 1, first)
                self.conn.write_bytes(obj + 0x44, struct.pack("<f", floor))
                if name == "uEm07":                             # it keeps its floor and ceiling itself (enemy_fixes.py)
                    self.conn.write_bytes(obj + 0x1798, struct.pack("<2f", floor, floor + 380.0))
                log.info("Enemy randomiser: %s at %#x was %.0f above the floor of room %#x - set down.", name, obj, y - floor, room)
        except Exception:
            log.debug("Floor check failed", exc_info=True)

    def _shortcut_tick(self, flags: int, number: Optional[int]):
        self._shortcut_jump_tick(number)
        sc = self.shortcut
        if not sc.s:
            return
        pid = getattr(self.conn, "pid", None)
        if sc.s.get("session") != self.session_token:
            sc.cleanup_after_restart(self.conn, flags, pid, number)   # an earlier client session's
            return
        if not self.save_known_ours or not self._jill_present() or self.wrong_door.active:
            return
        sc.update(self.conn, flags, number, pid)
        self.notices.extend(sc.notices)
        sc.notices.clear()

    def _save_wrong_door(self):
        self.state.wrong_door = self.wrong_door.s
        self.state_file.save(self.state)

    def set_door_locks(self, layout: dict, key_uses: dict):
        """Door lock randomiser: the seed's layout (door_locks.py) and key uses (item name -> n)."""
        from ..items import item_table
        from ..door_locks import DOOR_TABLE, NEVER_LOCK
        # seeds made before NEVER_LOCK may still lock those doors: leave them as the game has them
        # (only ever opens a way, so the seed's logic still holds)
        self.lock_sides = {side: (int(v[0]), int(v[1])) for did, entry in (layout or {}).items()
                           if did not in NEVER_LOCK for side, v in entry["sides"].items()}
        # ... and where the game has no lock at all, take the old one off the door Jill may be standing at
        for did in NEVER_LOCK & set(layout or {}):
            self.lock_sides.update({side: (0, 0) for side, v in DOOR_TABLE[did]["sides"].items() if v and set(v) == {(0, 0)}})
        self.key_qty, self.sword_uses = {}, None
        for name, n in (key_uses or {}).items():
            if name == "Book of Curses":
                self.sword_uses = int(n)        # the Sword Key comes out of the book: fixed in _lock_tick
            elif name in item_table and item_table[name].game_id is not None:
                self.key_qty[item_table[name].game_id] = int(n)
        if self.lock_sides:
            log.info("Door lock randomiser: %d door sides, key uses %s.", len(self.lock_sides), key_uses)

    def _jill_position(self):
        """Jill's (x, y, z) through the pointer paths in hd_versions.JILL_POSITION: the first that
        gives sane numbers (None if none does, e.g. while a room loads)."""
        for static, offsets, z_step in hv.JILL_POSITION.get(getattr(self.conn, "build_key", None), ()):
            try:
                a = struct.unpack("<I", self.conn.read_bytes(static - hv.DEFAULT_IMAGE_BASE + self.conn.module_base, 4))[0]
                for off in offsets[:-1]:
                    if not a:
                        break
                    a = struct.unpack("<I", self.conn.read_bytes(a + off, 4))[0]
                if not a:
                    continue
                a += offsets[-1]
                x, y = struct.unpack("<ff", self.conn.read_bytes(a, 8))
                z, = struct.unpack("<f", self.conn.read_bytes(a + z_step, 4))
            except Exception:
                continue
            if all(math.isfinite(v) and abs(v) < 1e5 for v in (x, y, z)):
                return x, y, z
        return None

    def _check_position(self, number: Optional[int]):
        """Self-check, logged: right after a door, Jill's position should be the game's own arrival
        spot for that door (door_data.ARRIVALS). Logs once per room change."""
        due = getattr(self, "_pos_check", None)
        if not due or time.time() < due[2]:
            return
        self._pos_check = None
        came_from, room = due[0], due[1]
        if room != number or self.jill_pos is None:
            return
        from .door_data import ARRIVALS
        spots = [a for a in ARRIVALS.get(room, []) if a[0] == came_from and any(a[1:4])]
        spots += [a for a in SEEN_ARRIVALS.get(room, []) if a[0] == came_from]
        if not spots:
            return
        x, _y, z = self.jill_pos
        d = min(math.hypot(x - s[1], z - s[3]) for s in spots)
        if d <= 60:
            log.info("Jill position check %#x (from %#x): OK, at the door spot (%.0f units).", room, came_from, d)
        else:
            log.info("Jill position check %#x (from %#x): %.0f units from the door spot - the Key Map may "
                     "be off. Jill is at (%.1f, %.1f, %.1f); Claude can add this spot from the log.",
                     room, came_from, d, x, _y, z)

    def _lock_tick(self, inv: int, number: Optional[int]):
        """Door lock randomiser: write the seed's lock into every door record of the room Jill is in
        (the game rebuilds them on every room load; this runs every 0.1 s, long before she can reach
        a door). Same live door list as the Wrong Door Trap. Verified in-game 2026-11-12: a lock
        written like this works, a key loses one use per door, both sides share one unlock flag."""
        if number is None:
            return
        self._log_room_locks(number)
        from ..door_locks import ALWAYS_OPEN_SIDES
        if not (self.lock_sides or self.horde_locks or self.abilities or self.souls or number == 0x21C):
            return
        wd = self.wrong_door
        pid = getattr(self.conn, "pid", None)
        game = wd._game(self.conn, pid)
        if game:
            for rec, dest in wd._live(self.conn, game):
                side = f"{number:x}->{dest:x}"
                want = (self.horde_locks.get(side) or self._ability_lock(side) or ALWAYS_OPEN_SIDES.get(side)
                        or self.lock_sides.get(side))
                if want is None:
                    continue
                t, flag = want
                cur = self.conn.read_bytes(rec + 0x43, 5)
                new = bytes([(cur[0] & 0x80) | t]) + struct.pack("<i", flag)
                if cur != new:
                    self.conn.write_bytes(rec + 0x44, new[1:])
                    self.conn.write_bytes(rec + 0x43, new[:1])
                    self.locks_written += 1
        if self.sword_uses and not self.state.sword_uses_set:
            base = inv + hv.INVENTORY_SLOTS_OFFSET
            for i in range(hv.INVENTORY_SLOT_COUNT):
                iid, qty = struct.unpack("<ii", self.conn.read_bytes(base + i * 8, 8))
                if iid == SWORD_KEY_ID:
                    self.conn.write_bytes(base + i * 8, struct.pack("<ii", iid, self.sword_uses))
                    self.state.sword_uses_set = True
                    self.state_file.save(self.state)
                    log.info("Door lock randomiser: Sword Key set to %d uses.", self.sword_uses)
                    break

    def _log_room_locks(self, number: int):
        """Once per room entry, ~1 s in: every locked door side here, its unlock flag and whether
        that flag is set. 2026-11-14 (TessarionAM): the Graveyard gate to the Large Gallery was
        locked again at 01:23 after working at 23:04 and 00:32, and the log couldn't say why."""
        if self._locks_logged == number or time.time() - self.room_since < 1.0:
            return
        wd = self.wrong_door
        game = wd._game(self.conn, getattr(self.conn, "pid", None))
        if not game:
            return
        self._locks_logged = number
        parts = []
        try:
            for _rec, dest in wd._live(self.conn, game):
                cur = self.conn.read_bytes(_rec + 0x43, 5)
                kind, flag = cur[0] & 0x7F, struct.unpack("<i", cur[1:])[0]
                if kind:
                    state = "open" if flag in self.unlocked_flags else "locked"
                    parts.append(f"->{dest:#x} type {kind} flag {flag} {state}")
        except Exception:
            return
        if parts:
            log.info("Locks in %#x: %s.", number, "; ".join(parts))

    def _knob_tick(self, flags: int):
        """East Wing Stairway doorknob - see KNOB_BROKEN_BYTE."""
        try:
            uses = self.conn.read_bytes(flags + KNOB_USES_BYTE, 1)[0]
            if uses & KNOB_SECOND_USE:
                # the 2nd trip is counted while Jill is still in the Dark Corridor; un-count it so
                # the stairway never loads "broken" (v0.9.26 reset it after the break, but the
                # stairway had already loaded the broken door by then - TessarionAM, 13:14)
                self.conn.write_bytes(flags + KNOB_USES_BYTE, bytes([uses & ~KNOB_SECOND_USE & 0xFF]))
                log.info("Doorknob: second trip un-counted, so the handle can't break (+0x248 %02x).", uses)
            broken = self.conn.read_bytes(flags + KNOB_BROKEN_BYTE, 1)[0]
            if broken & KNOB_BROKEN_BIT:
                # an older save that already has it broken: fixed from the next time the room loads
                self.conn.write_bytes(flags + KNOB_BROKEN_BYTE, bytes([broken & ~KNOB_BROKEN_BIT & 0xFF]))
                log.info("Doorknob: was already broken (+0x23A %02x) - mended; it works again once the "
                         "East Wing Stairway is entered again.", broken)
        except Exception as exc:
            log.debug("Doorknob check: %s", exc)

    def _stalker_auto_tick(self, inv: int):
        """Tyrant Stalker YAML option (TessarionAM, 2026-12-18): switch the stalker on once Jill is
        in her game, and tell it when she fires a gun (her equipped gun's loaded rounds go down
        with no menu open). The stalker switches itself off for good once the real Tyrant is dead."""
        if not self.tyrant_stalker or self.stalker_off_by_hand:
            return
        ctl = self._stalker_ctl()
        if ctl is None:
            return
        if not ctl.kind:
            if ctl.retired and not ctl.tyrant_flag():
                ctl.retired = False                 # a new game (or an earlier save): it may come back
            if self.current_room is not None and not ctl.retired:
                msg = ctl.start("tyrant")
                if ctl.kind:
                    log.info("Tyrant Stalker: %s", msg)
            return
        try:
            eid, qty = SLOT.unpack(self.conn.read_bytes(inv + EQUIPPED_SLOT_OFFSET, SLOT.size))
            menu = self._menu_open(inv)
            # 2026-12-18 log review: in 50 minutes of play only one shot was seen through the
            # equipped copy (+0x84) - the game seems to count down the inventory slot and copy it
            # over later. Both are watched now; either going down 1-3 with no menu open is a shot.
            held = sum(q for i, q in self._slots(inv)[:8] if i == eid) if eid in SHOT_GUNS else 0
        except Exception:
            return
        last, self._last_shot_slot = self._last_shot_slot, (eid, qty, held)
        if last is None or menu or eid not in SHOT_GUNS or last[0] != eid:
            return
        # 2026-12-20 13:14 (TessarionAM emptied a magazine; one shot seen): fired quickly, more than
        # 3 rounds go between two reads - any drop of the same gun with no menu open is shooting
        how = ("equipped" if qty < last[1] else
               "inventory" if len(last) > 2 and held < last[2] else None)
        if how:
            log.debug("Gunshot seen (%s copy).", how)
            ctl.heard_shot()

    def _crimson_tick(self, flags: int):
        """0.9.36 (TessarionAM, 2026-12-18: "turn on the crimson head trigger" at game start).
        The trigger is the balcony Collar pickup flag (game_data.CRIMSON_TRIGGER, research
        v0.9.35-crimson-head-trigger-research). Seeds from 0.9.36 have no Cerberus check, so the
        flag is free to use; the dog never brings a Collar (the Collar is a pool item)."""
        if not self.crimson_trigger:
            return
        try:
            off, bit = CRIMSON_TRIGGER
            byte = self.conn.read_bytes(flags + off, 1)[0]
            if not byte >> bit & 1:
                self.conn.write_bytes(flags + off, bytes([byte | 1 << bit]))
                log.info("Crimson Head trigger switched on (+%#x.%d).", off, bit)
        except Exception:
            log.debug("Crimson Head trigger flag not reachable yet.", exc_info=True)

    def _ceiling_trap_tick(self, flags: int, number: Optional[int]):
        """See CEILING_SHOTGUN. Not while Jill is in the Marble Room (a scene may be running)."""
        if number == MARBLE_ROOM:
            return
        try:
            off, bit = CEILING_SHOTGUN
            if not self.conn.read_bytes(flags + off, 1)[0] >> bit & 1:
                return
            changed = []
            for off, bit in CEILING_DONE:
                byte = self.conn.read_bytes(flags + off, 1)[0]
                if not byte >> bit & 1:
                    self.conn.write_bytes(flags + off, bytes([byte | 1 << bit]))
                    changed.append(f"+{off:#x}.{bit}")
            if changed:
                log.info("Ceiling trap switched off (the Shotgun spot is taken): %s.", ", ".join(changed))
        except Exception:
            log.debug("Ceiling trap flags not reachable yet.", exc_info=True)

    def _aqua_exit_tick(self, flags: int, number: Optional[int]):
        """See AQUA_EXIT_FLAG. Only reachable rooms are opened up: getting to the Control Room or
        Storage already needed the way in, and the game keeps that way unlocked."""
        if number not in AQUA_EXIT_ROOMS:
            return
        try:
            byte = self.conn.read_bytes(flags + UNLOCK_FLAGS + AQUA_EXIT_FLAG // 8, 1)[0]
            bit = 1 << (AQUA_EXIT_FLAG % 8)
            if not byte & bit:
                self.conn.write_bytes(flags + UNLOCK_FLAGS + AQUA_EXIT_FLAG // 8, bytes([byte | bit]))
                log.info("Aqua Ring Exit door unlocked (flag %d), so the drained Aqua Ring can't cut "
                         "the Walkway side off.", AQUA_EXIT_FLAG)
        except Exception:
            log.debug("Aqua Ring Exit flag not reachable yet.", exc_info=True)

    def _heliport_door_tick(self, flags: int, inv: int, number: Optional[int]):
        """See HELI_DOOR_FLAG. Only in the Lab Entrance, only with the Master Key in the inventory."""
        if number != HELI_DOOR_ROOM:
            return
        try:
            addr = flags + UNLOCK_FLAGS + HELI_DOOR_FLAG // 8
            bit = 1 << (HELI_DOOR_FLAG % 8)
            byte = self.conn.read_bytes(addr, 1)[0]
            if byte & bit or not any(i == MASTER_KEY_ID for i, _q in self._slots(inv)):
                return
            self.conn.write_bytes(addr, bytes([byte | bit]))
            log.info("Passage to Heliport door unlocked with the Master Key (flag %d).", HELI_DOOR_FLAG)
        except Exception:
            log.debug("Passage to Heliport flag not reachable yet.", exc_info=True)

    def _horde(self):
        if self.horde is None:
            from .horde import HordeMode
            self.horde = HordeMode(self)
        return self.horde

    def _error_box_tick(self):
        """Log what the game says when it stops with its own error box (2026-12-22): it then exits
        without any Windows crash record, so this is the only place the reason is written down."""
        now = time.time()
        if now - getattr(self, "_error_box_at", 0.0) < 1.0:
            return
        self._error_box_at = now
        try:
            text = error_box_text(getattr(self.conn, "pid", None))
        except Exception:
            return
        if text and text != getattr(self, "_error_box_seen", None):
            log.warning("The game stopped with its own error: %s (last room %s)", text,
                        f"{self.current_room:#x}" if self.current_room is not None else "?")
        self._error_box_seen = text

    def game_units(self) -> list:
        """The game's live objects (line, address, class, state), read at most twice a second and shared by
        everything that looks at them (limited ammo, added bosses, the results screen). [] if unreadable."""
        now = time.time()
        conn, at, units = getattr(self, "_units_seen", (None, 0.0, []))
        if conn is not self.conn or now - at >= 0.45:
            from .filters import live_units
            try:
                units = live_units(self.conn) if self.conn else []
            except Exception:
                units = []
            self._units_seen = (self.conn, now, units)
        return units

    def still_there(self, obj: int, name: str) -> bool:
        """Ask right before writing into an enemy. The shared list is up to half a second old: once Jill has left
        the room the game uses that memory for something else (crash 2026-12-23 10:27:29, West Wing Outer Stairway:
        a spider's push size was written over an address, and the game jumped to 0). So: Jill free (never in a
        door), and the object still in the game's own list, read now."""
        try:
            if self.conn is None or self._jill_busy():
                return False
            from .filters import live_units
            return any(o == obj and n == name and state not in (3, 4) for _l, o, n, state in live_units(self.conn))
        except Exception:
            return False

    def result_screen_now(self) -> Optional[bool]:
        """Is the game's results screen (uBhdGUI_Result) up? None if the game's objects can't be read.
        Only looked for once Jill has been at the Heliport (the ending is there), until she is seen
        in another room - after the ending the game drops back to the Main Hall's number."""
        room = self.current_room
        if room == RocketGoalWatcher.HELIPORT:
            self._ending_watch = True
        elif room is not None and room != START_ROOM_NUMBER:
            self._ending_watch = False
        if not getattr(self, "_ending_watch", False):
            return None
        units = self.game_units()
        if not units:
            return None
        up = any(name == "uBhdGUI_Result" and state not in (3, 4) for _l, _u, name, state in units)
        if up and not getattr(self, "_result_logged", False):
            self._result_logged = True
            log.info("Results screen (uBhdGUI_Result) is up (room %s).",
                     f"{room:#x}" if room is not None else "?")
        return up

    def filters(self):
        """The game's own screen filters (client/filters.py)."""
        if getattr(self, "_filters", None) is None:
            from .filters import Filters, UnitWatch
            self._filters = Filters(self)
            self.unit_watch = UnitWatch(self._filters)
            from .filters import GameProbe
            self.game_probe = GameProbe(self._filters)
            from .filters import LimitedAmmo
            self.limited_ammo = LimitedAmmo(self._filters)
        return self._filters

    def crimson(self):
        if getattr(self, "_crimson", None) is None:
            from .crimson_trap import CrimsonTrap
            self._crimson = CrimsonTrap(self)
        return self._crimson

    def horde_active(self) -> bool:
        return self.horde is not None and self.horde.active

    def horde_hud(self) -> Optional[str]:
        return self.horde.hud() if self.horde is not None else None

    def horde_results(self):
        h = self.horde
        if h is None or h.results is None:
            return None
        board, h.results = h.results, None
        return board

    def enemy_class_of(self, obj: int) -> Optional[str]:
        from .enemy_watch import EnemyWatch
        watch = getattr(self, "enemy_watch", None) or EnemyWatch(self.conn, self.flags_ptr)
        return watch.class_of(obj)

    def _game_effects_tick(self, number: Optional[int]):
        """In-game traps (2026-12-20): the game's filters, the Crimson Head Trap, the unit watch."""
        now = time.time()
        try:
            c = self.crimson()
            if not c.models_on and getattr(self, "crimson_traps", False):
                c.ensure_models()             # em10 everywhere from the next room on (appears at once)
            c.tick(number, now)
            self.filters()                        # the bonus guns use real rounds (2026-12-21)
            self.limited_ammo.tick(now)
            if getattr(self, "_filters", None) is not None:
                self._filters.tick()
                self.unit_watch.tick(now)
                if getattr(self, "game_probe", None) is not None:
                    self.game_probe.tick(now)
        except Exception:
            log.debug("In-game trap tick failed", exc_info=True)

    def _horde_tick(self, inv: int, flags: int, number: Optional[int]):
        """Main Hall defence (client/horde.py). A copy left from a client that closed mid-mode
        puts Jill's inventory and box back first."""
        h = self._horde()
        if self.state.horde and not h.active:
            # the client closed mid-mode. Only if the game is still in it (Main Hall, the mode's
            # loadout: nothing but a Handgun) are the items put back; a game that was restarted
            # and loaded a save already has its own items, which must not be overwritten.
            # 2026-12-20 12:46 (TessarionAM lost his key items): he had bought a Shotgun and a Green
            # Herb, so "nothing but a Handgun" failed, the copy was dropped and the game kept the mode's
            # items. The item box still being the shop is the sure sign the game is still in the mode.
            if h.box_is_shop(inv) or (number == 0x106 and h.looks_like_loadout(inv)):
                log.info("Main Hall defence was running when the client closed - putting Jill's items back.")
                h.restore(inv, flags, self.state.horde)
                self.notices.append("Main Hall defence ended (the client restarted). Your items are back.")
            else:
                log.info("Main Hall defence: an old copy of the items was left from a closed client - "
                         "the loaded save has its own, so it isn't used (kept in the backups).")
            h._end()
            return
        if h.active:
            waiting = max(0, len(self.last_received) - self.state.delivered)
            if waiting > h.waiting:
                self.notices.append(f"{waiting} item{'s' * (waiting != 1)} from the multiworld "
                                    f"{'are' if waiting != 1 else 'is'} waiting for you.")
            h.waiting = waiting
            h.tick(inv, flags, number, self._jill_position(), time.time())

    def _message_probe(self, inv: int, number: Optional[int]):
        """Research (2026-12-18, Main Hall defence minigame): log where Jill is whenever a game
        message opens (state +0x30 = 4), so the front door's spot and message can be found."""
        try:
            state = struct.unpack("<I", self.conn.read_bytes(inv + TALK_STATE, 4))[0]
        except Exception:
            return
        was, self._msg_state = getattr(self, "_msg_state", None), state
        if state == 4 and was != 4:
            pos = self._jill_position()
            log.info("Message opened in room %s at %s.", f"{number:#x}" if number else "?",
                     tuple(round(v) for v in pos) if pos else "?")
            from .horde import FRONT_DOOR, FRONT_DOOR_RADIUS, MAIN_HALL, near
            if self.horde_enabled and number == MAIN_HALL and near(pos, FRONT_DOOR, FRONT_DOOR_RADIUS):
                flags = self._ptr(self.flags_ptr)
                if flags:
                    self._horde().door_used(inv, flags, time.time())

    def _has_signal_rockets(self, inv: int) -> bool:
        slots = self._slots(inv)[:8]
        box = parse_slots(self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, (hv.ITEM_BOX_SLOTS - 2) * SLOT.size))
        return any(iid == SIGNAL_ROCKETS_ID for iid, _q in list(slots) + list(box))

    def _fuse_in(self) -> bool:
        try:
            flags = self._ptr(self.flags_ptr)
            return bool(flags and self.conn.read_bytes(flags + FUSE_IN[0], 1)[0] >> FUSE_IN[1] & 1)
        except Exception:
            return False

    def _heliport_lift_tick(self, inv: int, number: Optional[int]):
        """Heliport lift both ways - see client/heliport_lift.py."""
        target = getattr(self, "heli_jump_to", None)
        if self.heli_lift_jump and number == target:
            self.heli_lift_jump, self.heli_jump_to = False, None       # arrived: ready for the next ride
        elif self.heli_lift_jump and number not in (HELIPORT, PASSAGE_TO_HELIPORT):
            self.heli_lift_jump, self.heli_jump_to = False, None       # left some other way
            try:
                if self.jumper is not None and self.jumper.flag() == ARMED:
                    self.jumper.cancel()
                    log.info("Heliport lift: Jill left before the jump - cancelled it.")
            except Exception:
                pass
        try:
            state = struct.unpack("<I", self.conn.read_bytes(inv + TALK_STATE, 4))[0] if inv else 0
        except Exception:
            return
        pos = self.jill_pos if number in (HELIPORT, PASSAGE_TO_HELIPORT) else None
        now = time.time()
        up = self.heli_up.update(number, state, pos, now)
        down = self.heli_lift.update(number, state, pos, now)
        if up and not self._fuse_in():
            log.info("Heliport lift: the Fuse Unit isn't in yet - Jill stays here.")
            return
        if not (up or down):
            return
        if self.shortcut_jump is not None or self.heli_lift_jump or self.lab_lift_jump:
            return
        try:
            # (no Signal Rockets rule any more: "it should work for both" - TessarionAM 2026-12-20 12:32)
            to = HELIPORT if up else PASSAGE_TO_HELIPORT
            if self._get_jumper().arm(to, HELIPORT_ELEVATOR):
                self.heli_lift_jump, self.heli_jump_to = True, to
                log.info("Heliport lift: message closed at %s - taking Jill %s.", pos,
                         "up to the Heliport" if up else "down to the Passage to Heliport")
                self.journal.write(event="heliport_lift_up" if up else "heliport_lift_jump")
            else:
                log.warning("Heliport lift: no arrival spot for room 0x%x - not jumping.", to)
        except Exception as exc:
            log.warning("Heliport lift: the room jump couldn't be set up (%s).", exc)

    def _lab_lift_tick(self, number: Optional[int]):
        """Lab Entrance lift after the Tyrant - see client/lab_lift.py. When the game's "no need
        to go back" message closes at the lift, Jill is taken to the lift in Jessica's Tomb."""
        if self.lab_lift_jump and number != LAB_ENTRANCE:
            self.lab_lift_jump = False                 # left some other way: never jump later
            try:
                if self.jumper is not None and self.jumper.flag() == ARMED:
                    self.jumper.cancel()
                    log.info("Lab Entrance: Jill left before the lift jump - cancelled it.")
            except Exception:
                pass
        try:
            inv = self._ptr(self.inv_ptr)
            state = struct.unpack("<I", self.conn.read_bytes(inv + TALK_STATE, 4))[0] if inv else 0
        except Exception:
            return
        pos = self.jill_pos if number == LAB_ENTRANCE else None
        if not self.lab_lift.update(number, state, pos, time.time()):
            return
        if self.shortcut_jump is not None or self.lab_lift_jump:
            return
        try:
            if self._get_jumper().arm(TOMB, FOUNTAIN):
                self.lab_lift_jump = True
                log.info("Lab Entrance: lift message closed at %s - taking Jill to Jessica's Tomb.",
                         pos)
                self.journal.write(event="lab_lift_jump")
            else:
                log.warning("Lab Entrance: no arrival spot for Jessica's Tomb - not jumping.")
        except Exception as exc:
            log.warning("Lab Entrance: the room jump couldn't be set up (%s).", exc)

    def _gate_tick(self, flags: int, inv: int, received: List[Incoming], number: Optional[int]):
        """Stone & Metal gate - "locked" (TessarionAM 2026-12-18 12:51: "once we put the stone and
        metal in the gate for the player ... never let him take it back out").
        Once the gate has been filled - the object received, a Courtyard-side start, or the player
        putting their own object in - it stays filled for good, and Jill always keeps exactly the
        objects she had (she needs one at the Altar):
          * putting her own object in gives it straight back;
          * taking the object out of the gate is undone: the object she got is taken away again
            and the gate is filled again at once;
          * +0x304.0 (the game's "taken out" flag) is cleared while she's outside the Roofed
            Passage - with it on, the room loads in a state where taking the object crashes
            (test 07, and 12:32 today).
        No copies, no losses, and the Garden Shed never shuts."""
        try:
            raw = self.conn.read_bytes(flags + SM_GATE_BYTE, 1)[0]
            gate = bool(raw & SM_GATE_BIT)
            placed = bool(self.conn.read_bytes(flags + SM_PLACED_BYTE, 1)[0] & SM_PLACED_BIT)
            taken = bool(self.conn.read_bytes(flags + SM_TAKEN_BYTE, 1)[0] & SM_TAKEN_BIT)
            slots = self._slots(inv)
            last, self._gate_last = self._gate_last, (gate, placed)
            before = self._last_gate_slots
            self._last_gate_slots = slots
            received_sm = any(i.game_id == SM_OBJECT_ID for i in received[:self.state.delivered])
            # 1. a pending take-back: remove the object it gave her
            if self._gate_copy is not None:
                snap, since = self._gate_copy
                plan = sm_copy_removal(snap, slots)
                if plan == [] and time.time() - since < SM_COPY_WAIT:
                    return                                   # not in the inventory yet
                self._gate_copy = None
                if plan and self._apply(inv, plan, slots):
                    log.info("Stone & Metal gate: the object stays in the gate (taken back out of "
                             "the inventory).")
                    self.notices.append("The Stone & Metal Object stays in the gate - it's open for good.")
                    self.journal.write(event="sm_gate_copy_removed")
                    self._last_gate_slots = self._slots(inv)
            # 2. the player puts their own object in: the gate is now held, and she gets it back
            if last is not None and not last[1] and placed and before is not None:
                gone = [k for k, ((bi, bq), (ai, aq)) in enumerate(zip(before[:8], slots[:8]))
                        if bi == SM_OBJECT_ID and (ai != SM_OBJECT_ID or aq < bq)]
                if gone:
                    k = gone[0]
                    bi, bq = before[k]
                    self._apply(inv, [(k, (SM_OBJECT_ID, bq))], slots)
                    log.info("Stone & Metal gate: you put your object in - it stays there for good "
                             "and you keep yours for the Altar.")
                    self.notices.append("The gate keeps a Stone & Metal Object for good - you keep yours.")
                    self._last_gate_slots = self._slots(inv)
                if not self.state.sm_gate_hold:
                    self.state.sm_gate_hold = True
                    self.state_file.save(self.state)
            hold = self.state.sm_gate_hold or received_sm or self.gate_open or taken
            if hold and not self.state.sm_gate_hold:
                self.state.sm_gate_hold = True
                self.state_file.save(self.state)
            # 3. taken out of a held gate (in the room): undo it
            if (hold and last is not None and last[0] and not gate and number == ROOFED_PASSAGE
                    and before is not None):
                self._gate_copy = (before, time.time())
                self.conn.write_bytes(flags + SM_GATE_BYTE, bytes([raw | SM_GATE_BIT]))
                return
            # 3b. whatever the timing (2026-12-18 16:04, TessarionAM's seed: the gate was refilled 9
            # times but the object taken the first time stayed in her inventory - a copy), she never
            # leaves the Roofed Passage with more objects than she brought in
            count = sum(q or 1 for i, q in slots[:8] if i == SM_OBJECT_ID)
            if number != ROOFED_PASSAGE:
                self._sm_expected = None
            elif self._sm_expected is None:
                self._sm_expected = count            # what she walked in with
            elif hold and count > self._sm_expected and self._gate_copy is None:
                extra = [k for k, (i, _q) in enumerate(slots[:8]) if i == SM_OBJECT_ID]
                k = extra[-1]
                qty = slots[k][1]
                new = (SM_OBJECT_ID, qty - 1) if qty > 1 else (0, 0)
                if self._apply(inv, [(k, new)], slots):
                    log.info("Stone & Metal gate: an extra object (%d, she came in with %d) was taken "
                             "back - the gate keeps its own.", count, self._sm_expected)
                    self.notices.append("The Stone & Metal Object stays in the gate - it's open for good.")
                    self._last_gate_slots = self._slots(inv)
            elif count < self._sm_expected and not hold:
                self._sm_expected = count
            # 4. never let the room load with the crash state
            if taken and number != ROOFED_PASSAGE:
                tb = self.conn.read_bytes(flags + SM_TAKEN_BYTE, 1)[0]
                self.conn.write_bytes(flags + SM_TAKEN_BYTE, bytes([tb & ~SM_TAKEN_BIT & 0xFF]))
                log.info("Stone & Metal gate: cleared the 'taken out' flag (+0x304.0) so the gate "
                         "can't crash the game.")
            # 5. keep it filled
            if hold and not gate:
                self.conn.write_bytes(flags + SM_GATE_BYTE, bytes([raw | SM_GATE_BIT]))
                log.info("Stone & Metal gate: kept filled (%s).", "received" if received_sm else
                         "Courtyard-side start" if self.gate_open else "held since it was first filled")
                if not self._gate_logged:
                    self.notices.append("The Roofed Passage gate to the Garden Shed is open for good.")
                    self._gate_logged = True
        except Exception:
            log.warning("Stone & Metal gate check failed", exc_info=True)

    @staticmethod
    def _spot_state(bits: Dict[str, bool]):
        """Tell the tracker whether the spot-event pickups (Armor Key, Helmet Key spots) are taken in
        the save that's loaded now (logic_tracker.SPOT_TAKEN)."""
        from ..data import EVENT_SPOT_CHECK
        from .. import logic_tracker
        state = {spot: bool(bits[spot]) for spot in EVENT_SPOT_CHECK.values() if spot in bits}
        if state != logic_tracker.SPOT_TAKEN:
            log.info("Spot pickups in this save: %s", ", ".join(
                f"{k} {'taken' if v else 'still there'}" for k, v in sorted(state.items())))
            logic_tracker.SPOT_TAKEN.clear()
            logic_tracker.SPOT_TAKEN.update(state)

    def _hide_collected(self, flags: int, bits: Dict[str, bool], number: Optional[int], masked):
        """2026-12-18 (TessarionAM): after loading an older save, pickups whose check was already
        sent are back in the game and give nothing. The client marks them as taken (their pickup
        flag on), so they're gone - but only in rooms Jill isn't in (a room already loaded keeps
        its items until she comes back; taking one there still gives nothing, as before).
        Left alone: story hand-overs (Barry, Wesker), pickups that start an event (the Armor Key
        ceiling, Plant 42's Helmet Key), rooms with a story scene (SCENE_ROOMS: the Enrico Room's
        crank froze the game), missable checks, Wrong Door rooms, and anything the
        player put back themselves this session. Bits it sets count as already seen (no "Check
        found", nothing taken back)."""
        if not self.server_checked:
            return
        rooms = _pickup_room_of()
        todo = []
        for name in self.server_checked:
            if (name not in bits or bits[name] or name in HIDE_SKIP or name in masked or name in self.put_back
                    or name in self.maybe_put_back):
                continue
            room = rooms.get(name)
            if room is None or room == number or (room in SCENE_ROOMS and name not in SCENE_SAFE_PICKUPS):
                continue
            todo.append(name)
        if not todo:
            return
        for name in todo:
            off, bit, _ = DETECTED_PICKUPS[name]
            byte = self.conn.read_bytes(flags + off, 1)[0]
            self.conn.write_bytes(flags + off, bytes([byte | 1 << bit]))
            bits[name] = True
        log.info("Already collected, so marked as taken in the game (%d): %s", len(todo),
                 ", ".join(sorted(todo)[:12]) + (" ..." if len(todo) > 12 else ""))

    def _holds_sm(self, inv: int) -> bool:
        """Jill has a Stone & Metal Object: in her inventory or in the item box."""
        if any(i == SM_OBJECT_ID for i, _q in self._slots(inv)[:8]):
            return True
        box = self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, SEED_TAG_SLOT * SLOT.size)
        return any(SLOT.unpack_from(box, i * SLOT.size)[0] == SM_OBJECT_ID for i in range(SEED_TAG_SLOT))

    def _lift_tick(self, flags: int, number: Optional[int]):
        """Courtyard lifts follow Jill's floor (see LIFT_FLAGS_BYTE). Written once per change of
        (room, room a door / ride is taking her to): the target room changes ~1 s before the new
        room loads, and the game sets the lifts up as the room loads - so writing for the room she's
        GOING to puts them right in time. (v0.9.23 wrote on arrival: after riding the pool lift down
        from the Water Pool, the Falls Area had already loaded with the Battery lift at the top -
        TessarionAM, 2026-11-15.) A ride flips its own bit the same way, so this never fights it.
        Each lift only once it works in the game (POOL_DRAINED_BYTE / BATTERY_IN_BYTE)."""
        try:
            stage, room = struct.unpack("<ii", self.conn.read_bytes(flags + hv.DOOR_TARGET_ROOM_OFFSET, 8))
            target = stage * 0x100 + room if 1 <= stage <= 6 and 0 <= room < 0x100 else None
        except Exception:
            target = None
        key = (number, target)
        if key == self._lift_room:
            return
        self._lift_room = key
        where = target if target in LIFT_UPPER_ROOMS | LIFT_LOWER_ROOMS else number
        if where in LIFT_UPPER_ROOMS:
            top, floor = True, "top"
        elif where in LIFT_LOWER_ROOMS:
            top, floor = False, "bottom"
        else:
            return
        try:
            cur = self.conn.read_bytes(flags + LIFT_FLAGS_BYTE, 1)[0]
            pool_ok = bool(self.conn.read_bytes(flags + POOL_DRAINED_BYTE, 1)[0] & POOL_DRAINED_BIT)
            battery_ok = bool(self.conn.read_bytes(flags + BATTERY_IN_BYTE, 1)[0] & BATTERY_IN_BIT)
            new = cur
            if pool_ok:
                new = (new & ~POOL_LIFT_DOWN) if top else (new | POOL_LIFT_DOWN)
            if battery_ok:
                new = (new | BATTERY_LIFT_UP) if top else (new & ~BATTERY_LIFT_UP)
            new &= 0xFF
            if new != cur:
                self.conn.write_bytes(flags + LIFT_FLAGS_BYTE, bytes([new]))
                log.info("Courtyard lifts: Jill is %s the %s floor (room %#x) - lifts moved there "
                         "(+0x249 %02x -> %02x; pool lift %s, Battery lift %s).",
                         "going to" if where == target and target != number else "on", floor, where, cur, new,
                         "moved" if pool_ok else "not working yet", "moved" if battery_ok else "not working yet")
        except Exception as exc:
            log.debug("Courtyard lifts: %s", exc)

    def _wrong_door_tick(self, flags: int, number: Optional[int]):
        """Wrong Door Trap (wrong_door.py): runs before the pickup flags are read, so flags it
        sets or clears this tick are already masked / unmasked."""
        wd = self.wrong_door
        if not self.save_known_ours or not self._jill_present():
            return
        pid = getattr(self.conn, "pid", None)
        wd.warm_up(self.conn, pid)               # find the door data ahead of time (background, once)
        if not wd.s:
            return
        if not self.wrong_door_restart_checked:
            self.wrong_door_restart_checked = True
            if wd.s.get("session") != self.session_token:
                # a trap from an earlier client session: put everything back, re-arm if not used yet
                was = dict(wd.s)
                wd.cleanup_after_restart(self.conn, flags, pid, number)
                if was.get("phase") == "armed" and number is not None:
                    wd.start(number, was.get("sender", "someone"), bool(was.get("themed")), self.rng)
                    wd.s["session"] = self.session_token
                return
        was_active, told = wd.active, bool(wd.s.get("told"))
        wd.update(self.conn, flags, number, pid, lambda r: self.pickups_by_room.get(r, []),
                  self.room_checks.get)
        if was_active and not wd.active:
            # back home: Archipelago's own line now. In the client's log only, if the screen already said it.
            self.fun_done.append((time.time(), WRONG_DOOR, None, told))
        self.notices.extend(wd.notices)
        wd.notices.clear()

    def ensure_game(self) -> bool:
        if self.conn is not None:
            if getattr(self.conn, "module_base", 0) is not None:
                return True
            # 2026-12-18 12:32:36 (TessarionAM): the game crashed and the connection forgot its
            # module base - every tick then failed (334 tracebacks) instead of waiting for the game
            log.info("The game has closed - waiting for it to start again.")
            self.conn = None
            self.stalker_ctl = None
        try:
            self.conn, self.inv_ptr, self.flags_ptr = self._connect()
            # Jill's character manager pointer sits at a fixed distance from the flags pointer
            # in bhd.exe's data (0xCF2E84 vs 0xCF2FC8).
            self.char_mgr_ptr = self.flags_ptr - hv.CHARACTER_MANAGER_BEFORE_FLAGS
            log.info("Connected to Resident Evil HD Remaster.")
            self.last_game_error = None
            return True
        except (ProcessError, GameNotReady) as exc:
            if str(exc) != self.last_game_error:
                self.last_game_error = str(exc)
                log.info("Game not available: %s", exc)
            self.conn = None
            return False

    def set_door_skip(self, enable: bool) -> str:
        """Door skip in the game's code (same patches as BhdTool, see door_skip.py)."""
        key = getattr(self.conn, "build_key", None)
        if self.conn is None or key is None:
            return "The game isn't connected."
        try:
            set_door_skip(self.conn, key, enable)
        except (DoorSkipError, ProcessError) as exc:
            # Seed test 3: right after the game starts, Steam's copy protection hasn't unpacked
            # the game's code yet, so the bytes look "unexpected". Try again in a few seconds.
            self.door_skip_retry = time.time() + 5
            if not self.door_skip_warned:
                self.door_skip_warned = True
                log.info("Door skip not possible yet (%s) - will keep trying.", exc)
            return f"Door skip couldn't be changed yet: {exc}"
        self.door_skip_pid = getattr(self.conn, "pid", None)
        self.door_skip_warned = False
        log.info("Door skip %s.", "on" if enable else "off")
        return f"Door skip {'on' if enable else 'off'}."

    def set_borderless(self, enable: bool) -> str:
        self.borderless = enable
        if enable:
            self.next_window_check = 0.0
            return ("Borderless fullscreen on. The game must be in Windowed mode (Options > Display), "
                    "ideally at your monitor's resolution.")
        return "Borderless fullscreen off." if self.window.restore() else "Borderless fullscreen off."

    def drop_game(self, why: str):
        log.info("Lost the game connection (%s). Will keep trying.", why)
        self.conn, self.last_bits, self.last_inv, self.pending_removals = None, None, None, []
        self.last_def = None

    def _ptr(self, address: int) -> int:
        return int.from_bytes(self.conn.read_bytes(address, 4), "little")

    def rockets_state_now(self):
        """(Signal Rockets in the inventory or box, any other item there) read live; None if unknown."""
        try:
            if not self.conn:
                return None
            inv = self._ptr(self.inv_ptr)
            if not inv:
                return None
            box = parse_slots(self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, (hv.ITEM_BOX_SLOTS - 2) * SLOT.size))
            ids = [iid for iid, _q in list(self._slots(inv)[:8]) + list(box) if iid]
            return SIGNAL_ROCKETS_ID in ids, any(i != SIGNAL_ROCKETS_ID for i in ids)
        except Exception:
            return None

    def inventory_empty_now(self) -> bool:
        """Jill's 8 inventory slots are all empty right now (read live; False if unknown).
        Used by the helicopter-ending check, which must work while no game is "loaded"."""
        try:
            if not self.conn:
                return False
            inv = self._ptr(self.inv_ptr)
            if not inv:
                return False
            return all(iid == 0 for iid, _ in self._slots(inv)[:8])
        except Exception:
            return False

    # ---------------------------------------------------------------- one tick
    def tick(self, received: List[Incoming]) -> Optional[set]:
        """Returns the set of detected location names whose flag is on, or None
        if no game is loaded right now."""
        self._in_tick, self._jill_cache = True, None
        try:
            return self._tick(received)
        finally:
            self._in_tick, self._jill_cache = False, None

    def _tick(self, received: List[Incoming]) -> Optional[set]:
        if not self.ensure_game():
            return None
        # While the client is disconnected the received list is empty (TessarionAM's overnight log,
        # 2026-12-20 00:45:41: with 0 "received", Barry's Magnum, the Assault Shotgun, the Lock Pick
        # and the Master Key were all taken back as extras). Nothing that compares the game against
        # the received items may run until the list has caught up with what was delivered.
        synced = len(received) >= self.state.delivered
        self._error_box_tick()
        try:
            self._flag_watch_tick()
        except Exception:
            log.debug("Flag watch failed", exc_info=True)
        ctl = getattr(self, "stalker_ctl", None)
        if ctl is not None:
            if ctl.conn is not self.conn:
                self.stalker_ctl = None            # the game restarted: its memory changes are gone
            else:
                try:
                    if not self.horde_active():        # Main Hall defence: the stalker waits
                        ctl.tick(self.current_room, paused=self._game_paused(), held=self._jill_busy())
                except Exception:
                    log.warning("Stalker tick failed", exc_info=True)
        if getattr(self, "enemy_watch", None) is not None:
            try:
                self.enemy_watch.rebind(self.conn, self.flags_ptr)
                self.enemy_watch.tick(self.current_room)
            except Exception:
                log.debug("Enemy watch failed", exc_info=True)
        if (self.door_skip and self.door_skip_pid != getattr(self.conn, "pid", None)
                and time.time() >= self.door_skip_retry):
            self.set_door_skip(True)
        if self.box_anywhere and (self.box_hotkey or self.box_button):
            down = ((bool(self.box_hotkey) and key_held(VK_CODES[self.box_hotkey]))
                    or self._game_button_down(self.box_button) or button_down(self.box_button))
            if down and not self.box_key_was_down and game_has_focus(getattr(self.conn, "pid", 0)):
                answer = self.open_item_box()
                if answer != "Opening the item box...":
                    self.notices.append(answer)
            self.box_key_was_down = down
        if self.borderless and time.time() >= self.next_window_check:
            self.next_window_check = time.time() + 2      # the game may put its border back
            try:
                self.window.ensure(getattr(self.conn, "pid", 0))
            except Exception as exc:
                log.debug("Borderless window: %s", exc)
        self._scene_saves_tick()
        try:
            inv, flags = self._ptr(self.inv_ptr), self._ptr(self.flags_ptr)
            if inv == 0 or flags == 0:          # title screen / loading
                self._autoload_tick()
                self.last_bits, self.last_inv, self.pending_removals = None, None, []
                self.as_room, self.as_armed = None, False
                self._lift_room = None           # a loaded save sets its lifts again
                self._gate_last = self._gate_copy = None
                self._kill_last = None           # a load sets many kill bits at once
                if self.mapper:
                    self.mapper.last_zone = self.mapper.last_inv = None
                return None
            stage, room = struct.unpack("<ii", self.conn.read_bytes(flags + hv.CURRENT_ROOM_OFFSET, 8))
            number = stage * 0x100 + room if 1 <= stage <= 6 and 0 <= room < 0x100 else None
            if number != self.current_room and number is not None:
                log.debug("Room: %#x %s", number, sorted(world_rooms_for_number(number)))
                if self.current_room is not None:
                    self._pos_check = (self.current_room, number, time.time() + 0.6)
                self.room_since = time.time()
                self.box_debug_triggers_due = time.time() + 1.0
                # Key Map shortcuts also unlock on Jill being seen in the room (TessarionAM,
                # 2026-12-17: the Cabin's never did - the game turns its visited flag off again;
                # the 11-10 recording, 17:50:15, +0x347.4 off on entering the Cabin)
                # - see _shortcut_seen: only in this seed's own save
            self._box_debug(flags)
            self.current_room = number
            self._door_list_check(number)
            self._door_shuffle_tick(flags, number)     # first: gives the room back to a trap / shortcut
            self._wrong_door_tick(flags, number)
            self._shortcut_tick(flags, number)
            if self.save_known_ours and self._jill_present():
                if synced:
                    self._abilities_tick(received, number)
                self._lock_tick(inv, number)
                self._knob_tick(flags)
                self._shortcut_seen(number)
                self._attic_shotgun_tick(flags, number)
                self._ammo_shown_tick()
                self._empty_launcher_tick(inv)
                self._always_there_tick()
                self._dog_gate_tick(flags, number)
                self._lift_tick(flags, number)
                if synced:
                    self._gate_tick(flags, inv, received, number)
                self._aqua_exit_tick(flags, number)
                self._heliport_door_tick(flags, inv, number)
                self._ceiling_trap_tick(flags, number)
                self._crimson_tick(flags)
                self._stalker_auto_tick(inv)
                self._enemy_rando_tick()
                if synced:
                    self._documents_tick(flags, received)
                    self._souls_tick(flags, received, number)
                    self._license_tick(inv, received, number)
                    self._hints_tick(inv, received, number)
                self._codes_tick(inv)
                self._dogs_tick(inv, flags, number)
                self._puzzles_tick(inv, number)
                self._guns_tick()
                self._titles_tick()
                self._note_tick()
            self._spider_push_tick()
            self._lab_lift_tick(number)
            self._heliport_lift_tick(inv, number)
            self._message_probe(inv, number)
            self.jill_pos = self._jill_position()
            self._check_position(number)
            try:                                # Key Map: doors you've unlocked show as ordinary doors
                table = self.conn.read_bytes(flags + UNLOCK_FLAGS, 32)
                self.unlocked_flags = frozenset(n for n in range(256) if table[n // 8] >> (n % 8) & 1)
                if self.conn.read_bytes(flags + ELECTRIC_OPEN[0], 1)[0] >> ELECTRIC_OPEN[1] & 1:
                    self.unlocked_flags |= ELECTRIC_DOORS
            except Exception:
                pass
            slots, defense = self._slots(inv), self._defense(inv)     # before the flags: see _before_pickup
            zone = self.conn.read_bytes(flags + ZONE[0], ZONE[1] - ZONE[0])
            bits = {name: bool(zone[off - ZONE[0]] >> bit & 1)
                    for name, (off, bit, _) in DETECTED_PICKUPS.items()}
            for name, alts in ALT_FLAGS.items():
                if name in bits and any(zone[o - ZONE[0]] >> b & 1 for o, b in alts):
                    bits[name] = True
            masked = self.wrong_door.masked()
            for name in masked:
                if name in bits:
                    bits[name] = False          # flags the Wrong Door Trap set: not pickups
            if self.mapper:
                picked = struct.unpack("<i", self.conn.read_bytes(inv + hv.LAST_PICKED_ITEM_OFFSET, 4))[0]
                self.mapper.update(zone, slots + virtual_slots(defense), picked=picked,
                                   rooms=world_rooms_for_number(number) if number else None)
            self.cur_inv = inv
            self._health()
            if not self._jill_present():
                # Title screen / menus / loading: the game's memory there is NOT the game you're
                # about to play (seed test 3, 2026-11-11: items "delivered" at the title screen
                # were wiped by New Game). Touch nothing until Jill is really in the game.
                self._autoload_tick()
                # the next game may be another save: check it before the door / gate fixes above write
                # to it again (2026-12-20 15:55:20: they ran on a save before its seed check)
                self.save_known_ours = False
                return None
            if self.autoloader is not None and self.autoloader.armed:
                self.autoloader.disarm("Jill is back in the game")
            self._new_game_reset(inv, number, bits)
            box_open = self._protect_records(inv)
            if box_open:
                pass                          # item box open in a save we already know: carry on
            elif not self._save_is_ours(inv, bits):
                # a save from another seed / a vanilla save: its flags would send this seed's
                # checks and deliveries would go into the wrong game (seed test 4, 02:21: 244
                # checks sent at once after loading an old Laboratory save). Do nothing at all.
                # (our changes to the game's rules go back to normal for it)
                self._documents_tick(flags, [], ours=False)
                self._souls_tick(flags, [], number, ours=False)
                self._codes_tick(inv, ours=False)
                self._dogs_tick(inv, flags, number, ours=False)
                self._puzzles_tick(inv, number, ours=False)
                self._guns_tick(ours=False)
                self._titles_tick(ours=False)
                self._map_text_off()
                self._abilities_tick([], number, ours=False)
                self._game_map_tick(ours=False)
                self._lab_timer_tick(number, ours=False)
                return None
            if self.random_start and not self.state.start_swapped:
                self._swap_start(inv, number, bits, slots)
                slots = self._slots(inv)
            if self.random_start and self.state.start_swapped:
                self._unequip_missing(inv, slots)
            self._guard(inv, bits, slots)
            start = (self.state.delivered, slots, defense)
            self._defense_tick(inv)
            if not self.horde_active() and synced:
                self._excess_weapon_tick(inv, number, received)
            if synced and not box_open and not self._menu_open(inv):
                self._restore_wrong_takebacks(inv, received)
            self._setup_start_box(inv, number, bits)
            self._start_room_tick(number, bits)
            # (the "lift only goes up once" warning is gone: the lift goes both ways now - TessarionAM
            # 2026-12-20 12:16 "Once this is fixed we can remove the warning")
            if not box_open:                  # the records may be mid-edit in the box screen
                self._check_save_marker(inv, bits)
            self.last_received = received
            self._horde_tick(inv, flags, number)
            self._game_effects_tick(number)
            horde = self.horde_active()
            if not horde:                       # Main Hall defence: items and traps wait
                self._deliver(inv, received)
                self._trap_queue_tick()
            self._infinite_ammo(inv)
            self._flush_timed_notices()
            if not horde:
                self._autosave(number)
                self._box_reminder(number)
            self._box_open_poll()
            self._box_sound_tick(inv)
            self._game_map_tick()
            self._lab_timer_tick(number)
            self.last_bits = bits
            self._spot_state(bits)
            if not horde:
                self._hide_collected(flags, bits, number, masked)
            if not horde:
                self._barry_tick(inv, number)
            self.last_inv = self._slots(inv)
            now = time.time()
            counts: Dict[int, int] = {}
            for iid, qty in self.last_inv:
                if iid:
                    counts[iid] = counts.get(iid, 0) + 1
            self.inv_hist = [h for h in self.inv_hist if h[0] >= now - PUT_BACK_WINDOW] + [(now, counts)]
            self.last_def = self._defense(inv)
            self.last_start = start
            if not horde:
                self._lost_checks_tick(flags)
            checked = {name for name, on in bits.items() if on}
            checked |= self._room_entries(flags, number)
            if not horde:
                self._map_seen_tick(flags, number)
            self._kill_watch(flags, number)
            checked |= self._boss_rush(flags, number)
            checked |= self.extra_checked
            return checked - masked
        except ProcessError as exc:
            self.drop_game(str(exc))
            return None

    def _kill_watch(self, flags: int, number: Optional[int]):
        """Playtest log (2026-11-15, test 04): every bit that turns on in the per-enemy kill table
        (+0x26C..+0x2AF) with the room it happened in, so the boss bits in data.BOSSES can be
        checked against real kills (Neptune's especially). Many bits at once = a save was loaded:
        not logged."""
        try:
            table = self.conn.read_bytes(flags + 0x26C, 0x44)
        except Exception:
            return
        old, self._kill_last = getattr(self, "_kill_last", None), table
        if old is None or len(old) != len(table):
            return
        new = [(0x26C + i, b) for i in range(len(table)) for b in range(8)
               if table[i] >> b & 1 and not old[i] >> b & 1]
        if not new or len(new) > 8:
            return
        from ..data import BOSSES
        names = {(off, bit): name for name, _room, (off, bit), _req in BOSSES}
        for off, bit in new:
            boss = names.get((off, bit))
            log.info("Kill table: +%#x.%d on in room %s%s.", off, bit,
                     f"{number:#x}" if number is not None else "?", f" ({boss})" if boss else "")

    def _boss_rush(self, flags: int, number: Optional[int]) -> set:
        """Boss Rush (option boss_rush; all seven kill bits confirmed in TessarionAM's seed, 2026-11-15): each boss's bit in the per-enemy kill table
        (data.BOSSES). When all seven are on, the Boss Rush check is sent; it holds the Signal
        Rockets. The bits are saved with the game, so this is read again every tick."""
        if not self.boss_rush:
            return set()
        from ..data import BOSSES, BOSS_RUSH_LOCATION
        try:
            table = self.conn.read_bytes(flags + 0x26C, 0x44)          # +0x26C..+0x2AF
        except Exception:
            return set()
        dead = {name: bool(table[off - 0x26C] >> bit & 1) for name, _room, (off, bit), _req in BOSSES}
        # The game switches the Tyrant's bit off again in the last scene; without this, beating another boss after him
        # could never finish the Boss Rush (found in the log of 2026-12-24)
        if not dead["Tyrant Defeated"]:
            from .stalker import TYRANT_OVER
            dead["Tyrant Defeated"] = bool(self.conn.read_bytes(flags + TYRANT_OVER[0], 1)[0] >> TYRANT_OVER[1] & 1)
        for name, on in dead.items():
            if on and self.bosses_dead.get(name) is False:
                left = sum(1 for v in dead.values() if not v)
                log.info("Boss Rush: %s (%d left).", name, left)
                # the boss's name in red (TessarionAM, 2026-12-16)
                self.notices.append(([("Boss Rush: ", None), (name.replace(" Defeated", ""), BOSS_RED),
                                      (" defeated! " + (f"{left} to go." if left else
                                                        "All seven - the Signal Rockets are coming."), None)],
                                     "info"))
        self.bosses_dead = dead
        return {BOSS_RUSH_LOCATION} if all(dead.values()) else set()

    def bosses_status(self) -> List[str]:
        from ..data import BOSSES
        return [f"{name.replace(' Defeated', '')}: {'Dead' if self.bosses_dead.get(name) else 'Alive'}"
                for name, *_rest in BOSSES]

    BARRY = "Main Hall - Acid Shells (Barry)"

    def _barry_tick(self, inv: int, number: Optional[int]):
        """Barry gives Jill six Acid Shells in the Main Hall. His scene sets no pickup flag, so: the shells she carries (in the
        Grenade Launcher too) go up by exactly six, nothing else changes, no box or menu or load in between. They are
        taken back like any pickup's own item, and the check is sent."""
        shells, loaded, given = 19, 8, 6
        slots, played = self._slots(inv)[:8], struct.unpack("<f", self.conn.read_bytes(inv + PLAY_TIME, 4))[0]
        was, self._barry = getattr(self, "_barry", None), (slots, played, self.state.delivered)
        byte, bit, _item = DETECTED_PICKUPS[self.BARRY]
        flags = self._ptr(self.flags_ptr)
        if self.conn.read_bytes(flags + byte, 1)[0] >> bit & 1:      # picked up from the floor (barry_shells.py), or had
            return
        if self._box_ui_open() or self._menu_open(inv) or not self._jill_present():
            self._barry = None
            return
        if was is None or number != 0x106 or self.BARRY not in self.seed_checks:
            return
        before, then, delivered = was
        total = lambda some: sum(q for i, q in some if i in (shells, loaded))
        rest = lambda some: sorted(x for x in some if x[0] not in (shells, 0))
        if delivered != self.state.delivered or not then <= played <= then + 600 or total(slots) != total(before) + given or rest(slots) != rest(before):
            return
        base = inv + hv.INVENTORY_SLOTS_OFFSET
        for i, (old, new) in enumerate(zip(before, slots)):
            if old != new:
                self.conn.write_bytes(base + i * SLOT.size, SLOT.pack(*old))
        self._barry = (self._slots(inv)[:8], played, delivered)
        self.extra_checked.add(self.BARRY)
        now = self.conn.read_bytes(flags + byte, 1)[0]
        self.conn.write_bytes(flags + byte, bytes([now | 1 << bit]))
        log.info("Barry's Acid Shells: taken back, the check is sent.")

    def _lost_checks_tick(self, flags: int):
        """What the game has taken away for good (data.LOST_CHECKS) sends its checks. Read from the game's own flags, so
        it also counts when the client wasn't running at that moment."""
        from ..data import LOST_CHECKS
        for (byte, bit), names in LOST_CHECKS.items():
            if self.conn.read_bytes(flags + byte, 1)[0] >> bit & 1 and not self.extra_checked.issuperset(names):
                self.extra_checked.update(names)
                log.info("Gone from the game, sent: %s.", ", ".join(names))

    def _dogs_tick(self, inv: int, flags: int, room, ours: bool = True):
        """dog_statues: this seed's directions, the diary while the menu is open, the signpost in its room."""
        from .dog_statues import ROOM, VANILLA, DogStatues
        want = self.dog_statues if ours and self.dog_statues else VANILLA
        dogs = self._hook("Dog statues", DogStatues, want is not VANILLA)
        if dogs is None:
            return
        try:
            dogs.set_ways(want)
        except Exception as exc:
            if getattr(self, "_dogs_warned", None) is not self.conn:
                self._dogs_warned = self.conn
                log.warning("Dog statues couldn't be set: %s", exc)
            return
        try:
            if want is not VANILLA and self._menu_open(inv):
                dogs.write_diary()
            elif want is not VANILLA and room == ROOM:
                dogs.write_sign(self.dog_sign)
        except Exception:
            log.debug("Dog statue texts failed", exc_info=True)

    def _puzzles_tick(self, inv: int, room, ours: bool = True):
        """random_puzzles (knights, clock, gallery, books): this seed's answers in the game, and in their files while the menu is open."""
        from . import armor_room, books, clock, gallery
        from .file_hints import FileHints, clock_text, knights_text
        from ..data import CLOCK_FILE, KNIGHTS_FILE
        want = self.puzzles if ours else {}
        for key, name, cls, give, own in (
                ("knights", "Armor Room", armor_room.ArmorRoom, "set_order", armor_room.VANILLA),
                ("clock", "Dining Room clock", clock.Clock, "set_hands", clock.VANILLA),
                ("books", "Room 003", books.Books, "set_order", books.VANILLA),
                ("gallery", "Large Gallery", gallery.Gallery, "set_colours", gallery.VANILLA)):
            # made in every game: a seed without the puzzle, or another save, gets the game's own back
            hook = self._hook(name, cls, True)
            if hook is None or getattr(self, f"_warned_{key}", None) is self.conn:
                continue
            try:
                getattr(hook, give)(want.get(key) or own)
            except Exception as exc:
                setattr(self, f"_warned_{key}", self.conn)
                log.log(logging.WARNING if key in want else logging.DEBUG, "%s couldn't be set: %s", name, exc)
        texts = self._hook("Hint files", FileHints, bool(want))
        if texts is None or not want:
            return
        try:
            if self._menu_open(inv):
                texts.write_answers({f: t(want[k]) for k, f, t in (("knights", KNIGHTS_FILE, knights_text),
                                                                   ("clock", CLOCK_FILE, clock_text)) if k in want})
            elif room == clock.ROOM and "clock" in want:
                texts.write_room(room, clock.PICTURE, "the picture", clock.picture_text(self.clock_picture))
        except Exception:
            log.debug("Puzzle texts failed", exc_info=True)

    BEHIND_THE_DOGS, DOG_GATE = 0x312, (0x225, 4)         # Small Headstone Area; flag (1, 0x4C) = the gate is open

    def _dog_gate_tick(self, flags: int, room):
        """Coming from the Cabin's side the switches are behind the closed gate: once Jill is past it, it is open."""
        if room != self.BEHIND_THE_DOGS or self.wrong_door.active:
            return
        byte, bit = self.DOG_GATE
        now = self.conn.read_bytes(flags + byte, 1)[0]
        if not now >> bit & 1:
            self.conn.write_bytes(flags + byte, bytes([now | 1 << bit]))
            log.info("Muddy Path: the dogs' gate is open, Jill came from the other side.")

    def _swap_start(self, inv: int, room: Optional[int], bits: Dict[str, bool], slots):
        """Random starting inventory: on a brand-new game (Main Hall, nothing picked up, exactly
        the vanilla Handgun + Combat Knife), take those two away once per seed. The two random
        starting items arrive as normal starting items. EXPERIMENTAL (needs an in-game test)."""
        fresh = (room == START_ROOM_NUMBER and not any(bits.values())
                 and [tuple(s) for s in slots[:2]] == VANILLA_START
                 and all(tuple(s) == EMPTY for s in slots[2:8]))
        if not fresh:
            return
        for i, expected in enumerate(VANILLA_START):
            addr = inv + hv.INVENTORY_SLOTS_OFFSET + i * SLOT.size
            if SLOT.unpack(self.conn.read_bytes(addr, SLOT.size)) == expected:
                self.conn.write_bytes(addr, SLOT.pack(*EMPTY))
        eq = inv + EQUIPPED_SLOT_OFFSET
        if SLOT.unpack(self.conn.read_bytes(eq, SLOT.size))[0] == VANILLA_START[0][0]:
            self.conn.write_bytes(eq, SLOT.pack(*EMPTY))       # unequip the removed Handgun
        self.state.start_swapped = True
        self.swapped_this_run = True
        self.state_file.save(self.state)
        log.info("Random starting inventory: took the Handgun and Combat Knife; your 2 starting items follow.")
        self.notices.append("Your Handgun and Knife are now in the multiworld - 2 random items instead!")

    def _unequip_missing(self, inv: int, slots):
        """The equipped weapon (+0x80 id, +0x84 loaded ammo; confirmed with hd_equip_watch
        2026-11-11) is always also in an inventory slot in the normal game. After the random
        start took the Handgun away, the game could still show it in Jill's hands - so if the
        equipped item isn't in her inventory any more, unequip it."""
        eq = inv + EQUIPPED_SLOT_OFFSET
        eid, eqty = SLOT.unpack(self.conn.read_bytes(eq, SLOT.size))
        if eid and all(sid != eid for sid, _ in slots[:8]):
            self.conn.write_bytes(eq, SLOT.pack(*EMPTY))
            log.info("Unequipped item %d: it isn't in Jill's inventory any more.", eid)
            eid = 0
        if eid == 0:
            self._drop_held_weapon(inv, slots)

    def _drop_held_weapon(self, inv: int, slots):
        """Nothing is equipped, but Jill may still hold (or look like she holds) a weapon: the
        game only changes her weapon when the inventory menu closes after a change. We do what
        the menu does on unequip (v0.9.8, see _unarm_step), with the menu closed, after 2 s in the
        room, and only while Jill can move. Done when she holds a weapon that isn't in her
        inventory, and once right after the random start swap (same client run)."""
        if self.unarm:
            self._unarm_step()
            return
        now = time.time()
        if now < self.next_drop_try or now - self.room_since < 2.0:
            return
        obj = self._jill()
        if not obj:
            return
        held = self._u32(obj + JILL_HELD_WEAPON)
        stray = held != 0 and not any(0 < sid < len(WEAPON_KIND) and WEAPON_KIND[sid] == held for sid, _ in slots[:8])
        # 2026-11-15 (TessarionAM: Jill T-posed for a second when the client connected to a save
        # mid-game): the menu-style put-away also ran once per client run with nothing to fix. Now
        # only for a weapon she holds that isn't in her inventory, or straight after the random
        # start took the Handgun away (in this client run).
        if not stray and (self.unarmed_once or not self.swapped_this_run):
            return
        menu = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4) + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        if menu[0] & 0x1000 or menu[1] != 0:
            return                                      # inventory menu open
        self.next_drop_try = now + 5
        self.unarm = {"phase": "find", "since": now, "held": held, "stray": stray}
        self._unarm_step()

    def _unarm_step(self):
        """The inventory menu's own unequip, one game call per step (each on the game's thread):
          1. find the weapon archive loader (find_object, as menu 0x549B3F);
          2. switch the weapon archive to "empty hands" (weapon_arc(0, Jill+0x1580), as menu
             0x549B06 - Jill goes to a neutral pose, wep11 starts loading);
          3. poll loader_ready on loader +0x358 and +0x390 until both are done (as menu 0x549B5C);
          4. queue the weapon change (queue_weapon(0, 0), as menu 0x549BC1).
        v0.9.6/v0.9.7 skipped 1-3, so the game had to load pl01_2w01 (in wep11) from a loose file
        and crashed ("Failed open file ...pl01_2w01.lmt", seed test 6). Steps 1, 2 and 4 only run
        while Jill can move. Gives up after UNARM_TIMEOUT s."""
        st = self.unarm
        saver = self._ensure_hook()
        if saver is None or time.time() - st["since"] > UNARM_TIMEOUT:
            log.warning("Couldn't put Jill's weapon away (step %s) - it will be tried again.", st["phase"])
            self.unarm = None
            return
        if not saver.call_ready():
            return                                       # the last step hasn't run yet
        try:
            phase = st["phase"]
            if phase == "find":
                objects = self._u32(saver.address("object_list"))
                if objects:
                    saver.request_call("find_object", objects, (saver.address("weapon_object_class"),), in_control=True)
                    st["phase"] = "found"
            elif phase == "found":
                obj, jill = saver.call_result(), self._jill()
                if not obj or not jill:
                    st["phase"] = "find"
                    return
                st["obj"] = obj
                saver.request_call("weapon_arc", obj + 0x50, (0, self._u32(jill + JILL_VARIANT)), in_control=True)
                st["phase"] = "loading"
            elif phase == "loading":
                saver.request_call("loader_ready", st["obj"] + 0x358)
                st["phase"] = "ready1"
            elif phase == "ready1":
                if saver.call_result() & 0xFF:
                    saver.request_call("loader_ready", st["obj"] + 0x390)
                    st["phase"] = "ready2"
                else:
                    st["phase"] = "loading"
            elif phase == "ready2":
                jill = self._jill()
                if saver.call_result() & 0xFF and jill:
                    saver.request_call("queue_weapon", jill, (0, 0), in_control=True)
                    st["phase"] = "queued"
                else:
                    st["phase"] = "loading"
            elif phase == "queued":
                self.unarm = None
                self.unarmed_once = True
                if st["stray"]:
                    log.info("Jill was still holding weapon type %d with nothing equipped - put it away "
                             "(the same way the inventory menu does).", st["held"])
                else:
                    log.info("Random start: made sure Jill's hands are empty (nothing equipped).")
        except (AutosaveError, ProcessError) as exc:
            log.warning("Couldn't put the held weapon away: %s", exc)
            self.unarm = None

    def _map_seen_tick(self, flags: int, number: Optional[int]) -> None:
        """TessarionAM 2026-12-20 13:20: "I do want the parts of the map that you have visited to
        always show that you have been in there." Every room Jill has been in on this seed (any save)
        is kept in the state file; a loaded save missing a room's "visited" flag gets it back."""
        if number is None or not self._jill_present():
            return
        wd = getattr(self, "wrong_door", None)
        if wd is not None and getattr(wd, "s", None):
            return              # a Wrong Door Trap visit isn't a real visit (its flags are put back)
        seen = self.state.map_seen
        if number not in seen and room_visited_flag(number):
            seen.append(number)
            self.state_file.save(self.state)
        block = getattr(self, "visited_block", None)
        if not block:
            return
        fixed = []
        for room in seen:
            pos = room_visited_flag(room)
            if not pos:
                continue
            off, bit = pos
            if not (VISITED[0] <= off < VISITED[1]):
                continue
            if not block[off - VISITED[0]] >> bit & 1:
                cur = self.conn.read_bytes(flags + off, 1)[0]
                self.conn.write_bytes(flags + off, bytes([cur | (1 << bit)]))
                fixed.append(room)
        if fixed:
            self.visited_block = self.conn.read_bytes(flags + VISITED[0], VISITED[1] - VISITED[0])
            log.info("Map: %d visited room(s) put back on the map (%s).", len(fixed),
                     ", ".join(f"{r:#x}" for r in fixed[:12]))

    def _room_entries(self, flags: int, number: Optional[int]) -> set:
        """ "First Visit" checks. Verified rooms use the game's saved "room visited" flag (works
        after reloads and for rooms entered while the client was closed); other rooms use the
        live room number, and we log whether their predicted flag agrees so it can be verified."""
        visited = self.conn.read_bytes(flags + VISITED[0], VISITED[1] - VISITED[0])
        self.visited_block = visited
        # Key Map shortcuts unlock with their room's visited flag (from this same read)
        self.shortcuts_unlocked = frozenset(
            name for name, (room, _f) in SHORTCUTS.items()
            if room in self.state.rooms_seen
            or (room not in SEEN_ONLY_SHORTCUTS
                and (lambda o, b: VISITED[0] <= o < VISITED[1] and visited[o - VISITED[0]] >> b & 1)(*room_visited_flag(room))))
        if self._room_flags_for is not self.room_checks:
            # the rooms' flag positions, worked out once (were recalculated every tick)
            self._room_flags = [(nb, name) + room_visited_flag(nb) for nb, name in self.room_checks.items()]
            self._room_flags_for = self.room_checks
        out = set()
        for room_nb, name, off, bit in self._room_flags:
            flag_on = bool(visited[off - VISITED[0]] >> bit & 1)
            if room_nb in ROOM_VISITED_VERIFIED:
                if flag_on:
                    out.add(name)
            elif room_nb == number and self._jill_present():
                # live method: only while Jill is actually in the game - at the title screen the
                # game also reports the Main Hall (seed test 1, 2026-11-11)
                out.add(name)
                if flag_on and room_nb not in self.flag_confirmed:
                    self.flag_confirmed.add(room_nb)
                    log.info("Room flag check: %s's predicted visited flag +%#x.%d is ON - matches.",
                             name, off, bit)
        return out

    # ------------------------------------------------------- health, traps, Death Link
    def _hp(self, obj: int) -> Tuple[int, int]:
        return struct.unpack("<ii", self.conn.read_bytes(obj + hv.JILL_HEALTH_OFFSET, 8))

    def _death_snapshot(self, obj: int):
        """Research log for the Death Link "kill" bug (2026-11-15): Jill's object +0x1400..+0x15FF
        at the moment of a death and 0.5 s / 2 s later - for a real death and for a Death Link kill -
        so the field that starts the death animation can be found by comparing the two."""
        snaps = getattr(self, "_death_snaps", None)
        if not snaps or time.time() < snaps[0][0]:
            return
        _due, label = snaps.pop(0)
        try:
            raw = self.conn.read_bytes(obj + 0x1400, 0x200)
        except Exception:
            return
        log.debug("Death research %s: Jill+0x1400 %s", label, raw.hex())

    def _set_hp(self, obj: int, hp: int):
        self.conn.write_bytes(obj + hv.JILL_HEALTH_OFFSET, struct.pack("<i", hp))

    def _health(self):
        """Notice Jill dying (Death Link out) and apply received Death Links (Death Link in)."""
        obj = self._jill()
        if not obj:
            self.last_hp = None
            return
        hp, mx = self._hp(obj)
        if (self.last_hp is not None and self.last_hp > 0 and hp <= 0 and self.horde_active()):
            # Main Hall defence: no DeathLink; the autosave made at its start loads by itself
            self.horde.died()
            self.last_hp = hp
            self.as_room, self.as_armed, self.last_load_time = None, False, time.time()
            self._arm_autoload(force=True)
            return
        if self.last_hp is not None and self.last_hp > 0 and hp <= 0 and time.time() >= self.ignore_death_until:
            self.jill_died = True
            self.as_room, self.as_armed, self.last_load_time = None, False, time.time()
            log.info("Jill died.")
        if self.last_hp is not None and self.last_hp > 0 and hp <= 0:
            if self.save_known_ours:
                self.state.deaths += 1
                self.state_file.save(self.state)
            self._arm_autoload()                 # any death, Death Link ones included
            ours = time.time() < self.ignore_death_until
            now = time.time()
            self._death_snaps = [(now, f"{'Death Link kill' if ours else 'real death'} t+0.0"),
                                 (now + 0.5, "t+0.5"), (now + 2.0, "t+2.0")]
        self._death_snapshot(obj)
        self.last_hp = hp
        if self.deaths_to_apply and self.horde_active():      # not in the Main Hall defence: it waits
            if not getattr(self, "_death_waits", False):
                self._death_waits = True
                self.notices.append("A Death Link waits until the Main Hall defence is over.")
            return
        self._death_waits = False
        if self.deaths_to_apply and hp > 0 and mx > 0:
            self.deaths_to_apply -= 1
            if self.death_link_kill:
                new = 0
            else:
                new = max(1, min(hp - 1, below_next_state(hp, mx)))   # exactly one health state down
            self.ignore_death_until = time.time() + 15   # a death we caused isn't sent back
            self._set_hp(obj, new)
            self.last_hp = new
            if new <= 0:
                # our own write doesn't go through the "health reached 0" check above
                now = time.time()
                self._death_snaps = [(now, "Death Link kill t+0.0"), (now + 0.5, "t+0.5"), (now + 2.0, "t+2.0")]
                self._arm_autoload()
            log.info("Death Link: Jill's health %d -> %d.", hp, new)
            self.notices.append("Death Link! Jill " + ("dies." if new <= 0 else "loses a health state."))

    # ------------------------------------------------------- starting box, autosave
    def _vanilla_box_slots(self, inv: int):
        """(spray slot, ribbon slot) if the item box is exactly a new game's box, else None."""
        data = self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, SAVE_MARKER_SLOT * SLOT.size)
        used = [(i, SLOT.unpack_from(data, i * SLOT.size)) for i in range(SAVE_MARKER_SLOT)]
        used = [(i, s) for i, s in used if s[0] != 0]
        if len(used) != 2:
            return None
        spray = [i for i, s in used if s[0] == VANILLA_BOX_SPRAY]
        ribbon = [i for i, s in used if tuple(s) == VANILLA_BOX_RIBBON]
        if len(spray) != 1 or len(ribbon) != 1:
            return None
        return spray[0], ribbon[0]

    def _box_ui_open(self) -> bool:
        """The item box screen is up (menu object [[0xCF30D8]+0x40] +0x60A0 = 5, BOXDEBUG log)."""
        try:
            root = self._u32(self.flags_ptr - 0x00CF2FC8 + 0x00CF30D8)
            menu = self._u32(root + 0x40) if root else 0
            return bool(menu) and self._u32(menu + 0x60A0) == 5
        except Exception:
            return False

    def _protect_records(self, inv: int) -> bool:
        """The last two box slots hold the client's records (seed tag, delivery count) and look empty
        in the box screen, so the player can put an item there (seed test 5: the Grenade Launcher,
        Stone Ring and a mask sat there and the sort never moved them). When the box screen closes,
        move any item out of those two slots into a free slot and write the records back.
        Returns True while the box screen is open in a save already known to be ours (the seed
        check waits until it closes, so an item put there doesn't look like a foreign save)."""
        if self._box_ui_open():
            self.box_ui_was_open = True
            return self.save_known_ours
        if not self.box_ui_was_open:
            return False
        self.box_ui_was_open = False
        if not self.save_known_ours:
            return False
        base = inv + hv.ITEM_BOX_OFFSET
        for idx in (SEED_TAG_SLOT, SAVE_MARKER_SLOT):
            iid, qty = SLOT.unpack(self.conn.read_bytes(base + idx * SLOT.size, SLOT.size))
            if iid == 0:
                continue
            data = self.conn.read_bytes(base, SEED_TAG_SLOT * SLOT.size)
            free = next((i for i in range(SEED_TAG_SLOT) if SLOT.unpack_from(data, i * SLOT.size) == EMPTY), None)
            if free is None:
                log.warning("Item %d is in box slot %d (the client's record slot) and the box is full.", iid, idx + 1)
                self.notices.append(f"Box slot {idx + 1} must stay empty - make room in the box.")
                continue
            self.conn.write_bytes(base + free * SLOT.size, SLOT.pack(iid, qty))
            self.conn.write_bytes(base + idx * SLOT.size, SLOT.pack(0, 0))
            log.info("Moved item %d x%d out of box slot %d (kept for the client's records) to slot %d.",
                     iid, qty, idx + 1, free + 1)
            if idx == SEED_TAG_SLOT and self.seed_tag:
                self.conn.write_bytes(self._tag_address(inv), SLOT.pack(0, self.seed_tag))
            else:
                self._write_marker(inv)
            self.box_sort_due = time.time()           # and tidy it into place
        # 2026-12-16 19:08 (TessarionAM): an item put in slot 255 and taken out again before the box
        # closed leaves the slot EMPTY - the game wipes our record with it, and the save then looked
        # like another seed's (slot 256 emptied the same way would read "0 items delivered" and
        # everything would arrive again). The save is ours (checked above), so write both back.
        if self.seed_tag and SLOT.unpack(self.conn.read_bytes(self._tag_address(inv), SLOT.size)) == EMPTY:
            self.conn.write_bytes(self._tag_address(inv), SLOT.pack(0, self.seed_tag))
            log.info("Box slot 255 was emptied in the box screen: this seed's tag written back.")
        mid, count = SLOT.unpack(self.conn.read_bytes(self._marker_address(inv), SLOT.size))
        if mid == 0 and count != self.state.delivered:
            self.conn.write_bytes(self._marker_address(inv), SLOT.pack(0, self.state.delivered))
            log.info("Box slot 256 was emptied in the box screen: the delivery record (%d) written back.",
                     self.state.delivered)
        return False

    def _move_out_of_tag_slot(self, inv: int, iid: int, qty: int) -> bool:
        """Put the item found in box slot 255 into the first free box slot (not 255/256)."""
        base = inv + hv.ITEM_BOX_OFFSET
        data = self.conn.read_bytes(base, SEED_TAG_SLOT * SLOT.size)
        free = next((i for i in range(SEED_TAG_SLOT) if SLOT.unpack_from(data, i * SLOT.size) == EMPTY), None)
        if free is None:
            return False
        self.conn.write_bytes(base + free * SLOT.size, SLOT.pack(iid, qty))
        return True

    def _tag_address(self, inv: int) -> int:
        return inv + hv.ITEM_BOX_OFFSET + SEED_TAG_SLOT * SLOT.size

    def _save_is_ours(self, inv: int, bits: Dict[str, bool]) -> bool:
        """Is the loaded game this seed's? Box slot 255 holds {0, seed tag} (written by us).
        A game with nothing picked up yet (New Game keeps the old box records) is ours and
        gets the tag.
        Anything else - another seed's tag, an item in slot 255, or an untagged save with things
        picked up (even with a delivery record) - is someone else's save: /adopt overrides."""
        if not self.seed_tag:
            self.save_known_ours = True
            return True
        tag_id, tag = SLOT.unpack(self.conn.read_bytes(self._tag_address(inv), SLOT.size))
        if (tag_id, tag) == (0, self.seed_tag):
            self.foreign_save = False
            self.save_known_ours = True
            self.foreign_since = 0.0
            return True
        mid, mcount = SLOT.unpack(self.conn.read_bytes(self._marker_address(inv), SLOT.size))
        why = None
        if self.adopt_save:
            self.adopt_save = False
        elif not any(bits.values()):
            pass        # nothing picked up yet (e.g. New Game, which keeps the old box records): ours
        elif tag_id != 0:
            # 2026-12-22 (TessarionAM: players, and he once, got this with the right save): an item
            # stored in box slot 255 (it looks empty in the box screen) while the client wasn't
            # watching - not running yet, or before the box screen closed - is saved over the tag.
            # The delivery record in slot 256 survives. It's this seed's save if that record is
            # this seed's (0 < n <= items received here) and every pickup in the save is a check
            # this seed has already sent: then the item is moved out and the tag written back.
            on = {n for n, v in bits.items() if v}
            if (mid == 0 and 0 < mcount <= self.state.delivered and self.server_checked
                    and on <= self.server_checked):
                if self._move_out_of_tag_slot(inv, tag_id, tag):
                    self.conn.write_bytes(self._tag_address(inv), SLOT.pack(0, self.seed_tag))
                    log.info("Box slot 255 held item %d x%d over this seed's tag; the save's record "
                             "(%d received) and pickups match this seed, so the item was moved to a "
                             "free slot and the tag written back.", tag_id, tag, mcount)
                    self.foreign_save = False
                    self.save_known_ours = True
                    self.foreign_since = 0.0
                    return True
            why = (f"item box slot 255 holds an item ({tag_id} x{tag}) where the client keeps this "
                   "seed's tag")
        elif tag != 0:
            why = "it was played with a different seed"
        else:
            # 2026-11-14 (TessarionAM): an untagged save with a delivery record used to count as
            # "this seed, older client". A save from an earlier seed passed that way and sent its
            # 30 old pickups as checks. Every save of a current seed is tagged when it's first
            # loaded or started, so an untagged save with pickups is another seed's: /adopt.
            why = ("it has no tag from this seed (made by an older client or another seed)"
                   + (f"; its record says {mcount} items received" if mid == 0 and mcount else ""))
        if why is None:
            self.conn.write_bytes(self._tag_address(inv), SLOT.pack(0, self.seed_tag))
            log.info("This save now belongs to this seed (tag %d written to box slot 255).", self.seed_tag)
            self.foreign_since = 0.0
            self.foreign_save = False
            self.save_known_ours = True
            return True
        now = time.time()
        # 2026-12-22: a read while a save is still loading can see half of one game and half of
        # another (2026-12-20 15:55:20 - the warning, then the next save loaded fine). The client
        # still does nothing with the save until it passes, but only says so once the same answer
        # has held for FOREIGN_SETTLE seconds.
        if not self.foreign_since:
            self.foreign_since = now
        self.save_known_ours = False
        if now - self.foreign_since < FOREIGN_SETTLE:
            return False
        if not self.foreign_save or now >= self.foreign_notice_at:
            log.warning("This save isn't from this seed (%s). The client does nothing with it - no "
                        "checks, no items. Load this seed's save, or start a new game. If it really "
                        "is this seed's save, type /adopt.", why)
            self.notices.append("This save isn't from this seed - load the right save (or /adopt).")
            self.foreign_notice_at = now + 30
        self.foreign_save = True
        self.save_known_ours = False
        return False

    def _new_game_reset(self, inv: int, room: Optional[int], bits: Dict[str, bool]):
        """A NEW game (Main Hall, nothing picked up, the untouched new-game item box) has none of
        your received items - but the game leaves the old delivery record in box slot 256
        (seed test 3). So: forget it, and send everything again (starting items included)."""
        if room != START_ROOM_NUMBER or any(bits.values()) or self._vanilla_box_slots(inv) is None:
            self.fresh_handled = False
            return
        if self.fresh_handled:                 # already reset for this new game
            return
        self.fresh_handled = True
        st = self.state
        if st.deaths:                            # a new run: the tracker counts from 0
            st.deaths = 0
            self.state_file.save(st)
        if st.start_room_done:                   # a new game: the start room jump happens again
            st.start_room_done = False
            self.state_file.save(st)
        mid, mcount = SLOT.unpack(self.conn.read_bytes(self._marker_address(inv), SLOT.size))
        if st.delivered == 0 and not st.start_swapped and (mid, mcount) == (0, 0):
            return
        log.info("New game started - sending all %d received item(s) again.", st.delivered)
        if st.delivered:
            self.notices.append("New game: your received items are on their way.")
        st.delivered, st.pending, st.start_swapped = 0, None, False
        self.state_file.save(st)
        if mid == 0:
            self.conn.write_bytes(self._marker_address(inv), SLOT.pack(0, 0))
        self.as_armed, self.last_load_time = False, time.time()

    def _setup_start_box(self, inv: int, room: Optional[int], bits: Dict[str, bool]):
        """New game: the item box holds exactly a First Aid Spray and 3 Ink Ribbons. Replace the
        spray with the seed's random item and the ribbons with 99 Ink Ribbons (or, with autosave
        on, a second random item). Only that exact vanilla box is touched, so it never repeats."""
        if len(self.start_box) != 2 or room != START_ROOM_NUMBER or any(bits.values()):
            return
        found = self._vanilla_box_slots(inv)
        if found is None:
            return
        for i, new in zip(found, self.start_box):
            self.conn.write_bytes(inv + hv.ITEM_BOX_OFFSET + i * SLOT.size, SLOT.pack(*new))
        log.info("New game: item box set up with %s and %s.", self.start_box[0], self.start_box[1])

    def _ensure_hook(self):
        """Install the game-thread routine (autosave + game function calls) once per game process."""
        pid = (id(self.conn), getattr(self.conn, "pid", None))    # one install per game process
        if self.autosaver_pid == pid:
            return self.autosaver
        if getattr(self.conn, "module_base", 0) is None:
            return None                                  # the game has just closed
        self.autosaver_pid, self.autosaver, self.as_deadline = pid, None, None
        try:
            key = getattr(self.conn, "build_key", None) or "hd_6699874012183562949"
            saver = self.autosaver_factory(self.conn, key)
            saver.install()
            self.autosaver = saver
            log.info("Game-thread routine ready%s.",
                     f", working through another hook at {saver.chained_to:#010x} (BhdTool or an older client)"
                     if getattr(saver, "chained_to", None) else "")
        except (AutosaveError, ProcessError) as exc:
            log.warning("Autosave / unequip are off for this game session: %s", exc)
            self.notices.append("Autosave couldn't start - see the client log.")
        return self.autosaver

    # ---------------------------------------------------------------- research (2026-12-16)
    FLAG_WATCH_SPAN = (0x200, 0x340)        # story, pickup, kill and door-unlock flags

    def _flag_on(self, offset: int, bit: int) -> bool:
        flags = self._ptr(self.flags_ptr)
        return bool(flags) and bool(self.conn.read_bytes(flags + offset, 1)[0] >> bit & 1)

    def research_flag(self, offset: int, bit: int, value) -> str:
        flags = self._ptr(self.flags_ptr)
        if not flags or not 0 <= bit <= 7 or not 0 <= offset < 0x1000:
            return "No game loaded, or that isn't a flag (offset 0..0xfff, bit 0..7)."
        byte = self.conn.read_bytes(flags + offset, 1)[0]
        if value in ("on", "off"):
            new = byte | (1 << bit) if value == "on" else byte & ~(1 << bit)
            self.conn.write_bytes(flags + offset, bytes([new]))
            log.info("Research: set +%#x bit %d %s.", offset, bit, value)
            byte = self.conn.read_bytes(flags + offset, 1)[0]
        return f"+{offset:#x} bit {bit} is {'ON' if byte >> bit & 1 else 'off'} (room {self.current_room or 0:#x})."

    def research_files(self) -> str:
        """Research (2026-12-18, TessarionAM has the Researcher's Will but its check never sent):
        every bit of the file flags +0x318..+0x31B that is on, with the file it's mapped to."""
        from ..data import FILE_CHECKS
        flags = self._ptr(self.flags_ptr)
        if not flags:
            return "No game loaded."
        mapped = {(off, bit): name for _room, name, off, bit in FILE_CHECKS}
        raw = self.conn.read_bytes(flags + 0x318, 4)
        on = [(0x318 + i, b) for i in range(4) for b in range(8) if raw[i] >> b & 1]
        lines = [f"+{o:#x} bit {b}: {mapped.get((o, b), 'NOT MAPPED')}" for o, b in on]
        missing = [name for (o, b), name in mapped.items() if (o, b) not in on]
        log.info("Research: file flags on: %s | mapped but off: %s", "; ".join(lines), ", ".join(missing))
        return "File flags on:\n  " + "\n  ".join(lines or ["(none)"])

    def set_enemy_watch(self, on: bool) -> str:
        """Research (2026-12-17): read-only enemy watch, see client/enemy_watch.py."""
        if not on:
            self.enemy_watch = None
            return "Enemy watch off."
        if not self.conn or not self.flags_ptr:
            return "Start the game first."
        from .enemy_watch import EnemyWatch
        self.enemy_watch = EnemyWatch(self.conn, self.flags_ptr)
        return "Enemy watch on: enemies in each room go to the client log (read-only)."

    def enemy_report(self) -> str:
        if not self.conn or not self.flags_ptr:
            return "Start the game first."
        from .enemy_watch import EnemyWatch
        watch = getattr(self, "enemy_watch", None) or EnemyWatch(self.conn, self.flags_ptr)
        return watch.report(self.current_room, "/enemies")

    def _game_paused(self) -> bool:
        """For the stalker's clock: True while the inventory, map, files or item box are open, or
        while the game's own play-time clock stands still (pause menu, loading, cutscenes).
        Play time: float at game state +0xE474C ("mPlayTime", the game's own property table at
        0x4ED3AA). It only counts once it has been seen moving, so a wrong guess can't freeze
        the stalker for good."""
        try:
            inv = self._ptr(self.inv_ptr)
            if not inv:
                return True
            if self._menu_open(inv):
                return True
            t = self.conn.read_bytes(inv + PLAY_TIME, 4)
        except Exception:
            return False
        now = time.time()
        last = getattr(self, "_play_time", None)
        if last is None or t != last[0]:
            if last is not None and not getattr(self, "_play_time_ok", False):
                self._play_time_ok = True
                log.info("Play-time clock found (+%#x) - the stalker pauses with the game.", PLAY_TIME)
            self._play_time = (t, now)
            return False
        return bool(getattr(self, "_play_time_ok", False)) and now - last[1] > 1.5     # it may only tick once a second

    def _enemy_rando_tick(self):
        """Enemy randomiser (0.9.36, client/enemy_rando.py): installed once per game start."""
        if not self.enemy_seed or not self.conn:
            return
        rando = self.enemy_rando
        if rando is None or rando.conn is not self.conn:
            self.enemy_rando = None
            if self._enemy_rando_failed is self.conn:
                return
            from .enemy_rando import EnemyRandomiser
            from .stalker import shared_lists
            rando = EnemyRandomiser(self.conn, self.enemy_seed, shared_lists(self.conn),
                                    getattr(self, "enemy_mode", "ungrouped"))
            try:
                rando.install(self.current_room)
            except Exception as exc:
                self._enemy_rando_failed = self.conn
                log.warning("The enemy randomiser could not start: %s", exc)
                return
            self.enemy_rando = rando
        ctl = getattr(self, "stalker_ctl", None)
        if ctl is not None:
            ctl.room_enemy_map = rando.room_type
        try:
            rando.tick(self.current_room, self.room_since, time.time(), self._ensure_hook(),
                       bool(ctl is not None and ctl.obj))
        except Exception:
            log.warning("Enemy randomiser tick failed", exc_info=True)
        self._enemy_sounds_tick(rando, bool(ctl is not None and ctl.obj))
        self._boss_push_tick(rando)
        self._on_the_floor_tick(rando)
        from .enemy_fixes import EnemyFixes
        self._hook("Enemy fixes", EnemyFixes, True)

    def _hook(self, name: str, cls, wanted: bool):
        """One of the small memory changes (souls, codes): made and installed once per game start, only
        when this seed uses it. None = not in use / couldn't start (logged once)."""
        obj = getattr(self, "_h_" + name, None)
        if obj is not None and obj.conn is self.conn:
            return obj
        setattr(self, "_h_" + name, None)
        if not wanted or getattr(self, "_hf_" + name, None) is self.conn:
            return None
        obj = cls(self.conn)
        try:
            if hasattr(obj, "install"):
                obj.install()
        except Exception as exc:
            setattr(self, "_hf_" + name, self.conn)
            log.warning("%s: works as in the normal game (%s).", name, exc)
            return None
        setattr(self, "_h_" + name, obj)
        return obj

    @staticmethod
    def _names(received: List[Incoming]) -> set:
        return {i.label.split(" from ")[0] for i in received if no_inventory_item(i.game_id)}

    def _souls_tick(self, flags: int, received: List[Incoming], room, ours: bool = True):
        from .souls import Souls
        self.missing_souls = frozenset(self.souls) - self._names(received) if ours else frozenset()
        for soul, door_room in (("Lisa Trevor's Soul", 0x31A), ("Tyrant's Soul", 0x514)):
            if soul in self.missing_souls and room == door_room and (soul, room) not in self._ability_told:
                self._ability_told.add((soul, room))
                self.notices.append(f"You need {'the ' if soul.startswith('Tyrant') else ''}{soul} to go further here.")
        souls = self._hook("Boss souls", Souls, ours and bool(self.souls))
        if souls is not None:
            try:
                if souls.update(self.missing_souls, flags, room):
                    self.notices.append("The coffin stays shut: you need the Crypt Crimson Head's Soul.")
            except Exception:
                log.debug("Boss souls tick failed", exc_info=True)

    def note_box(self, name: str, mine: bool, check: str = ""):
        """A map or file check was just done: name = what was hidden there (client/note_box.py)."""
        if check and check == getattr(self, "_map_shown", None):
            return                                      # the game's own message already said it
        if check in getattr(self, "_notes_said", ()):
            self._notes_said.discard(check)             # quick_note did, before the server answered
            return
        self._note_wait = (getattr(self, "_note_wait", None) or []) + [(name, mine)]

    def quick_note(self) -> bool:
        """Between two ticks, every frame: is a file just taken, or may its message box come up now? What it held is
        known since the client connected, so nothing waits for the server (TessarionAM 2026-12-24 16:33: "you can move
        slightly then the text pop ups it doesn't feel clean"; in his log it was 0.1 to 0.3 s). False: nothing to
        watch for, the normal tick is enough."""
        now = time.monotonic()
        if now - self._note_ready > 0.5 or self.conn is None or self.unarm:
            self._file_bits = None                      # not in the game, or a save was loaded: start over
            return False
        try:
            left = {n: v for n, v in self.file_holds.items() if n not in self.server_checked}
            if left:
                bits = int.from_bytes(self.conn.read_bytes(self._ptr(self.flags_ptr) + FILE_BITS, 4), "little")
                new, self._file_bits = bits & ~(bits if self._file_bits is None else self._file_bits), bits
                check = FILE_BY_BIT.get(new)            # one at a time; more is a save being loaded
                if check in left and check not in self._notes_said and check not in self.wrong_door.masked():
                    self._notes_said.add(check)
                    self._note_ctl.add(*left[check])
            if self._note_ctl.waiting and not self._box_coming():
                if self._note_ctl.tick(self._ensure_hook()):
                    log.info("The game's message box: what the note held.")
                return True
            return bool(left)
        except Exception:
            log.debug("Quick note failed", exc_info=True)
            return False

    def _map_text_off(self):
        """Another game's save: the map message gets its own words back."""
        box = self._note_ctl
        if box is not None and box.conn is self.conn and box.map_said is not None:
            try:
                box.map_text(None)
            except Exception:
                log.debug("Map message failed", exc_info=True)
        self._map_shown = None

    def _map_text_tick(self, box):
        """The map checks of Jill's room: name them in the game's own "You got the map" message. Until she leaves,
        not until the check is done - the message comes a moment after it."""
        from .note_box import text
        here = next(((c, v) for c, v in (getattr(self, "map_holds", None) or {}).items()
                     if MAP_ROOMS.get(c) == self.current_room), None)
        try:
            ok = box.map_text(text(*here[1]) if here and not self.horde_active() else None)
            self._map_shown = here[0] if ok else None
        except Exception:
            self._map_shown = None
            log.debug("Map message failed", exc_info=True)

    def _note_tick(self):
        from .note_box import NoteBox
        box = self._note_ctl
        if box is None or box.conn is not self.conn:
            box = self._note_ctl = NoteBox(self.conn)
        for name, mine in getattr(self, "_note_wait", None) or ():
            box.add(name, mine)
        self._note_wait = []
        self._map_text_tick(box)
        if not self.horde_active():
            self._note_ready = time.monotonic()
        try:
            end = box.watch(self.autosaver)
            if end:
                log.info("The game's message box: %s.", "closed" if end == "closed" else "closed, Jill was still held - let go")
        except Exception:
            box.watching = False
            log.debug("Note message watch failed", exc_info=True)
        if not box.waiting or self.unarm or self.horde_active() or self._box_coming():
            return
        try:
            if box.tick(self._ensure_hook()):
                log.info("The game's message box: what the note held.")
        except Exception:
            box.waiting.clear()
            log.debug("Note message failed", exc_info=True)

    def _ability_lock(self, side: str):
        """The lock of a ladder (its way down) or a place Jill can't leave without the abilities, or of a boss whose
        soul is missing (Lisa, the Tyrant), or its own open state once she has them. None: not one of those doors,
        or not in this seed."""
        needs = [n for n in ABILITY_LOCKS.get(side, ()) if n in self.abilities or n in self.souls]
        if not needs:
            return None
        return (22, ABILITY_LOCK_FLAG) if (self.missing_abilities | self.missing_souls).intersection(needs) else (0, 0)

    def _extras_tick(self, received: List[Incoming], ours: bool):
        """second_strength_upgrade, first_aid_training, and Blue Herbs that cure Yawn's poison (in every game)."""
        from .abilities import FastPush
        from .herbs import Herbs
        from .manual_reload import ManualReload
        extras = self.extras if ours else ()
        upgrades = sum(1 for i in received if i.label.split(" from ")[0] == STRENGTH)
        fast = SECOND_STRENGTH in extras and upgrades > int(STRENGTH in self.abilities)
        try:
            push = self._hook("Pushing speed", FastPush, True)
            if push is not None:
                push.set(fast)
            herbs = self._hook("Herbs", Herbs, True)
            if herbs is not None:
                herbs.set_mix(FIRST_AID not in extras or FIRST_AID in self._names(received))
            reload = self._hook("Manual reload", ManualReload, True)
            if reload is not None:
                reload.set(ours and self.manual_reload)
        except Exception:
            log.debug("Extras tick failed", exc_info=True)

    def _abilities_tick(self, received: List[Incoming], room, ours: bool = True):
        """strength_upgrade / climbing_gear (client/abilities.py). ours=False: another game's save, where
        Jill can do everything. So can she in the rooms with no way back (ABILITY_FREE_ROOMS)."""
        from .abilities import CLIMB_ROOMS, PUSH_ROOMS, Abilities
        hook = self._hook("Abilities", Abilities, ours and bool(self.abilities))
        names = self._names(received)
        self.missing_abilities = frozenset(n for n in self.abilities if n not in names) if ours else frozenset()
        self._extras_tick(received if ours else [], ours)
        if hook is None:
            return
        free = room in ABILITY_FREE_ROOMS
        try:
            hook.set(free or STRENGTH not in self.missing_abilities, free or CLIMB not in self.missing_abilities)
        except Exception:
            log.debug("Abilities tick failed", exc_info=True)
        for name, rooms, what in ((STRENGTH, PUSH_ROOMS, "push things"), (CLIMB, CLIMB_ROOMS, "climb")):
            if name in self.missing_abilities and room in rooms and (name, room) not in self._ability_told:
                self._ability_told.add((name, room))
                self.notices.append(f"You need the {name} to {what} here.")
        if room in (0x309, 0x31A) and self.missing_abilities and ("way down", room) not in self._ability_told:
            self._ability_told.add(("way down", room))
            self.notices.append(f"You need the {' and the '.join(sorted(self.missing_abilities))} to go further here.")

    def _codes_tick(self, inv: int, ours: bool = True):
        """laboratory_codes: this seed's codes, and their answers in the files while the menu is open."""
        from .lab_codes import VANILLA, LabCodes
        codes = self._hook("Laboratory codes", LabCodes, ours and bool(self.lab_codes))
        if codes is None:
            return
        want = self.lab_codes if ours and self.lab_codes else VANILLA
        try:
            codes.set_codes(want)
        except Exception as exc:
            if getattr(self, "_codes_warned", None) is not self.conn:
                self._codes_warned = self.conn
                log.warning("Laboratory codes couldn't be set: %s", exc)
            return
        try:
            if want is not VANILLA and self._menu_open(inv):
                codes.write_texts(want)
        except Exception:
            log.debug("Laboratory code texts failed", exc_info=True)

    LICENSED = frozenset({3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15})      # every gun (not the knives, 1 / 2 / 66)

    def _license_tick(self, inv: int, received: List[Incoming], room):
        """gun_license: until it is received the inventory's Equip command refuses guns (client/license.py);
        one already in her hands goes away like the menu does it (_drop_held_weapon).
        The Heliport's Rocket Launcher ends the game, so it always works there."""
        no = self.gun_license and GUN_LICENSE not in self._names(received)
        no = no and not self.horde_active() and room != 0x303
        from .license import License
        hook = self._hook("Gun License", License, no)
        try:
            tried = hook is not None and hook.set(self.LICENSED if no else ())
        except Exception:
            tried = False
            log.debug("Gun License tick failed", exc_info=True)
        if tried and time.time() > getattr(self, "_license_told", 0.0):
            self._license_told = time.time() + 20
            self.notices.append("You need the Gun License to use guns.")
        if not no:
            return
        # one that got there another way (an older save, the random start)
        slots = self._slots(inv)
        eq = inv + EQUIPPED_SLOT_OFFSET
        eid, _qty = SLOT.unpack(self.conn.read_bytes(eq, SLOT.size))
        if eid in self.LICENSED:
            self.conn.write_bytes(eq, SLOT.pack(*EMPTY))
            log.info("No Gun License yet: item %d unequipped.", eid)
            if time.time() > getattr(self, "_license_told", 0.0):
                self._license_told = time.time() + 20
                self.notices.append("You need the Gun License to use guns.")
            eid = 0
        if eid == 0:
            self._drop_held_weapon(inv, [(0, 0) if i in self.LICENSED else (i, q) for i, q in slots])

    def _spider_push_tick(self):
        """TessarionAM 2026-12-22 18:42: "Spiders take entire corridors and we need to turn off their
        collision with Jill so she can run past". Every spider (uEm20), its own room's or the
        randomiser's: the same two switches as the stalker's (stalker.PUSH_FLAGS / PUSH_SIZE). They
        still bite and can still be shot. The Black Tiger is left as it is in its own room."""
        now = time.time()
        if self.current_room is None or now < getattr(self, "_spider_at", 0.0):
            return
        self._spider_at = now + 0.4
        try:
            from .stalker import PUSH_FLAGS, PUSH_SIZE
            for _line, obj, name, state in self.game_units():
                if name != "uEm20" or state in (3, 4):
                    continue
                pf = struct.unpack("<I", self.conn.read_bytes(obj + PUSH_FLAGS, 4))[0]
                size = struct.unpack("<f", self.conn.read_bytes(obj + PUSH_SIZE, 4))[0]
                sized = 1.0 <= size < 1000.0                     # 0 already, or not a size at all
                if not (pf & 0x08 or sized) or not self.still_there(obj, name):
                    continue
                if pf & 0x08:
                    self.conn.write_bytes(obj + PUSH_FLAGS, struct.pack("<I", pf & ~0x08))
                if sized:
                    self.conn.write_bytes(obj + PUSH_SIZE, struct.pack("<f", 0.0))
                    log.log(logging.DEBUG if getattr(self, "_spider_said", None) == self.current_room else logging.INFO,
                            "Spider at %#x: Jill can walk through it (push size was %.0f).", obj, size)
                    self._spider_said = self.current_room
        except Exception:
            log.debug("Spider push switch failed", exc_info=True)

    def inventory_rect(self):
        """The game's place on the screen while its inventory is open and it has the focus, else None."""
        try:
            inv = self._ptr(self.inv_ptr)
            if not inv or self.current_room is None:
                return None
            # The status screen itself, by its mode. (+0x34 of the inventory, used until 2026-12-22 20:44, is
            # also on while a door opens, so the strips showed there.)
            from .enemy_rando import rebase
            screen = self._u32(rebase(self.conn, STATUS_SCREENS))
            screen = screen and self._u32(screen + 0x40)
            mode, step = struct.unpack("<II", self.conn.read_bytes(screen + 0x60A0, 8)) if screen else (0, 0)
            if mode not in STATUS_INVENTORY or step not in STATUS_STEPS:
                return None                     # gone with the first frame of the fade (TessarionAM 2026-12-24)
            from .window_mode import game_rect
            pid = getattr(self.conn, "pid", 0)
            return game_rect(pid) if game_has_focus(pid) else None
        except Exception:
            return None

    def _jill_busy(self) -> bool:
        """Jill can't act: a scene, a message or a menu. The game's state word (inventory struct = game
        state, +0x2C): 0x20 = she's under control, 0x20000 = a scene is running, 0x1000 = a menu or
        message; +0x30 = the running scene. TessarionAM's probe, 2026-12-22 18:41:12-18:42:18 (the
        Tiger Statue's gem, the Researcher's Bedroom wardrobe)."""
        try:
            word, scene = struct.unpack("<II", self.conn.read_bytes(self._ptr(self.inv_ptr) + MENU_FLAGS, 8))
        except Exception:
            return False
        return bool(word & 0x21000 or scene or not word & 0x20)

    def _documents_tick(self, flags: int, received: List[Incoming], ours: bool = True):
        """Maps and files are items (2026-12-22, client/documents.py). ours=False: the save belongs to
        another game - its maps and files work as the game has them."""
        docs = getattr(self, "documents_ctl", None)
        if docs is None or docs.conn is not self.conn:
            self.documents_ctl = None
            if not ours or not self.documents or getattr(self, "_documents_failed", None) is self.conn:
                return
            from .documents import Documents
            docs = Documents(self.conn)
            try:
                docs.install()
            except Exception as exc:
                self._documents_failed = self.conn
                log.warning("Maps and files work as in the normal game: %s", exc)
                return
            self.documents_ctl = docs
        try:
            if ours:
                docs.update(flags, self.documents, [i.label.split(" from ")[0] for i in received
                                                    if is_document(i.game_id)])
            else:
                docs.update(flags, set(), [])
        except Exception:
            log.debug("Maps and files tick failed", exc_info=True)

    def _boss_push_tick(self, rando):
        """Bosses the randomiser ADDED to a room can't block Jill (TessarionAM 2026-12-22: "their
        clipping turned off similar to the stalker enemy so they cant block paths"): the same switch
        as the stalker's - bit 0x08 of +0xFF4 off, so the game's character push skips them
        (stalker.PUSH_FLAGS). Only in rooms where the randomiser put a boss (never a boss's own room)."""
        from .enemy_rando import BOSS_CLASSES
        room = self.current_room
        now = time.time()
        if room is None or now < getattr(self, "_boss_push_at", 0.0):
            return
        self._boss_push_at = now + 0.5
        picks = rando._all_slots().get(room) if room != rando.held_room else None
        if not picks or not any(x in BOSS_CLASSES for row in picks.values() for x in row):
            return
        try:
            from .stalker import PUSH_FLAGS
            names = set(BOSS_CLASSES.values())
            for _line, obj, name, state in self.game_units():
                if name not in names or state in (3, 4):
                    continue
                flags = struct.unpack("<I", self.conn.read_bytes(obj + PUSH_FLAGS, 4))[0]
                if flags & 0x08 and self.still_there(obj, name):
                    self.conn.write_bytes(obj + PUSH_FLAGS, struct.pack("<I", flags & ~0x08))
                    log.debug("Added boss %s at %#x: no push (it can't block the way).", name, obj)
        except Exception:
            log.debug("Boss push switch failed", exc_info=True)

    def _enemy_sounds_tick(self, rando, stalker_here: bool):
        """Every enemy its own sounds (2026-12-22, client/enemy_sounds.py), in randomised rooms."""
        snd = getattr(self, "enemy_sounds", None)
        if snd is None or snd.conn is not self.conn:
            self.enemy_sounds = None
            if getattr(self, "_enemy_sounds_failed", None) is self.conn:
                return
            from .enemy_sounds import EnemySounds
            snd = EnemySounds(self.conn)
            try:
                snd.install()
            except Exception as exc:
                self._enemy_sounds_failed = self.conn
                log.warning("Enemy sounds could not start: %s", exc)
                return
            self.enemy_sounds = snd
        room = self.current_room
        types = None
        if room is not None and room != rando.held_room:
            picks = rando._all_slots().get(room)
            if picks:
                from .enemy_rooms import ROOM_TYPES
                types = set(ROOM_TYPES.get(room, ())) | {x for row in picks.values()
                                                         for x in (row if isinstance(row, list) else [row])}
        try:
            snd.tick(room, self.room_since, time.time(), self._ensure_hook(), types, stalker_here)
        except Exception:
            log.warning("Enemy sounds tick failed", exc_info=True)

    def _stalker_ctl(self):
        """Stalker test build (2026-12-17), see client/stalker.py. Made on first use."""
        if not self.conn or not self.flags_ptr:
            return None
        ctl = getattr(self, "stalker_ctl", None)
        if ctl is None or ctl.conn is not self.conn:
            from .enemy_watch import EnemyWatch
            from .stalker import StalkerControl
            watch = EnemyWatch(self.conn, self.flags_ptr)
            ctl = StalkerControl(self.conn, self.flags_ptr, self._ensure_hook, watch.class_of,
                                 self._jill_position)
            ctl.jill_room = self.current_room          # loaded before any change: no stalker model
            if self.current_room is not None:
                ctl.loaded[self.current_room] = []
            self.stalker_ctl = ctl
        return ctl

    def stalker_info(self):
        """For the Key Map: (game room number, name, down) while the stalker is on, else None."""
        ctl = getattr(self, "stalker_ctl", None)
        if ctl is None or not ctl.kind or ctl.room is None:
            return None
        name = {"lisa": "Lisa Trevor", "tyrant": "Tyrant"}.get(ctl.kind, ctl.kind)
        return ctl.room, name, ctl.down_until > ctl._now(), ctl.map_position()

    def stalker_command(self, action: str, arg: str = "", extra: str = "") -> str:
        from .stalker import StalkerError
        ctl = self._stalker_ctl()
        if ctl is None:
            return "Start the game first."
        try:
            if action == "modeltest":
                arg = arg or "lisa"
                if arg not in ("lisa", "tyrant", "both", "off"):
                    return "Use /modeltest lisa, /modeltest tyrant, /modeltest both or /modeltest off."
                return ctl.model_test(arg)
            if action == "spawntest":
                return ctl.spawn_test(int(arg or "19", 0), force=extra == "force")
            if action == "on":
                self.stalker_off_by_hand = False
                return ctl.start(arg or "lisa")
            if action == "off":
                self.stalker_off_by_hand = True
                return ctl.stop()
            if action == "next":
                return ctl.advance()
            if action == "col":
                return ctl.set_collision(arg or "normal")
            return ctl.status()
        except (StalkerError, AutosaveError, ProcessError, ValueError) as exc:
            return f"Stalker: {exc}"

    def _flag_watch_tick(self):
        if not getattr(self, "flag_watch", False):
            return
        flags = self._ptr(self.flags_ptr)
        if not flags:
            return
        lo, hi = self.FLAG_WATCH_SPAN
        now = self.conn.read_bytes(flags + lo, hi - lo)
        last, self.flag_watch_last = getattr(self, "flag_watch_last", None), now
        if last is None or len(last) != len(now):
            return
        changes = [f"+{lo + i:#x}.{b} {'ON' if n >> b & 1 else 'off'}"
                   for i, (o, n) in enumerate(zip(last, now)) if o != n
                   for b in range(8) if (o ^ n) >> b & 1]
        if changes:
            log.info("Flag watch (room %#x): %s", self.current_room or 0, ", ".join(changes[:40]))

    def _heliport_lift_warning(self, inv: int, number: Optional[int]) -> None:
        """TessarionAM, 2026-12-16 20:37: the Heliport lift takes Jill up once and never again (his
        seed: up at 20:18 without the Signal Rockets, then "The elevator isn't working" for good). On
        each arrival in the Passage to Heliport without the Signal Rockets (inventory or item box), warn."""
        if number != PASSAGE_TO_HELIPORT:
            self.heliport_warned_since = None
            return
        if getattr(self, "heliport_warned_since", None) == self.room_since:
            return
        self.heliport_warned_since = self.room_since
        try:
            slots = self._slots(inv)[:8]
            box = parse_slots(self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, (hv.ITEM_BOX_SLOTS - 2) * SLOT.size))
        except Exception:
            return
        if any(iid == SIGNAL_ROCKETS_ID for iid, _q in list(slots) + list(box)):
            return
        log.info("Passage to Heliport without the Signal Rockets: lift warning shown.")
        self.notices.append(("The Heliport lift only goes up once. Don't ride it until you have the "
                             "Signal Rockets.", "info"))

    def _escape_running(self) -> bool:
        """The Tyrant has been beaten (kill bit +0x2AE.1): the lab's self-destruct escape."""
        try:
            flags = self._ptr(self.flags_ptr)
            return bool(flags and self.conn.read_bytes(flags + TYRANT_KILL[0], 1)[0] >> TYRANT_KILL[1] & 1)
        except Exception:
            return False

    def _autosave(self, room: Optional[int]):
        """Save to the autosave slot a moment after Jill walks into a save room (not after a load)."""
        if self.autosave_slot is None:
            return
        now = time.time()
        self._ensure_hook()
        saver = self.autosaver
        if saver is None:
            return
        if self.as_deadline is not None:
            result = saver.poll()
            if result is None:
                if now > self.as_deadline:
                    waited = saver.waiting_for_control()
                    saver.cancel()
                    self.as_deadline = None
                    if waited:
                        log.info("Autosave skipped: Jill wasn't free to move for 30 s (menu, "
                                 "pickup, door or scene). It saves in the next save room.")
                    else:
                        log.warning("Autosave didn't finish in time.")
                    self.notices.append("Autosave didn't happen - save at a typewriter to be safe.")
                return
            self.as_deadline = None
            if result == 0:
                log.info("Autosaved to slot %d.", self.autosave_slot + 1)
                if not self.state.autosave_made:
                    self.state.autosave_made = True
                    self.state_file.save(self.state)
                self.notices.append(f"Autosaved (slot {self.autosave_slot + 1}).")
            else:
                log.warning("Autosave failed: the game reported error %d.", result)
                self.notices.append("Autosave failed - save at a typewriter to be safe.")
            return
        present = self._jill_present()
        if room != self.as_room:
            # walked from one real room into another. A load (title screen, many pickup flags at
            # once) or a death resets this, so loading a save never overwrites the autosave.
            self.as_armed = (self.as_room is not None and room is not None
                             and now - self.last_load_time > 10)
            self.as_room, self.as_since = room, now
        if (self.as_armed and room in SAVE_ROOMS and present and now - self.as_since >= 2.0
                and saver.game_idle() and self.cur_inv and not self._menu_open(self.cur_inv)
                and not self._scene_playing()):
            if self._escape_running():
                # 2026-12-16 audit: no autosave once the Tyrant is down. The lab is on its
                # self-destruct countdown; a save made then could load into a countdown Jill
                # can't finish (e.g. without the Fuse Unit), and autoload would repeat it.
                self.as_armed = False
                log.debug("Autosave skipped: the self-destruct countdown is running.")   # not for players
                return
            self.as_armed = False
            saver.request(self.autosave_slot)
            self.as_deadline = now + 30
            log.info("Autosaving in %s...", SAVE_ROOMS[room])

    # ------------------------------------------------------- random start room
    def _start_room_tick(self, room: Optional[int], bits: Dict[str, bool]):
        """random_start_room (2026-11-15): on a new game (Main Hall, nothing picked up yet, the
        random starting inventory already given) move Jill to the seed's start room once. The jump
        stub fires the first frame the game checks door triggers (~10 s into a new game)."""
        if not self.start_room or self.state.start_room_done:
            return
        now = time.time()
        if self.start_jump_armed_at is not None:
            if self.jumper is None or self.jumper_pid != getattr(self.conn, "pid", None):
                self.start_jump_armed_at = None      # the game restarted: arm again below
                return
            if self.jumper.flag() == JUMPED and room == self.start_room:
                self.state.start_room_done = True
                self.state_file.save(self.state)
                self.start_jump_armed_at = None
                self.jumper.cancel()
                log.info("Start room: Jill is in %s (%#x).", self.start_room_name, room)
                self.notices.append(f"Your start room: {self.start_room_name}.")
                # autosave there straight away, so a death comes back to the start room
                self.as_room, self.as_armed, self.as_since = room, True, now
            elif room != START_ROOM_NUMBER and self.jumper.flag() != JUMPED:
                # left the Main Hall before the jump fired (shouldn't happen: doors are triggers)
                self.jumper.cancel()
                self.start_jump_armed_at = None
                log.warning("Start room: Jill left the Main Hall before the jump - not moving her.")
            return
        if room != START_ROOM_NUMBER or any(bits.values()):
            return
        if self.random_start and not self.state.start_swapped:
            return                                   # the starting inventory first
        pid = getattr(self.conn, "pid", None)
        try:
            if self.jumper is None or self.jumper_pid != pid:
                jumper = self.jumper_factory(self.conn, log)
                jumper.install()
                self.jumper, self.jumper_pid = jumper, pid
            if not self.jumper.arm(self.start_room):
                log.warning("Start room: no arrival spot known for %#x - staying in the Main Hall.", self.start_room)
                self.start_room = 0
                return
        except ProcessError as exc:
            log.warning("Start room: the room jump couldn't be set up (%s) - staying in the Main Hall.", exc)
            self.notices.append("The start room jump didn't work - see the client log.")
            self.start_room = 0
            return
        self.start_jump_armed_at = now
        log.info("Start room: moving Jill to %s (%#x) as soon as she can move.", self.start_room_name,
                 self.start_room)

    # ------------------------------------------------------- autoload after a death
    def autoload_status(self) -> str:
        if self.autosave_slot is None:
            return "Autoload after death: off (it needs the autosave option, which is off in this seed)."
        where = "set with /autoload" if self.state.autoload_choice is not None else "from your YAML"
        if not self.autoload:
            return f"Autoload after death: OFF ({where}). Turn it on with /autoload on."
        made = "" if self.state.autosave_made else " It starts working after your first autosave in this seed."
        return (f"Autoload after death: ON ({where}) - after a death, slot {self.autosave_slot + 1} "
                f"loads by itself from the title screen menu.{made}")

    def set_autoload(self, on: bool) -> str:
        if self.autosave_slot is None:
            return self.autoload_status()
        self.autoload = on
        self.state.autoload_choice = on
        self.state_file.save(self.state)
        if not on and self.autoloader is not None:
            self.autoloader.disarm("turned off with /autoload off")
        return self.autoload_status()

    def _arm_autoload(self, force: bool = False):
        if (not self.autoload and not force) or self.autosave_slot is None:
            return
        if not self.state.autosave_made:
            log.info("Autoload: no autosave made in this seed yet - load your save yourself.")
            self.notices.append("No autosave yet in this seed - load your save yourself.")
            return
        pid = getattr(self.conn, "pid", None)
        if self.autoloader is None or self.autoloader_pid != pid:
            shift = self.conn.module_base - hv.DEFAULT_IMAGE_BASE
            self.autoloader = AutoLoader(self.conn, shift, self.autosave_slot, log)
            self.autoloader_pid = pid
        self.autoloader.slot = self.autosave_slot
        self.autoloader.arm()

    def _autoload_tick(self):
        if self.autoloader is None or not self.autoloader.armed:
            return
        if self.autoloader_pid != getattr(self.conn, "pid", None):
            self.autoloader.disarm("the game restarted")
            return
        try:
            notice = self.autoloader.tick()
        except ProcessError:
            raise
        except Exception as exc:                 # never let autoload break the client
            log.warning("Autoload stopped: %s", exc)
            self.autoloader.disarm()
            notice = "Autoload didn't work - load your save yourself."
        if notice:
            self.notices.append(notice)

    def sort_box(self, why: str = "") -> str:
        """Sort the item box (see box_sort.py). Only while Jill is in the game, with the inventory
        menu closed and no delivery or autosave half-way; one write for the whole box."""
        inv = self.cur_inv
        if not inv or self.conn is None:
            return "The game isn't running."
        # Main Hall defence (TessarionAM 2026-12-18 17:31): the box is the shop, in a fixed order
        if self.horde_active():
            return "The item box is the shop right now."
        if self.state.pending is not None or self.as_deadline is not None:
            return "Busy (delivering or saving) - try again in a moment."
        menu = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4) + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        if menu[0] & 0x1000 or menu[1] != 0:
            return "Close the menu first."
        base = inv + hv.ITEM_BOX_OFFSET
        raw = self.conn.read_bytes(base, SEED_TAG_SLOT * SLOT.size)       # never the last 2 slots
        slots = [tuple(SLOT.unpack_from(raw, i * SLOT.size)) for i in range(SEED_TAG_SLOT)]
        new = sorted_box(slots, STACK_LIMITS)
        if new == slots:
            return "The item box is already sorted."
        data = b"".join(SLOT.pack(*s) for s in new)
        if self.conn.read_bytes(base, len(raw)) != raw:       # changed while we worked: leave it
            return "The box changed while sorting - try again."
        self.conn.write_bytes(base, data)
        log.info("Item box sorted%s (%d items).", f" ({why})" if why else "", sum(1 for s in new if s[0]))
        return "Item box sorted."

    def _box_debug(self, flags: int):
        """Research log for item box anywhere (seed test 4: F7 = "Failed open file
        nativePC\\arc\\itemv\\v.arc" - the menu tried to load an item viewer with an empty name).
        Logs the menu object's state fields whenever they change, and the room's trigger list once
        per room, so a real item box opening can be compared with F7. Read-only."""
        if not self.box_debug:
            return
        try:
            root = self._u32(self.flags_ptr - 0x00CF2FC8 + 0x00CF30D8)
            menu = self._u32(root + 0x40) if root else 0
            if menu:
                raw = self.conn.read_bytes(menu + 0x60A0, 0x40) + self.conn.read_bytes(menu + 0x6860, 0x10)
                vals = struct.unpack("<16i4i", raw)
                state = vals[:16] + vals[16:] + (self._u32(menu + 0x624C),)
                if state != self.box_debug_last and self.box_debug_lines < 600:
                    self.box_debug_lines += 1
                    log.info("BOXDEBUG menu +60a0..60dc=%s +6860..686c=%s +624c=%d", list(vals[:16]),
                             [hex(v & 0xFFFFFFFF) for v in vals[16:]], state[-1])
                    self.box_debug_last = state
            if self.box_debug_triggers_due and time.time() >= self.box_debug_triggers_due:
                self.box_debug_triggers_due = None
                mgr = flags + 0x3A0
                count = min(self._u32(mgr + 0xD4), 64)
                arr = self._u32(mgr + 0xE0)
                for i in range(count if arr else 0):
                    t = self._u32(arr + 4 * i)
                    if t:
                        log.info("BOXDEBUG room %s trigger %d @%#x: %s", f"{self.current_room:#05x}"
                                 if self.current_room is not None else "?", i, t,
                                 self.conn.read_bytes(t, 0x40).hex(" "))
        except Exception as exc:
            log.debug("box debug: %s", exc)

    def _box_reminder(self, room: Optional[int]):
        """Walking into an item box room: tell the player what's arrived in the box since last time,
        and (auto sort) sort the box. The sort starts 0.3 s after the room change and retries every
        0.5 s while she's there (seed test 4: sorting on the very frame of the room change never
        worked - the game is still busy with the door - and it was never retried)."""
        if room not in BOX_ROOM_NUMBERS:
            self.box_room_seen, self.box_sort_due = None, None
            return
        now = time.time()
        if room != self.box_room_seen:
            self.box_room_seen = room
            self.box_sort_due = now + 0.3 if self.box_auto_sort else None
            self._sort_wait_said = None
            if self.state.box_unseen:
                self.notices.append("In the item box: " + box_summary(self.state.box_unseen))
                self.state.box_unseen = []
                self.state_file.save(self.state)
        if self.box_sort_due is not None and now >= self.box_sort_due:
            answer = self.sort_box("walked into an item box room")
            if answer in ("Item box sorted.", "The item box is already sorted."):
                self.box_sort_due = None
            else:
                if answer != getattr(self, "_sort_wait_said", None):   # once per reason, not every retry
                    log.debug("Auto sort waiting: %s", answer)
                    self._sort_wait_said = answer
                self.box_sort_due = now + 0.5

    def _game_button_down(self, name: Optional[str]) -> bool:
        """Is this controller button held, as the GAME sees it? Steam Input gives the virtual pad
        only to the game, so the client's own XInput sees nothing (seed test 4: L1 did nothing).
        The game's input manager [0xD599E4] keeps the pad's XInput-style button bits at +0x198
        (button finder, 2026-11-12 03:06: L1 held = 0x100 there, 0 released). Triggers aren't
        in that word, so lt_l2 / rt_r2 still use the client's own XInput."""
        if not name or name == "off" or self.conn is None:
            return False
        parts = COMBOS.get(name, (name,))
        if any(p not in BUTTONS for p in parts):
            return False
        try:
            mgr = self._u32(self.flags_ptr - 0x00CF2FC8 + 0x00D599E4)
            if not mgr:
                return False
            held = self._u32(mgr + 0x198)
        except Exception:
            return False
        return all(held & BUTTONS[p] for p in parts)

    def open_item_box(self) -> str:
        """/itembox (or the hotkey): open the item box wherever Jill is, by queueing the same game
        event an item box uses. Only with Jill standing in a room (alive, menu closed, not just
        through a door) and no delivery / save / other game call half-way."""
        if not self.box_anywhere:
            return "Item box anywhere is off in your YAML (item_box_anywhere: save_rooms or anywhere)."
        if self.box_anywhere == 1 and self.current_room not in SAVE_ROOMS:
            return "The item box only opens in rooms with a typewriter (item_box_anywhere: save_rooms)."
        inv = self.cur_inv
        if not inv or self.conn is None:
            return "The game isn't running."
        obj = self._jill()
        if not obj or self._hp(obj)[0] <= 0:
            return "Jill isn't in the game right now."
        if time.time() - self.room_since < 1.0:
            return "Wait until Jill is in the room."
        if self.state.pending is not None or self.as_deadline is not None:
            return "Busy (delivering or saving) - try again in a moment."
        menu = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4) + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        if menu[0] & 0x1000 or menu[1] != 0:
            return "Close the menu first."
        try:
            if self._note_ctl is not None and self._note_ctl.conn is self.conn and self._note_ctl.busy():
                return "Close the message first."          # over it, Jill stays frozen (note_box.py)
        except Exception:
            log.debug("Message check failed", exc_info=True)
        saver = self._ensure_hook()
        if saver is None:
            return "The game-thread routine isn't ready - see the client log."
        if self.box_auto_sort:
            self.sort_box("opening the box anywhere")      # sorted before it opens
        self._box_sound(True)
        try:
            saver.open_item_box()
        except (AutosaveError, ProcessError) as exc:
            log.warning("Couldn't open the item box: %s", exc)
            return f"Couldn't open the item box: {exc}"
        self.box_open_deadline = time.time() + 2
        log.info("Item box requested in room %s.", f"{self.current_room:#05x}" if self.current_room is not None else "?")
        return "Opening the item box..."

    def _scene_saves_tick(self):
        """Saves made during a scene load normally (client/scene_saves.py); in place before a save is loaded."""
        if getattr(self, "_scene_saves", None) is not self.conn:
            now = time.time()
            if getattr(self, "_scene_saves_for", None) is not self.conn:
                self._scene_saves_for, self._scene_saves_since, self._scene_saves_next = self.conn, now, 0.0
            if now < self._scene_saves_next:
                return
            self._scene_saves_next = now + 1                     # the game may still be unpacking its code
            try:
                from .scene_saves import install
                if install(self.conn):
                    self._scene_saves = self.conn
                elif now - self._scene_saves_since > 60:
                    self._scene_saves = self.conn
                    log.warning("Saves made during a scene: unexpected game code, left alone.")
            except Exception:
                log.debug("Scene saves: not yet", exc_info=True)

    def _scene_playing(self) -> bool:
        from .scene_saves import SCENE, STATE
        return bool(struct.unpack("<I", self.conn.read_bytes(self.cur_inv + STATE, 4))[0] & SCENE)

    def _box_coming(self) -> bool:
        """The item box was asked for, or is open: no message on top of it (note_box.py)."""
        return self.box_open_deadline is not None or self.box_opened

    def _box_sound(self, opening: bool):
        """The lid (client/box_sound.py): the box opened by the client has no lid of its own to sound. Only in a room with
        an item box (TessarionAM 2026-12-25 00:39: "I preferred it without the item box opening and closing sound (only
        when using item box anywhere) When in a box room I still want that sound to play"). Moving items sounds anywhere."""
        from .box_sound import CLOSE, OPEN, BoxSound
        try:
            hook = self._hook("Item box sounds", BoxSound, True)
            if hook is None:
                return
            if opening:
                self.box_sound_room = self.current_room
                hook.use(True)
            self.box_sound_until = None if opening else time.time() + 1.5
            if self.current_room in BOX_ROOM_NUMBERS:
                self.play_game_sound(1, OPEN if opening else CLOSE)
        except Exception:
            log.debug("Item box sound failed", exc_info=True)

    def _lab_timer_tick(self, number: Optional[int], ours: bool = True):
        """No self-destruct (client/lab_timer.py). In another game's save it is as normal."""
        from .lab_timer import LabTimer
        timer = self._hook("The Laboratory's self-destruct", LabTimer, True)
        if timer is None:
            return
        try:
            if not ours:
                timer.normal()
                return
            fired = self.timer_rockets.update(number, self.rockets_state_now() if number == RocketGoalWatcher.HELIPORT else None,
                                              time.time())
            if timer.tick(number, fired) is not None:
                log.debug("Self-destruct: the clock was put back.")
        except Exception:
            log.debug("Self-destruct: the clock can't be read", exc_info=True)

    def _game_map_tick(self, ours: bool = True):
        """The game's own map (client/game_map.py): doors in the Key Map's colours, and a skull where the stalker is."""
        from .game_map import DOOR_COUNT, GameMap, door_colours
        hook = self._hook("Colours on the game's map", GameMap, self.game_map_on)
        if hook is None:
            return
        try:
            on, state = ours and self.game_map_on, self.key_map_state
            if not on:
                hook.set_colours([0] * DOOR_COUNT)
            elif state is not None and state is not self._game_map_seen:
                hook.set_colours(door_colours(state))
            self._game_map_seen = state if on else None
            from .map_key import MapKey
            words = self._hook("The key on the game's map", MapKey, self.game_map_on)
            painted = words is not None and words.painted()
            hook.set_key(words.widths if on and painted else None)
            info = self.stalker_info() if on else None
            hook.set_stalker(hook.place(info[0], info[3]) if info else None, bool(info and info[2]), painted)
        except Exception:
            log.debug("The game's map: not updated", exc_info=True)

    def _box_sound_tick(self, inv: int):
        """The box was opened by the client: once it is shut again the lid sounds, then the room has its sounds back."""
        from .box_sound import BoxSound
        hook = self._hook("Item box sounds", BoxSound, bool(self.box_anywhere))
        if hook is None:
            return
        if self.box_sound_room is not None and self.current_room != self.box_sound_room:
            # Jill left with the box open (a shortcut) or just shut: that file went with its room (crash 2026-12-25 13:43)
            self.box_sound_room = self.box_sound_until = None
            self.box_opened = False
            hook.use(False)
        elif self.box_opened and self.box_open_deadline is None and not self._menu_open(inv):
            self.box_opened = False
            self._box_sound(False)
        elif self.box_sound_until is not None and time.time() > self.box_sound_until:
            self.box_sound_room = self.box_sound_until = None
            hook.use(False)

    def _box_open_poll(self):
        """Follow an item box request: done, or withdrawn if the game didn't take it within 2 s
        (a cutscene, a door...) so the box can't pop up later by surprise."""
        if self.box_open_deadline is None or self.autosaver is None:
            return
        try:
            state = self.autosaver.box_state()
            if state == 2:
                self.autosaver.clear_item_box_done()
                self.box_open_deadline = None
                self.box_opened = True
                log.info("Item box opened.")
            elif time.time() > self.box_open_deadline:
                self.autosaver.cancel_item_box()
                self.box_open_deadline = None
                self.box_sound_until = time.time()
                self.notices.append("The item box can't open right now.")
        except (AutosaveError, ProcessError) as exc:
            self.box_open_deadline = None
            log.warning("Item box request: %s", exc)

    def autosave_now(self) -> str:
        """/autosave: save to the autosave slot right now (only in a save room)."""
        if self.autosave_slot is None:
            return "Autosave is off in your YAML (autosave: true)."
        if self.autosaver is None:
            return "Autosave isn't ready - is the game running? See the client log."
        if self.current_room not in SAVE_ROOMS:
            return "Only in a save room (a room with a typewriter)."
        if self.as_deadline is not None or not self.autosaver.game_idle():
            return "The game is busy saving - try again in a moment."
        self.autosaver.request(self.autosave_slot)
        self.as_deadline = time.time() + 30
        return f"Saving to slot {self.autosave_slot + 1}..."

    def unstick(self) -> str:
        """/unstick (TEST, 2026-11-14): a save made while a "take it?" prompt was up loads with the
        game still thinking a menu is open - camera stuck, no inventory, no item box, and the
        client's menu check (inventory +0x2C bit 0x1000 / +0x34) says open. This puts those two
        fields to their closed values (32-style flags without 0x1000, screen 0; equip watch
        2026-11-11) and logs before/after, so the log shows whether that was all of it."""
        inv = self.cur_inv
        if not inv or self.conn is None:
            return "The game isn't running."
        if not self._jill_present():
            return "Load the stuck save first (Jill must be in the room)."
        if self._box_ui_open():
            return "The item box screen is open - close it first."
        flags, screen = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4)
                                      + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        log.info("Unstick: before - menu flags %#x, menu screen %d.", flags, screen)
        if not flags & 0x1000 and screen == 0:
            return "No stuck menu found (menu flags and screen are already closed). Send the client log."
        self.conn.write_bytes(inv + MENU_FLAGS, struct.pack("<i", flags & ~0x1000))
        self.conn.write_bytes(inv + MENU_SCREEN, struct.pack("<i", 0))
        after = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4)
                              + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        log.info("Unstick: after - menu flags %#x, menu screen %d.", *after)
        return ("Menu state reset. Try the inventory and walking about. If it works, save at a "
                "typewriter. If not, send the client log.")

    def _menu_open(self, inv: int) -> bool:
        menu = struct.unpack("<ii", self.conn.read_bytes(inv + MENU_FLAGS, 4) + self.conn.read_bytes(inv + MENU_SCREEN, 4))
        return bool(menu[0] & 0x1000 or menu[1] != 0) or self._box_ui_open()

    def _apply_trap(self, item: Incoming) -> bool:
        """Apply a trap to Jill. False = she isn't in the game right now (try again later)."""
        sender = item.label.split(" from ")[-1]
        if item.trap == STARS_EMBLEM:                 # shown once, never again after a reload
            if item.message:
                self.notices.append(item.message)
            log.info("%s (%s)", item.label, item.message)
            return True
        if item.trap == WRONG_DOOR:
            if not self._jill_present() or self.current_room is None or not self.save_known_ours:
                return False
            if self.wrong_door.active or self.shortcut.s or self.shortcut_jump is not None:
                return False                          # one at a time: wait for this one to finish
            if not self.wrong_door.start(self.current_room, sender, self.room_entries_on, self.rng):
                return False                          # she's in the Cell itself: wait until she leaves
            self.wrong_door.s["session"] = self.session_token
            self.wrong_door_restart_checked = True
            self._save_wrong_door()
            log.info("Wrong Door Trap from %s: armed.", sender)
            return True
        if item.trap == CRIMSON_TRAP:
            if (not self._jill_present() or self.current_room is None or self.horde_active()
                    or self.wrong_door.active):
                return False
            if not self.crimson().start(self.current_room):
                return False                          # still making the last ones / model not loaded: later
            self.notices.append(f"Crimson Head Trap! {sender} woke the dead.")
            return True
        if item.trap in FUN_TRAPS:
            # pranks: only while Jill is really in the game (not the title screen)
            if not self._jill_present():
                return False
            self._fun_trap(item.trap, sender)
            return True
        if item.trap in ("Ammo Leak Trap", "Infinite Ammo (60s)"):
            inv = self.cur_inv
            if not inv or not self._jill_present() or self._menu_open(inv):
                return False                          # only while Jill is walking around
            if item.trap == "Ammo Leak Trap":
                self._ammo_leak(inv, sender)
            else:
                self._start_infinite_ammo(inv, sender)
            return True
        obj = self._jill()
        if not obj:
            return False
        hp, mx = self._hp(obj)
        if hp <= 0 or mx <= 0:
            return False
        if item.trap == "Damage Trap":
            # at least the set damage, and always at least one health state (TessarionAM, seed test 3:
            # a 25 % hit from full health left him on Fine)
            new = min(hp - mx * self.trap_damage_percent // 100, below_next_state(hp, mx))
            new = max(new, 0 if self.trap_can_kill else 1)
            if new <= 0:
                self.ignore_death_until = 0.0            # a trap death IS Jill's own death
            self._set_hp(obj, new)
            log.info("Damage Trap: Jill's health %d -> %d.", hp, new)
            self.notices.append("Damage Trap! " + item.label.split(" from ")[-1] + " hurt you.")
        elif item.trap == "Poison Trap":
            addr = obj + hv.JILL_POISON_OFFSET
            b = self.conn.read_bytes(addr, 1)[0]
            self.conn.write_bytes(addr, bytes([b | (1 << hv.JILL_POISON_BIT)]))
            log.info("Poison Trap: Jill is poisoned.")
            self.notices.append("Poison Trap! Find a Blue Herb.")
        elif item.trap == "Critical Damage Trap":
            # TessarionAM: rare, and puts Jill on one health. Never kills (she's already at 1 = no change).
            self._set_hp(obj, min(hp, 1))
            log.info("Critical Damage Trap: Jill's health %d -> %d.", hp, min(hp, 1))
            self.notices.append("CRITICAL DAMAGE TRAP! " + sender + " left you on 1 health.")
            # 2026-12-16 (TessarionAM): the red danger flash (once a fun trap of its own) plays here
            self.fun_requests.append((CRITICAL_FLASH, sender))
        return True

    def _fun_trap(self, name: str, sender: str):
        """Queue a fun trap for the client window (fun_requests) or the overlay (notices).
        Messages with a delay go to timed_notices: (due time, text, kind)."""
        now = time.time()
        log.info("%s from %s.", name, sender)
        # v0.9.9 (TessarionAM): Archipelago's own "X sent you <trap>" line is held back by the client
        # until the prank is over (fun_done), so it can't give the joke away.
        if name == "Fake Item Trap":
            have = {i.label.split(" from ")[0] for i in self.last_received}
            choices = [n for n in FAKE_ITEM_CHOICES if n not in have] or list(FAKE_ITEM_CHOICES)
            fake = self.rng.choice(choices)
            # exactly like a real one: the item's name in its own colour (TessarionAM, 2026-12-16)
            from BaseClasses import ItemClassification
            from ..items import item_table
            from .overlay import item_colour
            kind = item_table[fake].kind if fake in item_table else None
            flags = 1 if kind & ItemClassification.progression else 2 if kind & ItemClassification.useful else 0
            # the same line as the real one (TessarionAM, 2026-12-16 20:26): your own trap reads like one
            # of your own checks ("You found your X."), another player's like a received item
            if sender == getattr(self, "own_name", None):
                self.notices.append(([("You found your ", None), (fake, item_colour(flags)), (".", None)], "found"))
            else:
                self.notices.append(([(f"{sender} sent you ", None), (fake, item_colour(flags)), (".", None)],
                                     "received"))
            self.timed_notices.append((now + 3.0, f"...Just kidding! ({fake} was a fake item sent by {sender})",
                                       "info"))
            self.fun_done.append((now + 3.0, name))
        elif name == "Fake Death Link Trap":
            if self.alone:                              # nobody else could have died (an older seed)
                self.fun_done.append((now, name))
                return
            what = "dies." if self.death_link_kill else "loses a health state."
            self.notices.append(("Death Link! Jill " + what, "info"))
            self.timed_notices.append((now + 3.0, f"...Just kidding! (Fake Death Link from {sender})", "info"))
            self.fun_done.append((now + 3.0, name))
        else:
            self.fun_requests.append((name, sender))       # crash box, screen: client side

    def play_game_sound(self, bank: int, sound_id: int) -> bool:
        """Queue one of the game's own sound effects (sSound 0x4E0C40, via the game-thread routine).
        False = not possible right now (no game / routine / sound system, or another call running)."""
        if not self.conn:
            return False
        saver = self._ensure_hook()
        if saver is None:
            return False
        try:
            return saver.play_sound(bank, sound_id)
        except (AutosaveError, ProcessError) as exc:
            log.warning("Couldn't play game sound %d/%d: %s", bank, sound_id, exc)
            return False

    def _flush_timed_notices(self):
        now = time.time()
        due = [n for n in self.timed_notices if n[0] <= now]
        self.timed_notices = [n for n in self.timed_notices if n[0] > now]
        for _, text, kind in due:
            self.notices.append((text, kind))

    def _ammo_leak(self, inv: int, sender: str):
        """Ammo Leak Trap: one ammo stack, picked at random from Jill's inventory and the item box
        (never the client's record slots), disappears. Loaded ammo in guns is left alone."""
        inv_base = inv + hv.INVENTORY_SLOTS_OFFSET
        box_base = inv + hv.ITEM_BOX_OFFSET
        found = []
        for i, (iid, qty) in enumerate(self._slots(inv)[:8]):
            if iid in AMMO_IDS and qty > 0:
                found.append((inv_base + i * SLOT.size, iid, qty, f"inventory slot {i + 1}"))
        box = self.conn.read_bytes(box_base, SEED_TAG_SLOT * SLOT.size)
        for i in range(SEED_TAG_SLOT):
            iid, qty = SLOT.unpack_from(box, i * SLOT.size)
            if iid in AMMO_IDS and qty > 0:
                found.append((box_base + i * SLOT.size, iid, qty, f"item box slot {i + 1}"))
        if not found:
            log.info("Ammo Leak Trap from %s: no ammo to leak.", sender)
            self.notices.append("Ammo Leak Trap from " + sender + " - but you had no ammo!")
            return
        addr, iid, qty, where = self.rng.choice(found)
        if SLOT.unpack(self.conn.read_bytes(addr, SLOT.size)) == (iid, qty):
            self.conn.write_bytes(addr, SLOT.pack(*EMPTY))
        name = AMMO_NAMES.get(iid, f"item {iid}")
        log.info("Ammo Leak Trap from %s: removed %s x%d (%s).", sender, name, qty, where)
        self.notices.append(f"Ammo Leak! {sender} took your {name} x{qty} ({where}).")

    def _start_infinite_ammo(self, inv: int, sender: str):
        self.infinite_until = time.time() + INFINITE_AMMO_SECONDS
        self.infinite_floor = {}
        log.info("Infinite Ammo from %s for %d s.", sender, INFINITE_AMMO_SECONDS)
        self.notices.append(f"Infinite Ammo for {INFINITE_AMMO_SECONDS} seconds! (from {sender})")
        self._infinite_ammo(inv)

    def _infinite_ammo(self, inv: int):
        """While Infinite Ammo runs, keep the equipped gun's loaded rounds (equipped slot +0x84, and
        the matching inventory slot) at the level it had when the effect started (or, for an empty
        gun, GUN_CAPACITY). EXPERIMENTAL: which copy the game counts down is to be confirmed."""
        if not self.infinite_until:
            return
        if time.time() >= self.infinite_until:
            self.infinite_until, self.infinite_floor = 0.0, {}
            self.notices.append("Infinite Ammo has run out.")
            log.info("Infinite Ammo ended.")
            return
        eq = inv + EQUIPPED_SLOT_OFFSET
        eid, eqty = SLOT.unpack(self.conn.read_bytes(eq, SLOT.size))
        if eid not in GUN_CAPACITY:
            return
        floor = self.infinite_floor.setdefault(eid, eqty if eqty > 0 else GUN_CAPACITY[eid])
        if eqty < floor:
            self.conn.write_bytes(eq, SLOT.pack(eid, floor))
        base = inv + hv.INVENTORY_SLOTS_OFFSET
        for i, (iid, qty) in enumerate(self._slots(inv)[:8]):
            if iid == eid and qty < floor:
                self.conn.write_bytes(base + i * SLOT.size, SLOT.pack(eid, floor))

    def _jill_present(self) -> bool:
        """True when Jill's character object exists with health > 0."""
        obj = self._jill()
        if not obj:
            return False
        try:
            return struct.unpack("<i", self.conn.read_bytes(obj + hv.JILL_HEALTH_OFFSET, 4))[0] > 0
        except Exception:
            return False

    def _jill(self) -> int:
        """Address of Jill's character object, or 0 (verified path, see
        claude/health-and-death.md). 0 at the title screen / while loading.
        Looked up once per tick (it was read 5 times per tick); calls from outside a tick (the
        item box button, shortcuts) always read it fresh."""
        if self._in_tick and self._jill_cache is not None:
            return self._jill_cache
        obj = self._read_jill()
        if self._in_tick:
            self._jill_cache = obj
        return obj

    def _read_jill(self) -> int:
        try:
            mgr = self._u32(self.char_mgr_ptr)
            if not mgr:
                return 0
            lo, hi = self._u32(mgr + 0x20), self._u32(mgr + 0x24)
            index = (hi >> 16) & 0xFFFF
            if index >= 0x40:
                return 0
            entry = mgr + 0x8B0 + index * 24
            obj = self._u32(entry)
            if not obj or self._u32(entry + 4) != lo:
                return 0
            return obj
        except Exception:
            return 0

    def _u32(self, addr: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(addr, 4))[0]

    def _defense(self, inv: int) -> Dict[int, int]:
        return {iid: struct.unpack("<i", self.conn.read_bytes(inv + off, 4))[0]
                for iid, off in hv.DEFENSE_COUNT_OFFSETS.items()}

    def _slots(self, inv: int):
        return parse_slots(self.conn.read_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, GUARDED_SLOTS * SLOT.size))

    # ---------------------------------------------------------------- pickups
    def _guard(self, inv: int, bits: Dict[str, bool], slots):
        now = time.time()
        if self.last_bits is not None:
            turned_on = sum(1 for n, on in bits.items() if on and not self.last_bits[n])
            turned_off = sum(1 for n, on in bits.items() if self.last_bits[n] and not on)
            if turned_on >= LOAD_BURST or turned_off >= LOAD_BURST:
                # several pickups at once = a save was loaded, not a pickup. Taking "vanilla"
                # items back now would remove items the player legitimately holds (seed test 2:
                # a reload set the Battery Pack count to 0). Just take the new state as given.
                log.info("A save was loaded (%d pickup flags changed at once) - not taking anything back.",
                         turned_on)
                self.pending_removals = []
                self.maybe_put_back.clear()
                self.as_armed, self.last_load_time = False, now
                return
            for name, on in bits.items():
                was = self.last_bits[name]
                vanilla = DETECTED_PICKUPS[name][2]
                here = _pickup_room_of().get(name) in (None, self.current_room)
                if was and not on and (player_put_back(self.last_inv, slots, vanilla)
                                       or (here and self._lost_recently(vanilla, slots, now))):
                    self._mark_put_back(name)
                elif was and not on and here:
                    # nothing seen leaving yet: the item may leave the inventory a moment later
                    self.maybe_put_back[name] = (now, _count(slots, vanilla))
                elif on and not was:
                    log.info("Check found: %s", name)
                    self.journal.write(event="check_collected", location=name)
                    if name in self.put_back:
                        self.put_back.discard(name)
                        if name in self.state.put_back:
                            self.state.put_back.remove(name)
                            self.state_file.save(self.state)
                        log.info("You took your own item back (%s): it stays with you.", name)
                        self.journal.write(event="vanilla_kept", location=name, why="player re-took own item")
                    else:
                        self.pending_removals.append((name, *self._before_pickup(vanilla), now))
        for name, (t0, had) in list(self.maybe_put_back.items()):
            if now - t0 > PUT_BACK_WINDOW or bits.get(name) or _pickup_room_of().get(name) not in (None, self.current_room):
                del self.maybe_put_back[name]
            elif _count(slots, DETECTED_PICKUPS[name][2]) < had:
                del self.maybe_put_back[name]
                self._mark_put_back(name)
        still = []
        for name, before, before_def, t0 in self.pending_removals:
            vanilla = DETECTED_PICKUPS[name][2]
            if vanilla in NO_TAKE_BACK:
                continue                       # e.g. maps: nothing to take back
            if vanilla in hv.DEFENSE_COUNT_OFFSETS:
                result = self._take_back_count(inv, vanilla, before_def[vanilla])
                if result == "wait" and now - t0 < WAIT_FOR_VANILLA:
                    still.append((name, before, before_def, t0))
                elif result == "done":
                    self.journal.write(event="vanilla_removed", location=name)
                else:
                    log.warning("Left the %s count alone after %s.", vanilla, name)
                    self.journal.write(event="vanilla_not_removed", location=name, why=f"count {result}")
                continue
            after = self._slots(inv)
            if name in SCENE_HANDOVERS:
                plan = [(i, EMPTY) for i, (b, a) in enumerate(zip(before, after)) if a[0] == vanilla and b[0] != vanilla][:1]
                if not plan and now - t0 < HANDOVER_WAIT:
                    still.append((name, before, before_def, t0))
                    continue
            else:
                plan = plan_removal(before, after, vanilla)
            if plan == [] and now - t0 < WAIT_FOR_VANILLA:
                still.append((name, before, before_def, t0))
                continue
            if not plan:
                why = "no item seen" if plan == [] else "unexpected inventory change"
                log.warning("Left the inventory alone after %s (%s).", name, why)
                self.journal.write(event="vanilla_not_removed", location=name, why=why)
                continue
            if self._apply(inv, plan, after):
                self.journal.write(event="vanilla_removed", location=name)
            else:
                log.warning("Couldn't take back the vanilla item for %s - left it.", name)
                self.journal.write(event="vanilla_not_removed", location=name, why="slot changed")
        self.pending_removals = still

    def _mark_put_back(self, name: str) -> None:
        self.put_back.add(name)
        self.maybe_put_back.pop(name, None)
        if name not in self.state.put_back:
            self.state.put_back.append(name)
            self.state_file.save(self.state)
        log.info("You put the item back (%s). Taking it again will leave it with you.", name)
        self.journal.write(event="put_back", location=name)

    def _before_pickup(self, vanilla: int):
        """The inventory and counts from before a pickup whose flag has just been seen. Normally the end of
        the last tick; but the item can arrive between that tick's look at the flags and its end, and then
        it is in there already (2026-12-24 23:29:46: Aqua Ring Exit's Magnum Rounds stayed with Jill).
        So where the last tick gained this very item and the client delivered nothing, the start of that tick."""
        if self.last_start and self.last_start[0] == self.state.delivered:
            _n, slots, counts = self.last_start
            if vanilla in counts and counts[vanilla] < self.last_def[vanilla]:
                return self.last_inv, {**self.last_def, vanilla: counts[vanilla]}
            if plan_removal(slots, self.last_inv, vanilla):
                return slots, self.last_def
        return self.last_inv, self.last_def

    def _lost_recently(self, item_id: int, slots, now: float) -> bool:
        """Jill held more of item_id at some read in the last PUT_BACK_WINDOW seconds than now."""
        have = _count(slots, item_id)
        return any(t >= now - PUT_BACK_WINDOW and counts.get(item_id, 0) > have for t, counts in self.inv_hist)

    def _restore_qty(self, iid: int) -> int:
        """What a received copy comes with: a gun loaded, a key with its uses (2026-12-20: the first
        restore gave Barry's Magnum 1 round)."""
        from ..game_data import DELIVERY_QUANTITY
        return int(self.key_qty.get(iid) or self.guns.get(iid, {}).get("clip") or DELIVERY_QUANTITY.get(iid, 1))

    def _top_up_restored_guns(self, inv: int) -> None:
        """Once: a gun given back by the first restore build holds 1 round - fill it to how it's
        received (TessarionAM 2026-12-20: Barry's Magnum had one shot and he never fired). Only a gun
        still holding exactly 1; keys are left as they are (a use may really have been spent)."""
        if self.state.restore_topped or not self.state.restored:
            return
        self.state.restore_topped = True
        self.state_file.save(self.state)
        guns = {name: iid for iid, name in EXCESS_TAKE_BACK.items() if iid in (15, 13)}
        items = {k.split("|")[1] for k in self.state.restored}
        for name, iid in guns.items():
            if name not in items:
                continue
            full = self._restore_qty(iid)
            places = [(inv + hv.ITEM_BOX_OFFSET, hv.ITEM_BOX_SLOTS - 2), (inv + hv.INVENTORY_SLOTS_OFFSET, 8)]
            for base, n in places:
                slots = parse_slots(self.conn.read_bytes(base, n * SLOT.size))
                k = next((i for i, (sid, q) in enumerate(slots) if sid == iid and q == 1), None)
                if k is not None:
                    self.conn.write_bytes(base + k * SLOT.size, SLOT.pack(iid, full))
                    log.info("Filled the given-back %s to %d rounds.", name, full)
                    break

    def _restore_wrong_takebacks(self, inv: int, received: List[Incoming]) -> None:
        """Give back what an older client took as an "extra" while it was disconnected: a journal
        "excess_removed" entry whose count of received copies is below what had really been
        delivered of that item (2026-12-20: 0 counted, 1 delivered). Once per entry (state)."""
        if self._restore_checked:
            return
        self._restore_checked = True
        self._top_up_restored_guns(inv)
        done = set(self.state.restored)
        names = {v: k for k, v in EXCESS_TAKE_BACK.items()}
        todo = []
        for e in self.journal.entries():
            if e.get("event") != "excess_removed" or e.get("item") not in names:
                continue
            key = f"{e.get('time')}|{e.get('item')}|{e.get('where')}"
            if key in done:
                continue
            iid = names[e["item"]]
            delivered = sum(1 for r in received[:self.state.delivered] if r.game_id == iid and not r.trap)
            if int(e.get("received", 0)) < delivered:
                todo.append((key, iid, e["item"]))
        for key, iid, name in todo:
            try:
                hidden = inv + hv.HIDDEN_SLOTS_OFFSET
                qty = self._restore_qty(iid)
                if iid in HIDDEN_SLOT_ITEMS and SLOT.unpack(self.conn.read_bytes(hidden, SLOT.size)) == EMPTY:
                    self.conn.write_bytes(hidden, SLOT.pack(iid, qty))
                else:
                    deliver_to_box(self.conn, inv, iid, qty, self.journal, reason="restore wrong take-back")
            except Exception:
                log.warning("Couldn't give back the %s yet - will try again next start.", name)
                continue
            self.state.restored.append(key)
            self.state.restore_topped = True       # given back with the right amount already
            self.state_file.save(self.state)
            log.info("Gave back the %s that was wrongly taken while the client was disconnected.", name)
            self.notices.append(f"Your {name} is back in the item box.")

    def _excess_weapon_tick(self, inv: int, number: Optional[int], received: List[Incoming]) -> None:
        """Barry's Magnum (and the Assault Shotgun) are in the item pool; their game copies (Barry's
        body / the Altar choice) are extras. Outside the scene room, with the menu closed, count
        Jill's copies (inventory + item box) against the ones delivered from the multiworld and
        take the extra ones away: from the box first, then an inventory copy that isn't the only
        one while it's equipped (a held gun is never pulled out of her hands)."""
        if number is None:
            return
        if self.state.pending is not None or self.as_deadline is not None:
            return
        try:
            if self._menu_open(inv):
                return
            inv_slots = self._slots(inv)            # 8 slots + the hidden Lock Pick slot
            box_base = inv + hv.ITEM_BOX_OFFSET
            box = parse_slots(self.conn.read_bytes(box_base, (hv.ITEM_BOX_SLOTS - 2) * SLOT.size))
            equipped = SLOT.unpack(self.conn.read_bytes(inv + EQUIPPED_SLOT_OFFSET, SLOT.size))[0]
        except Exception:
            return
        for iid, name in EXCESS_TAKE_BACK.items():
            sent = sum(1 for r in received[:self.state.delivered] if r.game_id == iid and not r.trap)
            in_inv = [i for i, (sid, _q) in enumerate(inv_slots) if sid == iid]
            in_box = [i for i, (sid, _q) in enumerate(box) if sid == iid]
            extra = len(in_inv) + len(in_box) - sent
            if extra <= 0:
                self.excess_seen.pop(iid, None)
                continue
            first = self.excess_seen.setdefault(iid, time.time())
            if time.time() - first < EXCESS_WAIT:
                continue
            while extra > 0:
                if in_box:
                    i = in_box.pop()
                    addr, old = box_base + i * SLOT.size, tuple(box[i])
                    where = "item box"
                elif in_inv and not (equipped == iid and len(in_inv) == 1):
                    i = in_inv.pop()
                    addr, old = inv + hv.INVENTORY_SLOTS_OFFSET + i * SLOT.size, tuple(inv_slots[i])
                    where = "inventory"
                else:
                    break                          # the only copy is in her hands: try again later
                if SLOT.unpack(self.conn.read_bytes(addr, SLOT.size)) != old:
                    break                          # changed under us: look again next tick
                self.conn.write_bytes(addr, SLOT.pack(*EMPTY))
                extra -= 1
                log.info("Took back an extra %s from the %s (%d received from the multiworld).", name, where, sent)
                self.journal.write(event="excess_removed", item=name, where=where, received=sent)

    def _defense_tick(self, inv: int) -> None:
        """Keep the equipped defensive item in step with the counts, as the game does itself.
        1. Equipped with none left: the game's defence routine only takes one off when the count is
           above 0 (0x6A9F57), so it never ran out (players' report, 2026-12-15: a new game starts
           with one equipped and none held). Put it away with the game's own function
           (remove_defense) - what the game does when the last one is used.
        2. Nothing equipped but some held (TessarionAM, 2026-12-15 05:29: received daggers didn't
           auto-equip after fix 1): equip one with the game's own request (equip_defense) -
           a dagger first, otherwise the stun gun (type 3 for Jill, as the game picks it at
           0x6A9FE1). Both run on the game's thread while Jill can move, after a second."""
        jill = self._jill()
        if not jill:
            self.defense_zero_since = None
            return
        try:
            kind = struct.unpack("<i", self.conn.read_bytes(jill + JILL_DEFENSE, 4))[0]
            counts = self._defense(inv)
            if self._menu_open(inv):
                self.defense_zero_since = None
                return
        except Exception:
            return
        if kind in (1, 2, 3):
            self.last_defense_kind, self.defense_refused = kind, None
        action = None
        if kind in (1, 2, 3) and counts[112 if kind == 1 else 121] <= 0:
            action = ("remove_defense", ())
        elif kind == 0 and (counts[112] > 0 or counts[121] > 0):
            stun = 3 if self._u32(jill + JILL_VARIANT) else 2
            # 2026-12-15 (his seed's log): the game takes the item off when one is used, so after a
            # stun gun use we used to equip a dagger. Re-equip the kind Jill had, while she has any.
            if self.last_defense_kind in (2, 3) and counts[121] > 0:
                pick = stun
            else:
                pick = 1 if counts[112] > 0 else stun
            if self.defense_refused == pick and counts[112] > 0 and counts[121] > 0:
                pick = stun if pick == 1 else 1        # the game didn't take it (his log 2026-12-25 17:50:27: eight times)
            action = ("equip_defense", (pick,))
        if action is None:
            self.defense_zero_since = None
            return
        now = time.time()
        if self.defense_zero_since is None:
            self.defense_zero_since = now
            return
        if now - self.defense_zero_since < DEFENSE_STUCK_AFTER or now < self.defense_retry_at:
            return
        saver = self._ensure_hook()
        if saver is None or not saver.call_ready():
            return
        try:
            saver.request_call(action[0], jill, action[1], in_control=True)
        except (AutosaveError, ProcessError) as exc:
            log.warning("Couldn't update the defensive item (%s): %s", action[0], exc)
            self.defense_retry_at = now + 10
            return
        self.defense_retry_at = now + 5          # the call runs once Jill can move; check again then
        if action[0] == "remove_defense":
            log.info("Defensive item %s was equipped with none left (count 0) - put it away, as the "
                     "game does when the last one is used.", "dagger" if kind == 1 else "stun gun")
        else:
            self.defense_refused = action[1][0]                # until it is seen on her
            log.info("Defensive items held but none equipped - equipped the %s, as the game does.",
                     "dagger" if action[1][0] == 1 else "stun gun")

    def _take_back_count(self, inv: int, item_id: int, before: int) -> str:
        """A vanilla dagger / battery pack was picked up: put the count back to `before`."""
        addr = inv + hv.DEFENSE_COUNT_OFFSETS[item_id]
        now = struct.unpack("<i", self.conn.read_bytes(addr, 4))[0]
        if now == before:
            return "wait"
        if now != before + 1:
            return "changed unexpectedly"
        self.conn.write_bytes(addr, struct.pack("<i", before))
        return "done" if struct.unpack("<i", self.conn.read_bytes(addr, 4))[0] == before else "write failed"

    def _apply(self, inv, plan, expected) -> bool:
        self._barry = None                               # ours, not Barry's
        base = inv + hv.INVENTORY_SLOTS_OFFSET
        for index, (iid, qty) in plan:
            addr = base + index * SLOT.size
            if SLOT.unpack(self.conn.read_bytes(addr, SLOT.size)) != tuple(expected[index]):
                return False
            self.conn.write_bytes(addr, SLOT.pack(iid, qty))
            if SLOT.unpack(self.conn.read_bytes(addr, SLOT.size)) != (iid, qty):
                return False
        return True

    # ---------------------------------------------------------------- deliveries
    def _deliver(self, inv: int, received: List[Incoming]):
        st = self.state
        if st.pending is not None:
            self._resolve_pending(inv)
        if st.delivered >= len(received) or time.time() < self.next_delivery_try:
            return
        if self.as_deadline is not None:
            return          # an autosave is copying the game: no item may land halfway through
        item = received[st.delivered]
        if item.trap in RETIRED_ITEMS:                    # a scrapped trap from an older seed
            self._finish(item, "scrapped trap - nothing happens")
            return
        if item.trap:
            if item.index in st.applied_traps:            # e.g. re-sent after loading a save
                self._finish(item, "(trap already applied earlier)")
                return
            if item.trap == STARS_EMBLEM:                 # not a trap: counted and announced now
                if not self._apply_trap(item):
                    self.next_delivery_try = time.time() + 2
                    return
                st.applied_traps.append(item.index)
                self._finish(item, "counted")
                return
            # traps wait their turn (_trap_queue_tick); other items keep arriving meanwhile
            st.trap_queue.append({"index": item.index, "trap": item.trap, "label": item.label})
            st.applied_traps.append(item.index)
            self._finish(item, "trap queued")
            return
        if item.game_id is None:
            log.error("Can't deliver %s: no in-game item for it yet. Noted in the client state file.", item.label)
            st.undeliverable.append({"index": item.index, "label": item.label})
            st.delivered += 1
            self.state_file.save(st)
            return
        if no_inventory_item(item.game_id):   # maps, files, the license, souls: the ticks act on them
            self._finish(item, "received, no inventory item")
            return
        qty = self.key_qty.get(item.game_id) or self.guns.get(item.game_id, {}).get("clip") or delivery_quantity(item.game_id)   # keys: the seed's door count
        if item.game_id in AMMO_IDS and self.ammo_mode:
            qty = ammo_amount(item.game_id, self.ammo_mode, item.key or str(item.index), self.ammo_custom)   # option ammo_amounts
        if item.game_id == DEFENCE_BUNDLE:
            # several counters in one delivery; "multi" lets _resolve_pending finish a half-done one
            multi = []
            for iid, add in DEFENCE_BUNDLE_CONTENTS.items():
                addr = inv + hv.DEFENSE_COUNT_OFFSETS[iid]
                old = struct.unpack("<i", self.conn.read_bytes(addr, 4))[0]
                multi.append([addr, old, old + add])
            st.pending = {"index": item.index, "game_id": item.game_id, "multi": multi}
            self.state_file.save(st)
            for addr, _, new in multi:
                self.conn.write_bytes(addr, struct.pack("<i", new))
            self._finish(item, "Defence Bundle (daggers %d, battery packs %d)" % (multi[0][2], multi[1][2]))
            return
        if item.game_id in hv.DEFENSE_COUNT_OFFSETS:
            addr = inv + hv.DEFENSE_COUNT_OFFSETS[item.game_id]
            new = struct.unpack("<i", self.conn.read_bytes(addr, 4))[0] + qty
            st.pending = {"index": item.index, "address": addr, "game_id": item.game_id, "count": new}
            self.state_file.save(st)
            self.conn.write_bytes(addr, struct.pack("<i", new))
            self._finish(item, f"defensive items (now {new})")
            return
        if item.game_id in HIDDEN_SLOT_ITEMS:
            hidden = inv + hv.HIDDEN_SLOTS_OFFSET
            if SLOT.unpack(self.conn.read_bytes(hidden, SLOT.size)) == EMPTY:
                st.pending = {"index": item.index, "address": hidden, "game_id": item.game_id, "qty": qty}
                self.state_file.save(st)
                self.conn.write_bytes(hidden, SLOT.pack(item.game_id, qty))
                self._finish(item, "Jill's hidden Lock Pick slot")
                return
        # the log shows how much ammo an ammo item gave (TessarionAM checks amounts from the log)
        amount = f" (amount {qty})" if item.game_id in AMMO_IDS else ""
        st.pending = {"index": item.index, "address": None, "game_id": item.game_id, "qty": qty,
                      "tag": delivery_tag(item)}
        self.state_file.save(st)
        try:
            # Boss Rush: the Signal Rockets come after the Lab Tyrant, on the way out - no item box
            direct = (item.starting or item.game_id in DIRECT_INVENTORY_ITEMS
                      or (self.boss_rush and item.game_id == SIGNAL_ROCKETS_ID))
            if self.destination == INVENTORY_THEN_BOX or direct:
                try:
                    d = deliver_to_inventory(self.conn, inv, item.game_id, qty, self.journal,
                                             reason=delivery_tag(item))
                    self._finish(item, f"Jill's inventory, slot {d.slot_number}" + amount)
                    return
                except InventoryFull:
                    name = item.label.split(" from ")[0]
                    if direct:
                        # must NOT go to a box (it may be what you need to reach one): wait for room
                        st.pending = None
                        self.state_file.save(st)
                        log.warning("Inventory full - make room for %s (it can't go to the item box).", item.label)
                        self.notices.append(f"Make room in your inventory: {name} is waiting for you.")
                        self.next_delivery_try = time.time() + 15
                        return
                    log.info("Inventory full - %s goes to the item box instead.", item.label)
                    self.notices.append(f"Inventory full: {name} went to the item box.")
            d = deliver_to_box(self.conn, inv, item.game_id, qty, self.journal, reason=delivery_tag(item),
                               stack_limit=STACK_LIMITS.get(item.game_id))
        except DeliveryError as exc:
            st.pending = None
            self.state_file.save(st)
            log.warning("Couldn't deliver %s yet: %s Retrying in 10 s.", item.label, exc)
            self.next_delivery_try = time.time() + 10
            return
        self.state.box_unseen.append(item.label.split(" from ")[0] + (f" ({qty})" if qty > 1 else ""))
        self._finish(item, f"item box slot {d.slot_number}" + amount)

    def _blue_herb_available(self) -> bool:
        """TessarionAM, 2026-12-17: a Poison Trap waits until Jill can cure it - a Blue Herb in her
        inventory or the item box, or one in logic (blue_herb_in_logic, set by the client from the
        tracker)."""
        if getattr(self, "blue_herb_in_logic", True):
            return True
        try:
            inv = self.cur_inv
            slots = self._slots(inv)[:8]
            box = parse_slots(self.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, (hv.ITEM_BOX_SLOTS - 2) * SLOT.size))
        except Exception:
            return False
        return any(iid == BLUE_HERB_ID for iid, _q in list(slots) + list(box))

    def _trap_queue_tick(self):
        """Play the first queued trap that may play now (see ROOM_TRAPS / TRAP_GAP)."""
        st, now = self.state, time.time()
        if not st.trap_queue or now < getattr(self, "last_trap_at", 0.0) + TRAP_GAP:
            return
        for entry in list(st.trap_queue):
            if entry["trap"] in RETIRED_ITEMS:            # queued before it was scrapped
                st.trap_queue.remove(entry)
                self.state_file.save(st)
                continue
            if entry["trap"] == "Poison Trap" and not self._blue_herb_available():
                continue                              # waits until a Blue Herb is held or in logic
            if entry["trap"] in ROOM_TRAPS:
                if (getattr(self, "room_effect_busy", False) or self.current_room is None
                        or self.current_room == getattr(self, "last_room_trap_room", None)
                        or now < getattr(self, "room_since", 0.0) + ROOM_SETTLE):
                    continue                          # waits for the next room
            if not self._apply_trap(Incoming(entry["index"], None, entry["label"], trap=entry["trap"])):
                continue                              # not now (Jill not in the game, a door trap busy)
            st.trap_queue.remove(entry)
            self.state_file.save(st)
            self.last_trap_at = now
            if entry["trap"] in ROOM_TRAPS:
                self.last_room_trap_room = self.current_room
            log.info("Trap played: %s (%d still queued)", entry["label"], len(st.trap_queue))
            return

    def _finish(self, item: Incoming, where: str):
        self.state.delivered = item.index + 1
        self.state.pending = None
        self.state_file.save(self.state)
        if self.cur_inv:
            self._write_marker(self.cur_inv)
        log.info("Received %s -> %s", item.label, where)
        if item.message and not item.trap:          # e.g. a spare Stars Emblem's junk item
            self.notices.append(item.message)

    def _marker_address(self, inv: int) -> int:
        return inv + hv.ITEM_BOX_OFFSET + SAVE_MARKER_SLOT * SLOT.size

    def _check_save_marker(self, inv: int, bits: Dict[str, bool]):
        """Received items live in the game's memory, so loading an older save (e.g. after dying)
        wipes the ones delivered since that save (seed test 2, 2026-11-11). We keep the number of
        delivered items in the LAST item box slot as {0, count}: it's saved with the game, so after
        a load it tells us exactly what that save already has, and we deliver the rest again."""
        st = self.state
        if st.pending is not None:
            self._resolve_pending(inv)          # settle an interrupted delivery first
        mid, mcount = SLOT.unpack(self.conn.read_bytes(self._marker_address(inv), SLOT.size))
        if self.force_marker:                    # /redeliver: the player's choice wins
            self.force_marker = False
            self._write_marker(inv)
            return
        if mid != 0 or mcount < 0:
            if not self.marker_warned:
                self.marker_warned = True
                log.warning("The last item box slot (256) holds an item, so the client can't track "
                            "deliveries in your save. Please keep box slot 256 empty.")
                self.notices.append("Please keep item box slot 256 empty (the client uses it).")
            return
        if mcount == st.delivered:
            return
        if mcount < st.delivered:
            new_game = not any(bits.values())
            if mcount == 0 and not new_game:
                # an older save from before the marker existed, or the marker was cleared
                if not self.marker_warned:
                    self.marker_warned = True
                    log.warning("This save has no delivery record. If you're missing items, type "
                                "/redeliver 0 (everything is sent again; you may get duplicates).")
                    self.notices.append("Missing items after loading? Type /redeliver 0 in the client.")
                self._write_marker(inv)
                return
            log.info("Loaded a save made after %d received items (client had delivered %d) - "
                     "sending items %d onwards again.", mcount, st.delivered, mcount)
            self.notices.append(f"Earlier save loaded: re-sending {st.delivered - mcount} item(s).")
        else:
            log.info("This save already has %d received items (client record said %d) - "
                     "continuing from there.", mcount, st.delivered)
        st.delivered = mcount
        self.state_file.save(st)
        self.as_armed, self.last_load_time = False, time.time()     # a save was loaded

    def _write_marker(self, inv: int):
        addr = self._marker_address(inv)
        mid, _ = SLOT.unpack(self.conn.read_bytes(addr, SLOT.size))
        if mid == 0:
            self.conn.write_bytes(addr, SLOT.pack(0, self.state.delivered))

    def _resolve_pending(self, inv: int):
        """The client stopped mid-delivery last time: was the write done?"""
        p = self.state.pending
        landed = False
        if "multi" in p:
            # finish whichever counter wasn't written yet; a counter that moved otherwise is left alone
            for addr, old, new in p["multi"]:
                if struct.unpack("<i", self.conn.read_bytes(addr, 4))[0] == old:
                    self.conn.write_bytes(addr, struct.pack("<i", new))
            landed = True
        elif "count" in p:
            landed = struct.unpack("<i", self.conn.read_bytes(p["address"], 4))[0] == p["count"]
        elif p.get("address"):
            landed = SLOT.unpack(self.conn.read_bytes(p["address"], SLOT.size)) == (p["game_id"], p["qty"])
        else:
            # find the box slot chosen for THIS delivery (journal "intent" carries its unique tag)
            intents = [e for e in self.journal.entries()
                       if e.get("event") == "intent" and e.get("reason") == p.get("tag")]
            if intents:
                address = intents[-1]["address"]
                expect = tuple(intents[-1].get("expect") or (p["game_id"], p["qty"]))   # stacks: old+new
                landed = SLOT.unpack(self.conn.read_bytes(address, SLOT.size)) == expect
        if landed:
            self.state.delivered = p["index"] + 1
            log.info("Item %d had already been delivered before the client stopped.", p["index"])
        self.state.pending = None
        self.state_file.save(self.state)
        if landed:
            self._write_marker(inv)

    def redeliver_from(self, index: int):
        """After reloading an older save: deliver everything from received item `index` again."""
        self.state.delivered = max(0, index)
        self.state.pending = None
        self.state_file.save(self.state)
        self.force_marker = True


AMMO_NAMES = {16: "Grenade Shells", 17: "Handgun Magazine", 18: "Shotgun Shells", 19: "Acid Shells",
              20: "Incendiary Shells", 25: "Magnum Rounds"}


class RocketGoalWatcher:
    """Goal "complete_game" (TessarionAM 2026-12-20 12:24): "It should only send the release and
    mark as complete on signal rockets use on the helipad."

    Done when, in the Heliport (0x303), the Signal Rockets were held (inventory or box) and then
    are gone from both, while other items are still there, for CONFIRM seconds without leaving the
    room. The old check (Main Hall with an empty inventory soon after the Heliport) fired when he
    died in the Main Hall defence 9 minutes after visiting the Heliport and released his items.
    "Other items still there" keeps a death / title screen (everything empties) from counting.
    """
    HELIPORT, CONFIRM = 0x303, 1.0

    def __init__(self):
        self.had_rockets = False
        self.gone_since: Optional[float] = None

    def update(self, room: Optional[int], state, now: float) -> bool:
        """state: None if unknown, else (rockets held, any other item held)."""
        if room != self.HELIPORT or state is None:
            self.had_rockets, self.gone_since = False, None
            return False
        rockets, others = state
        if rockets:
            self.had_rockets, self.gone_since = True, None
            return False
        if not self.had_rockets or not others:
            self.gone_since = None
            return False
        if self.gone_since is None:
            self.gone_since = now
        return now - self.gone_since >= self.CONFIRM


class ResultGoalWatcher:
    """Goal "complete_game" from 2026-12-22 (TessarionAM: "if the player saves Barry and has to fight
    Helipad Tyrant after 'completing' the seed it feels strange", and the rockets are "fine since it
    ensures seeds cant break"). Done at the first of:
      * the game's results screen, the uBhdGUI_Result object, up for SEEN seconds;
      * after the rockets: the game back at an empty Main Hall (EndingWatcher - what the 2026-11-10
        full run showed after the ending);
      * FALLBACK seconds after the rockets, whatever was or wasn't seen: a finished seed always counts.
    Holding the rockets again (a save from before them was loaded) starts over."""
    SEEN, FALLBACK = 0.5, 600.0

    def __init__(self):
        self.seen_since: Optional[float] = None
        self.rockets_at: Optional[float] = None

    def rockets_used(self, now: float):
        if self.rockets_at is None:
            self.rockets_at = now

    def rockets_held(self):
        self.rockets_at = None

    def update(self, result: Optional[bool], now: float, ended: bool = False) -> bool:
        if not result:
            self.seen_since = None
        elif self.seen_since is None:
            self.seen_since = now
        if self.seen_since is not None and now - self.seen_since >= self.SEEN:
            return True
        return self.rockets_at is not None and (ended or now - self.rockets_at >= self.FALLBACK)


class EndingWatcher:
    """Goal "complete_game": the helicopter ending.

    Seen in TessarionAM's full run (2026-11-10): after the ending at the Heliport (room 0x303)
    the game drops back to a fresh state - room 0x106 (Main Hall) with an EMPTY inventory -
    while the credits/title load. We call the game complete when that happens within
    ENDING_WINDOW seconds of last being at the Heliport. (Dying at the Heliport reloads a
    save instead, which has items; /escaped stays as the manual backup.)
    UNVERIFIED as a goal signal until the seed test - it is what the log showed once.
    """
    HELIPORT, RESET_ROOM, ENDING_WINDOW = 0x303, 0x106, 600.0

    def __init__(self):
        self.last_heliport: Optional[float] = None

    def update(self, room: Optional[int], inventory_empty: bool, now: float) -> bool:
        if room == self.HELIPORT:
            self.last_heliport = now
            return False
        return (self.last_heliport is not None and room == self.RESET_ROOM and inventory_empty
                and now - self.last_heliport <= self.ENDING_WINDOW)


def delivery_tag(item: Incoming) -> str:
    """Unique per received item, so a restart can tell two identical herbs apart."""
    return f"AP item #{item.index}: {item.label}"


class GameNotReady(Exception):
    pass


def connect_to_game():
    conn = ProcessConnection("bhd.exe", writable=True)
    if not conn.connect():
        raise GameNotReady("bhd.exe is not running")
    build = hv.find_build(sha256_of(conn.exe_path))
    if build is None or not build.verified or build.key not in hv.FLAGS_POINTER:
        conn.disconnect()
        raise GameNotReady("this bhd.exe version isn't supported yet")
    inv_ptr = build.inventory_pointer - hv.DEFAULT_IMAGE_BASE + conn.module_base
    flags_ptr = hv.FLAGS_POINTER[build.key] - hv.DEFAULT_IMAGE_BASE + conn.module_base
    log.info("Game version: %s", build.description)
    conn.build_key = build.key
    return conn, inv_ptr, flags_ptr
