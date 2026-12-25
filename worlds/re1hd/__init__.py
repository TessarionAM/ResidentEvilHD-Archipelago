"""
Archipelago world for Resident Evil HD Remaster (Steam), Jill, Normal.

The whole game (Mansion, Courtyard, Residence, Caves, Altar, Laboratory).
Goal: complete the game (default) or just escape the mansion.
Data: Evil Resource; item IDs: BhdTool. See THIRD_PARTY.md for credits.
Licence: GPL-3.0.
"""

import logging
from collections import Counter
from itertools import permutations, product
from typing import Any, Dict, Iterable

from BaseClasses import Item, ItemClassification, Region, Tutorial
from worlds.AutoWorld import WebWorld, World
from worlds.LauncherComponents import Component, Type, components, launch as launch_component

from .data import box_gate_for, box_rooms_of
from .data import AMMO, EXTRAS, SECOND_STRENGTH, STRENGTH, roll_guns, GUN_STATS, BOOKS_VANILLA, GALLERY_COLOURS, GALLERY_VANILLA, book_swaps, ANSWER_IN, CLOCK, CLOCK_FILE, CLOCK_TIMES, KNIGHTS, ARSENAL, LAUNCHERS, SAMURAI, ABILITIES, ABILITY_LOCKS, ability_marker, BOSS_SOULS, SOULS_WITH_SHUFFLED_DOORS, CODE_FILES, CODE_NAMES, CODE_WORDS, DOG_FILE, DOG_WAYS, NO_PROGRESSION, with_dogs, GUN, GUN_LICENSE, GUNS, KEYPAD, LICENSE_ON, with_codes
from .data import BOSSES, BOSS_RUSH_ITEM, BOSS_RUSH_LOCATION, DIRECT_ITEMS, DOCUMENT_AT, DOORS, EITHER_ROOM, EVENTS, EVENT_NAMES, KEEP_VANILLA, MISSABLE, MISSABLE_POOL_ITEMS, POOL_SWAP, RETIRED_CHECKS, FINAL_REQUIRES, FINAL_ROOM, GOAL_ROOM, ROOMS, START
from .data import GATE_SIDE_STARTS, START_ROOM_MISSABLE, START_ROOMS_ALL, START_ROOMS_MANSION
from .data import FLAMETHROWER_LOCATIONS
from .game_data import DELIVERY_QUANTITY, DETECTED_PICKUPS, ROOM_NUMBERS, START_BOX_RIBBONS
from .items import RE1HDItem, item_name_groups, item_table
from .locations import BOSS_RUSH_LOCATION_ID, RE1HDLocation, all_location_ids, extra_location_table, location_name_groups, location_table
from .options import NOT_YET_IMPLEMENTED, OPTION_GROUPS, RE1HDOptions
from . import door_locks, door_shuffle

WORLD_VERSION = "0.9.37"
# The door randomiser isn't ready: no seed uses it and nothing mentions it (TessarionAM 2026-12-25). True for our own tests.
DOOR_RANDOMISER = False
LOCK_REROLLS = 40         # door randomiser: lock layouts tried before giving up (12 -> 40 on 2026-12-15: the game's one-way doors stay vanilla now, so fewer lock layouts can be joined up)
# random_start_room: a start needs at least this many locations reachable with nothing (sphere 0).
# 2026-11-15: a door-randomiser seed starting in the East Wing Storeroom had 1 and Archipelago's
# fill failed although our simulated fill had passed (it fails 3 times in 20 there); the plain
# doors' smallest working start, the Mining Area, has 5. Also the start check runs 3 simulated fills.
# 0.9.32: raised from 4 to 5 - with Barry's lift now one-way, two door-randomiser seeds in 60 with
# exactly 4 failed Archipelago's fill (our simulated fill passed them 38-39 times in 40).
MIN_START_LOCATIONS = 5
START_CHECK_RUNS = 3
# 2026-11-15: 1 seed in 60 (door randomiser coupled) found no start room on the first pass; the
# rooms are tried again with new door layouts before giving up.
START_ROUNDS = 3
VICTORY_LOCATION = "Escape the Mansion"
FINAL_VICTORY_LOCATION = "Escape on the Helicopter"
# Random starting inventory choices (2026-11-10): weapons and supplies that fit in a slot.
START_GUNS = ("Handgun", "Shotgun", "Grenade Launcher", "Magnum")
START_ITEM_CHOICES = ("Handgun", "Combat Knife", "Shotgun", "Grenade Launcher", "Magnum",
                      "First Aid Spray", "Green Herb", "Blue Herb", "Handgun Magazine", "Shotgun Shells")
START_WEAPONS = frozenset({"Handgun", "Combat Knife", "Shotgun", "Grenade Launcher", "Magnum"})
# Junk weights (TessarionAM, 2026-11-11: e.g. handgun ammo more common than magnum ammo).
# 2026-12-15 (TessarionAM): Magnum Rounds, Grenade, Acid and Incendiary Shells each -2; Green Herb +5,
# First Aid Spray +3. The weights add up to 100, so each is the % chance per junk item.
FILLER_WEIGHTS = {"Handgun Magazine": 25, "Green Herb": 25, "Shotgun Shells": 14, "Red Herb": 8,
                  "Blue Herb": 8, "First Aid Spray": 9, "Grenade Shells": 4, "Acid Shells": 2,
                  "Incendiary Shells": 2, "Magnum Rounds": 3}
FILLER_ITEMS = ("Green Herb", "Red Herb", "Blue Herb", "First Aid Spray", "Handgun Magazine",
                "Shotgun Shells", "Magnum Rounds", "Grenade Shells", "Acid Shells", "Incendiary Shells")
VICTORY_ITEM = "Victory"
# Stars Emblems (TessarionAM, 2026-12-16): enough of them give this world's copy of the reward item,
# which comes out of the pool. Its vanilla spot (must be a check, or the mode is turned off).
EMBLEM = "Stars Emblem"
EMBLEM_REWARD_LOCATION = "Stars Emblems Collected"
EMBLEM_REWARDS = {1: ("Fuse Unit", "Passage to Heliport - Fuse Unit"),               # complete_game
                  0: ("Stone & Metal Object", "Crypt - Stone & Metal Object")}    # mansion_escape
EMBLEM_MINIMUM = 5            # TessarionAM, 2026-12-16

log = logging.getLogger("RE1HD")


def launch_client(*args: str):
    from .client.RE1HDClient import launch
    launch_component(launch, name="RE1HDClient", args=args)


components.append(Component("Resident Evil HD Remaster Client", func=launch_client,
                            component_type=Type.CLIENT, description="Connects RE HD Remaster to Archipelago."))


BOX_ACCESS = "Item Box Access"        # event: you have reached an item box
# Items the client hands to Jill directly, not via the item box: the Lock Pick (her hidden
# slot) and the Book of Curses (inventory - every item box needs the Sword Key to reach).
# Starting items also go straight to the inventory.
# DIRECT_ITEMS (data.py) mirrors game_data.DIRECT_INVENTORY_ITEMS + the Lock Pick.


def _rule(requires: Iterable[str], player: int, box_gate: bool = False, direct=DIRECT_ITEMS, guns=GUNS):
    """Turn a list of required item names into an access rule (None = always open).
    box_gate: received items wait in the item box, so any requirement on an item that isn't
    handed over directly also needs an item box to have been reached."""
    requires = tuple(requires)
    if not requires:
        return None
    if box_gate and any(r not in direct and r not in EVENT_NAMES for r in requires):
        requires = requires + (BOX_ACCESS,)
    if GUN in requires:                                  # "A Gun": any one of GUNS
        others = tuple(r for r in requires if r != GUN)
        return lambda state: state.has_all(others, player) and state.has_any(guns, player)
    return lambda state: state.has_all(requires, player)


class RE1HDWeb(WebWorld):
    theme = "stone"
    option_groups = OPTION_GROUPS
    tutorials = [Tutorial(
        "Multiworld Setup Guide",
        "How to set up Resident Evil HD Remaster for Archipelago.",
        "English", "setup_en.md", "setup/en", ["TessarionAM"],
    )]


class RE1HDWorld(World):
    """
    Resident Evil HD Remaster: survive the Spencer Mansion as Jill Valentine.
    Every item pickup is shuffled into the multiworld.
    """
    game = "Resident Evil HD Remaster"
    web = RE1HDWeb()
    options_dataclass = RE1HDOptions
    options: RE1HDOptions
    topology_present = True

    item_name_to_id = {name: data.code for name, data in item_table.items()}
    location_name_to_id = dict(all_location_ids)
    item_name_groups = item_name_groups
    location_name_groups = location_name_groups

    def generate_early(self) -> None:
        self.extra_checks_made = 0
        self.documents: list = []         # this seed's map / file items (data.DOCUMENT_AT)
        # 0.9.33 option names: a value changed from its default carries over to the new option
        o = self.options
        if o.door_randomisation.value and not DOOR_RANDOMISER:
            log.warning("%s (%s): door_randomisation isn't available in this version, so it is off.", self.player_name, self.game)
            o.door_randomisation.value = 0
        if o.random_start_guaranteed_gun.value != o.random_start_guaranteed_gun.default:
            o.random_start_guaranteed_weapon.value = o.random_start_guaranteed_gun.value
        if self.options.ammo_amounts.value == self.options.ammo_amounts.option_custom:
            from Options import OptionError
            from .options import CustomAmmoAmounts
            bad = CustomAmmoAmounts.problems(self.options.custom_ammo_amounts.value)
            if bad:
                raise OptionError(f"{self.player_name} ({self.game}): custom_ammo_amounts: " + "; ".join(bad))
        self.arsenal = self._pick_arsenal()
        self.guns = roll_guns(self.random) if self.options.random_gun_stats.value else {}
        # Starting item box (TessarionAM, 2026-11-11): the First Aid Spray becomes a random item, the
        # 3 Ink Ribbons become 99 - or another random item when autosave is on.
        spray = self.get_filler_item_name()
        ribbon = self.get_filler_item_name() if self.options.autosave.value else None
        as_box = lambda name: [item_table[name].game_id, self.guns.get(item_table[name].game_id, {}).get("clip")
                               or DELIVERY_QUANTITY.get(item_table[name].game_id, 1)]
        self.start_box = [as_box(spray), as_box(ribbon) if ribbon else [68, START_BOX_RIBBONS]]
        # Stars Emblems (2026-12-16)
        self.emblem_reward, self.emblems_total, self.emblems_required = None, 0, 0
        if self.options.stars_emblems.value:
            reward, spot = EMBLEM_REWARDS[self.options.goal.value]
            if self.is_check(spot):
                self.emblem_reward = reward
            else:
                log.warning("%s: stars_emblems is off - the %s spot isn't a check with these options.",
                            self.player_name, reward)
        # Boss Rush (2026-11-14) locks the Signal Rockets, so it only means something with the
        # helicopter ending.
        self.boss_rush = bool(self.options.boss_rush.value)
        if self.boss_rush and self.options.goal.value != self.options.goal.option_complete_game:
            log.warning("%s (%s): boss_rush needs goal complete_game - ignored.", self.player_name, self.game)
            self.boss_rush = False
        self.door_layout = {}
        self.door_shuffle = {}
        self.codes: Dict[str, str] = self._pick_codes()
        self.dogs: Dict[str, str] = self._pick_dogs()
        self.puzzles: Dict[str, list] = self._pick_puzzles()
        self.abilities: tuple = self._pick_abilities()
        self.extras: tuple = tuple(n for n, o in zip(EXTRAS, (self.options.second_strength_upgrade,
                                                              self.options.first_aid_training)) if o.value)
        self._pick_start_room()
        for name in NOT_YET_IMPLEMENTED:
            if getattr(self.options, name).value:
                log.warning("%s (%s): option '%s' isn't implemented yet and will be ignored.",
                            self.player_name, self.game, name)

    def _pick_start_room(self) -> None:
        """random_start_room (2026-11-15): try the allowed save rooms in a random order; a room is
        used only if the doors (and the lock / door randomisers, built for that start) pass the
        same simulated fill and softlock checks as the door randomiser. Off: the Main Hall."""
        from Options import OptionError
        mode = self.options.random_start_room.value
        self.start_room = START
        self.missable = dict(MISSABLE)
        if not mode:
            self._make_doors()
            return
        self.missable.update({name: "Lock Pick" for name in START_ROOM_MISSABLE})
        rooms = list(START_ROOMS_MANSION if mode == self.options.random_start_room.option_mansion_save_rooms
                     else START_ROOMS_ALL)
        problems = []
        for _round in range(START_ROUNDS):       # each round: fresh door layouts for every room
            self.random.shuffle(rooms)
            problems = []
            for room in rooms:
                self.start_room = room
                self.door_layout, self.door_shuffle = {}, {}
                try:
                    self._make_doors()
                except OptionError as exc:
                    problems.append(f"{room}: {exc}")
                    continue
                reason = self._check_start()
                if reason is None:
                    return
                problems.append(f"{room}: {reason}")
        raise OptionError(f"{self.player_name} ({self.game}): random_start_room: no start room works with "
                          f"these options ({'; '.join(problems)})")

    def _validation_inputs(self):
        items, locs = door_locks.simple_progression()
        items += list(CODE_FILES) if self.codes else []
        items += [DOG_FILE] if self.dogs else []
        items += self._puzzle_files()
        items += [GUN_LICENSE] if self.options.gun_license.value else []
        items += [*self.abilities, *self._souls()]
        if self.arsenal:
            items = [i for i in items if i not in ARSENAL or i in self.arsenal] + [SAMURAI] * (SAMURAI in self.arsenal)
        locs = [loc for loc in locs if loc[0] not in self.missable]
        goal = self.options.goal.value == self.options.goal.option_complete_game
        box_gate = self._box_gate()
        everything = self.options.accessibility.value != self.options.accessibility.option_minimal
        return items, locs, goal, box_gate, everything

    def _doors(self, layout):
        """The doors with this seed's locks and laboratory codes."""
        doors = door_locks.effective_doors(layout)
        doors = with_codes(doors) if self.codes else doors
        return with_dogs(doors) if self.dogs else doors

    def _markers(self):
        return ((LICENSE_ON,) if self.options.gun_license.value else ()) + tuple(
            ability_marker(n) for n in (*self.abilities, *self._souls(), *((KEYPAD,) if self.codes else ()),
                                        *self._puzzle_marks(),
                                        *((SAMURAI,) if SAMURAI in self.arsenal else ())))

    def _souls(self) -> tuple:
        """The boss souls this seed uses (data.SOULS_WITH_SHUFFLED_DOORS)."""
        if not self.options.boss_souls.value:
            return ()
        return SOULS_WITH_SHUFFLED_DOORS if self.options.door_randomisation.value else tuple(BOSS_SOULS)

    def _pick_abilities(self) -> tuple:
        """The abilities this seed uses. With doors leading elsewhere the ladders and the places Jill
        can't leave aren't where the client looks for them, so they are off then."""
        on = tuple(n for n, o in zip(ABILITIES, (self.options.strength_upgrade, self.options.climbing_gear)) if o.value)
        if on and self.options.door_randomisation.value:
            log.warning("%s (%s): strength_upgrade and climbing_gear are off - they need door_randomisation off.",
                        self.player_name, self.game)
            return ()
        return on

    def _puzzle(self, name: str) -> bool:
        return bool(self.options.random_puzzles.value.get(name))

    def _pick_codes(self) -> Dict[str, str]:
        """laboratory_codes: the keypad's 4 digits, the computer's name and password, the doors'
        passwords ({} = the game's own). The answers are in items (data.CODE_FILES), so it needs the
        files in the pool; with doors leading elsewhere the rooms they guard aren't the same."""
        if not self._puzzle("laboratory_codes"):
            return {}
        for name, why in (("files_and_notes", not self.options.files_and_notes.value),
                          ("door_randomisation", bool(self.options.door_randomisation.value))):
            if why:
                log.warning("%s (%s): random_puzzles: laboratory_codes is off - it needs files_and_notes on.",
                            self.player_name, self.game)
                return {}
        digits = "8462"
        while digits == "8462":                    # the keypad has 1 to 9, no 0 (TessarionAM 2026-12-25 17:35)
            digits = "".join(str(self.random.randint(1, 9)) for _ in range(4))
        words = self.random.sample(CODE_WORDS, 2)
        return {"keypad": digits, "name": self.random.choice(CODE_NAMES), "password": words[0],
                "door1": words[1], "door2": "MOLE"}      # door2 opens nothing, client/lab_codes.py

    def _pick_dogs(self) -> Dict[str, str]:
        """dog_statues: the way each of the two dogs must look ({} = the game's own: north and west)."""
        if not self._puzzle("dog_statues"):
            return {}
        if not self.options.files_and_notes.value or self.options.door_randomisation.value:
            log.warning("%s (%s): random_puzzles: dog_statues is off - it needs files_and_notes on.",
                        self.player_name, self.game)
            return {}
        ways = [(b, r) for b in DOG_WAYS for r in DOG_WAYS if b != r and (b, r) != ("North", "West")]
        return dict(zip(("blue", "red"), self.random.choice(ways)))

    def _pick_puzzles(self) -> Dict[str, list]:
        """armor_room: the order of the four knights (client/armor_room.py: the last comes by itself);
        dining_room_clock: where the long and the short hand go; large_gallery: the colours; room_003_books: how the books
        stand at first. Never the game's own answer, nor the clock as it stands."""
        o = self.options
        on = [n for n, option in (("knights", "armor_room"), ("clock", "dining_room_clock")) if self._puzzle(option)]
        if on and not o.files_and_notes.value:
            log.warning("%s (%s): random_puzzles: armor_room and dining_room_clock are off - they need files_and_notes on.",
                        self.player_name, self.game)
            on = []
        out = {}
        if "knights" in on:
            out["knights"] = self.random.choice([list(p) for p in permutations(range(4)) if p != (3, 2, 1, 0)])
        if "clock" in on:
            out["clock"] = self.random.choice([[a, b] for a in CLOCK_TIMES for b in CLOCK_TIMES
                                               if (a, b) not in ((12, 6), (12, 12))])
        if self._puzzle("large_gallery"):
            out["gallery"] = self.random.choice([list(c) for c in product(*GALLERY_COLOURS) if c != GALLERY_VANILLA])
        if self._puzzle("room_003_books"):                       # never fewer swaps than the normal game's three
            books = [[*p[:3], 0, *p[3:]] for p in permutations(range(1, 7))]
            out["books"] = self.random.choice([b for b in books if tuple(b) != BOOKS_VANILLA and book_swaps(b) >= 3])
        return out

    def _puzzle_marks(self) -> tuple:
        return (KNIGHTS,) * ("knights" in self.puzzles) + (CLOCK,) * ("clock" in self.puzzles)

    def _puzzle_files(self) -> list:
        return [ANSWER_IN[m] for m in self._puzzle_marks()]

    def _where(self, file: str) -> list:
        """[whose world ("" = this one), the room or place] where a file with an answer lies. [] when it isn't lying
        anywhere (a starting item)."""
        for loc in self.multiworld.get_filled_locations():
            if loc.item.name == file and loc.item.player == self.player and loc.address is not None:
                if loc.player != self.player:
                    return [self.multiworld.get_player_name(loc.player), loc.name]
                return ["", loc.name.split(" - ")[0]]
        return []

    def _dog_sign(self) -> list:
        """What the signpost at the two dogs says: where the diary with the answer is (TessarionAM 2026-12-24)."""
        return self._where(DOG_FILE) if self.dogs else []

    def _clock_picture(self) -> list:
        """The same for the picture of the two knights by the clock (TessarionAM 2026-12-24 21:08: "making the picture of
        the swords give the hint for the clock puzzle file")."""
        return self._where(CLOCK_FILE) if "clock" in self.puzzles else []

    def _hint(self, item: str, loc) -> list:
        """What the client needs to say it and to tell the server: [item, whose world ("" = this one), the place, the
        player whose world it is, the location's id]."""
        mine = loc.player == self.player
        return [item, "" if mine else self.multiworld.get_player_name(loc.player), loc.name, loc.player, loc.address]

    def _hints(self) -> dict:
        """hint_files: {"files": {file: _hint}, "enrico": _hint of the Hexagonal Crank, "forest": ...}, {} = off (hints.py)."""
        if not self.options.hint_files.value:
            return {}
        from . import hints
        from .items import item_table
        spots = hints.spots(self)
        taken = {*(CODE_FILES if self.codes else ()), *((DOG_FILE,) if self.dogs else ()),
                 *self._puzzle_files()}
        files = [d for d in self.documents if d in hints.THEMES and d not in taken]
        good = {n: s for n, s in spots.items()
                if n in files or (n not in taken and n not in self.documents and n not in (hints.CRANK, "Stars Emblem")
                                  and (s[0][1].item.advancement or item_table[n].group == "Weapons"
                                       and item_table[n].kind == ItemClassification.useful))}
        import random as _random                       # its own dice: fill_slot_data may be asked twice
        said = hints.people({n: spots.get(n, ()) for _room, items in hints.PEOPLE.values() for n in items})
        good = {n: s for n, s in good.items() if n not in {item for item, _loc in said.values()}}
        for who, (room, _items) in hints.PEOPLE.items():
            if who not in said:                        # as a file that lies in that room would be
                good[who] = [(hints.sphere_of(self, room), None)]
        chosen = hints.pick([*files, *(w for w in hints.PEOPLE if w not in said)], good, _random.Random(f"{self.multiworld.seed}-{self.player}-hints"))
        out = {"files": {f: self._hint(item, loc) for f, (item, loc) in chosen.items() if f in files}}
        out.update({who: self._hint(*said.get(who) or chosen[who]) for who in hints.PEOPLE if who in said or who in chosen})
        if spots.get(hints.CRANK):
            out["enrico"] = self._hint(hints.CRANK, spots[hints.CRANK][0][1])
        if self.dogs and spots.get(DOG_FILE):          # what the signpost says anyway (_dog_sign)
            out["sign"] = self._hint(DOG_FILE, spots[DOG_FILE][0][1])
        if "clock" in self.puzzles and spots.get(CLOCK_FILE):          # and the picture by the clock (_clock_picture)
            out["picture"] = self._hint(CLOCK_FILE, spots[CLOCK_FILE][0][1])
        return out

    def _check_start(self):
        """The finished doors, measured from self.start_room, with the same check each door mode
        uses from the Main Hall: the door randomiser's (assumed fill + softlock), the lock
        randomiser's (assumed fill), and for the plain doors the full one (assumed fill + softlock -
        it's what rules out e.g. the Mansion Drug Room, left behind a one-way door)."""
        import random as _random
        items, locs, goal, box_gate, everything = self._validation_inputs()
        base = self._doors(self.door_layout)
        doors = door_shuffle.connections(self.door_shuffle, base)
        n = door_locks.start_locations(doors, locs, box_gate, self.start_room)
        if n < MIN_START_LOCATIONS:
            return f"only {n} checks reachable at the start"
        for _ in range(START_CHECK_RUNS):
            sim = _random.Random(self.random.getrandbits(64))
            if self.door_layout and not self.door_shuffle:
                reason = door_locks.check_layout(self.door_layout, items, locs, goal, box_gate, sim,
                                                 self._markers(), everything=everything,
                                                 doors=self._doors(self.door_layout), origin=self.start_room)
            else:
                reason = door_shuffle.check(self.door_shuffle, base, items, locs, goal, box_gate, sim,
                                            self._markers(), everything=everything, origin=self.start_room)
            if reason:
                return reason
        return None

    def _make_doors(self) -> None:
        self._make_doors_inner()
        self._open_box_path()

    def _box_at_start(self, shuffle):
        """Door randomiser: its doors lead elsewhere, so the box path can't be made by opening a
        door - a shuffle without an item box reachable at the start (no items) is re-rolled."""
        targets = box_gate_for(True, self.options.item_box_anywhere.value)
        if not targets:
            return None
        doors = door_locks.with_start(door_shuffle.connections(shuffle, self._doors(self.door_layout)),
                                      self.start_room)
        rooms, _h, _b = door_locks.reachable(doors, Counter(), False, self.start_room)
        return None if any(r in rooms for r in targets) else "no item box reachable at the start"

    def _open_box_path(self) -> None:
        """TessarionAM 2026-12-20: on every seed an item box must be reachable from the start with no
        items, door locks or not. If none is, the doors on the shortest way there are opened
        (door_locks.box_path; the client writes them open like any other lock layout)."""
        from Options import OptionError
        self.box_path_doors = []
        targets = box_gate_for(True, self.options.item_box_anywhere.value)
        if not targets or self.door_shuffle:
            return                     # the box opens in any room / the door randomiser checked it itself
        try:
            dids = door_locks.box_path(self.door_layout, self.start_room, targets, self.door_shuffle)
        except door_locks.LayoutError as exc:
            raise OptionError(f"{self.player_name} ({self.game}): {exc}") from exc
        if dids:
            self.door_layout = door_locks.open_box_path(self.door_layout, dids)
            self.box_path_doors = dids

    def _make_doors_inner(self) -> None:
        """Door locks, then where the doors lead (door randomiser, 2026-11-12). Both are checked
        with a simulated fill before they're accepted; if no door layout fits a lock layout, the
        locks are rolled again (up to LOCK_REROLLS times)."""
        import random as _random
        from Options import OptionError
        items, locs, goal, box_gate, everything = self._validation_inputs()
        origin = self.start_room
        sim = _random.Random(self.random.getrandbits(64))
        self._start_ok = lambda doors: (origin == START or door_locks.start_locations(
            doors, locs, box_gate, origin) >= MIN_START_LOCATIONS)
        shuffle_mode = self.options.door_randomisation.value
        last = None
        for _ in range(LOCK_REROLLS if shuffle_mode else 1):
            self._make_locks(items, locs, goal, box_gate, everything, sim)
            if not shuffle_mode:
                return
            base = self._doors(self.door_layout)
            try:
                self.door_shuffle = door_shuffle.make_layout(
                    shuffle_mode, self.random, base_doors=base, origin=origin,
                    validate=lambda lay: (
                        None if self._start_ok(door_shuffle.connections(lay, base)) else "too few checks at the start")
                    or self._box_at_start(lay)
                    or door_shuffle.check(lay, base, items, locs, goal, box_gate, sim, self._markers(),
                                          everything=everything, origin=origin))
                return
            except door_shuffle.ShuffleError as exc:
                last = exc
        raise OptionError(f"{self.player_name} ({self.game}): door_randomisation: {last}")

    def _make_locks(self, items, locs, goal, box_gate, everything, sim) -> None:
        mode = self.options.door_lock_randomisation.value
        if mode:
            # Door lock randomiser (2026-11-12): build the layout now (regions need it) and check
            # it with a simulated fill before accepting it (door_locks.check_layout).
            from Options import OptionError
            try:
                count = door_locks.resolve_count(mode, self.options.locked_door_count.value)
                origin = self.start_room
                # the same check as from the Main Hall, measured from the start room
                validate = lambda lay: (
                    None if self._start_ok(self._doors(lay)) else "too few checks at the start"
                ) or door_locks.check_layout(lay, items, locs, goal, box_gate, sim, self._markers(),
                                             everything=everything, doors=self._doors(lay), origin=origin)
                self.door_layout = door_locks.make_layout(mode, count, self.random, validate=validate,
                                                          origin=origin)
            except door_locks.LayoutError as exc:
                raise OptionError(f"{self.player_name} ({self.game}): {exc}") from exc

    def _rule(self, requires):
        return _rule(self._gun_free(requires), self.player, bool(self._box_gate()), DIRECT_ITEMS, self._guns())

    def _guns(self) -> tuple:
        """Everything that is "a gun" in this seed (the Samurai Edge only where the arsenal has it)."""
        return GUNS + ((SAMURAI,) if SAMURAI in self.arsenal else ())

    def _pick_arsenal(self) -> tuple:
        """random_arsenal: the guns of this seed, () = all as normal. One of them always takes ammo, and Jill's own
        Handgun is one of them unless random_starting_inventory takes it away."""
        count = self.options.random_arsenal.value
        if not count:
            return ()
        picks = [] if self.options.random_starting_inventory.value else ["Handgun"]
        left = [g for g in ARSENAL if g not in picks]
        self.random.shuffle(left)
        if not picks:
            picks = [next(g for g in left if ARSENAL[g])]
            left.remove(picks[0])
        return tuple(g for g in ARSENAL if g in picks + left[:count - len(picks)])

    def _fits(self, name: str) -> str:
        """An ammo item for a gun this seed doesn't have becomes one for a gun it has."""
        if not self.arsenal or name not in AMMO:
            return name
        good = [a for a in AMMO if any(a in ARSENAL[g] for g in self.arsenal)]
        return name if name in good else self.random.choice(good)

    def _arm(self, pool) -> None:
        """random_arsenal: the pool's guns are the arsenal's, one of each."""
        for i, item in enumerate(pool):
            if (item.name in ARSENAL and item.name not in self.arsenal) or item.name in LAUNCHERS:
                pool[i] = self.create_item(self.get_filler_item_name())

    def _gun_free(self, requires):
        """The Gun License (option) is part of "a gun".
        Without random_starting_inventory Jill starts with her own Handgun (not an item in the
        multiworld), so "a gun" is always met. The door/lock checks don't get this, which only
        makes them stricter."""
        answers = {*((KEYPAD,) if self.codes else ()), *self._puzzle_marks()}
        requires = tuple(ANSWER_IN.get(r, r) for r in requires if r not in ANSWER_IN or r in answers)
        requires = tuple(r for r in requires if (r not in ABILITIES or r in self.abilities)
                         and (r not in BOSS_SOULS or r in self._souls()))
        if GUN in requires and self.options.gun_license.value:
            requires += (GUN_LICENSE,)
        if not self.options.random_starting_inventory.value:
            return tuple(r for r in requires if r != GUN)
        return requires

    def _box_gate(self):
        """False, or the rooms where received items can be taken out of the item box
        (data.box_gate_for: real boxes, plus typewriter rooms with item_box_anywhere: save_rooms)."""
        dest = self.options.received_item_destination
        return box_gate_for(dest.value == dest.option_item_box, self.options.item_box_anywhere.value)

    def create_regions(self) -> None:
        menu = Region("Menu", self.player, self.multiworld)
        regions = {name: Region(name, self.player, self.multiworld) for name in ROOMS}
        self.multiworld.regions += [menu, *regions.values()]

        menu.connect(regions[self.start_room], "New Game")

        names = Counter()
        def name(a, b):
            names[(a, b)] += 1
            n = names[(a, b)]
            return f"{a} -> {b}" + (f" ({n})" if n > 1 else "")
        doors = door_shuffle.connections(self.door_shuffle, self._doors(self.door_layout))
        doors = door_locks.with_start(doors, self.start_room)
        for a, b, requires, one_way in doors:
            rule = self._rule(requires)
            regions[a].connect(regions[b], name(a, b), rule)
            if not one_way:
                regions[b].connect(regions[a], name(b, a), rule)

        for name, data in location_table.items():
            if name in RETIRED_CHECKS:
                continue                # gone from the game (its item is a pool item instead)
            region = regions[data.room]
            if self.is_check(name) and name in self.missable:
                # missable: a real check (sent when it happens) that always gives junk
                loc = RE1HDLocation(self.player, name, data.code, region)
                loc.place_locked_item(self.create_item(self.get_filler_item_name()))
            elif self.is_check(name):
                loc = RE1HDLocation(self.player, name, data.code, region)
                if name in NO_PROGRESSION:
                    loc.item_rule = lambda item: not item.advancement
            else:
                # Not detectable by the client yet: stays vanilla. An event location
                # holding its normal item, so logic knows the player will have it.
                loc = RE1HDLocation(self.player, name, None, region)
                v = item_table[data.vanilla_item]
                loc.place_locked_item(RE1HDItem(data.vanilla_item, v.kind, None, self.player))
            rule = self._rule(data.requires)
            if rule:
                loc.access_rule = rule
            region.locations.append(loc)

        # Extra checks (maps, ...): no vanilla item for logic, so if one isn't a check
        # in this seed it simply isn't created.
        for name, data in extra_location_table.items():
            if not self.extra_is_check(name, data.category):
                continue
            rule = self._rule(data.requires)
            if name in EITHER_ROOM:
                # reachable from any one of several rooms: hang it off Menu and ask for any of them
                region = menu
                rooms, player, base = EITHER_ROOM[name], self.player, rule
                rule = lambda state, rooms=rooms, player=player, base=base: (
                    any(state.can_reach_region(r, player) for r in rooms) and (base is None or base(state)))
            else:
                region = regions[data.room]
            loc = RE1HDLocation(self.player, name, data.code, region)
            if rule:
                loc.access_rule = rule
            region.locations.append(loc)
            if name in DOCUMENT_AT:
                self.documents.append(DOCUMENT_AT[name])       # the map / file itself goes into the pool
            else:
                self.extra_checks_made += 1

        # World events (e.g. the Armor Key spot has been used).
        for room, name, requires in EVENTS:
            ev = RE1HDLocation(self.player, name, None, regions[room])
            ev.place_locked_item(Item(name, ItemClassification.progression, None, self.player))
            rule = self._rule(requires)
            if rule:
                ev.access_rule = rule
            regions[room].locations.append(ev)

        # Boss Rush: one event per boss, and the check the client sends once all seven are dead.
        # It holds this world's Signal Rockets (locked), so they can only come from the bosses.
        if self.boss_rush:
            for name, room, _bit, requires in BOSSES:
                ev = RE1HDLocation(self.player, name, None, regions[room])
                ev.place_locked_item(Item(name, ItemClassification.progression, None, self.player))
                rule = self._rule(requires)
                if rule:
                    ev.access_rule = rule
                regions[room].locations.append(ev)
            loc = RE1HDLocation(self.player, BOSS_RUSH_LOCATION, BOSS_RUSH_LOCATION_ID, menu)
            names, player = [b[0] for b in BOSSES], self.player
            gun = GUN in self._gun_free((GUN,))
            # the license and the souls (options): the boss must be there, and be beatable
            names = names + [GUN_LICENSE] * bool(self.options.gun_license.value) + (
                list(self._souls()))
            loc.access_rule = lambda state, names=names, player=player, gun=gun, guns=self._guns(): (
                state.has_all(names, player) and (not gun or state.has_any(guns, player)))
            loc.place_locked_item(self.create_item(BOSS_RUSH_ITEM))
            menu.locations.append(loc)

        # Stars Emblems: an event holding the reward item (counted by name, so every rule that asks
        # for the Fuse Unit / Stone & Metal Object is met by it). The client gives the real item.
        if self.emblem_reward:
            ev = RE1HDLocation(self.player, EMBLEM_REWARD_LOCATION, None, menu)
            ev.place_locked_item(Item(self.emblem_reward, ItemClassification.progression, None, self.player))
            ev.access_rule = lambda state, w=self: state.has(EMBLEM, w.player, w.emblems_required)
            menu.locations.append(ev)

        # Reaching any item box gives "Item Box Access" (received items are waiting there).
        for room in sorted(box_rooms_of(self._box_gate())):
            box = RE1HDLocation(self.player, f"{room} - Item Box", None, regions[room])
            box.place_locked_item(Item(BOX_ACCESS, ItemClassification.progression, None, self.player))
            regions[room].locations.append(box)

        if self.options.goal.value == self.options.goal.option_complete_game:
            goal = regions[FINAL_ROOM]
            victory = RE1HDLocation(self.player, FINAL_VICTORY_LOCATION, None, goal)
            victory.access_rule = self._rule(FINAL_REQUIRES)
        else:
            goal = regions[GOAL_ROOM]
            victory = RE1HDLocation(self.player, VICTORY_LOCATION, None, goal)
        victory.place_locked_item(Item(VICTORY_ITEM, ItemClassification.progression, None, self.player))
        goal.locations.append(victory)

    def create_item(self, name: str) -> RE1HDItem:
        data = item_table[name]
        kind = data.kind
        if (name in CODE_FILES and getattr(self, "codes", None)) or (
                name == DOG_FILE and getattr(self, "dogs", None)) or (
                getattr(self, "puzzles", None) and name in self._puzzle_files()):
            kind = ItemClassification.progression       # it holds an answer the logic needs
        if name == SAMURAI and SAMURAI in getattr(self, "arsenal", ()):
            kind = ItemClassification.progression       # "a gun"
        return RE1HDItem(name, kind, data.code, self.player)

    def is_check(self, location_name: str) -> bool:
        if location_name in KEEP_VANILLA or location_name in RETIRED_CHECKS:
            return False
        return not self.options.only_detected_pickups.value or location_name in DETECTED_PICKUPS

    def extra_is_check(self, location_name: str, category: str) -> bool:
        if category == "room":
            # The client knows the current room, so room entries never need mapping.
            # With goal mansion_escape the Garden Shed is the goal itself, not a check.
            if (location_name == f"{GOAL_ROOM} - First Visit"
                    and self.options.goal.value == self.options.goal.option_mansion_escape):
                return False
            return bool(self.options.first_room_entries.value)
        enabled = {"map": self.options.map_checks.value,
                   "file": self.options.files_and_notes.value}.get(category, False)
        return bool(enabled) and self.is_check(location_name)

    def create_items(self) -> None:
        # The pool is exactly the vanilla contents of every location that is a check, plus one
        # junk item for every room entry; the maps and files are items themselves (2026-12-22).
        pool = [self.create_item(POOL_SWAP.get(d.vanilla_item, d.vanilla_item) or self.get_filler_item_name())
                for name, d in location_table.items() if self.is_check(name)]
        pool += [self.create_item(self.get_filler_item_name()) for _ in range(self.extra_checks_made)]
        pool += [self.create_item(name) for name in self.documents]

        def swap_junk(new_name: str) -> bool:
            """Replace one junk item with new_name. False if there's no junk left (never
            replaces a key or weapon, so a seed can't become unbeatable)."""
            junk = [i for i, it in enumerate(pool) if it.name in FILLER_ITEMS]
            if not junk:
                return False
            pool[self.random.choice(junk)] = self.create_item(new_name)
            return True

        # Missable checks (2026-11-12): the location holds locked junk (create_regions), its real
        # item stays in the pool - so one junk item leaves the pool to keep the counts equal.
        for name in self.missable:
            if name in location_table and self.is_check(name):
                for i, item in enumerate(pool):
                    if item.name in FILLER_ITEMS:
                        del pool[i]
                        break
        for name in MISSABLE_POOL_ITEMS:
            swap_junk(name)
        if self.arsenal:
            self._arm(pool)
        extra = ([GUN_LICENSE] if self.options.gun_license.value else []) + list(self.abilities) + (
            list(self._souls()))
        for name in extra:
            if not swap_junk(name):                 # no junk left to replace: she starts with it
                self.multiworld.push_precollected(self.create_item(name))
        for name in self.extras:                    # nothing needs these: without junk to replace they are left out
            if name == SECOND_STRENGTH:
                if swap_junk(STRENGTH):
                    # the logic only ever counts on one of the two
                    second = next(n for n, it in enumerate(pool) if it.name == STRENGTH)
                    pool[second].classification = ItemClassification.useful
            else:
                swap_junk(name)
        # The Broken Flamethrower goes below Barry's cave lift, before Lisa's door (data.DOORS):
        # the lift doesn't go back up, so it must be found down there (TessarionAM, 2026-11-15).
        spots = [n for n in FLAMETHROWER_LOCATIONS if self.is_check(n) and n not in self.missable]
        flame = next((i for i, it in enumerate(pool) if it.name == "Broken Flamethrower"), None)
        if flame is not None and spots:
            del pool[flame]
            spot = self.multiworld.get_location(self.random.choice(spots), self.player)
            spot.place_locked_item(self.create_item("Broken Flamethrower"))
        if self.boss_rush:
            # the Signal Rockets are on the Boss Rush check (create_regions): the Heliport's own
            # pickup gets a junk item in their place
            for i, item in enumerate(pool):
                if item.name == BOSS_RUSH_ITEM:
                    pool[i] = self.create_item(self.get_filler_item_name())
                    break

        if self.options.start_with_sword_key.value:
            self.multiworld.push_precollected(self.create_item("Book of Curses"))
            for i, item in enumerate(pool):
                if item.name == "Book of Curses":
                    pool[i] = self.create_item(self.get_filler_item_name())
                    break
        if self.options.random_starting_inventory.value:
            # Jill's Handgun and Combat Knife go into the pool (replacing junk) and she starts
            # with two random items instead. With no junk to replace she simply keeps the weapon.
            armed = lambda name: not self.arsenal or name not in ARSENAL or name in self.arsenal
            for weapon in filter(armed, ("Handgun", "Combat Knife")):
                if not swap_junk(weapon):
                    self.multiworld.push_precollected(self.create_item(weapon))
            if self.options.random_start_guaranteed_weapon.value:
                # Seed test 3 started with a First Aid Spray + Handgun Magazine: nothing to fight with.
                # 2026-12-16 (TessarionAM): a weapon, so the knife counts too.
                first = self.random.choice([*filter(armed, START_GUNS), "Combat Knife"])
                second = self.random.choice([c for c in filter(armed, START_ITEM_CHOICES) if c != first])
                picks = [first, second]
            else:
                picks = self.random.sample([*filter(armed, START_ITEM_CHOICES)], 2)
            # a weapon Jill already keeps (no junk to swap it for) isn't picked a second time
            kept = {i.name for i in self.multiworld.precollected_items[self.player]}
            if kept & set(picks) & START_WEAPONS:
                spare = [c for c in START_ITEM_CHOICES if c not in START_WEAPONS and c not in picks]
                picks = [p if p not in kept or p not in START_WEAPONS else self.random.choice(spare) for p in picks]
            for name in map(self._fits, picks):
                self.multiworld.push_precollected(self.create_item(name))
                # 0.9.35 (players' report, 2026-12-15: duplicate weapons): a starting weapon is the
                # pool's copy, not an extra one - otherwise a Magnum start also finds a second
                # Magnum later. Its place in the pool becomes junk. Supplies can repeat freely.
                if name in START_WEAPONS:
                    copy = next((i for i, it in enumerate(pool) if it.name == name), None)
                    if copy is not None:
                        pool[copy] = self.create_item(self.get_filler_item_name())
        if self.emblem_reward:
            self._add_emblems(pool)
        # Traps replace a share of the junk (after everything else, so they count all junk).
        traps = self.options.trap_percentage.value
        o = self.options
        weights = {"Damage Trap": o.damage_trap_weight.value,
                   "Poison Trap": o.poison_trap_weight.value,
                   "Critical Damage Trap": o.critical_damage_trap_weight.value,
                   "Ammo Leak Trap": o.ammo_leak_trap_weight.value,
                   "Crimson Head Trap": o.crimson_head_trap_weight.value}
        self._replace_junk(pool, traps, weights)
        # Fun traps (2026-11-12): their own small share; the Fake Crash at most once per seed.
        self._replace_junk(pool, o.fun_trap_percentage.value,
                           {"Fake Crash Trap": o.fake_crash_trap_weight.value,
                            "To Be Continued Trap": o.to_be_continued_trap_weight.value,
                            "Fake Item Trap": o.fake_item_trap_weight.value,
                            # only with somebody else to have died (TessarionAM 2026-12-24)
                            "Fake Death Link Trap": (o.fake_death_link_trap_weight.value
                                                     if self.multiworld.players > 1 else 0),
                            "Wrong Door Trap": o.wrong_door_trap_weight.value,
                            "Upside Down Trap": o.upside_down_trap_weight.value,
                            "1996 Trap": o.retro_1996_trap_weight.value,
                            "Mirror Trap": o.mirror_trap_weight.value},
                           limits={"Fake Crash Trap": 1})
        # Special items (2026-11-12) take a share of the junk that's left after the traps.
        self._replace_junk(pool, o.special_item_percentage.value,
                           {"Infinite Ammo (60s)": o.infinite_ammo_weight.value,
                            "Defence Bundle": o.defence_bundle_weight.value})
        if self.arsenal:
            pool = [it if self._fits(it.name) == it.name else self.create_item(self._fits(it.name)) for it in pool]
        self.multiworld.itempool += pool

    def _add_emblems(self, pool) -> None:
        """Stars Emblems: the reward's pool copy becomes junk, then stars_emblems_percentage % of
        the junk (at least EMBLEM_MINIMUM) becomes emblems. Before the traps, so they count all junk."""
        import math
        copy = next(i for i, it in enumerate(pool) if it.name == self.emblem_reward)
        pool[copy] = self.create_item(self.get_filler_item_name())
        junk = [i for i, it in enumerate(pool) if it.name in FILLER_ITEMS]
        total = min(len(junk), max(EMBLEM_MINIMUM, len(junk) * self.options.stars_emblems_percentage.value // 100))
        for i in self.random.sample(junk, total):
            pool[i] = self.create_item(EMBLEM)
        self.emblems_total = total
        self.emblems_required = max(1, math.ceil(total * self.options.stars_emblems_required.value / 100))

    def _replace_junk(self, pool, percent: int, weights: Dict[str, int],
                      limits: Dict[str, int] = None) -> None:
        """Replace percent % of the junk in pool with items picked by weight. limits: most copies
        of a name per seed (once reached, it isn't picked again)."""
        weights = dict(weights)
        if not percent or not sum(weights.values()):
            return
        junk = [i for i, it in enumerate(pool) if it.name in FILLER_ITEMS]
        used: Dict[str, int] = {}
        for i in self.random.sample(junk, len(junk) * percent // 100):
            names = [n for n in weights if weights[n] > 0]
            if not names:
                break
            name = self.random.choices(names, [weights[n] for n in names])[0]
            pool[i] = self.create_item(name)
            used[name] = used.get(name, 0) + 1
            if limits and used[name] >= limits.get(name, 1 << 30):
                weights[name] = 0

    def write_spoiler_header(self, spoiler_handle) -> None:
        if self.options.random_start_room.value:
            spoiler_handle.write(f"Start Room ({self.player_name}): {self.start_room}\n")
        if self.arsenal:
            spoiler_handle.write(f"Random Arsenal ({self.player_name}): {', '.join(self.arsenal)}\n")
        for item, stats in self.guns.items():
            words = [f"{stat} {value}{'' if stat == 'clip' else '%'}" for stat, value in stats.items() if stat != "bonus"]
            words += [stats["bonus"]] if "bonus" in stats else []
            spoiler_handle.write(f"{GUN_STATS[item]['name']} ({self.player_name}): {', '.join(words)}\n")
        if self.emblem_reward:
            spoiler_handle.write(f"Stars Emblems ({self.player_name}): {self.emblems_required} of "
                                 f"{self.emblems_total} give the {self.emblem_reward}\n")

    def set_rules(self) -> None:
        self.multiworld.completion_condition[self.player] = lambda state: state.has(VICTORY_ITEM, self.player)

    def get_filler_item_name(self) -> str:
        # TessarionAM's list (2026-11-10), weighted (2026-11-11): healing and ammo.
        names = list(FILLER_WEIGHTS)
        return self._fits(self.random.choices(names, weights=[FILLER_WEIGHTS[n] for n in names])[0])

    def fill_slot_data(self) -> Dict[str, Any]:
        return {
            "world_version": WORLD_VERSION,
            # ammo_amounts: custom (0.9.35): {game id: [lowest, highest]}
            "ammo_custom": ({str(item_table[n].game_id): list(v) for n, v in self.options.custom_ammo_amounts.value.items()}
                            if self.options.ammo_amounts.value == self.options.ammo_amounts.option_custom else {}),
            **self.options.as_dict("character", "difficulty", "goal", "item_pickups",
                                   "only_detected_pickups", "map_checks", "first_room_entries",
                                   "received_item_destination", "start_with_sword_key",
                                   "random_starting_inventory",
                                   "damage_trap_amount", "damage_trap_can_kill", "death_link",
                                   "death_link_effect", "door_skip", "autosave", "autosave_slot", "autoload_after_death", "item_box_auto_sort", "key_map_shortcuts", "item_box_anywhere", "item_box_button", "game_resolution", "ammo_amounts", "manual_reload",
                                   "borderless_fullscreen"),
            "start_box": self.start_box,
            "door_lock_randomisation": self.options.door_lock_randomisation.value,
            "door_locks": self.door_layout,
            "key_uses": door_locks.key_uses(self.door_layout),
            "door_randomisation": self.options.door_randomisation.value,
            "door_shuffle": self.door_shuffle,
            "boss_rush": int(self.boss_rush),
            # random_start_room: 0 = start in the Main Hall as usual, else stage*0x100 + room
            "start_room": ROOM_NUMBERS[self.start_room] if self.start_room != START else 0,
            "start_room_name": self.start_room,
            # beyond the Stone & Metal gate: the client keeps the gate open from the start
            # (data.GATE_SIDE_STARTS)
            "gate_open": int(self.start_room in GATE_SIDE_STARTS),
            # 0.9.36: the client turns the Crimson Head trigger (+0x2F6.7) on at game start. Only
            # for seeds without the Cerberus' Collar check (older seeds still have that check).
            "crimson_trigger": 1,
            # 2026-12-22: maps and files are items; older seeds don't have this and work as before
            "documents": sorted(self.documents),
            "gun_license": self.options.gun_license.value,
            "abilities": list(self.abilities),
            "extras": list(self.extras),
            "boss_souls": self.options.boss_souls.value,
            "souls": list(self._souls()),
            "lab_codes": dict(self.codes),
            "dog_statues": dict(self.dogs),
            "dog_sign": self._dog_sign(),
            "clock_picture": self._clock_picture(),
            "puzzles": dict(self.puzzles),
            "guns": {str(item): dict(stats) for item, stats in self.guns.items()},
            "hints": self._hints(),
            "arsenal": list(self.arsenal),
            "tyrant_stalker": self.options.tyrant_stalker.value,
            "tyrant_stalker_down_time": self.options.tyrant_stalker_down_time.value,
            # 2026-12-20: the client loads the Crimson Head model everywhere only when the seed has them
            "crimson_head_traps": int(self.options.crimson_head_trap_weight.value > 0
                                      and self.options.trap_percentage.value > 0),
            "main_hall_defence": self.options.main_hall_defence.value,
            # 0.9.36 enemy randomiser: the client builds each room's swaps from this seed
            # (client/enemy_rando.plan); empty = off
            "enemy_seed": (f"{self.multiworld.seed}-{self.player}"
                           if self.options.enemy_randomiser.value else ""),
            "enemy_mode": self.options.enemy_randomiser.current_key,
            # Stars Emblems: the client gives the reward once it has received `required` emblems
            # Poison Traps wait until a Blue Herb is in logic (TessarionAM, 2026-12-17): this world's
            # checks that hold one of this player's Blue Herbs
            "blue_herb_spots": sorted(loc.name for loc in self.multiworld.get_locations(self.player)
                                      if loc.item is not None and loc.item.name == "Blue Herb"
                                      and loc.item.player == self.player and loc.address is not None),
            "stars_emblems": ({"reward": self.emblem_reward, "required": self.emblems_required,
                               "total": self.emblems_total} if self.emblem_reward else {}),
        }
