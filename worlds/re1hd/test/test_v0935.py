"""0.9.35 (players' reports, 2026-12-15): ammo amounts, item box logic, duplicate weapons."""
import struct
import unittest

from . import RE1HDTestBase
from ..game_data import AMMO_IDS, ammo_amount, ammo_key, ammo_range, delivery_quantity


class AmmoAmountRules(unittest.TestCase):
    def test_ranges(self):
        self.assertIsNone(ammo_range(18, 0))                  # vanilla
        self.assertEqual(ammo_range(18, 1), (1, 6))           # TessarionAM's example: 1-6...
        self.assertEqual(ammo_range(18, 2), (1, 2))           # ...and scarce 1-2
        self.assertEqual(ammo_range(17, 1), (1, 15))
        self.assertEqual(ammo_range(17, 2), (1, 5))
        self.assertIsNone(ammo_range(33, 1))                  # not ammo

    def test_same_item_same_amount(self):
        key = ammo_key("seed", 1, 2, 1234, 7)
        self.assertEqual(key, ammo_key("seed", 1, 2, 1234, 99))     # index only matters for starting items
        self.assertEqual({ammo_amount(18, 1, key) for _ in range(5)}, {ammo_amount(18, 1, key)})

    def test_every_amount_in_range_and_all_reached(self):
        for gid in AMMO_IDS:
            for mode in (1, 2):
                lo, hi = ammo_range(gid, mode)
                got = {ammo_amount(gid, mode, f"s:1:2:{i}") for i in range(400)}
                self.assertEqual(got, set(range(lo, hi + 1)), (gid, mode))

    def test_vanilla_unchanged(self):
        for gid in AMMO_IDS:
            self.assertEqual(ammo_amount(gid, 0, "x"), delivery_quantity(gid))


class AmmoOptionInSlotData(RE1HDTestBase):
    options = {"ammo_amounts": "scarce"}

    def test_slot_data(self):
        self.assertEqual(self.world.fill_slot_data()["ammo_amounts"], 2)


class AmmoDefault(RE1HDTestBase):
    def test_default_is_vanilla(self):                    # TessarionAM (2026-12-15)
        sd = self.world.fill_slot_data()
        self.assertEqual(sd["ammo_amounts"], 0)
        self.assertEqual(sd["ammo_custom"], {})


class AmmoCustom(RE1HDTestBase):
    options = {"ammo_amounts": "custom",
               "custom_ammo_amounts": {"Handgun Magazine": [10, 40], "Magnum Rounds": [1, 1]}}

    def test_slot_data_and_ranges(self):
        sd = self.world.fill_slot_data()
        self.assertEqual(sd["ammo_custom"], {"17": [10, 40], "25": [1, 1]})
        custom = sd["ammo_custom"]
        self.assertEqual(ammo_range(17, 3, custom), (10, 40))
        self.assertEqual({ammo_amount(25, 3, f"k{i}", custom) for i in range(50)}, {1})
        got = {ammo_amount(17, 3, f"k{i}", custom) for i in range(2000)}
        self.assertEqual(got, set(range(10, 41)))
        self.assertEqual(ammo_amount(18, 3, "k", custom), 6)          # left out: the game's amount


class AmmoCustomValidation(unittest.TestCase):
    def test_problems(self):
        from ..options import CustomAmmoAmounts
        self.assertEqual(CustomAmmoAmounts.problems(CustomAmmoAmounts.default), [])
        for bad in ({"Shotgun Shells": [0, 6]}, {"Shotgun Shells": [7, 6]}, {"Shotgun Shells": [1, 101]},
                    {"Shotgun Shells": 6}, {"Shotgun Shells": [1, 2, 3]}, {"Shotgun Shells": ["1", 6]}):
            self.assertTrue(CustomAmmoAmounts.problems(bad), bad)

    def test_bad_value_stops_generation(self):
        from .test_door_locks import generate
        _mw, problem = generate({"ammo_amounts": "custom", "custom_ammo_amounts": {"Shotgun Shells": [0, 6]}}, 1)
        self.assertIn("custom_ammo_amounts", problem or "")


class AmmoMessages(unittest.TestCase):
    def test_amount_shown_in_message(self):
        from ..client.overlay import message_for
        args = {"type": "ItemSend", "receiving": 1, "item": {"item": 5, "player": 2, "location": 77, "flags": 0}}
        kind, text = message_for(args, 1, lambda i, s: "Shotgun Shells", lambda s: "Bob",
                                 lambda name, finder, location: "1" if (finder, location) == (2, 77) else None)
        self.assertEqual(text, "Bob sent you Shotgun Shells (1).")       # "(1)" shown for ammo
        kind, text = message_for(args, 1, lambda i, s: "Golden Arrow", lambda s: "Bob", lambda n: None)
        self.assertEqual(text, "Bob sent you Golden Arrow.")              # old one-argument form still works


class StartingWeaponsNotDuplicated(RE1HDTestBase):
    options = {"random_starting_inventory": True, "random_start_guaranteed_weapon": True}

    def test_each_weapon_once(self):
        from collections import Counter
        c = Counter(i.name for i in self.multiworld.itempool if i.player == self.player)
        c.update(i.name for i in self.multiworld.precollected_items[self.player])
        for w in ("Handgun", "Combat Knife", "Shotgun", "Grenade Launcher", "Magnum", "Barry's Magnum"):
            self.assertEqual(c[w], 1, w)


class JunkWeights(unittest.TestCase):
    """TessarionAM (2026-12-15 04:28): Magnum, Grenade, Acid and Incendiary each -2; Green Herb +5,
    First Aid Spray +3. The template YAML lists the same percentages."""

    def test_weights(self):
        from .. import FILLER_WEIGHTS
        self.assertEqual(FILLER_WEIGHTS, {"Handgun Magazine": 25, "Green Herb": 25, "Shotgun Shells": 14,
                                          "Red Herb": 8, "Blue Herb": 8, "First Aid Spray": 9,
                                          "Grenade Shells": 4, "Acid Shells": 2, "Incendiary Shells": 2,
                                          "Magnum Rounds": 3})
        self.assertEqual(sum(FILLER_WEIGHTS.values()), 100)

    def test_yaml_lists_them(self):
        from pathlib import Path
        from .. import FILLER_WEIGHTS
        yaml = Path(__file__).resolve().parents[3] / "yamls" / "Resident Evil HD Remaster.yaml"
        if not yaml.exists():
            self.skipTest("example YAML not found")
        text = " ".join(line.strip("# ").strip() for line in yaml.read_text().splitlines())
        for name, w in FILLER_WEIGHTS.items():
            self.assertIn(f"{name} {w}%", text)



class NoAutosaveDuringEscape(unittest.TestCase):
    """2026-12-16 audit: the Tyrant kill bit the client checks is the one data.BOSSES uses."""

    def test_same_bit(self):
        from ..client.game_bridge import TYRANT_KILL
        from ..data import BOSSES
        self.assertIn(("Tyrant Defeated", "Main Laboratory", TYRANT_KILL, ()), BOSSES)



class FakeItemLooksReal(unittest.TestCase):
    """2026-12-16 (TessarionAM): a Fake Item Trap's line has the item's real colour, and the Boss
    Rush line shows the boss's name in red."""

    def test_fake_item_colour(self):
        from ..client.overlay import ITEM_COLOUR
        from ..items import item_table
        from BaseClasses import ItemClassification
        from ..client.game_bridge import FAKE_ITEM_CHOICES
        for name in FAKE_ITEM_CHOICES:
            self.assertTrue(item_table[name].kind & (ItemClassification.progression | ItemClassification.useful), name)
        self.assertIn("progression", ITEM_COLOUR)


class SkippableChecksHoldPlainJunk(unittest.TestCase):
    """2026-12-16 20:44 (TessarionAM): skippable checks (data.MISSABLE, now with the Heliport's Signal
    Rockets) hold junk - never a Stars Emblem (or trap); the Signal Rockets come from elsewhere."""
    def test_missable_spots_never_hold_emblems(self):
        from .test_door_locks import generate
        from ..data import MISSABLE
        from .. import FILLER_ITEMS
        for options in ({"stars_emblems": 1, "stars_emblems_percentage": 100, "trap_percentage": 100},
                        {"stars_emblems": 1, "boss_rush": 1}, {}):
            for seed in range(3):
                mw, problem = generate(options, seed)
                self.assertIsNone(problem, (options, seed))
                for name in MISSABLE:
                    loc = mw.get_location(name, 1) if name in {l.name for l in mw.get_locations(1)} else None
                    if loc is not None and loc.address is not None:
                        self.assertIn(loc.item.name, FILLER_ITEMS, (options, seed, name))


class VisualDataRoomLockReplacesPuzzle(unittest.TestCase):
    """2026-12-17 (TessarionAM's seed): with a Power Key lock on Lab Stairway -> Visual Data Room the
    game let Jill in without the Slide Filter; the logic asks for the key alone then."""
    def test_key_only(self):
        from ..door_locks import effective_doors
        layout = {"503-504": {"kind": "key", "sides": {"503->504": (9, 245), "504->503": (9, 245)}}}
        need = {(a, b): r for a, b, r, _o in effective_doors(layout)}
        self.assertEqual(need[("Lab Stairway", "Visual Data Room")], ("Power Key",))

    def test_puzzle_kept_without_a_new_lock(self):
        from ..door_locks import effective_doors
        layout = {"503-504": {"kind": "open", "sides": {"503->504": (0, 0), "504->503": (0, 0)}}}
        need = {(a, b): r for a, b, r, _o in effective_doors(layout)}
        self.assertEqual(set(need[("Lab Stairway", "Visual Data Room")]), {"Slide Filter", "X-Ray 1", "X-Ray 2"})


class MarbleRoomDoorsNeverLocked(unittest.TestCase):
    """2026-12-17: a randomised lock on the Marble Room's doors broke the ceiling-trap scene."""
    def test_never_lock(self):
        from ..door_locks import NEVER_LOCK
        self.assertTrue({"109-115", "115-116"} <= NEVER_LOCK)
        from .test_door_locks import generate
        for seed in range(4):
            mw, problem = generate({"door_lock_randomisation": "full", "locked_door_count": "many"}, seed)
            self.assertIsNone(problem)
            layout = mw.worlds[1].door_layout
            for did in ("109-115", "115-116"):
                self.assertTrue(did not in layout or all(t == 0 for t, _f in layout[did]["sides"].values()), did)


class OldOptionNamesStillWork(unittest.TestCase):
    """2026-12-17 (TessarionAM): players shouldn't have to edit their YAML after updating."""
    def test_old_names_carry_over(self):
        from .test_door_locks import generate
        mw, problem = generate({"random_start_guaranteed_gun": 0, "danger_flash_trap_weight": 70}, 1)
        self.assertIsNone(problem)
        o = mw.worlds[1].options
        self.assertEqual((o.random_start_guaranteed_weapon.value, o.black_and_white_trap_weight.value), (0, 70))

    def test_hidden_from_the_template(self):
        from ..options import RandomStartGuaranteedGun, DangerFlashTrapWeight
        from Options import Visibility
        self.assertEqual(RandomStartGuaranteedGun.visibility, Visibility.none)
        self.assertEqual(DangerFlashTrapWeight.visibility, Visibility.none)
