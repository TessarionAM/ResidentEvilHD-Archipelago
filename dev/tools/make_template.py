"""Write yamls/Resident Evil HD Remaster.yaml: Archipelago's standard template for this world.

Run from an Archipelago source checkout that has worlds/re1hd:
    python dev/tools/make_template.py <archipelago folder> <this repository>

It uses Archipelago's own generator (Options.generate_yaml_templates), so the file has the same
layout as every other game's template: each option with its description and its choices with
weights. The descriptions come from the option classes in worlds/re1hd/options.py - change them
there (including the default-first order and custom_ammo_amounts' layout). Afterwards only the
name and description are set."""
import os
import sys
import tempfile

# most common to rarest, as in options.AMMO_NAMES (TessarionAM, 2026-12-15)
ORDER = ["Handgun Magazine", "Shotgun Shells", "Grenade Shells", "Magnum Rounds", "Acid Shells",
         "Incendiary Shells"]


def default_first(text: str) -> str:
    """Archipelago lists an option's choices in their value order; ours lists the default (the
    one with weight 50) first in every option (TessarionAM, 2026-12-15)."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        out.append(lines[i])
        if lines[i].startswith("  ") and not lines[i].startswith("   ") and lines[i].rstrip().endswith(":") \
                and not lines[i].strip().startswith("#"):
            i += 1
            while i < len(lines) and lines[i].startswith("    #"):
                out.append(lines[i])
                i += 1
            values = []
            while i < len(lines) and lines[i].startswith("    ") and not lines[i].startswith("    #"):
                values.append(lines[i])
                i += 1
            chosen = [v for v in values if v.split("#")[0].rstrip().endswith(": 50")]
            if len(chosen) == 1:
                values.remove(chosen[0])
                values.insert(0, chosen[0])
            out.extend(values)
            continue
        i += 1
    return "\n".join(out)


def main(ap: str, repo: str) -> None:
    sys.path.insert(0, ap)
    os.chdir(ap)
    import ModuleUpdate
    ModuleUpdate.update_ran = True
    from Options import generate_yaml_templates
    with tempfile.TemporaryDirectory() as tmp:
        generate_yaml_templates(tmp, False)
        with open(os.path.join(tmp, "Resident Evil HD Remaster.yaml"), encoding="utf-8-sig") as f:
            s = f.read()
    s = s.replace("name: Player{number}", "name: ResidentEvilHD{NUMBER}", 1)
    s = s.replace("description: Default Resident Evil HD Remaster Template",
                  "description: Resident Evil HD Remaster (Jill, Normal)", 1)
    # custom_ammo_amounts' order and one-line pairs come from options.py itself (2026-12-15), so the
    # Launcher's own template has them too; check they're there.
    assert "    Handgun Magazine: [1, 15]\n    Shotgun Shells: [1, 6]\n" in s, "custom_ammo_amounts layout"
    s = default_first("\n".join(line.rstrip() for line in s.split("\n")))
    with open(os.path.join(repo, "yamls", "Resident Evil HD Remaster.yaml"), "w", encoding="utf-8") as f:
        f.write(s)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
