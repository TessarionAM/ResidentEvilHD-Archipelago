"""
Game data for Resident Evil HD Remaster, Jill, Normal.

The Steam release is ONE continuous game (no Disc 1 / Disc 2 split - that only
mattered for the GameCube version). This file covers the whole game: Mansion,
Courtyard, Residence, Caves, Altar and Laboratory, in the same lists.

SOURCE: Evil Resource (https://www.evilresource.com/resident-evil-remake/maps),
        one page per room, "Jill (Normal)" contents and door locks, read 2026-11-09.
        Facts are restated in our own words. Credited in THIRD_PARTY.md.

HOW TO READ THIS FILE
---------------------
* ROOMS: every room we model. Each room becomes an Archipelago "region".
* DOORS: (room A, room B, requirements, one_way)
    - requirements = items the player must have (ALL of them).
    - one_way=True means you can only go A -> B (e.g. a door that
      "unlocks from the other side": once opened it gives no new access).
* PICKUPS: (room, location name, vanilla item, requirements)
    - each becomes an Archipelago location; its vanilla item goes into the pool.

Requirements always name the PHYSICAL item you pick up, e.g. "Golden Arrow"
(you examine it to get the Arrowhead), "Book of Curses" (holds the Sword Key),
"Collar" (holds the Coin -> Imitation of a key).

Anything marked CONFIRMED was reasoned from game knowledge (not stated on Evil
Resource) and then confirmed in-game by TessarionAM on 2026-11-09. Where unsure we
OVER-constrain: an extra requirement can only make seeds a little less
random, never impossible.

NOT MODELLED YET: files, Kerosene refills and
event-only rewards (Richard's Radio, Assault Shotgun). Locks outside the Mansion are
marked GUESS until the door scanner confirms them.
"""

START = "Main Hall"
# random_start_room (2026-11-15): the save rooms a seed can start in (logic room names; the client
# gets the room number from game_data.ROOM_NUMBERS). The Laboratory's two are left out: its doors
# depend on power and story events, and Barry / Wesker's Lab scenes weren't tested with a jump.
# The Mansion Drug Room was dropped after the 2026-11-15 generation runs: with the plain doors it
# never passes (going out leaves it behind a one-way door), and with door locks / door shuffle the
# seeds that passed our check then failed Archipelago's own fill (every failure in 480 seeds).
START_ROOMS_MANSION = ("Dining Room", "East Wing Storeroom")
# Also left out after checking every save room with the generator's own validation (2026-11-15): the
# Garbage Compactor Room and Room 003 can't reach the goal even with every item (their way out is a
# locked door), and the Altar Stairway Passage has too few checks within reach to start a fill.
# Every start is still validated per seed (World._pick_start_room); a room that fails is skipped.
START_ROOMS_ALL = START_ROOMS_MANSION + ("Mining Area", "Cabin", "Residence Storeroom")
# With a random start room, Barry's Lock Pick scene happens when Jill first walks back into the Main
# Hall (the intro replays). Proven in play (2026-11-15, log 16:51:29), and Barry is still there even
# after Lisa has killed him in an earlier playthrough (TessarionAM), so since 0.9.34 it's a normal
# check again. The mechanism stays for any future start-room missable.
START_ROOM_MISSABLE: frozenset = frozenset()
# Starts on the far side of the Stone & Metal gate (2026-11-15, TessarionAM's seed: from the
# Residence he walked Garden Shed -> Roofed Passage, which is free one way, and couldn't get back -
# the gate is the only way back to the Courtyard, Residence and Caves). TessarionAM (19:15): with
# these starts the client puts the object in the gate for you from the start (the gate holder,
# client._gate_tick: the drawn object is a copy, taken away again if picked up, so there are never
# more than the game's two), so the gate is open both ways and the logic needs nothing there.
GATE_SIDE_STARTS = frozenset({"Mining Area", "Cabin", "Residence Storeroom"})
GATE_LINK = ("Garden Shed", "Roofed Passage")
GATE_ITEM = "Stone & Metal Object"
GOAL_ROOM = "Garden Shed"   # reaching it = escaping the mansion (goal mansion_escape)

ROOMS = [
    # Mansion 1F
    "Main Hall", "Dining Room", "Tea Room", "Bar", "Art Room", "'L' Corridor",
    "Winding Corridor", "Bathroom", "Marble Room", "Living Room", "Outside Boiler",
    "Dark Corridor", "Roofed Passage", "Large Gallery", "Graveyard",
    "East Wing Stairway", "East Wing Storeroom", "West Wing Outer Stairway",
    "West Wing Inner Stairway", "Mansion Drug Room", "Small Storeroom",
    "Northern Corridor", "Greenhouse", "Researcher's Bedroom", "Tiger Statue Room",
    # Mansion 2F / 3F
    "Dining Room 2F", "Mirror Corridor", "'Death' Passage", "Outside Balcony",
    "Outside Patio", "'C' Corridor", "Small Library", "Armor Room", "Pillar Room",
    "Attic Entry", "Attic", "Small Dining Room", "Resting Room", "Deer Room",
    "Bedroom", "Fish Tank Room",
    # Mansion B1
    "Crypt", "Kitchen", "Concrete Passage 2", "Concrete Passage 1", "Secret Passage",
    # Goal
    "Garden Shed",
]

LOCKPICK = ("Lock Pick",)
SWORD = ("Book of Curses",)        # Sword Key is attached to the Book of Curses
ARMOR = ("Armor Key",)
ARMOR_SPOT = "Armor Key Spot Used"   # event, see EVENTS
ELEVATOR_POWER = "Kitchen Elevator Powered"   # event, see EVENTS
STATUE_PUSHED = "Dining Room Statue Pushed"   # event: the Blue Gemstone statue, pushed from 2F
HELMET_SPOT = "Helmet Key Spot Used"   # event: the Plant 42 Room Helmet Key pickup (vanilla spot)
POOL_DRAINED = "Water Pool Drained"          # event: the Square Crank used in the Water Pool
BATTERY_LIFT = "Falls Area Lift Powered"     # event: the Battery put in the Falls Area lift
SHIELD = ("Shield Key",)
MASKS = ("Mask without eyes", "Mask without a mouth", "Mask without a nose",
         "Mask without eyes, nose, or mouth")

# "A gun" (TessarionAM, 2026-12-16): the bosses the logic relies on can't be beaten with the knife -
# Plant 42 (for the Helmet Key; V-JOLT isn't an item), the Black Tiger, the Crypt's Crimson Head and
# the Tyrant. GUN in a requirement list means any one of GUNS; requirement_met() / has_gun() below
# are what every checker uses (the world's rules, the tracker, the lock randomiser).
GUN = "A Gun"
GUNS = ("Handgun", "Shotgun", "Grenade Launcher", "Magnum", "Barry's Magnum", "Assault Shotgun")
# RANDOM ARSENAL (option, TessarionAM 2026-12-24): only so many guns are in the seed, and the ammo is for those. The
# Samurai Edge is one of them since it can be reloaded with Handgun Magazines (client/ammo_shown.py); the two Rocket
# Launchers aren't ("the Infinite Launcher should not be added") and stay out of such a seed. gun -> what it fires.
SAMURAI = "Samurai Edge"
ARSENAL = {"Handgun": ("Handgun Magazine",), SAMURAI: ("Handgun Magazine",), "Shotgun": ("Shotgun Shells",),
           "Assault Shotgun": ("Shotgun Shells",), "Magnum": ("Magnum Rounds",), "Barry's Magnum": (),
           "Grenade Launcher": ("Grenade Shells", "Acid Shells", "Incendiary Shells")}
LAUNCHERS = ("Rocket Launcher", "Bonus Rocket Launcher")
AMMO = tuple(dict.fromkeys(a for kinds in ARSENAL.values() for a in kinds))


# The Royal Insignia Key (game item 63 "Emblem Key", key type 12: the Courtyard Study's door). The game
# makes it from the Broach in the Jewelry Box, opened with the Red Jewel. Since 2026-12-22 the key is
# the item: it takes the box's place in the pool and the Red Jewel, which opens nothing else, becomes
# junk. Their two pickups stay checks. Seeds made before that still have the box and the jewel.
INSIGNIA_KEY = "Royal Insignia Key"
INSIGNIA_OLD = ("Jewelry Box (Broach)", "Red Jewel")
POOL_SWAP = {"Jewelry Box (Broach)": INSIGNIA_KEY, "Red Jewel": None}      # None = a junk item


# GUN LICENSE and LABORATORY CODES (TessarionAM 2026-12-22 18:42), both options. A seed with the license
# puts the marker LICENSE_ON among the things "held" (never an item), so every place that evaluates
# "a gun" knows without another argument: the simulated fills, the client's tracker.
GUN_LICENSE = "Gun License"
LICENSE_ON = "*gun license"
# Where the answers are: the login in the Chief's mail, the doors' password in the memo, the Visual
# Data Room's keypad in the protocols. What they open, from the game's code (2026-12-24) and every visit to the
# Laboratory in TessarionAM's logs since 12-17: the computer in the Operating Room opens X-Ray Room A (the login, flag
# (1, 0x59), read at 0x4C9D57) and the Visual Data Room (the doors' password, (1, 0x58), read at 0x4C7FD8), whatever key
# the door has as well. The keypad inside the Visual Data Room only holds the Power Key. Everything else is open.
# (Until then everything past the Lab's box room asked for all three, so the tracker hid most of it.) The login and the
# password are asked for together: whether the computer wants a word for X-Ray Room A too hasn't been tried.
CODE_FILES = ("Mail to the Chief of Security", "Crumpled Memo", "Security Protocols")
# Resident Evil words only (TessarionAM 2026-12-25 00:59: "characters from the games, Locations, Gun names, Organisations,
# Enemy Types/ Bosses"). The computer's boxes hold 8 letters and its keyboard has only A to Z (0x539ECD). Never the
# game's own answers (JOHN, ADA, CELL, MOLE).
CODE_NAMES = (                                  # the login's name: characters
    "JILL", "CHRIS", "CLAIRE", "LEON", "BARRY", "REBECCA", "WESKER", "BRAD", "ENRICO", "KENNETH", "FOREST",
    "RICHARD", "JOSEPH", "KEVIN", "EDWARD", "BILLY", "SPENCER", "TREVOR", "JESSICA", "LISA", "MARCUS", "BIRKIN",
    "ANNETTE", "SHERRY", "MARVIN", "IRONS", "KENDO", "HUNK", "CARLOS", "NIKOLAI", "MIKHAIL", "TYRELL", "DARIO",
    "STEVE", "ALFRED", "ALEXIA", "ASHFORD", "ALYSSA", "CINDY", "ASHLEY", "LUIS", "KRAUSER", "SADDLER", "SALAZAR",
    "MENDEZ", "SHEVA", "JOSH", "EXCELLA", "IRVING", "HELENA", "JAKE", "PIERS", "SIMMONS", "PARKER", "MOIRA",
    "NATALIA", "ETHAN", "MIA", "ZOE", "LUCAS", "EVELINE", "ROSE", "MIRANDA", "DONNA", "MOREAU", "GRACE")
CODE_WORDS = (                                  # its password and the doors' password
    # places
    "RACCOON", "ARKLAY", "MANSION", "ROCKFORT", "SHEENA", "KIJUJU", "EDONIA", "DULVEY", "VILLAGE", "NEST",
    # organisations
    "UMBRELLA", "STARS", "BSAA", "UBCS", "TRICELL", "RPD", "FBC", "DSO",
    # guns
    "SAMURAI", "BERETTA", "MATILDA", "PYTHON", "MAGNUM", "SHOTGUN", "LAUNCHER", "STRIKER", "PUNISHER", "REDNINE",
    # enemies and bosses
    "ZOMBIE", "CERBERUS", "HUNTER", "CHIMERA", "CRIMSON", "YAWN", "NEPTUNE", "TYRANT", "NEMESIS", "LICKER", "IVY",
    "LEECH", "GANADO", "GARRADOR", "VERDUGO", "MAJINI", "UROBOROS", "NDESU", "USTANAK", "LYCAN", "MOLDED",
    # viruses
    "TVIRUS", "GVIRUS", "VERONICA", "PLAGA", "VJOLT")
LAB_COMPUTER = "Laboratory Computer"            # event: Jill can get to it
KEYPAD = "Keypad Code"                          # "Security Protocols" in a seed with codes, nothing otherwise
COMPUTER_LINKS = ({"Pass Code Corridor", "X-Ray Room A"}, {"Lab Stairway", "Visual Data Room"})
CODE_REPLACES = ("Slide Filter", "X-Ray 1", "X-Ray 2")      # they show the normal game's codes


# DOG STATUES (option, TessarionAM 2026-12-23): the way the Muddy Path's two dogs must look is new in every seed and
# written in this file. The Keeper looked after the dogs, his diary is long enough and no other puzzle uses it.
DOG_FILE = "Keeper's Diary"
DOG_LINK = ("Muddy Path", "Small Headstone Area")
DOG_WAYS = ("North", "West", "South", "East")


# THE MANSION'S TWO PUZZLES (options, TessarionAM 2026-12-24 20:36: "Build the randomised puzzles for the Armor push trap
# puzzle, The clock in the dining room. Add the solutions to the files in mansion 1"): the answers are in two files the
# Mansion has on the first visit. The Botany Book lies in the Small Library, next to the Armor Room.
KNIGHTS, CLOCK = "Armor Room Answer", "Clock Answer"        # like KEYPAD: the file in a seed with the puzzle, else nothing
KNIGHTS_FILE, CLOCK_FILE = "Botany Book", "Researcher's Will"
ANSWER_IN = {KEYPAD: CODE_FILES[2], KNIGHTS: KNIGHTS_FILE, CLOCK: CLOCK_FILE}
CLOCK_TIMES = (12, 3, 6, 9)
# These two show their answer themselves (TessarionAM 2026-12-24 21:27): the portrait in the Large Gallery, the picture
# on Room 003's books. Colours: bracelet, necklace, crown (client/gallery.py); the books from the left (client/books.py).
GALLERY_COLOURS = (("orange", "green", "white"), ("purple", "red"), ("green", "orange", "white"))
GALLERY_VANILLA, BOOKS_VANILLA = ("orange", "purple", "green"), (3, 5, 6, 0, 4, 1, 2)
PUZZLE_HINTS = {"knights": {KNIGHTS_FILE: "Armor Room Hint"}, "clock": {CLOCK_FILE: "Clock Hint"}}


# What a file is called when its text is a hint (TessarionAM 2026-12-24: "should also say X Hint")
CODE_HINTS = {"Mail to the Chief of Security": "Lab Login Hint", "Crumpled Memo": "Lab Password Hint",
              "Security Protocols": "Visual Data Room Hint"}
DOG_HINTS = {DOG_FILE: "Dog Statues Hint"}


# RANDOM GUN STATS (option, TessarionAM 2026-12-24 21:51: "70%-150% sounds good", "I think a special should be rare chance
# 15%", "a 'Slug' shotgun that doesnt spread and hit multiple enemies but does a lot more damage"). By game item number.
# What a gun has decides what is rolled: the Self-Defence Gun and Barry's Magnum take no ammo, the Grenade Launcher has no
# clip, and Barry's Magnum kills nearly everything with one shot. The order is the one in client/gun_stats.c.
GUN_BONUSES = ("Extra Pierce", "Spread", "Critical Hits", "Ammo Saver", "Vampire", "Last Round", "Boss Hunter", "Slug")
GUN_BONUS_CHANCE = 15
GUN_PERCENT = tuple(range(70, 151, 5))
_PIERCE, _SPREAD, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS, _SLUG = GUN_BONUSES
_ALL = ("damage", "clip", "fire", "reload")
GUN_STATS = {
    3: {"name": "Handgun", "clip": 15, "stats": _ALL,
        "bonuses": (_PIERCE, _SPREAD, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS)},
    4: {"name": "Self-Defence Gun", "clip": 1, "stats": ("damage",),
        "bonuses": (_PIERCE, _SPREAD, _CRITICAL, _SAVER, _VAMPIRE, _BOSS)},
    # (it and the Magnum go through three enemies as they are, the two shotguns hit three)
    5: {"name": SAMURAI, "clip": 30, "stats": _ALL, "bonuses": (_SPREAD, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS)},
    6: {"name": "Shotgun", "clip": 6, "stats": _ALL, "bonuses": (_SLUG, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS)},
    7: {"name": "Grenade Launcher", "clip": 0, "stats": ("damage", "fire"),
        "bonuses": (_CRITICAL, _SAVER, _VAMPIRE, _BOSS)},
    11: {"name": "Magnum", "clip": 6, "stats": _ALL, "bonuses": (_SPREAD, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS)},
    13: {"name": "Assault Shotgun", "clip": 10, "stats": _ALL,
         "bonuses": (_SLUG, _CRITICAL, _SAVER, _VAMPIRE, _LAST, _BOSS)},
    15: {"name": "Barry's Magnum", "clip": 6, "stats": ("clip", "fire"), "bonuses": (_PIERCE, _SPREAD, _SAVER, _VAMPIRE)},
}


def roll_guns(random) -> dict:
    """random_gun_stats: {item number: {"damage": %, "clip": rounds, "fire": %, "reload": %, "bonus": name}}."""
    out = {}
    for item, gun in GUN_STATS.items():
        out[item] = {stat: random.choice(GUN_PERCENT) for stat in gun["stats"]}
        if "clip" in out[item]:
            out[item]["clip"] = max(1, round(gun["clip"] * out[item]["clip"] / 100))
        if random.randrange(100) < GUN_BONUS_CHANCE:
            out[item]["bonus"] = random.choice(gun["bonuses"])
    return out


def book_swaps(order) -> int:
    """The fewest swaps that put Room 003's books right."""
    left, rounds = set(range(7)), 0
    while left:
        n, rounds = min(left), rounds + 1
        while n in left:
            left.remove(n)
            n = order[n]
    return 7 - rounds


def hint_names(codes, dogs, puzzles=()) -> dict:
    """The files that are hints in this seed -> their names. codes / dogs / puzzles: the slot data's ({} = off)."""
    out = {**(CODE_HINTS if codes else {}), **(DOG_HINTS if dogs else {})}
    for name in puzzles or ():
        out.update(PUZZLE_HINTS.get(name, {}))
    return out


def with_dogs(doors):
    """The doors of a seed with random dog statues: the gate needs the diary."""
    return [(a, b, tuple(req) + (DOG_FILE,) if {a, b} == set(DOG_LINK) else req, one) for a, b, req, one in doors]


def with_codes(doors):
    """The doors of a seed with random laboratory codes: (room, room, requirements, one way)."""
    out = []
    for a, b, req, one_way in doors:
        if {a, b} in COMPUTER_LINKS:
            # the login (the Mail) opens X-Ray Room A, the doors' password (the Memo) the Visual Data Room (his log 2026-12-25
            # 16:52: into X-Ray Room A without the Memo)
            req = tuple(r for r in req if r not in CODE_REPLACES) + CODE_FILES[:1 if "X-Ray Room A" in (a, b) else 2]
        out.append((a, b, req, one_way))
    return out


# BOSS SOULS (option): the boss isn't there until its soul is received (client/souls.py). Yawn's is for the Library
# fight, the one Boss Rush counts - never the Attic, whose scene waits for him with Jill held still.
BOSS_SOULS = {"Yawn's Soul": "Yawn Defeated", "Black Tiger's Soul": "Black Tiger Defeated",
              "Crypt Crimson Head's Soul": "Crypt Crimson Head Defeated", "Plant 42's Soul": "Plant 42 Defeated",
              "Neptune's Soul": "Neptune Defeated", "Lisa Trevor's Soul": "Lisa Trevor Defeated",
              "Tyrant's Soul": "Tyrant Defeated"}
# With door_randomisation only these two: the other five hold a way on, and the shuffled doors are laid out without them.
SOULS_WITH_SHUFFLED_DOORS = ("Yawn's Soul", "Black Tiger's Soul")


# STRENGTH UPGRADE and CLIMBING GEAR (options, TessarionAM 2026-12-22 19:16). In the requirement lists they
# stand under their own name; like the license, a seed that uses one holds the marker "*<name>", and
# without the marker the requirement counts as met. What needs them: ABILITY_DOORS / ABILITY_CHECKS below.
STRENGTH, CLIMB = "Strength Upgrade", "Climbing Gear"
ABILITIES = (STRENGTH, CLIMB)
# Nothing in the logic needs these (TessarionAM 2026-12-24 23:55): a second Strength Upgrade, the same item, and herbs.
SECOND_STRENGTH, FIRST_AID = "Second Strength Upgrade", "First Aid Training"
EXTRAS = (SECOND_STRENGTH, FIRST_AID)


def ability_marker(name: str) -> str:
    return "*" + name


def in_use(name: str, have) -> bool:
    """False for an ability or a boss soul this seed doesn't use."""
    return (name not in ABILITIES and name not in BOSS_SOULS) or have[ability_marker(name)] > 0


def has_item(name: str, have) -> bool:
    if name in ANSWER_IN:
        return not have[ability_marker(name)] or have[ANSWER_IN[name]] > 0
    if not in_use(name, have):
        return True
    if name == GUN:
        # (the Samurai Edge counts in a seed whose arsenal has it: it has the marker then)
        armed = any(have[g] > 0 for g in GUNS) or (have[SAMURAI] > 0 and have[ability_marker(SAMURAI)] > 0)
        return armed and (not have[LICENSE_ON] or have[GUN_LICENSE] > 0)
    return have[name] > 0 or (name == INSIGNIA_KEY and all(have[n] > 0 for n in INSIGNIA_OLD))


def requirement_met(requires, have) -> bool:
    """requires: item names (GUN = any gun); have: a Counter of item names."""
    return all(has_item(r, have) for r in requires)


DOORS = [
    # --- Mansion 1F ---
    ("Main Hall", "Dining Room", (), False),
    ("Main Hall", "Art Room", (), False),
    ("Main Hall", "Graveyard", (), False),            # CONFIRMED by TessarionAM: no key needed
    ("Main Hall", "Dining Room 2F", (), False),           # via the main staircase
    ("Main Hall", "'C' Corridor", SWORD, False),
    ("Main Hall", "Outside Patio", ARMOR, False),
    ("Outside Balcony", "Main Hall", (), True),            # unlocks from balcony side
    ("Dining Room", "Tea Room", (), False),
    ("Dining Room 2F", "West Wing Inner Stairway", SWORD, False),
    ("Tea Room", "Bar", ARMOR, False),
    ("Tea Room", "West Wing Outer Stairway", (), False),
    ("Tea Room", "Kitchen", SWORD, False),
    ("Northern Corridor", "Tea Room", (), True),           # unlocks from corridor side
    ("Art Room", "'L' Corridor", SWORD, False),
    ("'L' Corridor", "Winding Corridor", (), False),
    ("Winding Corridor", "Bathroom", (), False),
    ("Winding Corridor", "Marble Room", (), False),
    ("Winding Corridor", "Dark Corridor", (), False),
    ("Winding Corridor", "Outside Boiler", LOCKPICK, False),
    ("Marble Room", "Living Room", (), False),
    ("Dark Corridor", "East Wing Stairway", (), False),
    ("Dark Corridor", "Roofed Passage", (), False),
    ("Dark Corridor", "Large Gallery", ARMOR, False),
    # Door scanner: Large Gallery side = Lock Pick, Graveyard side = lock 22 ("locked from the other
    # side"). The Graveyard is also open from the Main Hall, so this must be one-way.
    ("Large Gallery", "Graveyard", LOCKPICK, True),
    ("Graveyard", "Crypt", ("Golden Arrow", GUN), False),      # CONFIRMED by TessarionAM: Arrowhead opens the crypt
    ("East Wing Stairway", "East Wing Storeroom", (), False),
    ("East Wing Stairway", "Deer Room", ARMOR, False),
    ("East Wing Stairway", "Resting Room", (), False),
    # Door scanner: the 'C' Corridor side is lock 22 ("locked from the other side"), the stairway
    # side is lock 21 (opens from this side). Was the wrong way round before 2026-11-11.
    ("East Wing Stairway", "'C' Corridor", (), True),
    ("Small Library", "East Wing Stairway", (), True),     # impassable from stairway side
    ("West Wing Outer Stairway", "Mirror Corridor", (), False),
    ("West Wing Inner Stairway", "Mansion Drug Room", (), False),
    ("West Wing Inner Stairway", "Small Storeroom", LOCKPICK, False),
    ("West Wing Inner Stairway", "Northern Corridor", ARMOR, False),
    ("West Wing Inner Stairway", "Outside Balcony", LOCKPICK, False),
    ("West Wing Inner Stairway", "Mirror Corridor", (), True),   # unlocks from inner side
    ("Northern Corridor", "Greenhouse", (), False),
    ("Northern Corridor", "Researcher's Bedroom", (), False),
    ("Northern Corridor", "Tiger Statue Room", (), False),
    # --- Mansion 2F / 3F ---
    ("Mirror Corridor", "Dining Room 2F", (), True),       # unlocks from mirror side
    ("Mirror Corridor", "'Death' Passage", (), False),
    ("'C' Corridor", "Small Library", (), False),
    ("'C' Corridor", "Armor Room", ARMOR, False),
    ("'C' Corridor", "Pillar Room", ARMOR, False),
    ("Pillar Room", "Attic Entry", (), False),
    ("Attic Entry", "Attic", SHIELD, False),
    ("Attic Entry", "Small Dining Room", (), False),
    ("Deer Room", "Bedroom", (), False),
    ("Deer Room", "Fish Tank Room", LOCKPICK, False),
    # --- Mansion B1 ---
    # Kitchen -> Concrete Passage 2 is "locked from the other side" (door scanner: lock 22 on the
    # Kitchen side; TessarionAM, seed test 3). B1 is entered from the Resting Room (Helmet Key, below).
    ("Concrete Passage 2", "Kitchen", (), True),
    ("Concrete Passage 2", "Concrete Passage 1", (), False),
    # The Secret Passage (Sliding Trap Room) drops down a hole into B1 and Jill can't climb back up
    # (TessarionAM, 2026-11-13: logic sent him to the Resting Room's herb "through" the Secret Passage
    # from B1). So it's one-way down: the Secret Passage, its Dagger and the Resting Room are only
    # reached through the Resting Room's own doors.
    ("Secret Passage", "Concrete Passage 1", (), True),
    # --- Goal ---
    # The gate only takes the Stone & Metal Object from the Roofed Passage side (TessarionAM,
    # 2026-11-14). Test 07 (17:35): from the Garden Shed the door to the Roofed Passage opens
    # without it; the way from the Roofed Passage into the Garden Shed needs the gate open. Since
    # 0.9.25 the client keeps it open once the object has been received (or taken back off the
    # gate for the Altar), so the rule is simply "have the object".
    ("Roofed Passage", "Garden Shed", ("Stone & Metal Object",), True),
    ("Garden Shed", "Roofed Passage", (), True),
]

PICKUPS = [
    # Main Hall
    ("Main Hall", "Main Hall - Lock Pick (Barry)", "Lock Pick", ()),
    ("Main Hall", "Main Hall - Acid Shells (Barry)", "Acid Shells", ()),
    # Dining Room
    ("Dining Room", "Dining Room - Ink Ribbons", "Ink Ribbon", ()),
    ("Dining Room", "Dining Room - Wooden Emblem", "Wooden Emblem", ()),
    # the statue is pushed off the 2F balcony, then the gemstone is picked up downstairs: both rooms
    # (TessarionAM 2026-12-20: in logic with only the Dining Room, but the 2F door was locked)
    ("Dining Room", "Dining Room - Blue Gemstone", "Blue Gemstone", (STATUE_PUSHED,)),
    ("Dining Room", "Dining Room - Shield Key", "Shield Key", ("Gold Emblem", CLOCK)),
    # Dining Room 2F
    ("Dining Room 2F", "Dining Room 2F - Dagger", "Dagger", ()),
    # Bar (piano puzzle: both music pieces; an emblem must be swapped in or you're trapped -
    # CONFIRMED by TessarionAM. The Wooden Emblem is the emblem you swap in.)
    ("Bar", "Bar - Missing Music", "Missing Music", ()),
    ("Bar", "Bar - Gold Emblem", "Gold Emblem", ("Missing Music", "Music, mid-pages", "Wooden Emblem")),
    # Art Room
    ("Art Room", "Art Room - Dagger", "Dagger", ()),
    # 'L' Corridor
    ("'L' Corridor", "'L' Corridor - Dagger", "Dagger", ()),
    ("'L' Corridor", "'L' Corridor - Handgun Magazine", "Handgun Magazine", ()),
    # Bathroom - nothing collectable for Jill (Normal) besides a Dagger
    ("Bathroom", "Bathroom - Dagger", "Dagger", ()),
    # Living Room
    ("Living Room", "Living Room - Dagger", "Dagger", ()),
    ("Living Room", "Living Room - Ink Ribbons", "Ink Ribbon", ()),
    ("Living Room", "Living Room - Shotgun", "Shotgun", ()),
    # Outside Boiler
    ("Outside Boiler", "Outside Boiler - Herbicide", "Herbicide", ()),
    ("Outside Boiler", "Outside Boiler - Green Herb 1", "Green Herb", ()),
    ("Outside Boiler", "Outside Boiler - Green Herb 2", "Green Herb", ()),
    ("Outside Boiler", "Outside Boiler - Red Herb", "Red Herb", ()),
    # Large Gallery
    ("Large Gallery", "Large Gallery - Mask without a mouth", "Mask without a mouth", ()),
    # Graveyard / Crypt
    ("Graveyard", "Graveyard - Shotgun Shells", "Shotgun Shells", ()),
    ("Crypt", "Crypt - Book of Curses", "Book of Curses", ()),
    ("Crypt", "Crypt - Shotgun Shells", "Shotgun Shells", MASKS),
    ("Crypt", "Crypt - Stone & Metal Object", "Stone & Metal Object", MASKS),
    # East Wing Storeroom
    # (East Wing Storeroom - Handgun Magazine deleted 2026-11-12: Easy/Hard only, not Jill Normal)
    ("East Wing Storeroom", "East Wing Storeroom - Fuel Canteen", "Fuel Canteen", ()),
    # Barry leaves these after the Armor Key SPOT in the 'Death' Passage has been used (TessarionAM,
    # seed test 3) - not when you hold an Armor Key from the multiworld.
    ("East Wing Storeroom", "East Wing Storeroom - First Aid Spray (Barry)", "First Aid Spray", (ARMOR_SPOT,)),
    ("East Wing Storeroom", "East Wing Storeroom - Incendiary Shells (Barry)", "Incendiary Shells", (ARMOR_SPOT,)),
    # West Wing Outer Stairway
    ("West Wing Outer Stairway", "West Wing Outer Stairway - Handgun Magazine", "Handgun Magazine", ()),
    ("West Wing Outer Stairway", "West Wing Outer Stairway - Green Herb 1", "Green Herb", ()),
    ("West Wing Outer Stairway", "West Wing Outer Stairway - Green Herb 2", "Green Herb", ()),
    # Mansion Drug Room / Small Storeroom
    ("Mansion Drug Room", "Mansion Drug Room - Serum", "Serum", ()),
    ("Small Storeroom", "Small Storeroom - Battery Pack", "Battery Pack", ()),
    ("Small Storeroom", "Small Storeroom - Broken Shotgun", "Broken Shotgun", ()),
    ("Small Storeroom", "Small Storeroom - Ink Ribbons", "Ink Ribbon", ()),
    # Northern Corridor and its rooms
    ("Northern Corridor", "Northern Corridor - Battery Pack", "Battery Pack", ()),
    # (Northern Corridor - Dagger deleted 2026-11-12: not in Jill (Normal); only the Battery Pack is)
    ("Researcher's Bedroom", "Researcher's Bedroom - Handgun Magazine", "Handgun Magazine", ()),
    ("Researcher's Bedroom", "Researcher's Bedroom - Battery Pack", "Battery Pack", ()),
    ("Tiger Statue Room", "Tiger Statue Room - Shotgun Shells", "Shotgun Shells", ("Blue Gemstone",)),
    # the herbs can be killed with the Herbicide (handle on "Green"), so they're MISSABLE (TessarionAM,
    # 2026-11-12): each check always gives junk. 2026-11-15 (TessarionAM): they can't be reached
    # until the Herbicide has killed the plant, so the tracker only shows them with it.
    *[("Greenhouse", f"Greenhouse - Green Herb {i}", "Green Herb", ("Herbicide",)) for i in range(1, 6)],
    ("Greenhouse", "Greenhouse - Mask without eyes", "Mask without eyes", ("Herbicide",)),
    # Mirror Corridor / 'Death' Passage
    ("Mirror Corridor", "Mirror Corridor - Golden Arrow", "Golden Arrow", ()),
    ("Mirror Corridor", "Mirror Corridor - Green Herb", "Green Herb", ()),
    ("Mirror Corridor", "Mirror Corridor - Handgun Magazine", "Handgun Magazine", ()),
    ("'Death' Passage", "'Death' Passage - Armor Key", "Armor Key", ("Collar",)),   # Imitation of a key from the Collar
    # Outside Balcony (Dog Whistle summons the Cerberus with the Collar - CONFIRMED by TessarionAM)
    # (The 3 Outside Balcony Green Herbs on Evil Resource's list are NOT pickups in this
    # version: using them changed neither the inventory nor any pickup flag - tested 2026-11-10.)
    # 2026-11-15 (TessarionAM): once Jill has a Collar the whistle can't be used any more, so this
    # check is missable (MISSABLE: junk) and leaves the tracker when a Collar is received (GONE_WHEN).
    ("Outside Balcony", "Outside Balcony - Collar (Cerberus)", "Collar", ("Dog Whistle",)),
    # Outside Patio
    ("Outside Patio", "Outside Patio - Dagger", "Dagger", ()),
    ("Outside Patio", "Outside Patio - Grenade Launcher", "Grenade Launcher", ()),
    ("Outside Patio", "Outside Patio - Green Herb 1", "Green Herb", ()),
    ("Outside Patio", "Outside Patio - Green Herb 2", "Green Herb", ()),
    # 'C' Corridor / Small Library / Armor Room / Pillar Room / Attic
    ("'C' Corridor", "'C' Corridor - Wooden Mount", "Wooden Mount", ()),
    ("Small Library", "Small Library - Dog Whistle", "Dog Whistle", ()),
    ("Small Library", "Small Library - Handgun Magazine", "Handgun Magazine", ()),
    ("Small Library", "Small Library - Lighter", "Lighter", ()),
    ("Armor Room", "Armor Room - Mask without eyes, nose, or mouth", "Mask without eyes, nose, or mouth", (KNIGHTS,)),
    ("Pillar Room", "Pillar Room - Green Herb 1", "Green Herb", ()),
    ("Pillar Room", "Pillar Room - Green Herb 2", "Green Herb", ()),
    ("Attic", "Attic - Mask without a nose", "Mask without a nose", ()),
    # Small Dining Room (candles need the Lighter)
    ("Small Dining Room", "Small Dining Room - Handgun Magazine (Table)", "Handgun Magazine", ()),
    ("Small Dining Room", "Small Dining Room - Handgun Magazine (Cabinet)", "Handgun Magazine", ("Lighter",)),
    ("Small Dining Room", "Small Dining Room - Music, mid-pages", "Music, mid-pages", ("Lighter",)),
    # East wing 2F
    ("Resting Room", "Resting Room - Green Herb", "Green Herb", ()),
    ("Deer Room", "Deer Room - Red Herb", "Red Herb", ()),
    ("Bedroom", "Bedroom - First Aid Box", "First Aid Box", ()),
    ("Bedroom", "Bedroom - Ink Ribbons", "Ink Ribbon", ()),
    ("Bedroom", "Bedroom - Green Herb", "Green Herb", ()),
    # Fish Tank Room (Wind Crest puzzle needs all three pieces - CONFIRMED by TessarionAM)
    ("Fish Tank Room", "Fish Tank Room - Fishhook", "Fishhook", ()),
    ("Fish Tank Room", "Fish Tank Room - Bee Specimen", "Bee Specimen", ()),
    ("Fish Tank Room", "Fish Tank Room - Lure without a hook", "Lure without a hook", ()),
    ("Fish Tank Room", "Fish Tank Room - Wind Crest", "Wind Crest",
     ("Fishhook", "Bee Specimen", "Lure without a hook")),
    # Mansion B1
    ("Kitchen", "Kitchen - Dagger", "Dagger", ()),
    # (No Handgun Magazine in the Kitchen, even on a new game - TessarionAM, 2026-11-10.)
    ("Concrete Passage 2", "Concrete Passage 2 - Red Herb", "Red Herb", ()),
    ("Concrete Passage 2", "Concrete Passage 2 - Blue Herb", "Blue Herb", ()),
    ("Concrete Passage 2", "Concrete Passage 2 - Dagger", "Dagger", ()),
    ("Concrete Passage 2", "Concrete Passage 2 - Handgun Magazine", "Handgun Magazine", ()),
    ("Concrete Passage 1", "Concrete Passage 1 - Shotgun Shells", "Shotgun Shells", ()),
    ("Secret Passage", "Secret Passage - Last Book Vol. 1", "Last Book, vol. 1", ()),
]

# Where each room's facts came from (for credit and re-checking).
ER = "https://www.evilresource.com/resident-evil-remake/maps/mansion/"
SOURCE_PAGES = {
    "1F": ER + "mansion-1f/", "2F": ER + "mansion-2f/", "3F": ER + "mansion-3f/", "B1": ER + "mansion-b1/",
}


# ===========================================================================
# THE REST OF THE GAME (added 2026-11-10): Mansion rooms behind the Helmet Key,
# Courtyard, Caves (Courtyard B1/B2), Residence + Aqua Ring, Altar, Laboratory.
#
# SOURCES
# * Pickups: TessarionAM's full play-through recorded with hd_event_recorder (2026-11-10),
#   every pickup paired with its flag bit (tools/full_game_data.py). So every pickup
#   below was SEEN in this version, Jill, Normal, and is detectable by the client.
# * Room connections: BhdTool's rooms.json (eleval, GPL-3.0) door list.
# * Locks: game knowledge + the order TessarionAM needed things in his run + a Jill
#   walkthrough (dtgre.com, read 2026-11-10, restated in our own words).
#   Where unsure we OVER-constrain (see the top of this file): a lock may list more
#   than the game strictly needs. That can only make seeds less random, never
#   impossible. Each such guess is marked GUESS so it can be relaxed after testing.
# * Not checks: the armed Fuel Capsule (refilled, not picked up) and taking the
#   Stone & Metal Object back off the Roofed Passage gate - both flip a bit but
#   give nothing new.
# ===========================================================================

HELMET = ("Helmet Key",)
CRESTS = ("Moon Crest", "Star Crest", "Sun Crest")
MEDALS = ("Last Book, vol. 1", "Last Book, vol. 2")       # the books hold the Eagle / Wolf medals
MO_DISKS = ("MO Disk 1", "MO Disk 2", "MO Disk 3")
# everything the vanilla route needs to reach Lisa's Room / the Main Laboratory (for GUESS locks
# that may depend on story progress rather than an item)
# The Broken Flamethrower is always found below Barry's cave lift (FLAMETHROWER_LOCATIONS), so the
# logic uses an event there instead of the item: generation and our own checks then agree on it.
FLAMETHROWER_FOUND = "Broken Flamethrower Found"
REACH_LISA = ("Square Crank", "Battery") + CRESTS + ("Shaft", "Cylinder", "Hexagonal Crank", FLAMETHROWER_FOUND)
REACH_MAIN_LAB = ("Power Key", "Fuel Capsule") + MO_DISKS

ROOMS += [r for r in ["Tiger Statue Room", "Large Art & Mirror Rooms", "Courtyard Study", "Garden Shed", "Secret Passage", "Elevator Corridor", "Trophy Room", "Library", "Materials Room", "Main Garden", "Heliport", "Zigzag Path", "Underground Statue Room", "Mining Area", "Generator Room", "Enrico Room", "Boulder Passage 1", "Spider Room", "Straight Passage", "Boulder Passage 2", "Small Headstone Area", "Cabin", "Jessica's Tomb", "Garbage Compactor Room", "Winding Underground Passage", "Underground Storage Room", "Lisa's Room", "Residence Entry Corridor", "Room 001", "Room 001 Bathroom", "Residence Storeroom", "Rec Room", "Room 002 Bathroom", "Gallery", "Plant 42 Room", "Aqua Ring Entry", "Aqua Ring Storage", "Control Room", "Aqua Ring Water Tank", "Passage to Heliport", "Lab Item Box Room", "Lab Stairway", "Visual Data Room", "'O' Room", "Operating Room", "Morgue", "Pass Code Corridor", "X-Ray Room B", "X-Ray Room A", "Lounge Room", "Power Maze A", "Power Maze B", "Main Laboratory", "Main Laboratory Entrance"] if r not in ROOMS] + [
    "Altar Stairway Passage", "Fountain", "Residence Central Corridor", "Room 002",
    "Lab Entrance", "Cell Entrance", "Lab Elevator Entry", "Heliport Elevator",
    "Power Control Room", "Cell", "Elevator to Main Laboratory", "Forked Passage",
] + ["Hidden Wardrobe"]

DOORS += [
    # Art Room -> Hidden Wardrobe: the Closet Key's door (2026-12-20, see CLOSET_KEY)
    ("Art Room", "Hidden Wardrobe", ("Closet Key",), False),
    # --- Mansion, Helmet Key doors (GUESS: every new Mansion room needs the Helmet Key) ---
    ("Main Hall", "Large Art & Mirror Rooms", HELMET, False),
    ("West Wing Inner Stairway", "Trophy Room", HELMET, False),
    # Door scanner (2026-11-11): Mirror Corridor -> Elevator Corridor is lock 22 = "locked from the
    # other side"; the Elevator Corridor is reached through the Library. It opens from that side.
    ("Elevator Corridor", "Mirror Corridor", (), True),
    # Resting Room -> Sliding Trap Room (our "Secret Passage", 0x20C) = lock 6 = Helmet Key.
    ("Resting Room", "Secret Passage", HELMET, False),
    # Kitchen Elevator (0x200) links the Kitchen and the Elevator Corridor. It has no power until
    # it's switched on in Concrete Passage 2 (TessarionAM, 2026-11-11).
    ("Elevator Corridor", "Kitchen", (ELEVATOR_POWER,), False),
    ("'Death' Passage", "Library", HELMET, False),
    # (no Elevator Corridor <-> Library door: Evil Resource links the Library only to the 'Death'
    # Passage, behind the Helmet Key - removed in the audit, 2026-11-12)
    ("Elevator Corridor", "Materials Room", (), False),
    # the door takes the Broach, which is inside the Jewelry Box - and the box only opens with the
    # Red Jewel (TessarionAM, seed test 5: had the box, not the gem, logic said Courtyard Study was open)
    # TessarionAM (2026-11-13): the door only needs the insignia (the Broach) - no Helmet Key
    # 2026-12-22 (TessarionAM: "the royal insignia key added to the item pool as well as its door
    # shuffled into the door lock randomiser"): the key itself is the item now (see POOL_SWAP).
    ("Dark Corridor", "Courtyard Study", (INSIGNIA_KEY,), False),
    # (Secret Passage = BhdTool 0x20C "Sliding Trap Room"; one-way drop down to Concrete Passage 1.)
    # --- Courtyard ---
    ("Garden Shed", "Main Garden", (), False),
    ("Garden Shed", "Muddy Path", (), False),
    ("Main Garden", "Water Pool", (), False),
    # Courtyard water (TessarionAM, 2026-11-14 + mapping run 2026-11-10): the Square Crank only works in
    # the Water Pool (top side): draining it opens the walk across the pool to the lift down to the
    # Falls Area (game door 301-302). The Battery goes into the lift at the Falls Area end (inventory,
    # 17:22:29 in 0x302); that lift (300-302) then joins the Falls Area and the Main Garden. So the way
    # back up from the Falls Area needs the pool drained from the top OR the Battery - never the crank
    # in hand.
    ("Water Pool", "Falls Area", (POOL_DRAINED,), False),
    ("Main Garden", "Falls Area", (BATTERY_LIFT,), False),
    ("Falls Area", "Zigzag Path", (), False),
    ("Muddy Path", "Small Headstone Area", (), False),
    ("Small Headstone Area", "Forest Pathway", (), False),
    ("Forest Pathway", "Cabin", (), False),
    # --- Residence + Aqua Ring ---
    ("Zigzag Path", "Residence Entry Corridor", (), False),
    ("Residence Entry Corridor", "Residence Storeroom", (), False),
    ("Residence Entry Corridor", "Rec Room", (), False),
    ("Residence Entry Corridor", "Residence Central Corridor", (), False),
    ("Residence Entry Corridor", "Room 001", ("001 Key",), False),
    ("Room 001", "Room 001 Bathroom", (), False),
    ("Residence Central Corridor", "Room 002", (), False),
    ("Room 002", "Room 002 Bathroom", (), False),
    ("Room 002", "Aqua Ring Entry", (), False),
    # Aqua Ring re-modelled 2026-11-12 from Evil Resource + the door scanner (the old version put
    # the Control Room Key on three wrong doors and had no Walkway / Guard Room). The only key door
    # is Walkway -> Control Room (game: key type 13 = Control Room Key, flag 42).
    ("Aqua Ring Entry", "Aqua Ring Walkway", (), False),
    ("Aqua Ring Walkway", "Guard Room", (), False),                         # Plant 42's roots
    ("Aqua Ring Walkway", "Control Room", ("Control Room Key",), False),
    ("Control Room", "Aqua Ring Storage", (), False),                       # the Control Room spans B1/B2
    ("Aqua Ring Storage", "Aqua Ring Water Tank", (), False),               # drained from the Control Room
    # the Aqua Ring Exit door "needs to be unlocked from the other side" (game: one-sided 22/21, flag 44)
    ("Aqua Ring Storage", "Aqua Ring Entry", (), True),
    ("Residence Central Corridor", "Gallery", ("Gallery Key",), False),
    ("Gallery", "Room 003", ("003 Key",), False),
    # TessarionAM 2026-12-20: Plant 42's room is through Room 003 (its bookcase needs the Red Book);
    # the 003 Key is only Room 003's door, which the door lock randomiser may change. Killed in his
    # 2026-12-19 seed with no Insecticide Spray and no Control Room Key.
    ("Room 003", "Plant 42 Room", ("Red Book", GUN), False),
    # --- Caves (Courtyard B1/B2) ---
    # TessarionAM (2026-11-12): the caves need the Battery (the S&M Object, Square Crank and Sword Key
    # are already on the way here). The three crests were a wrong guess.
    # The ladder down is behind the waterfall, which only stops when the pool is full again: refilled
    # with the crank at the top, then back down by the Battery lift (mapping run 17:28:25 -> 17:29:12).
    ("Falls Area", "Mining Area", ("Square Crank", BATTERY_LIFT), False),   # confirmed in play (TessarionAM, 2026-11-15)
    ("Mining Area", "Forked Passage", (), False),
    ("Forked Passage", "Generator Room", (), False),
    ("Generator Room", "Enrico Room", (), False),
    # the Mining Area corridor must be turned with the Hexagonal Crank first (TessarionAM, seed test 5:
    # Boulder Passages, Spider Room, Straight Passage and Underground Statue Room were in logic
    # without it; Evil Resource: the Mining Area Green Herb also needs the corridor turned)
    ("Mining Area", "Boulder Passage 1", ("Hexagonal Crank",), False),
    ("Boulder Passage 1", "Spider Room", (GUN,), False),      # the Black Tiger
    ("Spider Room", "Straight Passage", (), False),
    ("Straight Passage", "Boulder Passage 2", (), False),
    ("Boulder Passage 2", "Underground Statue Room", (), False),
    # Barry's cave lift only goes down: the game won't let Jill ride it back up (TessarionAM,
    # 2026-11-15), and the only way out is Lisa's door, which the Broken Flamethrower opens. So the
    # Broken Flamethrower is always placed down here, before that door (FLAMETHROWER_LOCATIONS,
    # World.create_items), and handed straight to Jill (DIRECT_ITEMS) - there's no item box below.
    # With it guaranteed here, Lisa's door needs nothing more in the logic.
    # TessarionAM 2026-12-20: the lift needs the Shaft and the Cylinder only (his seed: down at 21:03,
    # the Hexagonal Crank only arrived at 21:29)
    ("Generator Room", "Garbage Compactor Room", ("Shaft", "Cylinder"), True),
    ("Garbage Compactor Room", "Winding Underground Passage", (), False),
    ("Winding Underground Passage", "Underground Storage Room", (), False),
    ("Winding Underground Passage", "Lisa's Room", (), False),
    ("Lisa's Room", "Cabin", (), True),
    # --- Altar ---
    # Two Stone & Metal Objects (the 2nd = Stone Ring + Metal Object). GUESS: the passage may
    # only open after the caves story, so we also require everything that reaches Lisa's Room.
    # TessarionAM 2026-12-20: only the two Stone & Metal Objects are needed to go down (the crests,
    # crank and the rest of the caves were a guess; his seed went down with just the Wind Crest)
    ("Main Hall", "Altar Stairway Passage",
     ("Stone & Metal Object", "Jewelry Box (Stone Ring)", "Metal Object"), False),
    ("Altar Stairway Passage", "Jessica's Tomb", (), False),
    ("Jessica's Tomb", "Fountain", (), False),
    # --- Laboratory ---
    ("Fountain", "Lab Entrance", MEDALS, False),
    ("Lab Entrance", "Lab Item Box Room", (), False),
    ("Lab Item Box Room", "Lab Stairway", (), False),
    # The door has a password, which the X-rays (with the Slide Filter) tell you. It never changes, so
    # players who know it skip that (TessarionAM's 2026-12-19 seed: in with no X-Ray 1), but the logic
    # keeps it for players who don't (TessarionAM, 2026-12-20 11:06).
    ("Lab Stairway", "Visual Data Room", (LAB_COMPUTER, "Slide Filter", "X-Ray 1", "X-Ray 2"), False),
    ("Lab Stairway", "'O' Room", (), False),
    ("'O' Room", "Operating Room", (), False),
    ("'O' Room", "Morgue", ("Power Key",), False),     # Evil Resource: needs the Key for the Power Area
    ("'O' Room", "Pass Code Corridor", (), False),
    ("Pass Code Corridor", "X-Ray Room A", (LAB_COMPUTER,), False),
    ("Pass Code Corridor", "X-Ray Room B", (), False),
    ("Pass Code Corridor", "Cell Entrance", (), False),
    ("'O' Room", "Lab Elevator Entry", ("Power Key",), False),                     # confirmed in play (TessarionAM, 2026-11-15)
    ("Lab Elevator Entry", "Lounge Room", (), False),
    ("Lab Elevator Entry", "Power Maze A", (), False),
    ("Power Maze A", "Power Maze B", (), False),
    ("Power Maze B", "Power Control Room", (), False),
    ("Lab Elevator Entry", "Elevator to Main Laboratory", REACH_MAIN_LAB, False),  # confirmed in play (TessarionAM, 2026-11-15)
    # 2026-12-16 audit: beating the Tyrant starts the timed self-destruct escape, and the Heliport
    # elevator needs the Fuse Unit. Logic asks for the Fuse Unit before the Tyrant so the escape can
    # always be finished (no autosave runs during the escape either - game_bridge._escape_running).
    ("Elevator to Main Laboratory", "Main Laboratory Entrance", ("Fuse Unit",), False),
    ("Main Laboratory Entrance", "Main Laboratory", (GUN,), False),       # the Tyrant
    # The Cell door is electronic (types 10 Master Key + 19, flag 47); type 19 also checks event flag
    # 0xDA - the same lock as the Passage to Heliport, released in the self-destruct escape (the full
    # run freed Chris at 18:45, after the Tyrant at 18:42). It used to need only the Master Key, so
    # the tracker showed the Cell early (TessarionAM, 2026-12-15 11:32).
    ("Cell Entrance", "Cell", ("Master Key",) + REACH_MAIN_LAB, False),
    # TessarionAM 2026-12-20: the MO Disks have nothing to do with it. The Master Key opens it (the
    # client turns its type-19 lock off when Jill carries the key, v0.9.36); Power Key + Fuel Capsule kept.
    ("Lab Entrance", "Passage to Heliport", ("Master Key", "Power Key", "Fuel Capsule"), False),
    # 2026-12-16 audit: the Heliport elevator runs on the Fuse Unit (FINAL_REQUIRES already said so,
    # but the Heliport itself was reachable without it, so the Fuse Unit could be placed on the
    # Heliport check - 2 unbeatable seeds in 150).
    ("Passage to Heliport", "Heliport Elevator", ("Fuse Unit",), False),
    ("Heliport Elevator", "Heliport", (), False),
]

# every room a door leads to is a room (some new rooms have no pickups)
for _a, _b, _req, _one in DOORS:
    for _r in (_a, _b):
        if _r not in ROOMS:
            ROOMS.append(_r)

PICKUPS += [
    ("Tiger Statue Room", "Tiger Statue Room - MO Disk 1", "MO Disk 1", ("Yellow Jewel",)),
    ("Large Art & Mirror Rooms", "Large Art & Mirror Rooms - Dagger", "Dagger", ()),
    ("Large Art & Mirror Rooms", "Large Art & Mirror Rooms - Ink Ribbon", "Ink Ribbon", ()),
    ("Large Art & Mirror Rooms", "Large Art & Mirror Rooms - Green Herb", "Green Herb", ()),
    # the box can be taken without the Red Jewel (TessarionAM, seed test 5); the jewel opens it, which
    # the Courtyard Study door asks for
    ("Large Art & Mirror Rooms", "Large Art & Mirror Rooms - Jewelry Box (Broach)", "Jewelry Box (Broach)", ()),
    ("Courtyard Study", "Courtyard Study - Metal Object", "Metal Object", ()),
    ("Courtyard Study", "Courtyard Study - Shotgun Shells", "Shotgun Shells", ()),
    ("Courtyard Study", "Courtyard Study - Battery Pack", "Battery Pack", ()),
    # Shells, Battery Pack 1 and the shelf First Aid Spray are there on the first visit; the
    # other three appear after the Helmet Key is picked up in the Plant 42 Room (TessarionAM, seed test 4)
    ("Garden Shed", "Garden Shed - Shotgun Shells", "Shotgun Shells", ()),
    ("Garden Shed", "Garden Shed - First Aid Spray 1", "First Aid Spray", ()),
    ("Garden Shed", "Garden Shed - Battery Pack 1", "Battery Pack", ()),
    ("Garden Shed", "Garden Shed - Battery Pack 2", "Battery Pack", (HELMET_SPOT,)),
    ("Garden Shed", "Garden Shed - Grenade Shells", "Grenade Shells", (HELMET_SPOT,)),
    ("Garden Shed", "Garden Shed - First Aid Spray 2", "First Aid Spray", (HELMET_SPOT,)),
    ("Secret Passage", "Secret Passage - Dagger", "Dagger", ()),
    ("Elevator Corridor", "Elevator Corridor - Green Herb 1", "Green Herb", ()),
    ("Elevator Corridor", "Elevator Corridor - Red Herb", "Red Herb", ()),
    ("Elevator Corridor", "Elevator Corridor - Green Herb 2", "Green Herb", ()),
    ("Trophy Room", "Trophy Room - Yellow Jewel", "Yellow Jewel", ()),
    ("Trophy Room", "Trophy Room - Red Jewel", "Red Jewel", ()),
    ("Trophy Room", "Trophy Room - Dagger", "Dagger", ()),
    ("Trophy Room", "Trophy Room - Grenade Shells", "Grenade Shells", ()),
    ("Library", "Library - Green Herb 1", "Green Herb", ()),
    ("Library", "Library - Green Herb 2", "Green Herb", ()),
    ("Library", "Library - Last Book, vol. 2", "Last Book, vol. 2", ()),
    ("Materials Room", "Materials Room - Shotgun Shells", "Shotgun Shells", ()),
    ("Materials Room", "Materials Room - Acid Shells", "Acid Shells", ()),
    ("Materials Room", "Materials Room - Battery Pack", "Battery Pack", ()),
    ("Materials Room", "Materials Room - Battery", "Battery", ()),
    ("Main Garden", "Main Garden - Green Herb", "Green Herb", ()),
    ("Main Garden", "Main Garden - Blue Herb", "Blue Herb", ()),   # missed until seed test 5 (TessarionAM)
    ("Heliport", "Heliport - Signal Rockets", "Signal Rockets", ()),
    ("Zigzag Path", "Zigzag Path - Red Herb", "Red Herb", ()),
    ("Underground Statue Room", "Underground Statue Room - Cylinder", "Cylinder", ("Hexagonal Crank",)),
    ("Mining Area", "Mining Area - Green Herb", "Green Herb", ("Hexagonal Crank",)),
    ("Mining Area", "Mining Area - Ink Ribbon", "Ink Ribbon", ()),
    ("Generator Room", "Generator Room - Handgun Magazine 1", "Handgun Magazine", ()),
    ("Generator Room", "Generator Room - Shaft", "Shaft", ()),
    ("Generator Room", "Generator Room - Handgun Magazine 2", "Handgun Magazine", ()),
    ("Enrico Room", "Enrico Room - Hexagonal Crank", "Hexagonal Crank", ()),
    ("Boulder Passage 1", "Boulder Passage 1 - Shotgun Shells", "Shotgun Shells", ()),
    ("Spider Room", "Spider Room - Knife", "Knife", ()),
    ("Straight Passage", "Straight Passage - Blue Herb 1", "Blue Herb", ()),
    ("Straight Passage", "Straight Passage - Blue Herb 2", "Blue Herb", ()),
    ("Boulder Passage 2", "Boulder Passage 2 - First Aid Box", "First Aid Box", ()),
    # Evil Resource (Jill Normal): the Magnum is revealed with the Moon, Star and Sun Crests
    ("Small Headstone Area", "Small Headstone Area - Magnum", "Magnum", ("Wind Crest", "Moon Crest", "Star Crest", "Sun Crest")),
    ("Small Headstone Area", "Small Headstone Area - Star Crest", "Star Crest", ("Wind Crest",)),
    ("Small Headstone Area", "Small Headstone Area - Moon Crest", "Moon Crest", ("Wind Crest",)),
    ("Small Headstone Area", "Small Headstone Area - Sun Crest", "Sun Crest", ("Wind Crest",)),
    ("Cabin", "Cabin - Square Crank", "Square Crank", ()),
    ("Jessica's Tomb", "Jessica's Tomb - Barry's Magnum", "Barry's Magnum", ()),
    # the crate it's in is pushed down from the Underground Storage Room (TessarionAM's 2026-11-15
    # run: Storage Room 17:33, back in the Compactor Room 17:36, check 17:37)
    ("Garbage Compactor Room", "Garbage Compactor Room - Broken Flamethrower", "Broken Flamethrower", ()),
    ("Winding Underground Passage", "Winding Underground Passage - Green Herb", "Green Herb", ()),
    ("Winding Underground Passage", "Winding Underground Passage - Red Herb", "Red Herb", ()),
    ("Underground Storage Room", "Underground Storage Room - Handgun Magazine", "Handgun Magazine", ()),
    ("Underground Storage Room", "Underground Storage Room - Magnum Rounds", "Magnum Rounds", ()),
    ("Underground Storage Room", "Underground Storage Room - Battery Pack", "Battery Pack", ()),
    ("Lisa's Room", "Lisa's Room - Jewelry Box (Stone Ring)", "Jewelry Box (Stone Ring)", ()),
    ("Lisa's Room", "Lisa's Room - Green Herb", "Green Herb", ()),
    ("Lisa's Room", "Lisa's Room - Blue Herb", "Blue Herb", ()),
    ("Residence Entry Corridor", "Residence Entry Corridor - Blue Herb 1", "Blue Herb", ()),
    ("Residence Entry Corridor", "Residence Entry Corridor - Blue Herb 2", "Blue Herb", ()),
    ("Residence Entry Corridor", "Residence Entry Corridor - Blue Herb 3", "Blue Herb", ()),
    ("Room 001", "Room 001 - Handgun Magazine", "Handgun Magazine", ()),
    ("Room 001", "Room 001 - Self-Defence Gun", "Self-Defence Gun", ()),
    ("Room 001 Bathroom", "Room 001 Bathroom - Control Room Key", "Control Room Key", ()),
    ("Residence Storeroom", "Residence Storeroom - Battery Pack", "Battery Pack", ()),
    ("Residence Storeroom", "Residence Storeroom - Ink Ribbon", "Ink Ribbon", ()),
    ("Rec Room", "Rec Room - Green Herb 1", "Green Herb", ()),
    ("Rec Room", "Rec Room - Green Herb 2", "Green Herb", ()),
    ("Rec Room", "Rec Room - First Aid Box", "First Aid Box", ()),
    ("Rec Room", "Rec Room - Shotgun Shells", "Shotgun Shells", ()),
    ("Rec Room", "Rec Room - Red Book", "Red Book", ()),
    ("Room 002 Bathroom", "Room 002 Bathroom - 001 Key", "001 Key", ()),
    ("Gallery", "Gallery - Insecticide Spray", "Insecticide Spray", ()),
    ("Gallery", "Gallery - 003 Key", "003 Key", ("Insecticide Spray",)),   # under the giant beehive
    ("Gallery", "Gallery - Red Herb", "Red Herb", ()),
    ("Gallery", "Gallery - Handgun Magazine", "Handgun Magazine", ()),
    ("Plant 42 Room", "Plant 42 Room - Helmet Key", "Helmet Key", ()),
    ("Aqua Ring Entry", "Aqua Ring Entry - Green Herb", "Green Herb", ()),
    # in the Aqua Ring Exit: the part of the Entry room (0x40D) behind its one-sided door, reached
    # from the Aqua Ring Storage (TessarionAM 2026-12-18: "not in the Aqua Ring Entry but the exit
    # and are out of reach"; was Entry + Control Room Key, which ignored the Walkway door's lock)
    ("Aqua Ring Storage", "Aqua Ring Exit - Magnum Rounds", "Magnum Rounds", ()),
    ("Aqua Ring Storage", "Aqua Ring Storage - Shotgun Shells", "Shotgun Shells", ()),
    ("Control Room", "Control Room - First Aid Box", "First Aid Box", ()),
    ("Aqua Ring Water Tank", "Aqua Ring Water Tank - Gallery Key", "Gallery Key", ()),
    ("Passage to Heliport", "Passage to Heliport - Fuse Unit", "Fuse Unit", ()),
    ("Passage to Heliport", "Passage to Heliport - Shotgun Shells", "Shotgun Shells", ()),
    ("Passage to Heliport", "Passage to Heliport - First Aid Box", "First Aid Box", ()),
    ("Lab Item Box Room", "Lab Item Box Room - Ink Ribbon", "Ink Ribbon", ()),
    ("Lab Stairway", "Lab Stairway - MO Disk 2", "MO Disk 2", ()),
    ("Lab Stairway", "Lab Stairway - Green Herb 1", "Green Herb", ()),
    ("Lab Stairway", "Lab Stairway - Green Herb 2", "Green Herb", ()),
    ("Visual Data Room", "Visual Data Room - First Aid Spray", "First Aid Spray", ()),
    ("Visual Data Room", "Visual Data Room - Power Key", "Power Key", (KEYPAD,)),
    ("Visual Data Room", "Visual Data Room - MO Disk 3", "MO Disk 3", ()),
    ("Visual Data Room", "Visual Data Room - Shotgun Shells", "Shotgun Shells", ()),
    ("'O' Room", "'O' Room - Dagger", "Dagger", ()),
    ("Operating Room", "Operating Room - First Aid Box", "First Aid Box", ()),
    ("Operating Room", "Operating Room - Battery Pack", "Battery Pack", ()),
    ("Operating Room", "Operating Room - Magnum Rounds", "Magnum Rounds", ()),
    ("Morgue", "Morgue - Battery Pack", "Battery Pack", ()),
    ("Morgue", "Morgue - Shotgun Shells", "Shotgun Shells", ()),
    ("Pass Code Corridor", "Pass Code Corridor - First Aid Box", "First Aid Box", ()),
    ("X-Ray Room B", "X-Ray Room B - X-Ray 2", "X-Ray 2", ()),
    ("X-Ray Room B", "X-Ray Room B - X-Ray 1", "X-Ray 1", ()),
    ("X-Ray Room A", "X-Ray Room A - Incendiary Shells", "Incendiary Shells", ()),
    ("X-Ray Room A", "X-Ray Room A - Slide Filter", "Slide Filter", ()),
    ("Lounge Room", "Lounge Room - Grenade Shells", "Grenade Shells", ()),
    ("Lounge Room", "Lounge Room - Ink Ribbon", "Ink Ribbon", ()),
    ("Lounge Room", "Lounge Room - First Aid Spray", "First Aid Spray", ()),
    ("Power Maze A", "Power Maze A - Fuel Capsule", "Fuel Capsule", ()),
    ("Power Maze B", "Power Maze B - Battery Pack", "Battery Pack", ()),
    ("Main Laboratory", "Main Laboratory - Master Key", "Master Key", ()),
    ("Main Laboratory Entrance", "Main Laboratory Entrance - Shotgun Shells", "Shotgun Shells", ()),
    # --- appended after the public release (IDs above never move) ---
    # 2026-11-14: Cell Shotgun Shells, flag +0x2FB bit 4. The client noted "item 18 arrived with new
    # bit +0x2fb bit 4" twice, both times with Jill in the Cell (0x512): 2026-11-13 13:51:37 and
    # 2026-11-14 00:53:05 (TessarionAM's logs).
    ("Cell", "Cell - Shotgun Shells", "Shotgun Shells", ()),
]
# Appended last (location ids are list positions): 2026-12-21.
PICKUPS += [("Attic", "Attic - Assault Shotgun", "Assault Shotgun", ())]

# Rooms with an ITEM BOX (2026-11-10, from where TessarionAM took items out of the box in his run,
# matching the typewriter rooms). Received items go to the item box, so they can only be USED
# after reaching one of these - the logic models that (see BOX_ACCESS in __init__.py).
BOX_ROOMS = ["Mansion Drug Room", "East Wing Storeroom", "Residence Storeroom", "Mining Area",
             "Cabin", "Altar Stairway Passage", "Lab Item Box Room", "Lounge Room"]
# The game's 11 typewriter rooms (client/autosave.SAVE_ROOMS), by logic room name. With
# item_box_anywhere: save_rooms the item box opens in any of them - the Dining Room's typewriter
# is reachable from the Main Hall with nothing (0.9.35: before, the logic only knew the 8 real item
# boxes, all behind the Sword Key, so it thought received keys were out of reach until then).
SAVE_ROOMS_LOGIC = ("Mansion Drug Room", "Dining Room", "East Wing Storeroom", "Mining Area", "Cabin",
                    "Garbage Compactor Room", "Altar Stairway Passage", "Residence Storeroom",
                    "Room 003", "Lab Item Box Room", "Lounge Room")


def box_gate_for(destination_item_box: bool, box_anywhere: int):
    """What logic needs before received items can be used.
    False: nothing (they go to Jill, or the box opens in any room).
    Otherwise the frozenset of rooms where the item box can be opened: the real item boxes, plus
    the typewriter rooms with item_box_anywhere: save_rooms (1). box_anywhere 2 = any room."""
    if not destination_item_box or box_anywhere == 2:
        return False
    rooms = set(BOX_ROOMS)
    if box_anywhere == 1:
        rooms |= set(SAVE_ROOMS_LOGIC)
    return frozenset(rooms)


def box_rooms_of(box_gate) -> "frozenset":
    """The box rooms for a box_gate value (True = the real item boxes, as before 0.9.35)."""
    return box_gate if isinstance(box_gate, frozenset) else frozenset(BOX_ROOMS)

# Goal "complete_game": the helicopter ending. Fire the Signal Rockets at the Heliport
# (the Fuse Unit restores the power on the way) and beat the Tyrant.
# EVENTS: things that happen in the game world, not items you receive.
# (room, event name, requirements). The event is "had" once its room is reachable with them.
EVENTS = [
    ("'Death' Passage", ARMOR_SPOT, ("Collar",)),   # same as the 'Death' Passage - Armor Key pickup
    ("Concrete Passage 2", ELEVATOR_POWER, ()),       # the power switch for the Kitchen Elevator
    ("Plant 42 Room", HELMET_SPOT, ()),               # same as the Plant 42 Room - Helmet Key pickup
    # 2026-11-14 (TessarionAM: these only work from one side; flags from the mapping run 2026-11-10):
    ("Water Pool", POOL_DRAINED, ("Square Crank",)),                # +0x221.4
    ("Falls Area", BATTERY_LIFT, ("Battery",)),                     # +0x22A.6
    # 2026-11-15: the Broken Flamethrower is always placed below the cave lift, before Lisa's door
    ("Garbage Compactor Room", FLAMETHROWER_FOUND, ()),
    ("Dining Room 2F", STATUE_PUSHED, ()),           # the Dining Room's Blue Gemstone statue
    ("Operating Room", LAB_COMPUTER, ()),            # opens X-Ray Room A and the Visual Data Room
]
EVENT_NAMES = frozenset(name for _, name, _ in EVENTS)

# MISSABLE checks (TessarionAM, 2026-11-12): a story choice decides whether you ever get them, so the
# check itself always holds a junk item, and its real item goes into the pool to be found
# elsewhere. Missable items that aren't a check yet (no flag mapped) still go into the pool.
# Since 2026-12-23 (TessarionAM: "are there other items like this that we can make sure always spawn and then return
# their checks to normal?") most of them are ordinary checks: client/always_there.py keeps the Master Key and the Bar's
# Gold Emblem, the client places the Attic's shotgun, and LOST_CHECKS covers the rest. The Heliport's Signal Rockets
# are one too since 2026-12-24 (TessarionAM: "make the signal rockets a normal check"): the lift goes both ways.
MISSABLE = {
    "Main Hall - Acid Shells (Barry)": "Acid Shells",      # only if Barry is there and you have room
}
# (A check since 2026-12-24, TessarionAM: "Barrys shells should be randomised but always have a junk check". His scene is
# seen by game_bridge._barry_tick; once it can't come any more the shells lie in the hall, client/barry_shells.py.)
# Pickups the game takes away for good: when it does, the client sends their checks, so none is ever lost.
# (flag byte, bit): the checks. (1, 0x66) = the Herbicide killed the herbs; (1, 0xA8) = the Gallery's bees are dead,
# its spray is gone. (Barry's Magnum lies there either way since 2026-12-24, client/altar_pickups.py.)
LOST_CHECKS = {(0x228, 6): tuple(f"Greenhouse - Green Herb {i}" for i in range(1, 6)),
               (0x231, 0): ("Gallery - Insecticide Spray",)}
# Checks that can hold anything but a progression item. None since 2026-12-24: there is no countdown after the Tyrant
# (TessarionAM played on for nine minutes), and the lifts lead out of the Laboratory again.
NO_PROGRESSION: frozenset = frozenset()
# The client never marks these as taken by itself after a reload: scenes and puzzles look at their flags.
STORY_PICKUPS = frozenset(MISSABLE) | NO_PROGRESSION | {"Heliport - Signal Rockets", "Main Laboratory - Master Key", "Bar - Gold Emblem", "Attic - Assault Shotgun"}.union(
    *LOST_CHECKS.values())
# Checks that can't be done any more once an item has been received: the tracker drops them.
GONE_WHEN: dict = {}
# Checks the game won't let you do any more once ANOTHER check is done (TessarionAM 2026-12-20 12:16):
# the Shield Key behind the Dining Room clock only comes out once a Gold Emblem is in the fireplace;
# if that was a received one, the Bar's own Gold Emblem can't be taken any more - leave the tracker.
# (Not any more since 2026-12-23: client/always_there.py.)
GONE_WHEN_CHECKED: dict = {}
# The Broken Flamethrower is always placed at one of these (the area below Barry's cave lift, before
# Lisa's door - see DOORS). Picked at random among those that are checks in the seed.
FLAMETHROWER_LOCATIONS = ("Garbage Compactor Room - Broken Flamethrower",
                          "Winding Underground Passage - Green Herb", "Winding Underground Passage - Red Herb",
                          "Underground Storage Room - Handgun Magazine", "Underground Storage Room - Magnum Rounds",
                          "Underground Storage Room - Battery Pack")
# Bonus weapons that are never a location (TessarionAM, 2026-11-14): Brad only drops the Heliport Rocket Launcher if both Barry and
# Chris were saved, which players can't be made to do. It is delivered to the item box fine
# (logs 2026-11-12/13/14), so they stay in the pool as found items.
MISSABLE_POOL_ITEMS = ("Rocket Launcher", "Collar",
                       "Closet Key",   # 2026-12-20: no vanilla spot in a normal game (see CLOSET_KEY)
                       "Bonus Rocket Launcher",   # 2026-12-24: 4 rockets (client/ammo_shown.py)
                       "Samurai Edge")   # 2026-12-21, 30 rounds since 2026-12-23: its unlimited ammo turned off (filters.LimitedAmmo)
# Retired checks (0.9.36, TessarionAM 2026-12-18): never checks again, but kept in PICKUPS so every
# other location keeps its id. The Cerberus' Collar: the client turns its balcony pickup flag
# (+0x2F6.7, the Crimson Head trigger) on at game start, so the dog never brings it. The Collar
# itself stays in the pool (MISSABLE_POOL_ITEMS): it holds the Coin for the 'Death' Passage key.
RETIRED_CHECKS = frozenset({"Outside Balcony - Collar (Cerberus)"})
# Spot events that happen when a pickup is taken from its vanilla spot. The live tracker only
# counts them once that pickup's check has really been collected (seed test 5, 2026-11-12).
EVENT_SPOT_CHECK = {ARMOR_SPOT: "'Death' Passage - Armor Key", HELMET_SPOT: "Plant 42 Room - Helmet Key"}

# Pickups that always stay vanilla, even when the client can see them (TessarionAM, seed test 3):
# the Serum is needed for Richard's story moment, which is on a timer.
KEEP_VANILLA = frozenset({"Mansion Drug Room - Serum"})

# Items the client hands to Jill directly, not via the item box (the Lock Pick goes to her hidden
# slot, the Book of Curses to her inventory - every item box needs the Sword Key to reach).
# (the abilities are never in the box either: they work from the moment they are received)
DIRECT_ITEMS = frozenset({"Lock Pick", "Book of Curses", "Broken Flamethrower", *ABILITIES, *BOSS_SOULS})

FINAL_ROOM = "Heliport"
FINAL_REQUIRES = ("Signal Rockets", "Fuse Unit", GUN, "Tyrant's Soul")      # GUN and the soul: the Tyrant

# BOSS RUSH (TessarionAM, 2026-11-14): the Signal Rockets are locked behind these seven bosses. The
# client sends BOSS_RUSH_LOCATION once every kill bit is on; that location holds the Signal Rockets.
# (event name, region, kill bit in the per-enemy kill table, extra requirements)
# Kill bits: mapping run 2026-11-10; all seven confirmed in TessarionAM's full Boss Rush seed (2026-11-15).
BOSSES = [
    ("Crypt Crimson Head Defeated", "Crypt", (0x270, 6), MASKS),      # it wakes when the masks are in
    ("Plant 42 Defeated", "Plant 42 Room", (0x270, 3), ()),
    ("Yawn Defeated", "Library", (0x2A5, 0), ()),
    ("Black Tiger Defeated", "Spider Room", (0x2AD, 0), ()),
    ("Neptune Defeated", "Aqua Ring Water Tank", (0x2AC, 0), ()),    # confirmed by TessarionAM 2026-11-15
    ("Lisa Trevor Defeated", "Jessica's Tomb", (0x272, 0), ()),      # the Altar fight
    ("Tyrant Defeated", "Main Laboratory", (0x2AE, 1), ()),
]
BOSS_RUSH_LOCATION = "Boss Rush - All Bosses Defeated"
BOSS_RUSH_ITEM = "Signal Rockets"


# ---------------------------------------------------------------------------
# EXTRA CHECKS - things that are checks but don't give an inventory item.
# (category, room, location name, requirements). Each category has a YAML
# option to switch it on. They get their own ID range (see locations.py), so
# adding pickups later never shifts them. Append only after release.
#
# Maps - SOURCE: Evil Resource map object pages and a community map location
# guide (2015), read 2026-11-10, restated in our own words:
#   * Mansion 1F map: Art Room, inside the urn of the statue (push the wooden
#     chest over to climb up). No item needed.
#   * Mansion 2F map: Resting Room. Light the fire with the Lighter and put the
#     Wooden Mount in the frame above the fireplace; the map burns onto it.
#   The other 6 maps are appended further down (found 2026-11-10).
# Room entries (first_room_entries option): entering a room for the first time.
# One per GAME room: Tea Room shares 0x103 with Northern Corridor, so only
# "Northern Corridor" has one. Rooms found later are in LATE_ROOM_ENTRIES (appended at the
# END of EXTRA_CHECKS so existing IDs never shift).
ROOM_ENTRY_ROOMS = [
    "Main Hall", "Dining Room", "Bar", "Art Room", "'L' Corridor", "Winding Corridor",
    "Marble Room", "Living Room", "Outside Boiler", "Dark Corridor", "Roofed Passage",
    "Large Gallery", "Graveyard", "East Wing Stairway", "East Wing Storeroom",
    "West Wing Outer Stairway", "West Wing Inner Stairway", "Mansion Drug Room",
    "Small Storeroom", "Northern Corridor", "Greenhouse", "Researcher's Bedroom",
    "Tiger Statue Room", "Dining Room 2F", "Mirror Corridor", "'Death' Passage",
    "Outside Balcony", "Outside Patio", "'C' Corridor", "Small Library", "Armor Room",
    "Pillar Room", "Attic Entry", "Attic", "Small Dining Room", "Resting Room", "Deer Room",
    "Bedroom", "Fish Tank Room", "Kitchen", "Concrete Passage 2", "Concrete Passage 1",
]

# Rooms of the rest of the game (2026-11-10), appended so earlier IDs never shift.
ROOM_ENTRY_ROOMS += ['Large Art & Mirror Rooms', 'Courtyard Study', 'Elevator Corridor', 'Trophy Room', 'Library', 'Materials Room', 'Main Garden', 'Heliport', 'Zigzag Path', 'Underground Statue Room', 'Mining Area', 'Generator Room', 'Enrico Room', 'Boulder Passage 1', 'Spider Room', 'Straight Passage', 'Boulder Passage 2', 'Small Headstone Area', 'Cabin', "Jessica's Tomb", 'Garbage Compactor Room', 'Winding Underground Passage', 'Underground Storage Room', "Lisa's Room", 'Residence Entry Corridor', 'Room 001', 'Room 001 Bathroom', 'Residence Storeroom', 'Rec Room', 'Room 002 Bathroom', 'Gallery', 'Plant 42 Room', 'Aqua Ring Entry', 'Aqua Ring Storage', 'Control Room', 'Aqua Ring Water Tank', 'Passage to Heliport', 'Lab Item Box Room', 'Lab Stairway', 'Visual Data Room', "'O' Room", 'Operating Room', 'Morgue', 'Pass Code Corridor', 'X-Ray Room B', 'X-Ray Room A', 'Lounge Room', 'Power Maze A', 'Power Maze B', 'Main Laboratory', 'Main Laboratory Entrance', 'Altar Stairway Passage', 'Fountain', 'Residence Central Corridor', 'Room 002', 'Lab Entrance', 'Cell Entrance', 'Lab Elevator Entry', 'Heliport Elevator', 'Power Control Room', 'Cell', 'Elevator to Main Laboratory', 'Forked Passage']

# Rooms that were missing a First Visit check (code review 2026-11-11). Appended so no ID shifts.
# Bathroom and Crypt share their room number with Winding Corridor / Graveyard, so they can't
# have their own. Garden Shed only counts with goal complete_game (with mansion_escape it IS the goal).
LATE_ROOM_ENTRIES = ["Secret Passage", "Water Pool", "Falls Area", "Muddy Path", "Forest Pathway",
                     "Room 003", "Garden Shed"]

EXTRA_CHECKS = [
    ("map", "Art Room", "Art Room - Map of the Mansion 1F", ()),
    ("map", "Resting Room", "Resting Room - Map of the Mansion 2F", ("Lighter", "Wooden Mount")),
] + [("room", room, f"{room} - First Visit", ()) for room in ROOM_ENTRY_ROOMS] + [
    # The other maps (2026-11-10): each one turned on a single flag at +0x316/+0x317, with nothing
    # entering the inventory, while TessarionAM was in the room. Appended so earlier IDs never shift.
    ("map", "Concrete Passage 1", "Concrete Passage 1 - Map of the Mansion B1", ()),
    ("map", "Cabin", "Cabin - Map of the Courtyard", ()),
    ("map", "Straight Passage", "Straight Passage - Map of the Caves", ()),
    ("map", "Residence Central Corridor", "Residence Central Corridor - Map of the Residence", ()),
    ("map", "Control Room", "Control Room - Map of the Aqua Ring", ()),
    ("map", "Visual Data Room", "Visual Data Room - Map of the Laboratory", ()),
] + [("room", room, f"{room} - First Visit", ()) for room in LATE_ROOM_ENTRIES]

# FILES (2026-11-11): each document sets one bit at flags +0x318..+0x31B the moment it's read
# (event recorder runs 2026-11-10/11, matched to TessarionAM's "file" key presses and to rooms; the bits
# are saved and restored with the game). +0x319 bit 4 is NOT here: it turns on at every new game.
# Appended so no existing ID shifts. Option: files_and_notes.
SAVE_ROOM_NOTE = "Save Room Note (Drug Room or East Wing Storeroom)"
# Checks you can do from any one of several rooms: name -> the rooms.
EITHER_ROOM = {SAVE_ROOM_NOTE: ("Mansion Drug Room", "East Wing Storeroom")}
# "Dining Room 2F - File" (+0x319.6) is the self-defence file: it pops up the first time Jill picks up
# a defensive item, wherever that is (TessarionAM 2026-12-20; his seed: on with the Art Room Dagger,
# the 2F door still locked; his 12-19 Cabin-start seed: on with the Garden Shed Battery Pack). Reachable
# from any room with a Dagger, Battery Pack or Self-Defence Gun lying free. It was called "Dining Room 2F - File" until
# his seed of 2026-12-24, where a hint gave that name and he had it in the mirror room. (IDs go by place in the list.)
SELF_DEFENCE_FILE = "First Self-Defence Item - Note"
DEFENSIVE_PICKUPS = ("Dagger", "Battery Pack", "Self-Defence Gun")
EITHER_ROOM[SELF_DEFENCE_FILE] = tuple(sorted({r for r, _n, i, q in PICKUPS if i in DEFENSIVE_PICKUPS and not q}))
FILE_CHECKS = [
    ("Researcher's Bedroom", "Researcher's Bedroom - File", 0x318, 0),
    ("Small Library", "Small Library - File 1", 0x318, 1),
    # on the Tea Room side of game room 0x103 (TessarionAM 2026-12-20; his seed: 6 s after walking in
    # from the Dining Room, the corridor door still shut). The name stays so the location ID stays.
    ("Tea Room", "Northern Corridor - File", 0x318, 3),
    ("Room 002", "Room 002 - File", 0x318, 4),
    ("Room 003", "Room 003 - File", 0x318, 5),
    ("Trophy Room", "Trophy Room - File", 0x318, 6),
    ("Visual Data Room", "Visual Data Room - File", 0x318, 7),
    ("X-Ray Room A", "X-Ray Room A - File", 0x319, 1),
    ("Fish Tank Room", "Fish Tank Room - File", 0x319, 2),
    ("Room 001", "Room 001 - File", 0x319, 3),
    ("Dining Room", "Dining Room - File", 0x319, 5),   # GUESS: seen in the Dining Room and once in the Mirror Corridor
    ("Dining Room 2F", SELF_DEFENCE_FILE, 0x319, 6),
    ("Jessica's Tomb", "Jessica's Tomb - File 1", 0x31a, 1),
    ("Main Laboratory", "Main Laboratory - File", 0x31a, 2),
    ("Bar", "Bar - File", 0x31a, 3),   # next to the Gold Emblem (TessarionAM)
    ("Secret Passage", "Secret Passage - File", 0x31a, 4),   # Sliding Trap Room
    ("Large Art & Mirror Rooms", "Large Art & Mirror Rooms - File", 0x31a, 5),
    ("Cabin", "Cabin - File", 0x31a, 6),
    ("Jessica's Tomb", "Jessica's Tomb - File 2", 0x31b, 2),
    ("Operating Room", "Operating Room - File", 0x31b, 4),
    # One note, two spots: it appears in whichever of the Mansion Drug Room / East Wing Storeroom you
    # enter first, and the other copy is deleted (TessarionAM, seed test 5). One check, reachable from
    # either room (EITHER_ROOM below). Flag from the event recorder (picked up in the East Wing
    # Storeroom, 2026-11-11 20:01). The old Drug Room guess (0x31a bit 0) is dropped.
    ("East Wing Storeroom", SAVE_ROOM_NOTE, 0x31b, 5),
    ("Small Library", "Small Library - File 2", 0x31b, 6),
]
# Files you can only reach after a puzzle (TessarionAM, seed test 4)
FILE_REQUIRES = {"Bar - File": ("Missing Music", "Music, mid-pages")}   # behind the piano wall: Moonlight Sonata
EXTRA_CHECKS += [("file", room, name, FILE_REQUIRES.get(name, ())) for room, name, _, _ in FILE_CHECKS]

# CLOSET KEY (TessarionAM 2026-12-20 13:20): the "Once again" bonus key, now part of every seed. His
# 12:59 log: a new "Once again" game had item 62 in the box (the game's key-type table at 0xC2FF20:
# key type 11 -> item 62) and it opened Art Room -> Hidden Wardrobe (0x11C; door record key 139 =
# type 11, unlock flag 46) at 13:07. The room is a costume closet with no pickup: its check is the
# First Visit. Appended last so no existing ID shifts.
CLOSET_KEY = "Closet Key"
CLOSET_ROOM = "Hidden Wardrobe"
EXTRA_CHECKS += [("room", CLOSET_ROOM, f"{CLOSET_ROOM} - First Visit", ())]

# MAPS AND FILES AS ITEMS (TessarionAM 2026-12-22): item name -> the game's flag number for it (type 3:
# number n = bit n % 8 of flags + 0x2DC + n // 8). Names from the game's own File menu (table 0xC3C910 +
# ItemMes_eng). Trevor's Diary and Family Picture & Notes are found in parts, each part its own item.
# Not here: the two help pages that pop up by themselves (flags 493 and 494: checks, junk items).
DOCUMENTS = {
    "Map of the Mansion 1F": 464, "Map of the Mansion 2F": 466, "Map of the Mansion B1": 467,
    "Map of the Courtyard": 468, "Map of the Caves": 469, "Map of the Residence": 471,
    "Map of the Aqua Ring": 472, "Map of the Laboratory": 473,
    "Keeper's Diary": 480, "Botany Book": 481, "Kenneth's Film": 483, "Plant 42 Report": 484,
    "Organic Chemistry Lab Experiment": 485, "Mail to the Chief of Security": 486,
    "Security Protocols": 487, "Fax": 489, "Researcher's Will": 490, "Suicide Note": 491,
    "Family Picture & Notes, part 2": 497, "Observation Note": 498,
    "Trevor's Diary, part 1": 499, "Trevor's Diary, part 2": 500, "Trevor's Diary, part 3": 501,
    "Family Picture & Notes, part 1": 502, "Barry's Photograph": 506, "V-ACT": 508,
    "Body Disposal": 509, "Crumpled Memo": 510,
}
# the check where the game has each one
DOCUMENT_AT = {}
for _doc, _n in DOCUMENTS.items():
    if _n < 480:
        DOCUMENT_AT[next(name for c, _r, name, _q in EXTRA_CHECKS if c == "map" and name.endswith(" - " + _doc))] = _doc
    else:
        DOCUMENT_AT[next(name for _r, name, off, bit in FILE_CHECKS if (off - 0x2DC) * 8 + bit == _n)] = _doc

# In-game item id each category's pickup shows (BhdTool's item table has a single
# "Map" = 130). Used by the client/mapper. The pool gets the map / file itself (DOCUMENTS).
EXTRA_CATEGORY_GAME_ID = {"map": 130, "file": 9001}   # 9001 = our own marker for "a file" (no item)

# ---------------------------------------------------------------------------
# WHAT NEEDS PUSHING, CLIMBING AND A GUN (TessarionAM 2026-12-22 19:16), added to the lists above.
# Read from the game (2026-12-22): only 26 object models can be pushed (class uObject04) and only 17 spots
# can be climbed (room area type 7); their rooms and places are in the project doc of that day.
# Where it isn't certain that a check needs the push, the logic asks for it: that can hide a check for a
# while, the other way round could make a seed impossible.
# (room, room): what is added, both ways where the link goes both ways
ABILITY_DOORS = {
    # the chest stands in the corridor to the Sword Key door, the Dagger and the wardrobe
    ("Art Room", "'L' Corridor"): (STRENGTH,),
    ("Art Room", "Hidden Wardrobe"): (STRENGTH,),
    ("'Death' Passage", "Library"): (STRENGTH, GUN),                  # a statue by the door; Yawn
    ("Attic Entry", "Attic"): (GUN,),                                 # Yawn
    ("Secret Passage", "Concrete Passage 1"): (STRENGTH,),            # the statue between the moving walls
    ("Water Pool", "Falls Area"): (CLIMB,),                           # down into the empty pool and out again
    ("Falls Area", "Mining Area"): (CLIMB,),                          # ladder
    # the lift is one way: everything the caves below need must be there first
    ("Generator Room", "Garbage Compactor Room"): (STRENGTH, CLIMB),
    ("Lisa's Room", "Cabin"): (CLIMB,),                               # ladder
    # the plant's holes in the floor: the statue goes over them
    ("Residence Entry Corridor", "Rec Room"): (STRENGTH,),
    ("Residence Entry Corridor", "Residence Central Corridor"): (STRENGTH,),
    ("Residence Entry Corridor", "Room 001"): (STRENGTH,),
    ("Room 002", "Aqua Ring Entry"): (STRENGTH, CLIMB),               # two bookcases, then a ladder
    ("Aqua Ring Entry", "Aqua Ring Walkway"): (STRENGTH, CLIMB),      # three crates into the water
    ("Control Room", "Aqua Ring Storage"): (CLIMB,),                  # down to the lower half
    ("Aqua Ring Storage", "Aqua Ring Water Tank"): (GUN,),            # Neptune
    ("Altar Stairway Passage", "Jessica's Tomb"): (STRENGTH, CLIMB, "Lisa Trevor's Soul"),  # Lisa: the four stones
    ("Room 003", "Plant 42 Room"): ("Plant 42's Soul",),              # the key comes out once the plant is dead
    ("Main Laboratory Entrance", "Main Laboratory"): ("Tyrant's Soul",),
    # The way on opens once all six webs are cut (0x637A20: kill flags 0x28B-0x290), and without the soul there are no
    # webs to cut (TessarionAM 2026-12-24: "I need black tigers soul to get the checks past his boss room")
    ("Spider Room", "Straight Passage"): ("Black Tiger's Soul",),
    # The Cell opens after the Tyrant: its lock (type 19) waits for flag (0, 0xC0), which the Main Laboratory Entrance
    # sets when Jill comes back from him (0x4CD1A9)
    ("Cell Entrance", "Cell"): ("Fuse Unit", GUN, "Tyrant's Soul"),
    ("Jessica's Tomb", "Fountain"): (GUN,),                           # Lisa, before the lift down
    ("Lab Entrance", "Lab Item Box Room"): (CLIMB,),                  # ladder
}
ABILITY_CHECKS = {
    "Art Room - Dagger": (STRENGTH,),
    "Art Room - Map of the Mansion 1F": (STRENGTH, CLIMB),
    "'L' Corridor - Handgun Magazine": (STRENGTH,),
    "Bar - Missing Music": (STRENGTH,),
    "Large Gallery - Mask without a mouth": (STRENGTH,),              # a pushable object right at the mask
    "Armor Room - Mask without eyes, nose, or mouth": (STRENGTH,),
    "Small Dining Room - Music, mid-pages": (STRENGTH,),
    "'Death' Passage - Armor Key": (STRENGTH,),                       # two statues beside the key
    "Trophy Room - Yellow Jewel": (STRENGTH, CLIMB),
    "Trophy Room - Red Jewel": (STRENGTH, CLIMB),
    "Library - Green Herb 1": (CLIMB, GUN),
    "Library - Green Herb 2": (CLIMB, GUN),
    # only there once Yawn is beaten (0x4B626B), so it needs him to be there (TessarionAM 2026-12-23 20:12). The herbs
    # are there from the start: he took both without the soul.
    "Library - Last Book, vol. 2": (CLIMB, GUN, "Yawn's Soul"),
    "Attic - Mask without a nose": (GUN,),
    "Attic - Assault Shotgun": (GUN,),
    "Jessica's Tomb - Barry's Magnum": (GUN, STRENGTH, CLIMB),        # there once Lisa is beaten
    "Jessica's Tomb - File 2": (GUN, STRENGTH, CLIMB),                # the same: Barry's photograph
    # the game puts the key there in the scene of Neptune's attack (0x657BC5; on later visits 0x4C6C15)
    "Aqua Ring Water Tank - Gallery Key": (GUN, "Neptune's Soul"),
    "Crypt - Stone & Metal Object": ("Crypt Crimson Head's Soul",),   # in the coffin once he is dead (0x4A7CAF)
    "Secret Passage - Last Book Vol. 1": (STRENGTH,),
    "Secret Passage - Dagger": (STRENGTH,),
    "Secret Passage - File": (STRENGTH,),
    "Trophy Room - File": (STRENGTH, CLIMB),
    "Underground Statue Room - Cylinder": (STRENGTH,),
    "Garbage Compactor Room - Broken Flamethrower": (STRENGTH, CLIMB),
    "Lisa's Room - Jewelry Box (Stone Ring)": (CLIMB,),
    "Lisa's Room - Green Herb": (CLIMB,),
    "Lisa's Room - Blue Herb": (CLIMB,),
    "Control Room - Map of the Aqua Ring": (CLIMB,),
    "Residence Entry Corridor - Blue Herb 1": (CLIMB,),               # behind the stack of crates
    "Residence Entry Corridor - Blue Herb 2": (CLIMB,),
    "Residence Entry Corridor - Blue Herb 3": (CLIMB,),
    "Morgue - Battery Pack": (STRENGTH, CLIMB),                       # on the raised parts of the floor
    "Morgue - Shotgun Shells": (STRENGTH, CLIMB),
    # events
    STATUE_PUSHED: (STRENGTH,),
    ARMOR_SPOT: (STRENGTH,),
    FLAMETHROWER_FOUND: (STRENGTH, CLIMB),
}
# Boss kills: a gun for every one of them, whatever lies in front of it.
_SOUL_OF = {boss: soul for soul, boss in BOSS_SOULS.items()}
BOSSES[:] = [(n, room, bit, tuple(req) + (GUN,) + {"Library": (CLIMB,), "Jessica's Tomb": (STRENGTH, CLIMB)}.get(room, ())
              + (_SOUL_OF[n],)) for n, room, bit, req in BOSSES]


def _add(req, more) -> tuple:
    return tuple(req) + tuple(m for m in more if m not in req)


def _add_abilities():
    links, names = set(), set()
    for i, (a, b, req, one_way) in enumerate(DOORS):
        more = ABILITY_DOORS.get((a, b))
        if more:
            links.add((a, b))
            DOORS[i] = (a, b, _add(req, more), one_way)
    for rows, name_at in ((PICKUPS, 1), (EVENTS, 1), (EXTRA_CHECKS, 2)):
        for i, row in enumerate(rows):
            more = ABILITY_CHECKS.get(row[name_at])
            if more:
                names.add(row[name_at])
                rows[i] = (*row[:-1], _add(row[-1], more))
    return set(ABILITY_DOORS) - links, set(ABILITY_CHECKS) - names


# With shuffled doors Jill can arrive inside these, so there the gun counts for the checks in the room
# (ABILITY_CHECKS), not for the doors (door_shuffle: 36 of 40 layouts work that way, under 17 the other way)
GUN_ON_CHECKS = ("Attic", "Library", "Aqua Ring Water Tank", "Fountain")
ABILITY_UNKNOWN = _add_abilities()        # names that match nothing (the tests want both empty)

# Doors the client keeps shut until the abilities are there, by game rooms: the way DOWN each ladder
# (never the way back up, so nobody gets stuck), and the two places Jill can't leave without them.
ABILITY_LOCKS = {
    "302->307": (CLIMB,), "406->40d": (CLIMB,), "500->502": (CLIMB,), "314->319": (CLIMB,),
    "309->316": (STRENGTH, CLIMB), "31a->315": (STRENGTH, CLIMB, "Lisa Trevor's Soul"),
    "514->513": ("Tyrant's Soul",),        # his scene, like Lisa's, starts as Jill walks in
}
ABILITY_LOCK_FLAG = 253                    # an unlock flag that stays off (door_locks keeps it free)
# Rooms where both abilities always work: no way back (below the cave lift, Lisa's fight), or Jill can step
# down from a ledge there and has to climb it again to get out (the Cabin, Neptune's tank).
ABILITY_FREE_ROOMS = frozenset({0x314, 0x315, 0x316, 0x317, 0x318, 0x319, 0x412})
