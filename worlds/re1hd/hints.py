"""Hints (option hint_files; on TessarionAM's list since 2026-12-16, "for the next seeds I want hints to be in so get
them all built" 2026-12-24): every file received as an item says where one of the player's own items is, and Enrico's
body where the Hexagonal Crank is ("Speaking to Enrico's dead corpse should give the hexagonal crank hint").

A file points at something that isn't reachable before the file itself (its sphere in the finished seed), so it is still
news when it's found; no two files name the same item. What fits the file's story is taken first (THEMES), then
anything else the seed needs. With nothing left to say a file keeps its own text.
"""
from typing import Dict, Iterable, List, Tuple

CRANK = "Hexagonal Crank"                              # what Enrico had
# The other S.T.A.R.S. members Jill can look at (TessarionAM 2026-12-24 18:54: "The grenade launcher (or random hint
# depending on settings), Yawns soul etc would be good hints for them"): room, and what they speak of. The first of
# those the seed has is named wherever it is, like Enrico's crank; with none of them it is a hint like a file's.
PEOPLE: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "forest": ("Outside Patio", ("Grenade Launcher",)),          # he had it
    "richard": ("Pillar Room", ("Yawn's Soul",)),                # its bite
    "kenneth": ("Tea Room", ("Gun License",)),                   # shot at the first zombie, and it didn't help
}
THEMES: Dict[str, Tuple[str, ...]] = {
    "Botany Book": ("Herbicide", "Insecticide Spray", "Red Book"),
    "Kenneth's Film": ("Lock Pick", "Wooden Emblem", "Gold Emblem"),
    "Plant 42 Report": ("Plant 42's Soul", "Red Book", "Helmet Key"),
    "Organic Chemistry Lab Experiment": ("Red Book", "Plant 42's Soul", "Insecticide Spray"),
    "Mail to the Chief of Security": ("Master Key", "Power Key", "Fuse Unit"),
    "Security Protocols": ("Power Key", "Fuse Unit", "Master Key"),
    "Keeper's Diary": ("Dog Whistle", "Collar", "Black Tiger's Soul"),
    "Crumpled Memo": ("Strength Upgrade", "Climbing Gear", "Stone & Metal Object"),
    "Fax": ("Fuse Unit", "Master Key", "Fuel Capsule"),
    "Researcher's Will": ("Power Key", "Slide Filter", "Fuel Capsule"),
    "Suicide Note": ("001 Key", "003 Key", "Control Room Key", "Gallery Key"),
    "Observation Note": ("Lisa Trevor's Soul", "Tyrant's Soul", "Slide Filter"),
    "Trevor's Diary, part 1": ("Armor Key", "Shield Key", "Golden Arrow"),
    "Trevor's Diary, part 2": ("Royal Insignia Key", "Last Book, vol. 1", "Last Book, vol. 2"),
    "Trevor's Diary, part 3": ("Wind Crest", "Sun Crest", "Moon Crest", "Star Crest"),
    "Family Picture & Notes, part 1": ("Lisa Trevor's Soul", "Stone & Metal Object"),
    "Family Picture & Notes, part 2": ("Metal Object", "Jewelry Box (Stone Ring)", "Broken Flamethrower"),
    "Barry's Photograph": ("Barry's Magnum", "Signal Rockets", "Lock Pick"),
    "V-ACT": ("Crypt Crimson Head's Soul", "Lighter", "Wind Crest"),
    "Body Disposal": ("Crypt Crimson Head's Soul", "Cylinder", "Shaft"),
}
# files that are read as one in the Files screen
TOGETHER = {**{f"Trevor's Diary, part {n}": "Trevor's Diary" for n in (1, 2, 3)},
            **{f"Family Picture & Notes, part {n}": "Family Picture & Notes" for n in (1, 2)}}
TOGETHER_NAME = {"Trevor's Diary": "Trevor's Diary Hints", "Family Picture & Notes": "Family Picture Hints"}
SHORT = {"Mask without eyes, nose, or mouth": "Mask without all three"}      # too long for a title
# the seed never needs these: only when there is nothing else
LAST = ("Closet Key", "Combat Knife", "Self-Defence Gun", "Samurai Edge", "Rocket Launcher", "Bonus Rocket Launcher")


def pick(files: Iterable[str], where: Dict[str, List[tuple]], random) -> Dict[str, tuple]:
    """file -> (item, its place). where: item -> [(sphere, place), ...], the files' own places included, and "good"
    things only (the caller decides which items count)."""
    files = [f for f in files if where.get(f)]
    order = sorted(files, key=lambda f: (where[f][0][0], f))
    spare = {n: spots for n, spots in where.items() if n not in files}
    out: Dict[str, tuple] = {}
    for file in order:
        since = where[file][0][0]
        later = {n: [s for s in spots if s[0] >= since] for n, spots in spare.items()}
        later = {n: spots for n, spots in later.items() if spots}
        names = ([n for n in THEMES.get(file, ()) if n in later] or sorted(n for n in later if n not in LAST)
                 or sorted(later))
        if not names:
            continue
        item = random.choice(names)
        out[file] = (item, random.choice(later[item])[1])
        del spare[item]
    return out


def people(where: Dict[str, List[tuple]]) -> Dict[str, tuple]:
    """Who names what whatever the sphere: person -> (item, its place)."""
    out: Dict[str, tuple] = {}
    for who, (_room, items) in PEOPLE.items():
        item = next((n for n in items if where.get(n)), None)
        if item:
            out[who] = (item, where[item][0][1])
    return out


def titles(hints: Dict[str, list]) -> Dict[str, str]:
    """File (as the Files screen has it) -> what it is called: "Fuse Unit Hint"."""
    out = {}
    for file, (item, *_rest) in hints.items():
        entry = TOGETHER.get(file)
        out[entry or file] = TOGETHER_NAME[entry] if entry else f"{SHORT.get(item, item)} Hint"
    return out


def the(item: str) -> str:
    """"the Fuse Unit", "Yawn's Soul", "Climbing Gear"."""
    if "'s " in item or item in ("Climbing Gear", "Missing Music", "Music, mid-pages"):
        return item
    return f"the {item}"


def sentence(item: str, whose: str, place: str) -> str:
    said = the(item)
    said = said[0].upper() + said[1:]
    return f"{said} is in {whose}'s world: {place}." if whose else f"{said} is here: {place}."


def sphere_of(world, room: str) -> int:
    """The first sphere in which something in the room can be had."""
    spheres = world.multiworld._re1hd_spheres
    return min((spheres.get(loc, 0) for loc in world.multiworld.get_region(room, world.player).locations), default=0)


def spots(world) -> Dict[str, List[tuple]]:
    """Every item of this world's player -> [(sphere, location)], in the finished multiworld."""
    mw = world.multiworld
    spheres = getattr(mw, "_re1hd_spheres", None)
    if spheres is None:                                # once for all players of this game
        spheres = {}
        for n, sphere in enumerate(mw.get_spheres()):
            for loc in sphere:
                spheres[loc] = n
        mw._re1hd_spheres = spheres
    out: Dict[str, List[tuple]] = {}
    for loc in sorted(mw.get_filled_locations(), key=lambda x: (x.player, x.name)):
        # not what is always in the same place (Boss Rush's Signal Rockets)
        if (loc.item.player == world.player and loc.address is not None and loc.item.code is not None
                and not (loc.locked and loc.item.advancement)):
            out.setdefault(loc.item.name, []).append((spheres.get(loc, 1 << 30), loc))
    return out
