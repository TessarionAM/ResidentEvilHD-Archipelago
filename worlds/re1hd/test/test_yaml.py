"""The template YAML (yamls/ in the repository) must match the implemented options exactly.

Since 0.9.35 it is Archipelago's own standard template (Options.generate_yaml_templates, the format
every other game uses: each option lists its choices with weights), made from the option
descriptions in options.py - see dev/tools/make_template.py."""
import unittest
from inspect import cleandoc
from pathlib import Path

from Options import OptionDict, Range, Toggle, Visibility

from ..options import CustomAmmoAmounts, RE1HDOptions

YAML = Path(__file__).resolve().parents[3] / "yamls" / "Resident Evil HD Remaster.yaml"
# Archipelago's own options (progression_balancing, local_items, start_inventory, ...): not ours
COMMON = set(RE1HDOptions.type_hints) - set(RE1HDOptions.__annotations__)
RANDOMS = ("random", "random-low", "random-high")


@unittest.skipUnless(YAML.exists(), "template YAML not found (not in a repository checkout)")
class TemplateYamlTest(unittest.TestCase):
    def setUp(self):
        import yaml
        self.text = YAML.read_text(encoding="utf-8")
        data = yaml.safe_load(self.text)
        self.data = data
        self.game = data["game"]
        self.opts = data[self.game]
        self.fields = RE1HDOptions.type_hints

    def test_game_and_name(self):
        self.assertEqual(self.game, "Resident Evil HD Remaster")
        self.assertTrue(self.data["name"].startswith("ResidentEvilHD"))

    def test_every_key_is_an_implemented_visible_option(self):
        for key in self.opts:
            self.assertIn(key, self.fields, key)
            if key not in COMMON:
                self.assertNotEqual(self.fields[key].visibility, Visibility.none, f"{key} is hidden")

    def test_every_visible_option_is_listed(self):
        for name, cls in self.fields.items():
            if cls.visibility != Visibility.none and name not in COMMON and name in RE1HDOptions.__annotations__:
                self.assertIn(name, self.opts, name)

    def test_weights_valid_and_default_chosen(self):
        for key, value in self.opts.items():
            cls = self.fields[key]
            if key in COMMON and not isinstance(value, dict):
                continue                                        # Archipelago's item/location lists
            if issubclass(cls, OptionDict):
                self.assertEqual(value, cls.default, key)
                continue
            self.assertIsInstance(value, dict, key)
            chosen = [k for k, w in value.items() if w]
            self.assertEqual(len(chosen), 1, key)              # the template picks exactly one value
            for k in value:
                if isinstance(k, str) and (k in RANDOMS or k.startswith("random-range")):
                    continue
                cls.from_any(k)                                 # every listed value is valid
            got = cls.from_any(chosen[0]).value
            self.assertEqual(got, cls.from_any(cls.default).value, f"{key}: the template's value isn't the default")

    def test_descriptions_are_the_options_own(self):
        for key in self.opts:
            if key in COMMON:
                continue
            first = cleandoc(self.fields[key].__doc__).splitlines()[0]
            self.assertIn("# " + first, self.text, key)

    def test_custom_ammo_template_is_valid(self):
        self.assertEqual(CustomAmmoAmounts.problems(self.opts["custom_ammo_amounts"]), [])

    def test_default_is_the_first_choice(self):
        """TessarionAM (2026-12-15): in every option the default (weight 50) is the top choice."""
        lines = self.text.split("\n")
        start = lines.index(f"{self.game}:")
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":") \
                    and not line.strip().startswith("#"):
                j = i + 1
                while j < len(lines) and lines[j].startswith("    #"):
                    j += 1
                first = lines[j].split("#")[0].rstrip() if j < len(lines) else ""
                if first.startswith("    ") and first[-1:].isdigit():
                    self.assertTrue(first.endswith(": 50"), line.strip())

    def test_ammo_types_most_common_first(self):
        from ..options import AMMO_NAMES
        self.assertEqual(list(self.opts["custom_ammo_amounts"]), list(AMMO_NAMES))
        self.assertEqual(AMMO_NAMES[:2], ("Handgun Magazine", "Shotgun Shells"))


class LauncherTemplateLayout(unittest.TestCase):
    """The Launcher's 'Generate Template Options' builds the template from the apworld alone, so
    the layout must come from options.py (TessarionAM, 2026-12-15: the fix wasn't in his template)."""

    def test_launcher_template(self):
        import os
        import tempfile
        from Options import generate_yaml_templates
        with tempfile.TemporaryDirectory() as tmp:
            generate_yaml_templates(tmp, False)
            with open(os.path.join(tmp, "Resident Evil HD Remaster.yaml"), encoding="utf-8-sig") as f:
                text = f.read()
        self.assertIn("    Handgun Magazine: [1, 15]\n    Shotgun Shells: [1, 6]\n    Grenade Shells: [1, 6]\n"
                      "    Magnum Rounds: [1, 6]\n    Acid Shells: [1, 6]\n    Incendiary Shells: [1, 6]\n", text)
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":") \
                    and not line.strip().startswith("#") and line.strip() not in ("progression_balancing:",
                                                                                  "locked_door_count:"):
                j = i + 1
                while j < len(lines) and lines[j].startswith("    #"):
                    j += 1
                first = lines[j].split("#")[0].rstrip()
                if first.startswith("    ") and first.endswith(": 0"):
                    self.fail(f"{line.strip()} doesn't list its default first: {first.strip()}")
