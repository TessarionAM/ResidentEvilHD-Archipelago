"""The abilities' pictures for the Items tracker (TessarionAM 2026-12-25 00:47: "Push should use some gloves checks the files
for good picture of the gloves and then the upgraded push should recolour those gloves gold or something. Climb should
be similar but for boots"). The game has no such items, so they are the gloves and boots of Jill's B.S.A.A. outfit, read
from the player's own game (nativePC\\\\arc\\\\pl\\\\pl21.arc) and drawn here like the bosses; none of its art is in this world.
Her usual outfit has both too, but in black, and the tracker's background is black.
"""
import math
from pathlib import Path
from typing import Dict

from .boss_pictures import SIZE, Texture, meshes, reader, render

ARC, MODEL = Path("pl") / "pl21.arc", "model\\pl\\pl21\\"
# material, its texture, mesh groups (a hand is there once for each pose: these two are the open hands), turned (axis,
# degrees), and how far apart the two are moved, in the model's units
GLOVES = ("11Hand", "pl0200_11Hand_BM", (30, 10), ((0, 90), (2, 90)), 3.9)
BOOTS = ("07Boots", "pl0200_07Boots_BM", (0,), ((1, -40), (0, 15)), 0)


def _turn(p, turns):
    q = list(p)
    for axis, degrees in turns:
        a, b = ((1, 2), (2, 0), (0, 1))[axis]
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        q[a], q[b] = q[a] * c - q[b] * s, q[a] * s + q[b] * c
    return q


def draw(data: bytes, what, size: int = SIZE, over: int = 3) -> bytes:
    """size x size RGBA, as large as fits."""
    material, texture, groups, turns, apart = what
    read = reader(data)
    model, raw = read(MODEL + "pl21", b"MOD\0"), read(MODEL + texture, b"TEX\0")
    if model is None or raw is None:
        raise ValueError(f"no {material} in {ARC}")
    tex, parts = Texture(raw), []
    for mat, group, points, idx in meshes(model):
        if mat != material or group not in groups:
            continue
        side = groups.index(group) * 2 - 1 if apart else 0
        # the hands stretch out to both sides: each fingers up, leaning out a little, next to each other
        turned = {i: _turn(p[:3], turns if not side else (*turns, (2, 12)) if side < 0 else ((0, 90), (2, -90), (2, -12))) + list(p[3:]) for i, p in points.items()}
        if side:
            used = [turned[i] for i in set(idx)]
            mid = [(min(v[k] for v in used) + max(v[k] for v in used)) / 2 for k in range(3)]
            turned = {i: [p[0] - mid[0] + side * apart, p[1] - mid[1], p[2] - mid[2] - side, *p[3:]] for i, p in turned.items()}
        parts.append((turned, idx))
    seen = [t[i] for t, idx in parts for i in set(idx)]
    if not seen:
        raise ValueError(f"no {material} in {MODEL}")
    lo, hi = [min(p[k] for p in seen) for k in range(2)], [max(p[k] for p in seen) for k in range(2)]
    n = size * over
    k = n * 0.97 / max(hi[0] - lo[0], hi[1] - lo[1])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    return render([(tex, {i: (n / 2 + (x - cx) * k, n / 2 - (y - cy) * k, z * k, u, v) for i, (x, y, z, u, v) in t.items()}, idx)
                   for t, idx in parts], size, over)


def recoloured(rgba: bytes, dark, light, gain: float = 1.0) -> bytes:
    """The same picture in one colour: its shades from black over dark to light."""
    out = bytearray(rgba)
    for i in range(0, len(out), 4):
        v = min(1.0, (out[i] * 0.3 + out[i + 1] * 0.59 + out[i + 2] * 0.11) / 255 * gain)
        for c in range(3):
            out[i + c] = int(dark[c] * v * 2 if v < 0.5 else dark[c] + (light[c] - dark[c]) * (v * 2 - 1))
    return bytes(out)


def gold(rgba: bytes) -> bytes:
    return recoloured(rgba, (205, 145, 25), (255, 240, 165), 1.25)


def green(rgba: bytes) -> bytes:
    return recoloured(rgba, (105, 190, 105), (205, 255, 205))


def pictures(folder) -> Dict[str, bytes]:
    """folder: the game's nativePC\\\\arc."""
    data = (Path(folder) / ARC).read_bytes()
    gloves = draw(data, GLOVES)
    return {"gloves": gloves, "gold": gold(gloves), "boots": draw(data, BOOTS)}
