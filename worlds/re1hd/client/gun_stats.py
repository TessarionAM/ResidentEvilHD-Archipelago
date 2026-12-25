"""Random gun stats and bonus abilities (option random_gun_stats, TessarionAM 2026-12-24 21:27 / 21:51: "Random weapon
stats", "70%-150% sounds good", "a special should be rare chance 15%", "a 'Slug' shotgun").

Where the game has them (claude/guns-research-damage-clip-fire-reload-bonus-2026-12-24.md):
  * damage: everything that loses health does it in 0x572250; the kind of hit (+0x13DC) is the number of the gun
  * shots and reloads last as long as Jill's movement: 0x230-0x232 / 0x242 and 0x234 / 0x244, begun at 0x680FE4
  * the clip: a number in each gun's class, and in the lists of what can be loaded into what (item data +58h)
  * the Magnum's way through three enemies: 0x6A9495...; a shot's round: 0x6B6F40
gun_stats.c does the work, called from the stubs below.

SHOWN: the name under the cursor in the inventory is ItemMes text number (word 0 of the item's data) in the game's message
window (0x4F6CB0). For a gun with stats the window gets another number, whose text is ours: the name and the stats, green
where better and red where worse. Other places use the name itself and don't change. The texts read when examining a gun
get pages added. SPARE: texts the game never shows Jill ("Invalid Message", two items it doesn't have, two for Chris, one
that is there twice).
"""
import logging
import struct
import time
from typing import Dict, List, Optional

from ..data import GUN_BONUSES, GUN_STATS
from .dog_statues import wrapped
from .enemy_rando import rebase
from .lab_codes import LANGUAGES, MESSAGE_DTI, TEXT_COUNT, TEXT_POINTERS
from .stalker import find_resource

log = logging.getLogger("RE1HDClient")

GREEN, RED, PLAIN = "<COL 70A040FF>", "<COL 903040FF>", "<COL DFDFBFFF>"       # the game's own, in its item texts
SAMURAI = 5
# item -> its numbers as a weapon, where its class gets the clip (Jill's), its class, the ammo, the examine texts
WEAPON = {3: (2,), 4: (12,), 5: (13,), 6: (4,), 7: (9, 10, 11), 11: (3,), 13: (8,), 15: (14,)}
CLIP_SITE = {3: 0x006BAE27, 5: 0x006BD037, 6: 0x006BB931, 11: 0x006BB457, 13: 0x006BC061, 15: 0x006BD517}
CLASS = {"uWep12": 3, "uWep1b": 5, "uWep14": 6, "uWep13": 11, "uWep18": 13, "uWep1c": 15}
AMMO = {3: 17, 5: 17, 6: 18, 11: 25, 13: 18}
EXAMINE = {3: (76,), 4: (78,), 5: (79,), 6: (81,), 7: (83, 84, 85, 86), 11: (90, 91), 13: (96,), 15: (100,)}
SAME = {7: (7, 8, 9)}                                            # the Grenade Launcher with each kind of shell
SPARE = {3: 304, 4: 399, 5: 402, 6: 119, 7: 138, 11: 101, 13: 276, 15: 74}
CLIP_HEAD = b"\xc7\x87\x00\x10\x00\x00"
ITEM_DATA, ITEM_SIZE, LIST_COUNT, LIST = 0x00CC11D0, 144, 0x54, 0x58

UNITS, SYSTEM, JILL, HELD = 0x00CF2E84, 0x00CF2F28, 0x004EC600, 0x004FB620
# Yawn, the Black Tiger, Neptune, Plant 42, Lisa, both Tyrants; and the Crimson Head of the Crypt
BOSSES = (0x00C43CFC, 0x00C43874, 0x00C442C4, 0x00C417BC, 0x00C4246C, 0x00C4207C, 0x00C428C4)
ZOMBIE, CRYPT = 0x00C42A18, 0x10B
HURT, HURT_CODE = 0x00572250, bytes.fromhex("5355568bd9")
ROUND, ROUND_CODE = 0x006B6F40, bytes.fromhex("8b91d0110000")
WINDOW, WINDOW_CODE = 0x004F6CB0, bytes.fromhex("535556578b7c2414")
RECORD, RECORD_CODE = 0x004F5A50, bytes.fromhex("8b4424043d85000000")
CALLS = {"move": ((0x00680FE4,), 0x00487370), "kind": ((0x006A9495, 0x006A94A1), 0x004FB610),
         "more": ((0x006A94B5, 0x006A94C4, 0x006A6BA6), 0x006AA330)}
MAGIC = b"RE1GUNS1"
D_STUBS, D_TABLE, D_CODE, D_OWN, D_TEXTS, SIZE = 0x10, 0x200, 0x600, 0xF00, 0x1000, 0x5000
TEXT_ROOM = 0x280
TEXTS = tuple(sorted({n for item in SPARE for n in (SPARE[item], *EXAMINE[item])}))
FUNC = {"hit": 0x0, "saved": 0x1ee, "moved": 0x241, "like_magnum": 0x2bb, "more": 0x2e9, "shown": 0x31f}
CODE = bytes.fromhex(
    "5589e557565383ec1c8b7d148b47148b008945e485c0740889c1ff57188945e48b4508837de4008b80bc1300008945dc0f84500100008b45"
    "e43945080f84440100008b4508837d0c008b90dc1300000f8e3101000083fa100f872801000075148b45e431f68b90d015000083fa0f0f87"
    "1401000089d189d0c1e104c1e00401f98db407e40000008b81e400000085c00f84f3000000ff47048b89f000000089c383f90875148d1c80"
    "b90200000089d899f7f989c3e9a000000083f90375270f313307b96400000031d269c00d661900055ff36e3c8907c1e810f7f183fa137779"
    "8d1c5beb7183f90675258955e08b4de4ff571c85c074628b55e03b90f80f0000755783b8fc0f0000007f4e01dbeb4783f90775458b55088b"
    "0a31d2394c972874284283fa0875f4394f48752d8b57248b0a85c974248b9150470e00c1e2080b9154470e003b574c75108d0440b9020000"
    "0099f7f989c3ff470883fb64742a817d0c0e2700007f218b450cc7450c010000000fafc383f8637e0fb96400000099f7f989450ceb0231f6"
    "50508b4d08ff7510ff750cff57208945e05a5985f67444837e0c05753e837ddc007e3885c07f348b45e48bb0bc1300008b88c013000085f6"
    "7e2139ce7d1d89c8bb1400000099f7fb01f08b75e439c80f4fc18986bc130000ff47108b45e08d65f45b5e5f5dc35589e5538b45088b4d0c"
    "8b80f80f000083f810760431c0eb37c1e00483bc08f00000000475ef0f313301bb6400000031d269c00d661900055ff36e3c8901c1e810f7"
    "f383fa1877cdff410cb8010000005b5dc35589e557565383ec0c8b7d108b75088b5d0c8b47148b0885c97457ff571885c074508d90001000"
    "0039d675468b80d015000083f810773b8d93ccfdffff83e2ef750cc1e0048b8438ec000000eb1d8d93d0fdffff83fa02760881fb42020000"
    "7511c1e0048b8438e800000085c0740389461083c40c5b5e5f5dc35589e58b45088b80d015000083f810771b89c18b550cc1e1048b9411f0"
    "0000004a83fa01ba030000000f46c25dc35589e58b45088b90d015000031c083fa1077218b450cc1e2048b9402f0000000b80100000083fa"
    "02740a31c083fa080f94c0f7d85dc35589e556837d08038b4d0c538b5510752431c06bd80c8b741a5485f674113b7250750c394c1a587506"
    "8b4c1a5ceb064083f80c75de5b89c85e5dc39090")


def speed(percent: Optional[int]) -> int:
    return struct.unpack("<I", struct.pack("<f", percent / 100))[0] if percent and percent != 100 else 0


def table(conn, stats: Dict[int, dict], back: int) -> bytes:
    at = lambda a: rebase(conn, a)
    out = struct.pack("<5I", 0x2545F491, 0, 0, 0, 0)
    out += struct.pack("<5I", at(UNITS), at(JILL), at(HELD), back, at(SYSTEM))
    out += struct.pack("<8I", *(at(b) for b in BOSSES), 0) + struct.pack("<3I", at(ZOMBIE), CRYPT, 0)
    names = [(item, SPARE[gun]) for gun in stats for item in SAME.get(gun, (gun,))]
    for item, text in (names + [(0, 0)] * 12)[:12]:
        name = struct.unpack("<I", conn.read_bytes(at(ITEM_DATA) + item * ITEM_SIZE, 4))[0] if item else 0
        out += struct.pack("<3I", item, name, text)
    guns = [(0, 0, 0, 0)] * 17
    for gun, s in stats.items():
        for number in WEAPON[gun]:
            guns[number] = (s.get("damage", 100), speed(s.get("fire")), speed(s.get("reload")),
                            1 + GUN_BONUSES.index(s["bonus"]) if s.get("bonus") else 0)
    return out + b"".join(struct.pack("<4I", *g) for g in guns)


def stubs(conn, base: int) -> Dict[str, tuple]:
    """name -> (address, code)."""
    t, put = struct.pack("<I", base + D_TABLE), {}
    at = base + D_STUBS

    def add(name: str, *parts):
        """bytes, or a place to call / jump to: ("call", address)."""
        nonlocal at
        code = b""
        for p in parts:
            code += p if isinstance(p, bytes) else p[0] + struct.pack("<i", p[1] - (at + len(code) + len(p[0]) + 4))
        put[name] = (at, code)
        at += len(code) + 15 & ~15

    ours = lambda f: (b"\xe8", base + D_CODE + FUNC[f])
    game = lambda a, op=b"\xe9": (op, rebase(conn, a))
    add("back", HURT_CODE, game(HURT + len(HURT_CODE)))                    # the game's own, past our jump
    # push table, spread, damage, ecx; call hit
    add("hurt", b"\x68" + t + b"\xff\x74\x24\x0c\xff\x74\x24\x0c\x51", ours("hit"), b"\x83\xc4\x10\xc2\x08\x00")
    add("round", b"\x51\x68" + t + b"\x51", ours("saved"), b"\x83\xc4\x08\x59\x85\xc0\x74\x01\xc3", ROUND_CODE,
        game(ROUND + len(ROUND_CODE)))
    # the four numbers again, the game's call; then moved(mover, which, table)
    add("move", b"\x51" + b"\xff\x74\x24\x14" * 4, game(CALLS["move"][1], b"\xe8"),
        b"\x59\x50\x68" + t + b"\xff\x74\x24\x0c\x51", ours("moved"), b"\x83\xc4\x0c\x58\xc2\x10\x00")
    add("kind", b"\x68" + t + b"\x51", ours("like_magnum"), b"\x83\xc4\x08\xc3")
    # 0: as always; 1: the second number (in one line) becomes 0; -1: nobody
    add("more", b"\x51\x68" + t + b"\x51", ours("more"), b"\x83\xc4\x08\x59\x85\xc0\x78\x0f\x74\x08\xc7\x44\x24\x08\0\0\0\0",
        game(CALLS["more"][1]), b"\x31\xc0\xc2\x08\x00")
    add("window", b"\x51\x68" + t + b"\xff\x74\x24\x10\xff\x74\x24\x10", ours("shown"),
        b"\x83\xc4\x0c\x59\x89\x44\x24\x08", WINDOW_CODE, game(WINDOW + len(WINDOW_CODE)))
    add("record", b"\x8b\x44\x24\x04\xa3" + struct.pack("<I", base + D_TABLE + 80), b"\x3d\x85\0\0\0",
        game(RECORD + len(RECORD_CODE)))
    assert at <= base + D_TABLE
    return put


def coloured(value: int, normal: int, unit: str = "") -> str:
    return f"{value}{unit}" if value == normal else f"{GREEN if value > normal else RED}{value}{unit}{PLAIN}"


def name_text(name: str, gun: int, s: dict) -> bytes:
    """Under the cursor: the name with the gun's bonus, and up to two lines (TessarionAM 2026-12-24 23:55, 2026-12-25 02:25:
    "it should say "Clip Size: x"", "if the weapon has the bonus it should say "Handgun - Piercing""). The others have no
    colon: with one the last line would be longer than the game's longest name there (33 letters)."""
    if s.get("bonus"):
        name = f"{name} - {s['bonus']}"
    first = [f"Damage {coloured(s['damage'], 100, '%')}"] if "damage" in s else []
    first += [f"Clip Size: {coloured(s['clip'], GUN_STATS[gun]['clip'])}"] if "clip" in s else []
    second = [f"Fire Rate {coloured(s['fire'], 100, '%')}"] if "fire" in s else []
    second += [f"Reload Speed {coloured(s['reload'], 100, '%')}"] if "reload" in s else []
    return "\r\n".join([name, *("  ".join(part) for part in (first, second) if part)]).encode("latin-1", "replace")


def examine_pages(gun: int, s: dict) -> List[str]:
    lines = []
    for key, words in (("damage", "Damage"), ("clip", "Clip"), ("fire", "Fire Rate"), ("reload", "Reload Speed")):
        if key in s:
            clip = key == "clip"
            lines.append(f"{words}: {coloured(s[key], GUN_STATS[gun]['clip'] if clip else 100, '' if clip else '%')}")
    pages = ["\r\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
    if s.get("bonus"):
        pages.append(f"Bonus: {GREEN}{s['bonus']}{PLAIN}")
        pages += wrapped(BONUS_WORDS[s["bonus"]])
    return pages


BONUS_WORDS = {
    "Extra Pierce": "Shots go through up to three enemies in a line.",
    "Spread": "Shots hit the three nearest enemies.",
    "Critical Hits": "One hit in five does triple damage.",
    "Ammo Saver": "One shot in four uses no ammo.",
    "Vampire": "Every kill heals Jill by 5%.",
    "Last Round": "The last round in the clip does double damage.",
    "Boss Hunter": "Does 50% more damage to bosses.",
    "Slug": "Hits one enemy only, but much harder.",
}


class GunStats:
    def __init__(self, conn):
        self.conn, self.base, self.stats = conn, 0, None
        self.looked = 0.0
        self.fresh, self.used = False, frozenset()               # our texts are this seed's; which are in use

    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.conn.read_bytes(a, 4))[0]

    def _install(self):
        conn = self.conn
        jumps = {"hurt": (HURT, HURT_CODE), "round": (ROUND, ROUND_CODE), "window": (WINDOW, WINDOW_CODE),
                 "record": (RECORD, RECORD_CODE)}
        now = {n: conn.read_bytes(rebase(conn, a), len(c)) for n, (a, c) in jumps.items()}
        calls = {a: (rebase(conn, a) + 5 + struct.unpack("<i", conn.read_bytes(rebase(conn, a) + 1, 4))[0], rebase(conn, own))
                 for sites, own in CALLS.values() for a in sites}
        if any(conn.read_bytes(rebase(conn, a), 1) != b"\xe8" for a in calls):
            raise RuntimeError("unexpected game code around the guns")
        if all(now[n] == c for n, (_a, c) in jumps.items()) and all(to == own for to, own in calls.values()):
            self.base = base = conn.alloc_code(SIZE)
            conn.write_bytes(base, MAGIC)
            conn.write_bytes(base + D_CODE, CODE)
            put = stubs(conn, base)
            conn.write_bytes(base + D_TABLE, table(conn, {}, put["back"][0]))
            for at, code in put.values():
                conn.write_bytes(at, code)
            for n, (a, c) in jumps.items():
                conn.write_code(rebase(conn, a), (b"\xe9" + struct.pack("<i", put[n][0] - (rebase(conn, a) + 5))).ljust(len(c), b"\x90"))
            for n, (sites, _own) in CALLS.items():
                for a in sites:
                    conn.write_code(rebase(conn, a) + 1, struct.pack("<i", put[n][0] - (rebase(conn, a) + 5)))
            return
        base = calls[CALLS["move"][0][0]][0]                     # ours, from before the client restarted?
        for d in range(D_STUBS, D_TABLE, 16):
            if conn.read_bytes(base - d, len(MAGIC)) == MAGIC and conn.read_bytes(base - d + D_CODE, len(CODE)) == CODE:
                self.base = base - d
                return
        raise RuntimeError("the guns were changed by something else")

    def ready(self) -> bool:
        """Whether the code is in this game already (a client before this one put it there)."""
        site = rebase(self.conn, HURT)
        return self.conn.read_bytes(site, 1) == b"\xe9"

    def set_stats(self, stats: Dict[int, dict]):
        """stats: item -> {damage, clip, fire, reload, bonus}; {} = the game's own guns. Every tick."""
        if stats != self.stats:
            if not self.base and (stats or self.ready()):
                self._install()
            if self.base:
                back = stubs(self.conn, self.base)["back"][0]
                data = table(self.conn, stats, back)
                self.conn.write_bytes(self.base + D_TABLE + 20, data[20:])
                self._clips(stats)
            self.stats, self.fresh = dict(stats), False
            log.info("Guns: %s.", "this seed's stats" if stats else "the game's own")
        if self.base and (not self.fresh or time.monotonic() - self.looked > 1.0):
            self.looked = time.monotonic()
            self._texts(stats)

    def clip(self, item: int) -> int:
        return (self.stats or {}).get(item, {}).get("clip") or GUN_STATS[item]["clip"]

    def _clips(self, stats: Dict[int, dict]):
        conn = self.conn
        for item, a in CLIP_SITE.items():
            want, site = stats.get(item, {}).get("clip") or GUN_STATS[item]["clip"], rebase(conn, a)
            now = conn.read_bytes(site, 10)
            if now[:6] != CLIP_HEAD:
                raise RuntimeError(f"unexpected game code at {a:#x}")
            if now[6:] != struct.pack("<I", want):
                conn.write_code(site + 6, struct.pack("<I", want))
            for record, field in ((item, 1), (AMMO.get(item), 0)):         # gun: (ammo, gun, clip); ammo: (gun, ammo, clip)
                if record is None:
                    continue
                at = rebase(conn, ITEM_DATA) + record * ITEM_SIZE
                count, where = self._u32(at + LIST_COUNT), self._u32(at + LIST)
                for n in range(count if where and count <= 8 else 0):
                    entry = struct.unpack("<4I", conn.read_bytes(where + 16 * n, 16))
                    if entry[field] == item and entry[2] != want:
                        conn.write_bytes(where + 16 * n + 8, struct.pack("<I", want))

    def _texts(self, stats: Dict[int, dict]):
        for lang in LANGUAGES:
            res = find_resource(self.conn, b"id\\e_rom\\common\\text\\" + lang + b"\\ItemMes_" + lang, MESSAGE_DTI)
            if res:
                break
        else:
            return
        pointers = self._u32(res + TEXT_POINTERS)
        if not pointers or not max(SPARE.values()) < self._u32(res + TEXT_COUNT) <= 2000:
            return
        ours = range(self.base + D_TEXTS, self.base + SIZE)
        read = lambda a: self.conn.read_bytes(a, TEXT_ROOM).split(b"\0")[0]
        first = min(TEXTS)
        block = self.conn.read_bytes(pointers + 4 * first, 4 * (max(TEXTS) - first + 1))
        now = {n: struct.unpack_from("<I", block, 4 * (n - first))[0] for n in TEXTS}
        kept = self.base + D_OWN                                 # the game's own pointers, also for the next client
        for n, number in enumerate(TEXTS):
            if now[number] not in ours:
                self.conn.write_bytes(kept + 4 * n, struct.pack("<I", now[number]))
        if self.fresh and all((now[n] in ours) == bool(stats) or n not in self.used for n in TEXTS):
            return
        own = dict(zip(TEXTS, struct.unpack(f"<{len(TEXTS)}I", self.conn.read_bytes(kept, 4 * len(TEXTS)))))
        texts: Dict[int, bytes] = {}
        for item, s in stats.items():
            number = self._u32(rebase(self.conn, ITEM_DATA) + item * ITEM_SIZE)
            name = "Samurai Edge" if item == SAMURAI else read(self._u32(pointers + 4 * number)).decode("latin-1")
            texts[SPARE[item]] = name_text(name, item, s)
            pages = "<PAGE>\r\n".join(examine_pages(item, s)).encode("ascii")
            for number in EXAMINE[item]:
                texts[number] = read(own[number]) + b"<PAGE>\r\n" + pages
        for n, number in enumerate(TEXTS):
            at = self.base + D_TEXTS + TEXT_ROOM * n
            if number in texts:
                self.conn.write_bytes(at, texts[number][:TEXT_ROOM - 1] + b"\0")
            want = at if number in texts else own[number]
            if now[number] != want:
                self.conn.write_bytes(pointers + 4 * number, struct.pack("<I", want))
        self.used, self.fresh = frozenset(texts), True

    def tick(self, units, still_there):
        """The gun that was made before the clip changed."""
        for _line, obj, name, state in units:
            item = CLASS.get(name)
            if item and self.base and state not in (3, 4):
                want = self.clip(item)
                if self._u32(obj + 0x1000) != want and still_there(obj, name):
                    self.conn.write_bytes(obj + 0x1000, struct.pack("<I", want))
