"""The Items tab (2026-12-22, TessarionAM: "a visual tracker built similar to the one in Ship of Harkinian").
What is on it and where; client/item_tracker_view.py draws it. Pure Python, tested offline.

Six pictures to a row on black, dim until you have the item. A cell = (item name, picture number,
caption). Picture numbers are the game's item numbers (client/game_icons.py); the negative ones are ours.
"""
from collections import Counter
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from .data import CLIMB, FIRST_AID, SECOND_STRENGTH, STRENGTH, ability_marker, CODE_HINTS, DOG_HINTS, PUZZLE_HINTS, GUN_LICENSE, INSIGNIA_KEY, has_item, in_use

COLUMNS = 6
STAR = -2
# the boss souls' pictures, drawn from the player's own game (client/boss_pictures.py, by boss name)
# All seven (TessarionAM 2026-12-23); the ones this seed doesn't use stay dim.
_SOULS = [("Crypt Crimson Head", "CRYPT"), ("Plant 42", "PLANT"), ("Yawn", "YAWN"), ("Black Tiger", "TIGER"),
          ("Neptune", "NEPTUNE"), ("Lisa Trevor", "LISA"), ("Tyrant", "TYRANT")]
SOUL_BOSS = {-10 - n: boss for n, (boss, _cap) in enumerate(_SOULS)}
SOULS = {f"{boss}'s Soul": icon for icon, boss in SOUL_BOSS.items()}
PAPER, MAP = 71, 130
# TessarionAM 2026-12-25 00:47: drawn or recoloured from the player's own game (client/gear_pictures.py)
GLOVES, GOLD_GLOVES, BOOTS, GREEN_PAPER = -3, -4, -5, -6
JILL = -7
GEAR = {GLOVES: "gloves", GOLD_GLOVES: "gold", BOOTS: "boots"}


class Cell(NamedTuple):
    name: str          # item name ("" = an empty place)
    icon: int
    caption: str
    have: bool
    note: str = ""     # e.g. "3 / 10" on the Stars Emblem
    over: str = ""     # written on the picture itself (the deaths, on Jill)


_KEYS = [("Book of Curses", 45, "SWORD"), ("Armor Key", 46, "ARMOR"), ("Shield Key", 47, "SHIELD"),
         ("Helmet Key", 48, "HELMET"), (INSIGNIA_KEY, 63, "ROYAL"), ("Closet Key", 62, "CLOSET"),
         ("001 Key", 49, "001"), ("003 Key", 50, "003"), ("Gallery Key", 30, "GALLERY"),
         ("Control Room Key", 110, "CONTROL"), ("Power Key", 54, "POWER"), ("Master Key", 55, "MASTER"),
         ("Lock Pick", 43, "PICK")]
_WEAPONS = ["Combat Knife", "Handgun", "Shotgun", "Grenade Launcher", "Magnum", "Barry's Magnum",
            "Assault Shotgun", "Samurai Edge", "Self-Defence Gun", "Rocket Launcher", "Bonus Rocket Launcher", "Broken Flamethrower"]
_STORY = [
    # Mansion
    "Wooden Emblem", "Gold Emblem", "Missing Music", "Music, mid-pages", "Lighter", "Herbicide",
    "Blue Gemstone", "Yellow Jewel", "Golden Arrow", "Dog Whistle", "Collar", "Wooden Mount",
    "Bee Specimen", "Lure without a hook", "Fishhook", "Red Book", "Fuel Canteen", "Serum",
    "Mask without eyes", "Mask without a nose", "Mask without a mouth", "Mask without eyes, nose, or mouth",
    "Stone & Metal Object", "Metal Object",
    # Courtyard, Residence, Caves
    "Wind Crest", "Sun Crest", "Moon Crest", "Star Crest", "Square Crank", "Hexagonal Crank", "Battery", "Insecticide Spray",
    "Shaft", "Cylinder", "Jewelry Box (Stone Ring)", "Last Book, vol. 1", "Last Book, vol. 2", "Fuse Unit",
    # Laboratory
    "MO Disk 1", "MO Disk 2", "MO Disk 3", "X-Ray 1", "X-Ray 2", "Slide Filter",
    "Fuel Capsule", "Signal Rockets", "Broken Shotgun"]
# items whose own number shows something else: the four masks look alike in the game (their jewelry
# box is number 103), and the pictures are told apart by the name under the pointer
_PICTURE = {"Mask without eyes, nose, or mouth": 125}
_MAPS = [("Map of the Mansion 1F", "1F"), ("Map of the Mansion 2F", "2F"), ("Map of the Mansion B1", "B1"),
         ("Map of the Courtyard", "YARD"), ("Map of the Caves", "CAVES"), ("Map of the Residence", "RESID."),
         ("Map of the Aqua Ring", "AQUA"), ("Map of the Laboratory", "LAB")]
# the files that are hints in this seed (data.hint_names)
_HINT = {"Mail to the Chief of Security": "LOGIN", "Crumpled Memo": "LAB PW", "Security Protocols": "VISUAL",
         "Keeper's Diary": "DOGS", "Botany Book": "ARMOR", "Researcher's Will": "CLOCK"}
_ANSWERS = {**CODE_HINTS, **DOG_HINTS, **PUZZLE_HINTS["knights"], **PUZZLE_HINTS["clock"]}
_FILES = [("Botany Book", "HERBS"), ("Keeper's Diary", "KEEPER"), ("Kenneth's Film", "FILM"),
          ("Researcher's Will", "WILL"), ("Mail to the Chief of Security", "MAIL"), ("Crumpled Memo", "MEMO"),
          ("Trevor's Diary, part 1", "TREV 1"), ("Trevor's Diary, part 2", "TREV 2"),
          ("Trevor's Diary, part 3", "TREV 3"), ("Family Picture & Notes, part 1", "FAM 1"),
          ("Family Picture & Notes, part 2", "FAM 2"), ("Barry's Photograph", "PHOTO"),
          ("Suicide Note", "RM 001"), ("Plant 42 Report", "PLANT"),
          ("Organic Chemistry Lab Experiment", "V-JOLT"), ("Security Protocols", "SECURE"), ("Fax", "FAX"),
          ("V-ACT", "V-ACT"), ("Observation Note", "NOTE"), ("Body Disposal", "BODY")]
def sections(received: Iterable[str], documents: Iterable[str] = (),
             emblems: Optional[dict] = None, license: bool = False, souls: Iterable[str] = (),
             maps: bool = True, files: bool = True, hints: Iterable[str] = (), deaths: Optional[int] = None) -> List[List[Cell]]:
    """documents: this seed's map / file items; emblems: the slot data's stars_emblems ({} = none in
    this seed); souls: the seed's boss souls; maps / files: show those. (No boss kills: TessarionAM 2026-12-22 20:44, "only the boss
    souls should be on the tracker and only if they are turned on".)"""
    from .items import item_table
    have = Counter(received)
    docs = set(documents)

    def got(name):
        return bool(has_item(name, have))

    def plain(names):
        return [Cell(n, _PICTURE.get(n, item_table[n].game_id), "", got(n)) for n in names]

    out = [[Cell(n, icon, cap, got(n)) for n, icon, cap in _KEYS], plain(_WEAPONS)]
    if license:
        out[0].append(Cell(GUN_LICENSE, PAPER, "LICENSE", got(GUN_LICENSE)))
    # the abilities show when the seed uses them (their marker is among the received, data.ability_marker)
    first, second = in_use(STRENGTH, have), bool(have[ability_marker(SECOND_STRENGTH)])
    if first or second:                                  # one place for both: gold once she pushes twice as fast
        n, need = have[STRENGTH], first + second
        fast = second and n >= need
        out[0].append(Cell(STRENGTH, GOLD_GLOVES if fast or not first else GLOVES, "PUSH", n > 0,
                           "Received: pushes twice as fast" if fast else f"{n} of {need}" if n and second else ""))
    if in_use(CLIMB, have):
        out[0].append(Cell(CLIMB, BOOTS, "CLIMB", got(CLIMB)))
    if have[ability_marker(FIRST_AID)]:
        out[0].append(Cell(FIRST_AID, GREEN_PAPER, "AID", have[FIRST_AID] > 0))
    if emblems:
        need = emblems.get("required", 0)
        n = have["Stars Emblem"]
        out[0].append(Cell("Stars Emblem", STAR, f"{min(n, need)}/{need}", n >= need,
                           f"{n} of {need} for the {emblems.get('reward', '')}"))
    out.append(plain(_STORY))
    out.append([Cell(n, MAP, cap, got(n)) for n, cap in _MAPS if maps and n in docs])
    said = hints if isinstance(hints, dict) else {}           # what a file is called in this seed, once it is there

    def paper(n, cap):
        answer = n in hints and said.get(n, _ANSWERS[n] if n in _ANSWERS else "") == _ANSWERS.get(n)
        return Cell(n, PAPER, _HINT[n] if answer else cap, got(n), said.get(n, "") if got(n) else "")

    out.append([paper(n, cap) for n, cap in _FILES if files and n in docs])
    seed_souls = set(souls)
    last = []                                            # at the bottom
    if seed_souls:
        last += [Cell(n, SOULS[n], cap, n in seed_souls and have[n] > 0, "" if n in seed_souls else "not in the seed")
                 for n, (_boss, cap) in zip(SOULS, _SOULS)]
    if deaths is not None:                               # TessarionAM 2026-12-25 01:48: next to the Tyrant, always lit
        last.append(Cell("Jill", JILL, "DEATHS", True,
                         f"{deaths} death{'' if deaths == 1 else 's'} in this run", str(deaths)))
    out.append(last)
    return [s for s in out if s]


def rows(cells: List[Cell], columns: int = COLUMNS) -> List[List[Cell]]:
    if columns < len(cells) <= 2 * columns and (len(cells) % columns == 1 or cells[-1].icon == JILL):
        half = (len(cells) + 1) // 2                     # 4 + 3, not 6 + 1; with Jill 4 + 4
        return [cells[:half], cells[half:]]
    return [cells[i:i + columns] for i in range(0, len(cells), columns)]


CAPTION = 0.30        # caption line height, in cells
LETTERS = 0.20        # every caption's letters, in cells: seven capitals fit over a picture
NUMBER = 0.46         # the number on Jill's picture: big, or it can't be read there
GAP = 0.25            # between sections
OVER = 0.24           # the middle of the writing on a picture, in cells from the picture's bottom
# a black edge round that writing, so it can be read on any picture: (x, y) in twelfths of the letters' size
EDGE = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]


def arrange(parts: List[List[Cell]], width: float, height: float, columns: int = COLUMNS,
            centre: bool = False) -> Tuple[float, List[Tuple[float, float, Cell]]]:
    """Place the sections in as many blocks of `columns` cells as give the biggest pictures without cutting a
    section up. centre: short rows in the middle of their block, and the blocks in the middle of the height.
    Returns (cell size, [(x, y from the top, cell)])."""
    def tall(part):
        return sum(1 + (CAPTION if any(c.caption for c in row) else 0) for row in rows(part, columns)) + GAP

    heights = [tall(p) for p in parts]
    best = (0.0, None, 1)
    for n in range(1, max(1, min(len(parts), 4)) + 1):
        # in order, split into n columns so the tallest is as short as possible
        def split(limit):
            cols, used = [[]], 0.0
            for i, h in enumerate(heights):
                if used and used + h > limit + 1e-9:
                    cols.append([])
                    used = 0.0
                cols[-1].append(i)
                used += h
            return cols
        for limit in sorted({sum(heights[i:j]) for i in range(len(heights)) for j in range(i + 1, len(heights) + 1)}):
            if limit >= max(heights) and len(split(limit)) <= n:
                break
        cols = split(limit)
        size = min(width / (len(cols) * (columns + 0.6)), height / max(limit, 0.1))
        if size > best[0]:
            best = (size, cols, len(cols))
    size, cols, n = best
    left = (width - n * (columns + 0.6) * size) / 2
    out = []
    for c, column in enumerate(cols or []):
        x0, y = left + (c * (columns + 0.6) + 0.3) * size, GAP / 2 * size
        if centre:
            y += max(0.0, height - sum(heights[i] for i in column) * size) / 2
        for i in column:
            for row in rows(parts[i], columns):
                if any(cell.caption for cell in row):
                    y += CAPTION * size
                shift = (columns - len(row)) / 2 if centre else 0
                for k, cell in enumerate(row):
                    out.append((x0 + (k + shift) * size, y, cell))
                y += size
            y += GAP * size
    return size, out
