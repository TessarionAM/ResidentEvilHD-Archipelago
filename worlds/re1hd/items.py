"""
Items for Resident Evil HD Remaster.

* `code`   - Archipelago item ID. NEVER change or reuse once released; only append.
* `kind`   - progression (logic needs it), useful (strong but optional), filler.
* `game_id`- the game's own item number, from BhdTool's item table
             (eleval, GPL-3.0; see THIRD_PARTY.md). None = not yet matched.
             All are UNVERIFIED until seen in-game.
"""

from typing import Dict, NamedTuple, Optional

from BaseClasses import Item, ItemClassification as IC

from .data import DOCUMENTS, GUN_LICENSE, INSIGNIA_KEY

BASE_ID = 1_302_000_000   # arbitrary unique-looking range for this game


class RE1HDItem(Item):
    game = "Resident Evil HD Remaster"


class ItemData(NamedTuple):
    code: int
    kind: IC
    game_id: Optional[int]
    group: str


P, U, F, T = IC.progression, IC.useful, IC.filler, IC.trap

# (name, classification, game_id, group) - order defines the ID, APPEND ONLY.
_ITEMS = [
    # Keys and quest items
    ("Lock Pick", P, 43, "Keys"),
    ("Book of Curses", P, 22, "Keys"),            # holds the Sword Key
    ("Armor Key", P, 46, "Keys"),
    ("Shield Key", P, 47, "Keys"),
    ("Golden Arrow", P, 21, "Quest"),             # holds the Arrowhead
    ("Collar", P, 24, "Quest"),                   # holds Coin -> Imitation of a key
    ("Dog Whistle", P, 96, "Quest"),
    ("Wooden Emblem", P, 69, "Quest"),
    ("Gold Emblem", P, 70, "Quest"),
    ("Missing Music", P, 32, "Quest"),            # seen in-game (Bar) 2026-11-10
    ("Music, mid-pages", P, 129, "Quest"),       # seen in-game (Small Dining Room) 2026-11-10
    ("Lighter", P, 77, "Quest"),
    ("Herbicide", P, 76, "Quest"),                # "Chemical" (76) - confirmed in-game 2026-11-09
    ("Blue Gemstone", P, 73, "Quest"),
    ("Mask without eyes", P, 126, "Masks"),       # "Death Mask (Eyes)" - confirmed in-game 2026-11-09
    ("Mask without a mouth", P, 128, "Masks"),    # BhdTool DeathMaskMouth - same naming pattern, unverified
    ("Mask without a nose", P, 127, "Masks"),     # BhdTool DeathMaskNose - unverified
    ("Mask without eyes, nose, or mouth", P, 103, "Masks"),  # seen in-game 2026-11-10 (BhdTool: "Jewelry Box (Mask)")
    ("Stone & Metal Object", P, 53, "Quest"),
    ("Fishhook", P, 117, "Quest"),
    ("Bee Specimen", P, 115, "Quest"),
    ("Lure without a hook", P, 116, "Quest"),
    ("Wind Crest", P, 57, "Quest"),               # opens the Small Headstone puzzle (Courtyard)
    ("Last Book, vol. 1", P, 91, "Quest"),        # holds the Medal of Eagle (Lab door)
    ("Wooden Mount", P, 108, "Quest"),            # progression: needed for the 2F map check
    ("Fuel Canteen", U, 27, "Quest"),
    ("Serum", U, 78, "Quest"),
    ("Broken Shotgun", F, 75, "Quest"),
    # Weapons
    # Guns are progression since 2026-12-16: the logic needs "a gun" for some bosses (data.GUN).
    ("Shotgun", P, 6, "Weapons"),
    ("Grenade Launcher", P, 7, "Weapons"),
    # Ammo
    ("Handgun Magazine", F, 17, "Ammo"),
    ("Shotgun Shells", F, 18, "Ammo"),
    ("Acid Shells", F, 19, "Ammo"),
    ("Incendiary Shells", F, 20, "Ammo"),
    # Healing / defence / saves
    ("Green Herb", F, 34, "Healing"),
    ("Red Herb", F, 35, "Healing"),
    ("Blue Herb", F, 36, "Healing"),
    ("First Aid Spray", U, 33, "Healing"),
    ("First Aid Box", U, 101, "Healing"),         # several box IDs exist (101/104/131/132); we deliver 101
    ("Dagger", F, 112, "Defence"),
    ("Battery Pack", F, 121, "Defence"),
    ("Ink Ribbon", F, 68, "Saves"),
    # --- The rest of the game (2026-11-10). Game ids all SEEN in TessarionAM's full run. ---
    ("Helmet Key", P, 48, "Keys"),
    ("Red Jewel", P, 72, "Quest"),
    ("Yellow Jewel", P, 74, "Quest"),
    ("Jewelry Box (Broach)", P, 102, "Quest"),
    ("Metal Object", P, 65, "Quest"),
    ("Battery", P, 67, "Quest"),
    ("Last Book, vol. 2", P, 92, "Quest"),        # holds the Medal of Wolf (Lab door)
    ("MO Disk 1", P, 93, "Quest"),
    ("MO Disk 2", P, 94, "Quest"),
    ("MO Disk 3", P, 95, "Quest"),
    ("Square Crank", P, 60, "Quest"),
    ("Moon Crest", P, 59, "Quest"),
    ("Star Crest", P, 56, "Quest"),
    ("Sun Crest", P, 58, "Quest"),
    ("Shaft", P, 122, "Quest"),
    ("Hexagonal Crank", P, 61, "Quest"),
    ("Cylinder", P, 123, "Quest"),
    ("Broken Flamethrower", P, 107, "Quest"),
    ("Jewelry Box (Stone Ring)", P, 99, "Quest"),
    ("001 Key", P, 49, "Keys"),
    ("003 Key", P, 50, "Keys"),
    ("Control Room Key", P, 110, "Keys"),
    ("Gallery Key", P, 30, "Keys"),
    ("Red Book", P, 90, "Quest"),
    ("Insecticide Spray", P, 100, "Quest"),
    ("X-Ray 1", P, 119, "Quest"),
    ("X-Ray 2", P, 120, "Quest"),
    ("Slide Filter", P, 109, "Quest"),
    ("Power Key", P, 54, "Keys"),
    ("Fuel Capsule", P, 111, "Quest"),
    ("Master Key", P, 55, "Keys"),
    ("Fuse Unit", P, 97, "Quest"),
    ("Signal Rockets", P, 106, "Quest"),
    ("Magnum", P, 11, "Weapons"),
    ("Barry's Magnum", P, 15, "Weapons"),
    ("Self-Defence Gun", U, 4, "Weapons"),
    ("Knife", F, 66, "Weapons"),
    ("Grenade Shells", F, 16, "Ammo"),
    ("Magnum Rounds", F, 25, "Ammo"),
    # Random starting inventory (2026-11-10): Jill's own starting weapons become items.
    ("Handgun", P, 3, "Weapons"),                 # new game: inventory slot 1 = {3, 15}
    ("Combat Knife", U, 1, "Weapons"),            # new game: inventory slot 2 = {1, 1}
    # Traps (2026-11-11): no game item - the client applies the effect to Jill directly.
    ("Damage Trap", T, None, "Traps"),
    ("Poison Trap", T, None, "Traps"),
    # Seed test 5 requests (TessarionAM, 2026-11-12). Specials replace junk like traps do.
    ("Infinite Ammo (60s)", U, None, "Specials"),   # effect: no game item (20 s until 2026-12-16)
    ("Defence Bundle", U, 9002, "Specials"),        # pseudo id: +1 Dagger and +1 Battery Pack
    ("Critical Damage Trap", T, None, "Traps"),
    ("Ammo Leak Trap", T, None, "Traps"),
    # Fun traps (TessarionAM, 2026-11-12): harmless pranks, rare. Jumpscare dropped (game sounds don't
    # play outside their own areas).
    ("Fake Crash Trap", T, None, "Fun Traps"),
    ("To Be Continued Trap", T, None, "Fun Traps"),
    ("Fake Item Trap", T, None, "Fun Traps"),
    ("Fake Death Link Trap", T, None, "Fun Traps"),
    ("Window Shake Trap", T, None, "Retired"),       # scrapped 2026-12-24 23:55 (never placed)
    # Missable (TessarionAM, 2026-11-12): Richard drops it in the Attic only if you saved him.
    ("Assault Shotgun", P, 13, "Weapons"),        # BhdTool id 13, comes loaded with 10 shells
    ("Self-Destruct Trap", T, None, "Retired"),       # scrapped 2026-12-24 20:36 (never placed)
    # 2026-12-16 (TessarionAM): was the Danger Flash Trap (its red flash now plays with the Critical
    # Damage Trap). Same slot, so the item id stays the same.
    # 2026-12-20 17:47 (TessarionAM): the Black and White Trap is scrapped. The slot stays so later
    # item ids don't move; it is never placed (RETIRED_ITEMS).
    ("Black and White Trap", T, None, "Retired"),
    # Missable: Brad drops it at the Heliport only if the Tyrant shows up (Barry alive).
    ("Rocket Launcher", U, 10, "Weapons"),        # BhdTool id 10
    # Fun trap (TessarionAM, 2026-11-12): the next door Jill opens takes her somewhere far away.
    ("Wrong Door Trap", T, None, "Fun Traps"),
    # Screen-warp fun traps (TessarionAM, 2026-12-16), each for one room (client/screen_warp.py).
    ("Upside Down Trap", T, None, "Fun Traps"),
    ("1996 Trap", T, None, "Fun Traps"),
    ("Mirror Trap", T, None, "Fun Traps"),
    # Stars Emblems (TessarionAM, 2026-12-16): replace junk; enough of them give the Fuse Unit
    # (the Stone & Metal Object with goal mansion_escape). No game item: the client counts them.
    ("Stars Emblem", IC.progression_skip_balancing, None, "Stars Emblems"),
    # Camera Crack and Blood Drip were tried and dropped (TessarionAM, 2026-12-16: they looked bad).
    # 2026-12-20: the Hidden Wardrobe's key (key type 11). Appended LAST: item IDs are positions here.
    ("Closet Key", P, 62, "Keys"),
    # 2026-12-20: in-game traps (client/crimson_trap.py, client/filters.py). Appended last.
    ("Crimson Head Trap", T, None, "Traps"),
    ("Fish Eye Trap", T, None, "Retired"),       # scrapped 2026-12-20 17:47 (never placed)
    ("Motion Blur Trap", T, None, "Retired"),       # scrapped 2026-12-25 (never in a release)
    # 2026-12-20 15:41 (TessarionAM: "I also got the other rocket launcher which we should include as a
    # random item drop ... change its ammo though to 4 shots"): item 5, the "Once again" bonus launcher
    # (his "Once again" box held {5, 1}, 15:32:49). Delivered with 4 rockets (game_data.DELIVERY_QUANTITY).
    # 2026-12-21 (TessarionAM): game item 5 is the Samurai Edge (BhdTool "Unlimited Samurai Edge"), not a
    # rocket launcher - renamed. 30 rounds (15 before 2026-12-23); the client turns its unlimited ammo off.
    ("Samurai Edge", U, 5, "Weapons"),
    # 2026-12-22 (TessarionAM): the maps and files are items. No inventory item: the client shows the map /
    # puts the file in the File menu (client/documents.py). Pseudo ids 9100 + flag number - 464.
] + [(_name, U if _n < 480 else F, 9100 + _n - 464, "Maps" if _n < 480 else "Files")
     for _name, _n in DOCUMENTS.items()] + [
    # 2026-12-22 (TessarionAM): the Courtyard Study's key (key type 12), see data.INSIGNIA_KEY
    (INSIGNIA_KEY, P, 63, "Keys"),
    # 2026-12-22 18:42 (TessarionAM): options gun_license and boss_souls. No inventory item (the client acts).
    (GUN_LICENSE, P, 9201, "Abilities"),
    ("Yawn's Soul", P, 9202, "Boss Souls"),
    ("Black Tiger's Soul", P, 9203, "Boss Souls"),
    # 2026-12-22 19:16 (TessarionAM): options strength_upgrade and climbing_gear, see data.ABILITY_DOORS
    ("Strength Upgrade", P, 9204, "Abilities"),
    ("Climbing Gear", P, 9205, "Abilities"),
    # 2026-12-24 (TessarionAM: "I would like the rest of them included"): the other five bosses' souls
    ("Crypt Crimson Head's Soul", P, 9206, "Boss Souls"),
    ("Plant 42's Soul", P, 9207, "Boss Souls"),
    ("Neptune's Soul", P, 9208, "Boss Souls"),
    ("Lisa Trevor's Soul", P, 9209, "Boss Souls"),
    ("Tyrant's Soul", P, 9210, "Boss Souls"),
    # 2026-12-24 (TessarionAM: "the 4 shots we was supposed to give it"): game item 14, 4 rockets (client/ammo_shown.py)
    ("Bonus Rocket Launcher", U, 14, "Weapons"),
    # 2026-12-24 23:55 (TessarionAM): option first_aid_training, client/herbs.py
    ("First Aid Training", U, 9211, "Abilities"),
    # append new items HERE (item IDs are positions in this list)
]

item_table: Dict[str, ItemData] = {
    name: ItemData(BASE_ID + i, kind, game_id, group)
    for i, (name, kind, game_id, group) in enumerate(_ITEMS)
}


def is_document(game_id: Optional[int]) -> bool:
    """A map or a file (items since 2026-12-22): our own number, no inventory item."""
    return game_id is not None and 9100 <= game_id < 9200


def no_inventory_item(game_id: Optional[int]) -> bool:
    """Maps, files, the Gun License, boss souls: received, but nothing to put in the box."""
    return game_id is not None and 9100 <= game_id < 9300


# scrapped items: their ids stay reserved, nothing places them and they're in no group
RETIRED_ITEMS = frozenset({"Black and White Trap", "Fish Eye Trap", "Self-Destruct Trap", "Window Shake Trap",
                           "Motion Blur Trap"})

item_name_groups = {}
for _name, _data in item_table.items():
    if _name not in RETIRED_ITEMS:
        item_name_groups.setdefault(_data.group, set()).add(_name)
