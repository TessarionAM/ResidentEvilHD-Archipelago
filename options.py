"""
Player options. Options that are fixed or not implemented yet are hidden (Visibility.none), so they
never appear on the website or in templates; YAMLs that still set them keep working.
"""

from dataclasses import dataclass

import yaml

from Options import (Visibility, OptionDict, Choice, DeathLink, DefaultOnToggle, NamedRange, OptionGroup, PerGameCommonOptions, Range,
                     Toggle, Visibility)



# --- Template layout (TessarionAM, 2026-12-15) -------------------------------------------------
# The Archipelago Launcher's "Generate Template Options" builds the template straight from this
# file, so the layout has to come from here, not from a tool run afterwards:
#   * custom_ammo_amounts is written in the game's order (most common ammo first), one line per
#     type - PyYAML would otherwise sort the types alphabetically and split each pair over 2 lines.
#   * every option lists its default choice first (see _default_first at the end of this file).
class _Pair(list):
    """[lowest, highest], written on one line."""


class _Table(dict):
    """A table written in its own order."""


def _represent_pair(dumper, data):
    return dumper.represent_sequence("tag:yaml.org,2002:seq", list(data), flow_style=True)


def _represent_table(dumper, data):
    # a list of pairs (not the dict) so PyYAML keeps our order instead of sorting the keys
    return dumper.represent_mapping("tag:yaml.org,2002:map", list(data.items()), flow_style=False)


for _dumper in (yaml.Dumper, yaml.SafeDumper):
    yaml.add_representer(_Pair, _represent_pair, Dumper=_dumper)
    yaml.add_representer(_Table, _represent_table, Dumper=_dumper)

class Character(Choice):
    """The playable character. Only Jill is supported."""
    visibility = Visibility.none     # hidden: fixed, or not implemented
    display_name = "Character"
    option_jill = 0
    default = 0


class Difficulty(Choice):
    """The game difficulty. Only Normal is supported (item placements differ between difficulties)."""
    visibility = Visibility.none     # hidden: fixed, or not implemented
    display_name = "Difficulty"
    option_normal = 2
    default = 2


class Goal(Choice):
    """How you win.

    complete_game: Escape on the helicopter at the end of the game.
    mansion_escape: Leave the Mansion for the Courtyard, through the gate in the Roofed Passage
    (it opens with the Stone & Metal Object). A shorter game."""
    display_name = "Goal"
    option_mansion_escape = 0
    option_complete_game = 1
    default = 1


class BossRush(Toggle):
    """Lock the Signal Rockets behind the game's seven bosses. You need the rockets to finish the
    game, and they go straight into Jill's inventory once all seven are dead.

    The bosses: the Crypt Crimson Head, Plant 42, Yawn in the Library, the Black Tiger, Neptune,
    Lisa Trevor at the Altar and the Tyrant in the Laboratory.

    Needs goal: complete_game."""
    display_name = "Boss Rush"


class ItemPickups(DefaultOnToggle):
    """Every item pickup is a location. Always on."""
    visibility = Visibility.none     # no effect: pickups are always locations
    display_name = "Item Pickups"


class OnlyDetectedPickups(DefaultOnToggle):
    """Only pickups the client can detect become locations; any other pickup keeps its normal
    item. Always on."""
    visibility = Visibility.none     # hidden: fixed, or not implemented
    display_name = "Only Detected Pickups"


class MapChecks(DefaultOnToggle):
    """Picking up a map is a location. The maps themselves are items: you see a map once you receive it."""
    display_name = "Map Checks"


class BossDefeats(Toggle):
    """Defeating a boss is a location. Not implemented."""
    visibility = Visibility.none     # hidden: fixed, or not implemented
    display_name = "Boss Defeats (not yet implemented)"


class FirstRoomEntries(Toggle):
    """Entering each room for the first time is a location."""
    display_name = "First Room Entries"


class EnemyChecks(Choice):
    """Killing enemies is a location. Not implemented.
    off: Enemy kills are not locations.
    species: The first kill of each enemy type is a location.
    every_enemy: Every enemy is a location."""
    visibility = Visibility.none     # hidden: fixed, or not implemented
    display_name = "Enemy Checks (not yet implemented)"
    option_off = 0
    option_species = 1
    option_every_enemy = 2
    default = 0


class FilesAndNotes(Toggle):
    """Picking up a file is a location. The files themselves are items: you can read one once you receive it."""
    display_name = "Files and Notes"


class ReceivedItemDestination(Choice):
    """Where items you receive from the multiworld go.
    The Lock Pick and the Book of Curses (Sword Key) always go straight to Jill.

    item_box: Into the item box. Ammo and Ink Ribbons are added to matching stacks.
    inventory_then_box: Into Jill's inventory when there's room, otherwise into the item box."""
    display_name = "Received Item Destination"
    option_item_box = 0
    option_inventory_then_box = 1
    default = 0


class StartWithSwordKey(Toggle):
    """Start the game holding the Book of Curses, which contains the Sword Key."""
    display_name = "Start With Sword Key"


class RandomStartingInventory(Toggle):
    """Start a new game with two random items instead of the Handgun and Combat Knife.
    The Handgun and Combat Knife are then found somewhere in the multiworld."""
    display_name = "Random Starting Inventory"


class RandomStartGuaranteedWeapon(DefaultOnToggle):
    """With random_starting_inventory, one of the two starting items is always a weapon
    (Handgun, Shotgun, Grenade Launcher, Magnum or Combat Knife). The logic never expects a boss to
    be beaten without a gun, whatever this is set to."""
    display_name = "Random Start: Guaranteed Weapon"


# Old names (0.9.33 YAMLs keep working without editing - TessarionAM, 2026-12-17). Hidden from
# the template and the website; generate_early copies a changed value onto the new option.
class RandomStartGuaranteedGun(DefaultOnToggle):
    """Old name of random_start_guaranteed_weapon."""
    display_name = "Random Start: Guaranteed Gun (old name)"
    visibility = Visibility.none




class RandomStartRoom(Choice):
    """Start a new game in a random save room instead of the Main Hall.

    off: The Main Hall, as normal.
    mansion_save_rooms: The Dining Room or the East Wing Storeroom.
    save_rooms: Any of those, or the Mining Area, the Cabin or the Residence Storeroom."""
    display_name = "Random Start Room"
    option_off = 0
    option_mansion_save_rooms = 1
    option_save_rooms = 2
    default = 0


class TrapPercentage(Range):
    """The percentage of filler items (spare healing items and ammo) that are replaced by traps.
    0 to 100. Set a trap's weight to 0 and it never appears."""
    display_name = "Trap Percentage"
    range_start = 0
    range_end = 100
    default = 0


class DamageTrapWeight(Range):
    """How often a trap is a Damage Trap: Jill loses health."""
    display_name = "Damage Trap Weight"
    range_start = 0
    range_end = 100
    default = 50


class PoisonTrapWeight(Range):
    """How often a trap is a Poison Trap: Jill is poisoned."""
    display_name = "Poison Trap Weight"
    range_start = 0
    range_end = 100
    default = 50


class CriticalDamageTrapWeight(Range):
    """How often a trap is a Critical Damage Trap: Jill drops to 1 health."""
    display_name = "Critical Damage Trap Weight"
    range_start = 0
    range_end = 100
    default = 5


class CrimsonHeadTrapWeight(Range):
    """How often a trap is a Crimson Head Trap: a Crimson Head appears at every door of the room."""
    display_name = "Crimson Head Trap Weight"
    range_start = 0
    range_end = 100
    default = 0




class AmmoLeakTrapWeight(Range):
    """How often a trap is an Ammo Leak Trap: one stack of ammo is lost."""
    display_name = "Ammo Leak Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class FunTrapPercentage(Range):
    """The percentage of the filler left after traps that is replaced by fun traps: harmless pranks
    that don't affect the game. 0 to 100."""
    display_name = "Fun Trap Percentage"
    range_start = 0
    range_end = 100
    default = 0


class FakeCrashTrapWeight(Range):
    """How often a fun trap is a Fake Crash: a fake error message. At most one per seed."""
    display_name = "Fake Crash Trap Weight"
    range_start = 0
    range_end = 100
    default = 5


class ToBeContinuedTrapWeight(Range):
    """How often a fun trap is To Be Continued: the screen fades to the words "To Be Continued..." and back."""
    display_name = "To Be Continued Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class FakeItemTrapWeight(Range):
    """How often a fun trap is a Fake Item: a message announcing a key item that never arrives."""
    display_name = "Fake Item Trap Weight"
    range_start = 0
    range_end = 100
    default = 30


class FakeDeathLinkTrapWeight(Range):
    """How often a fun trap is a Fake Death Link: a Death Link message that does nothing. Multiworlds only."""
    display_name = "Fake Death Link Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class DoorLockRandomisation(Choice):
    """Shuffle which key opens which door.

    disabled: The normal locks.
    mansion_only: Mansion doors, with Mansion keys (Sword, Armor, Shield, Helmet, Lock Pick).
    regional: Mansion, Residence and Laboratory doors, each area keeping its own keys.
    full: Any key on any of those doors."""
    display_name = "Door Lock Randomisation"
    option_disabled = 0
    option_mansion_only = 1
    option_regional = 2
    option_full = 3
    default = 0


class DoorRandomisation(Choice):
    """Shuffle where doors, ladders and lifts lead. Locks stay on their doors.
    Every seed can be finished, and every room you can reach has a way back.
    Story doors, one-way drops and the final escape route never change.

    off: The normal doors.
    coupled: Going back through a door takes you back to where you came from.
    decoupled: Each door always leads to the same place, but that place doesn't lead back.

    Still being tested: a story scene that doesn't expect a changed door could trap Jill, so keep
    a spare save."""
    visibility = Visibility.none     # not ready: turned off (DOOR_RANDOMISER in __init__.py), TessarionAM 2026-12-25
    display_name = "Door Randomisation"
    option_off = 0
    option_coupled = 1
    option_decoupled = 2
    default = 0


class LockedDoorCount(NamedRange):
    """How many doors are locked when door_lock_randomisation is on.

    vanilla: The normal number (19 with mansion_only, 25 otherwise).
    fewer: 25% fewer.
    more: 25% more.
    many: 50% more."""
    display_name = "Locked Door Count"
    range_start = 0
    range_end = 54
    default = -1
    special_range_names = {"vanilla": -1, "fewer": -2, "more": -3, "many": -4}


class UpsideDownTrapWeight(Range):
    """How often a fun trap is an Upside Down Trap: the picture and controls are upside down until you leave the room."""
    display_name = "Upside Down Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class Retro1996TrapWeight(Range):
    """How often a fun trap is a 1996 Trap: the picture looks like an old TV until you leave the room."""
    display_name = "1996 Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class MirrorTrapWeight(Range):
    """How often a fun trap is a Mirror Trap: the picture and controls are mirrored until you leave the room."""
    display_name = "Mirror Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class WrongDoorTrapWeight(Range):
    """How often a fun trap is a Wrong Door: the next door leads to the Laboratory Cell for 15 seconds."""
    display_name = "Wrong Door Trap Weight"
    range_start = 0
    range_end = 100
    default = 25


class SpecialItemPercentage(Range):
    """The percentage of filler items (spare healing items and ammo) that are replaced by special
    items. 0 to 100."""
    display_name = "Special Item Percentage"
    range_start = 0
    range_end = 100
    default = 0


class StarsEmblems(Toggle):
    """Stars Emblems replace some of the filler items (spare healing items and ammo). Collect
    enough of them and you are given the Fuse Unit (with goal mansion_escape: the Stone & Metal
    Object), which is then not found anywhere else. Fewer spare supplies makes the game harder."""
    display_name = "Stars Emblems"


class StarsEmblemsPercentage(Range):
    """With stars_emblems on: the percentage of filler items replaced by Stars Emblems. There are
    always at least 5."""
    display_name = "Stars Emblems Percentage"
    range_start = 1
    range_end = 100
    default = 20


class StarsEmblemsRequired(Range):
    """With stars_emblems on: the percentage of the Stars Emblems you need to collect (rounded up).
    Below 100 a few emblems stuck in another player's game won't block you."""
    display_name = "Stars Emblems Required"
    range_start = 1
    range_end = 100
    default = 80


class InfiniteAmmoWeight(Range):
    """How often a special item is Infinite Ammo: the gun Jill is holding uses no ammo for 60 seconds."""
    display_name = "Infinite Ammo Weight"
    range_start = 0
    range_end = 100
    default = 50


class DefenceBundleWeight(Range):
    """How often a special item is a Defence Bundle: one Dagger and one Battery Pack."""
    display_name = "Defence Bundle Weight"
    range_start = 0
    range_end = 100
    default = 50


class DamageTrapAmount(Range):
    """How much health a Damage Trap takes, as a percentage of Jill's maximum health (5 to 100)."""
    display_name = "Damage Trap Amount"
    range_start = 5
    range_end = 100
    default = 25


class DamageTrapCanKill(Toggle):
    """Whether a Damage Trap can kill Jill."""
    display_name = "Damage Trap Can Kill"


class TyrantStalker(Toggle):
    """The Tyrant stalks you through the game."""
    display_name = "Tyrant Stalker"


class TyrantStalkerDownTime(Range):
    """How many seconds the Tyrant stays down after you knock it down."""
    display_name = "Tyrant Stalker Down Time"
    range_start = 30
    range_end = 600
    default = 120


class RandomArsenal(Range):
    """How many different guns are in your seed. 0: all of them, as normal.

    Any other number: that many are picked at random from the Handgun, Samurai Edge, Shotgun, Assault Shotgun,
    Grenade Launcher, Magnum and Barry's Magnum, and the others can't be found. All ammo you find is for the guns that
    were picked. The knives are always there, the Rocket Launchers aren't. At least one gun is one that takes ammo.

    Without random_starting_inventory Jill starts with her Handgun, so it is always one of them."""
    display_name = "Random Arsenal"
    range_start = 0
    range_end = 7
    default = 0


class RandomGunStats(Toggle):
    """Every gun gets its own damage, clip size, fire rate and reload speed, each from 70% to 150% of normal. A gun
    also has a 15% chance of a bonus ability, such as Extra Pierce, Vampire or Slug (shotguns).
    The inventory shows a gun's stats, green if better and red if worse. Examine the gun to see its bonus."""
    display_name = "Random Gun Stats"


class ManualReload(Toggle):
    """Guns can't be loaded in the inventory or the item box. Jill has to reload them herself, with the
    reload button. The Grenade Launcher has no reload button in this game, so it is still loaded in the
    inventory."""
    display_name = "Manual Reload Only"


class GunLicense(Toggle):
    """Adds the Gun License to the items. Jill can't use any gun until you receive it. The Knife,
    Daggers and Battery Packs always work, and so does the Rocket Launcher at the Heliport."""
    display_name = "Gun License"


class StrengthUpgrade(Toggle):
    """Adds the Strength Upgrade to the items. Jill can't push statues, crates or furniture until you
    receive it."""
    display_name = "Strength Upgrade"


class SecondStrengthUpgrade(Toggle):
    """Adds a second Strength Upgrade to the items: with it Jill pushes everything twice as fast.
    With strength_upgrade off there is only this one, and Jill can push from the start."""
    display_name = "Second Strength Upgrade"


class ClimbingGear(Toggle):
    """Adds the Climbing Gear to the items. Jill can't climb onto or down from things, or go down
    the long ladders, until you receive it."""
    display_name = "Climbing Gear"


class FirstAidTraining(Toggle):
    """Adds First Aid Training to the items. Jill can't combine herbs until you receive it."""
    display_name = "First Aid Training"


class BossSouls(Toggle):
    """Adds a soul for each of the seven bosses to the items. A boss isn't there until you receive its soul."""
    display_name = "Boss Souls"


# in the order the template lists them
PUZZLES = ("laboratory_codes", "dog_statues", "armor_room", "dining_room_clock", "large_gallery", "room_003_books")


class RandomPuzzles(OptionDict):
    """New answers for the puzzles you set to true.
    The first four put the answer in a file, so they need files_and_notes on."""
    display_name = "Random Puzzles"
    valid_keys = PUZZLES
    default = _Table({name: False for name in PUZZLES})

    @classmethod
    def from_any(cls, data):
        if isinstance(data, bool):                      # random_puzzles: true = all of them
            data = {name: data for name in PUZZLES}
        for name, on in dict(data).items():
            if name in PUZZLES and not (isinstance(on, bool) or on in (0, 1)):
                raise ValueError(f"random_puzzles: {name} must be true or false (got {on!r})")
        return super().from_any({name: bool(on) for name, on in dict(data).items()})


class HintFiles(Toggle):
    """The files you receive, and Enrico, Kenneth, Forest and Richard, say where one of your items is.
    The files need files_and_notes on."""
    display_name = "Hint Files"


class EnemyRandomiser(Choice):
    """Shuffle the enemies.

    grouped: In each room, every enemy of one kind becomes the same thing.
    ungrouped: Every enemy is picked on its own.
    ungrouped_bosses: As ungrouped, with extra bosses in some rooms."""
    display_name = "Enemy Randomiser"
    option_off = 0
    option_grouped = 1
    option_ungrouped = 2
    option_ungrouped_bosses = 3
    alias_false = 0
    alias_true = 2
    default = 0


class MainHallDefence(Toggle):
    """A zombie wave game for while you wait for items. Use the Main Hall's front door twice in a row to
    start it or to leave. Nothing in it affects your seed."""
    display_name = "Main Hall Defence"


class DoorSkip(DefaultOnToggle):
    """Skip the door-opening animations."""
    display_name = "Door Skip"


class ItemBoxAutoSort(DefaultOnToggle):
    """Sorts the item box when you walk into a room with one."""
    display_name = "Item Box Auto Sort"


class KeyMapShortcuts(Toggle):
    """Buttons on the client's Key Map that take Jill to a typewriter room you have been in."""
    display_name = "Key Map Shortcuts"


class AmmoAmounts(Choice):
    """How much ammo each ammo item gives. Applies to Handgun Magazines, Shotgun Shells, Grenade
    Shells, Magnum Rounds, Acid Shells and Incendiary Shells.
    The amount is picked once for each item, so it never changes (not even after loading a save).

    vanilla: The game's amounts: Handgun Magazine 15, all the others 6.
    varied: A random amount from 1 up to the game's amount (Handgun Magazine 1-15, others 1-6).
    scarce: A random amount from 1 up to a third of it (Handgun Magazine 1-5, others 1-2).
    custom: A random amount within your own range for each type, set in custom_ammo_amounts."""
    display_name = "Ammo Amounts"
    option_vanilla = 0
    option_varied = 1          # ("random" is reserved by Archipelago: it picks a random choice)
    option_scarce = 2
    option_custom = 3
    default = 0                # TessarionAM (2026-12-15): vanilla by default


# most common to rarest (the filler odds), the order the template lists them in (TessarionAM, 2026-12-15)
AMMO_NAMES = ("Handgun Magazine", "Shotgun Shells", "Grenade Shells", "Magnum Rounds", "Acid Shells",
              "Incendiary Shells")
CUSTOM_AMMO_MAX = 100


class CustomAmmoAmounts(OptionDict):
    """Only used when ammo_amounts is custom: the lowest and highest amount for each ammo type,
    written as [lowest, highest].

    Both numbers can be 1 to 100, and the lowest can't be higher than the highest.
    The same number twice always gives that amount: [5, 5] always gives 5.
    An ammo type you leave out gives the game's amount.

    Example - plenty of handgun ammo but very little magnum ammo:
    Handgun Magazine: [10, 30]
    Magnum Rounds: [1, 2]"""
    display_name = "Custom Ammo Amounts"
    valid_keys = AMMO_NAMES
    default = _Table({"Handgun Magazine": _Pair([1, 15]), "Shotgun Shells": _Pair([1, 6]),
                          "Grenade Shells": _Pair([1, 6]), "Magnum Rounds": _Pair([1, 6]),
                          "Acid Shells": _Pair([1, 6]), "Incendiary Shells": _Pair([1, 6])})

    @classmethod
    def from_any(cls, data):
        # the default is an _Table (only for the template layout); Archipelago only takes a dict
        if isinstance(data, _Table):
            data = {key: list(value) for key, value in data.items()}
        return super().from_any(data)

    @staticmethod
    def problems(value) -> list:
        """What's wrong with a custom_ammo_amounts value (empty list = fine)."""
        out = []
        for name, span in dict(value).items():
            if (not isinstance(span, (list, tuple)) or len(span) != 2
                    or not all(isinstance(v, int) and not isinstance(v, bool) for v in span)):
                out.append(f"{name}: needs [lowest, highest], e.g. [1, 6] (got {span!r})")
            elif not 1 <= span[0] <= span[1] <= CUSTOM_AMMO_MAX:
                out.append(f"{name}: {span[0]}-{span[1]} - both must be 1 to {CUSTOM_AMMO_MAX}, "
                           "lowest no more than highest")
        return out


class ItemBoxAnywhere(Choice):
    """Open the item box without being at one, with F7 or item_box_button.

    save_rooms: In any room with a typewriter.
    off: Only at item boxes.
    anywhere: In any room."""
    display_name = "Item Box Anywhere"
    option_off = 0
    option_save_rooms = 1
    option_anywhere = 2
    default = 1


class GameResolution(Choice):
    """The resolution the game draws at, from the next time the game starts.

    keep: Don't change the game's setting."""
    display_name = "Game Resolution"
    option_keep = 0
    option_1080p = 1
    option_1440p = 2
    option_4k = 3
    default = 0


class ItemBoxButton(Choice):
    """The controller button that opens the item box when item_box_anywhere is on.

    lb_l1, rb_r1, lt_l2, rt_r2, l3, r3, back_select: That button.
    back_plus_lb: Hold Back/Select and press LB/L1.
    off: No button (F7 and /itembox still work)."""
    display_name = "Item Box Button"
    option_off = 0
    option_lb_l1 = 1
    option_rb_r1 = 2
    option_lt_l2 = 3
    option_rt_r2 = 4
    option_l3 = 5
    option_r3 = 6
    option_back_select = 7
    option_back_plus_lb = 8
    default = 1


class BorderlessFullscreen(Toggle):
    """Run the game in borderless fullscreen, so Archipelago messages can appear on top of it.
    Set the game itself to windowed mode."""
    display_name = "Borderless Fullscreen"


class Autosave(Toggle):
    """Save automatically, with no Ink Ribbon needed, when Jill walks into a save room."""
    display_name = "Autosave in Save Rooms"


class AutosaveSlot(Range):
    """Which save slot autosave uses (1 to 8). Don't save in this slot yourself: it gets
    overwritten."""
    display_name = "Autosave Slot"
    range_start = 1
    range_end = 8
    default = 8


class AutoloadAfterDeath(Toggle):
    """After Jill dies, load your autosave by itself. Needs autosave."""
    display_name = "Autoload After Death"


class DeathLinkEffect(Choice):
    """What happens to Jill when someone else's death reaches you through Death Link.

    kill: Jill dies.
    lose_health_state: Jill drops one health state (e.g. Fine to Caution)."""
    display_name = "Death Link Effect"
    option_lose_health_state = 0
    option_kill = 1
    default = 1


@dataclass
class RE1HDOptions(PerGameCommonOptions):
    character: Character
    difficulty: Difficulty
    goal: Goal
    boss_rush: BossRush
    item_pickups: ItemPickups
    only_detected_pickups: OnlyDetectedPickups
    map_checks: MapChecks
    boss_defeats: BossDefeats
    first_room_entries: FirstRoomEntries
    enemy_checks: EnemyChecks
    files_and_notes: FilesAndNotes
    received_item_destination: ReceivedItemDestination
    start_with_sword_key: StartWithSwordKey
    random_starting_inventory: RandomStartingInventory
    stars_emblems: StarsEmblems
    stars_emblems_percentage: StarsEmblemsPercentage
    stars_emblems_required: StarsEmblemsRequired
    random_start_guaranteed_weapon: RandomStartGuaranteedWeapon
    random_start_guaranteed_gun: RandomStartGuaranteedGun
    random_start_room: RandomStartRoom
    trap_percentage: TrapPercentage
    damage_trap_weight: DamageTrapWeight
    poison_trap_weight: PoisonTrapWeight
    critical_damage_trap_weight: CriticalDamageTrapWeight
    ammo_leak_trap_weight: AmmoLeakTrapWeight
    crimson_head_trap_weight: CrimsonHeadTrapWeight
    fun_trap_percentage: FunTrapPercentage
    fake_crash_trap_weight: FakeCrashTrapWeight
    to_be_continued_trap_weight: ToBeContinuedTrapWeight
    fake_item_trap_weight: FakeItemTrapWeight
    fake_death_link_trap_weight: FakeDeathLinkTrapWeight
    wrong_door_trap_weight: WrongDoorTrapWeight
    upside_down_trap_weight: UpsideDownTrapWeight
    retro_1996_trap_weight: Retro1996TrapWeight
    mirror_trap_weight: MirrorTrapWeight
    door_lock_randomisation: DoorLockRandomisation
    locked_door_count: LockedDoorCount
    door_randomisation: DoorRandomisation
    special_item_percentage: SpecialItemPercentage
    infinite_ammo_weight: InfiniteAmmoWeight
    defence_bundle_weight: DefenceBundleWeight
    damage_trap_amount: DamageTrapAmount
    damage_trap_can_kill: DamageTrapCanKill
    death_link: DeathLink
    death_link_effect: DeathLinkEffect
    door_skip: DoorSkip
    tyrant_stalker: TyrantStalker
    tyrant_stalker_down_time: TyrantStalkerDownTime
    enemy_randomiser: EnemyRandomiser
    main_hall_defence: MainHallDefence
    random_arsenal: RandomArsenal
    random_gun_stats: RandomGunStats
    manual_reload: ManualReload
    gun_license: GunLicense
    strength_upgrade: StrengthUpgrade
    second_strength_upgrade: SecondStrengthUpgrade
    climbing_gear: ClimbingGear
    first_aid_training: FirstAidTraining
    boss_souls: BossSouls
    random_puzzles: RandomPuzzles
    hint_files: HintFiles
    item_box_auto_sort: ItemBoxAutoSort
    key_map_shortcuts: KeyMapShortcuts
    item_box_anywhere: ItemBoxAnywhere
    ammo_amounts: AmmoAmounts
    custom_ammo_amounts: CustomAmmoAmounts
    item_box_button: ItemBoxButton
    game_resolution: GameResolution
    borderless_fullscreen: BorderlessFullscreen
    autosave: Autosave
    autosave_slot: AutosaveSlot
    autoload_after_death: AutoloadAfterDeath


# Planned check types (hidden options; the world warns if a YAML turns them on).
NOT_YET_IMPLEMENTED = ("boss_defeats", "enemy_checks")


# Order of the options on the website and in generated templates.
OPTION_GROUPS = [
    OptionGroup("Victory Conditions", [Goal, BossRush]),
    OptionGroup("Locations", [MapChecks, FirstRoomEntries, FilesAndNotes]),
    OptionGroup("Items", [ReceivedItemDestination, StartWithSwordKey, RandomStartingInventory,
                          RandomStartGuaranteedWeapon, RandomArsenal, RandomGunStats, ManualReload, AmmoAmounts, CustomAmmoAmounts,
                          SpecialItemPercentage, InfiniteAmmoWeight, DefenceBundleWeight]),
    OptionGroup("Stars Emblems", [StarsEmblems, StarsEmblemsPercentage, StarsEmblemsRequired]),
    OptionGroup("Abilities and Souls", [GunLicense, StrengthUpgrade, SecondStrengthUpgrade, ClimbingGear,
                                              FirstAidTraining, BossSouls]),
    OptionGroup("Puzzles", [RandomPuzzles]),
    OptionGroup("Hints", [HintFiles]),
    OptionGroup("Start Room", [RandomStartRoom]),
    OptionGroup("Enemies", [TyrantStalker, TyrantStalkerDownTime, EnemyRandomiser, MainHallDefence]),
    OptionGroup("Doors", [DoorLockRandomisation, LockedDoorCount]),
    OptionGroup("Death Link", [DeathLink, DeathLinkEffect]),
    OptionGroup("Quality of Life", [ItemBoxAutoSort, ItemBoxAnywhere, ItemBoxButton, KeyMapShortcuts,
                                    DoorSkip, Autosave, AutosaveSlot, AutoloadAfterDeath, BorderlessFullscreen,
                                    GameResolution]),
    OptionGroup("Traps", [TrapPercentage, DamageTrapWeight, PoisonTrapWeight, CriticalDamageTrapWeight,
                          AmmoLeakTrapWeight, CrimsonHeadTrapWeight, DamageTrapAmount, DamageTrapCanKill]),
    OptionGroup("Fun Traps", [FunTrapPercentage, FakeCrashTrapWeight, ToBeContinuedTrapWeight, FakeItemTrapWeight,
                              FakeDeathLinkTrapWeight,
                              WrongDoorTrapWeight, UpsideDownTrapWeight,
                              Retro1996TrapWeight, MirrorTrapWeight]),
]


def _default_first() -> None:
    """Archipelago writes a choice option's choices in the order the class defines them (a Toggle:
    false, then true). Put each option's default first instead (TessarionAM, 2026-12-15). Only the
    order of name_lookup changes - the same names and values, so nothing else is affected. Only
    this world's own classes are touched (DeathLink is Archipelago's, shared by every game)."""
    for cls in list(globals().values()):
        if isinstance(cls, type) and issubclass(cls, (Choice, Toggle)) and cls.__module__ == __name__ \
                and cls.default in cls.name_lookup:
            lookup = cls.name_lookup
            cls.name_lookup = {cls.default: lookup[cls.default],
                               **{k: v for k, v in lookup.items() if k != cls.default}}


_default_first()
