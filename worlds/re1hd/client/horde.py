"""
Main Hall defence - stage 1 test build (TessarionAM, 2026-12-18 15:12; research:
claude/research-2026-12-18-main-hall-defence-minigame.md).

While BK'd, the player can defend the Main Hall against waves, CoD Zombies style:
  * Start: interact with the Main Hall's front door (after its Cerberus scene has played, the game
    shows a message there: 15:34 log, Jill at (19, 203, 844) / (6, 203, 870)).
  * The client autosaves to the autosave slot, keeps its own copy of Jill's inventory and the
    item box (persisted, so a client restart puts them back), reloads the Main Hall with the
    zombie models, locks its doors, and gives Jill a Handgun with one magazine and 750 points
    (on screen, top right).
  * Waves: zombies on the ground floor, then the upper floor too (wave 4), Crimson Heads (6),
    Cerberus (7), Hunters (9). Points a kill: 100, Crimson Head 150, Hunter 200.
  * Shop: the item box (stage 3). Sold back for half. Two spare magazines (30
    rounds) as well; daggers and stun gun charges are put away for the mode and come back after.
  * Death: no DeathLink; the autosave loads by itself.
  * Archipelago items wait until the mode is over; nothing found in the mode is a check. A Death Link waits too.

2026-12-24 16:33 (TessarionAM said yes to these, plan in claude/horde-review-and-plan-2026-12-24.md):
  * Points for every hit, for a round survived, more for a kill with the knife.
  * The prices in the box, the points left going down as things are taken. Max Ammo and better guns / knife.
  * 20 s between rounds, the front door starts the next one at once. A round of dogs every 5th, a boss every 10th.
    Zombies all have the same health, slowly more from round 5 (the game's own is anything from 723 to 2401).
  * Now and then a kill brings Max Ammo or Insta-Kill.
  * The front door asks: a second use within 10 s starts or leaves.
  * Results at the end, and how many items from the multiworld are waiting.

Decisions (recorded in the project doc):
  * Leaving alive puts the inventory and box back from the client's copy and reloads the room
    (there's no in-game "load save" the client can start; the autosave stays as a safety net and
    is what loads after a death).
  * Every spawned enemy uses kill number 0x7F (kill index 0, like the stalker); the bit is put
    back after every kill and when the mode ends.
"""
import logging
import math
import struct
import time
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("RE1HDClient")
probe_log = logging.getLogger("re_ap.horde_probe")     # research lines, like re_ap.pc's (not for players)

MAIN_HALL = 0x106
DINING_ROOM = 0x105
FRONT_DOOR = (12.0, 203.0, 857.0)
FRONT_DOOR_RADIUS = 150.0
START_POINTS = 750
KILL_POINTS = 100
HIT_POINTS, ROUND_POINTS, KNIFE_KILL = 10, 60, 150      # a hit, a round survived, a kill with the knife
KNIVES = (1, 2)                                         # Survival Knife, Combat Knife
DOOR_AGAIN = 10.0                                       # seconds for the front door's second use
# Damage is the game's own; a better gun or knife takes this much more of it, per level, right after the hit. The
# client never takes the last point itself: the game has to do the killing (its death, its blood, its sound).
UPGRADE, LEVELS = 0.5, 3
ZOMBIE_HEALTH, HEALTH_STEP, HEALTH_MAX, HEALTH_FROM = 900, 90, 3000, 5       # about five Handgun shots
DROP_CHANCE, INSTA_KILL_SECONDS = 0.04, 30.0
MAX_AMMO, GUN_UP, KNIFE_UP = 68, 123, 28                  # the box items that stand for them (GUN_UP: below)
# 2026-12-20 12:32 (TessarionAM): "Set them to notice Jill state when they spawn in." The game does it at
# 0x5F356E: the "sees Jill" bit in +0x1444, then state (1, 1, 0, 0) into +0x1430..+0x143C (0x681190). From step 0
# the walk starts itself (0x5F4F10: animation and timers) and goes on to step 1.
# 2026-12-24: until now +0x143C was written as 1 and +0x1438 was left at the idle state's own step, so the start
# of the walk was skipped: "they turned to face Jill but didn't walk" (12-20 12:47).
ZSTATE, ZFLAGS, ZAWARE = 0x1434, 0x1444, 0x80000000
ZWALKING = struct.pack("<iii", 1, 0, 0)          # +0x1434 / +0x1438 / +0x143C
# A walking zombie that can't see Jill forgets her when +0x1694 has run out (0x5F4CFF); seeing her fills it up from
# +0x16FC. His log of 12-20: one forgot her after 19 s and stood still. Both are kept high, so none forgets.
WEAPON_ROUNDS = 0xFFC
ZFORGETS, ZMEMORY, LONG = 0x1694, 0x16FC, struct.pack("<f", 1e9)
WAKE_AFTER = 0.5
# "I had quite a few headshot kills and never any stomp kills": in that run zombies that died still
# standing (+0x1434 == 3) never went through the knockdown (6) first - the head-blown-off death.
# Bonus for those (Claude's amount: half a kill).
HEADSHOT_STATE, HEADSHOT_BONUS = 3, 50
HANDGUN, HANDGUN_ROUNDS = 3, 15
# 15 rounds weren't enough for wave 1 (TessarionAM 15:52): two spare magazines too
HANDGUN_MAGAZINE, SPARE_ROUNDS = 17, 30
# a knife, so running out of ammo never leaves Jill with nothing (TessarionAM 16:07)
COMBAT_KNIFE = 1
# models the Main Hall loads for the mode, from the rooms that use them: type 20 variant 0 = em10
# (Art Room), variant 1 = em11 (Pillar Room); a Crimson Head is type 20 variant 0 with set 10 (the
# Mirror Corridor's own data: em10 holds it); Hunters type 15 variant 0/1 = em06a/em06b (Winding
# Corridor); the Main Hall already loads the Cerberus (em00, em002)
MODELS = [b"em10", b"em11", b"em06a", b"em06b"]
ZOMBIE, CERBERUS, HUNTER, TYRANT, YAWN = 20, 9, 15, 49, 26
# One of these is the boss of a run, so only its model is loaded. (Lisa can't die outside her tomb, the Black Tiger
# needs its webs, the Heliport Tyrant only falls to the rocket launcher.)
BOSS_MODELS = {"tyrant": b"em0b", "yawn": b"em30"}
CRIMSON_SET = 10
# ground floor (height 200), inside the hall. 2026-12-18 17:15 (TessarionAM: "why is the next
# round not starting?"): the game's own dog spots at z 1114 / 1556 / 1914 are OUTSIDE the front
# door (z ~857) - where the Cerberus comes in from - so a zombie put there could never be reached
# and the round never ended. Only spots inside the hall now.
GROUND_SPOTS: List[Tuple[Tuple[float, float, float], float]] = [
    ((-342.4, 200.0, 414.4), 90.0), ((7.4, 200.0, 778.2), 180.0),
    ((-612.0, 200.0, 21.0), 90.0), ((586.0, 203.0, 168.0), -87.0), ((547.0, 200.0, 181.0), 279.0),
]
HALL_Z_MAX = 820.0             # anything beyond this is past the front door
# Research probe (TessarionAM 2026-12-18 17:31: zombies don't always come for Jill; headshot bonus).
# For each enemy: +0x1400..+0x15FF and its position at spawn, the dwords that change while it lives
# (with its distance to Jill), and the last read before it dies. claude/main-hall-defence-test-3-notes.
PROBE_START, PROBE_LEN = 0x13B8, 0x248   # 2026-12-20: from +0x13C0 for the hit type (+0x13DC)
PROBE_EVERY = 0.5
PROBE_MAX_LINES = 60            # per enemy
PROBE_NOISY = 6                 # a dword that has changed this often is a timer: no longer logged
STUCK_AFTER = 120.0            # an enemy nobody has killed for this long no longer holds up the round
# upper floor (650-700): the game's own dog spot up there + the upstairs door spots
UPPER_SPOTS: List[Tuple[Tuple[float, float, float], float]] = [
    ((-545.6, 650.0, 197.9), 90.0), ((-619.0, 650.0, 15.0), 75.0), ((585.0, 650.0, -356.0), -69.0),
    ((-598.0, 700.0, 421.0), 123.0), ((606.0, 700.0, 460.0), -123.0),
]
# (name, type, variant, set, points a kill)
KINDS = {
    "zombie": (ZOMBIE, 0, 0, 100), "zombie2": (ZOMBIE, 1, 0, 100),
    "crimson": (ZOMBIE, 0, CRIMSON_SET, 150),
    "cerberus": (CERBERUS, 0, 0, 100),
    "hunter": (HUNTER, 0, 0, 200), "hunter2": (HUNTER, 1, 0, 200),
    "tyrant": (TYRANT, 0, 0, 1000), "yawn": (YAWN, 0, 0, 1000),
}
# the shop: the item box (TessarionAM 15:2x). Slot n holds (item id, amount, price, name);
# taking one out costs its price, refused (put back) without the points. Restocked when it closes.
# ammo ~20% cheaper (TessarionAM 2026-12-20 12:32: "prices for ammo should be dropped slightly since
# you can barely get any money since it all goes on ammo") - was 250/300/500/750/750/1000
# 2026-12-24 18:07 (TessarionAM: "can we have it so its a part of the item box the price and sorted by ammo, weapon,
# heal etc ... first aid spray should only cost 500 and you should be able to sell an item back"): in that order, the
# price behind each name in the box itself (_shop_names), and what is put in is sold for half its price.
SHOP = [
    (17, 15, 200, "Handgun Magazine"),
    (18, 6, 250, "Shotgun Shells"),
    (16, 6, 400, "Grenade Shells"),
    (19, 6, 600, "Acid Shells"),
    (20, 6, 600, "Incendiary Shells"),
    (25, 6, 800, "Magnum Rounds"),
    (MAX_AMMO, 1, 1500, "Max Ammo"),
    (4, 2, 400, "Self-Defence Gun"),
    (6, 6, 1000, "Shotgun"),
    (13, 10, 1750, "Assault Shotgun"),          # comes loaded with 10 (game_data.DELIVERY_QUANTITY)
    (7, 6, 2000, "Grenade Launcher"),
    (11, 6, 2500, "Magnum"),
    (10, 4, 5000, "Rocket Launcher"),           # 4 rockets (as delivered since 2026-12-18)
    (GUN_UP, 1, 2500, "Gun Upgrade"),           # each costs more than the one before
    (KNIFE_UP, 1, 1000, "Knife Upgrade"),
    (34, 1, 300, "Green Herb"),
    (33, 1, 500, "First Aid Spray"),
]
SELL = 0.5                                      # of the price; ammo by the round
SELL_ONLY = {3: (200, "Handgun")}               # not in the shop: what it would cost
SELL_AS = {8: 7, 9: 7}                          # a Grenade Launcher with other shells in it
NO_SALE = 50                                    # points for what can't be sold when there's no room to give it back
ROOM_TO_SELL = 10                               # box slots past the shop's own that are looked at
SPECIALS = (MAX_AMMO, GUN_UP, KNIFE_UP)
SHOP_TEXT = "The item box is the shop. What you put in is sold for half its price."
# gun -> (its most rounds, its ammo, the spare rounds Max Ammo leaves her with)
AMMO_OF = {3: (15, 17, 60), 6: (6, 18, 24), 13: (10, 18, 24), 7: (6, 16, 18), 8: (6, 19, 18), 9: (6, 20, 18),
           11: (6, 25, 18), 4: (2, 0, 0), 10: (4, 0, 0)}
NAMES = {i: n for i, _q, _p, n in SHOP} | {3: "Handgun", 1: "Knife", 2: "Knife", 8: "Grenade Launcher", 9: "Grenade Launcher"}


def price_of(iid: int, price: int, level: int) -> int:
    return price * (level + 1) if iid in (GUN_UP, KNIFE_UP) else price


def by_piece(iid: int) -> bool:
    """A gun counts as one, however many rounds are in it; everything else counts by its amount."""
    return iid in AMMO_OF


def zombie_health(wave: int) -> int:
    return min(HEALTH_MAX, ZOMBIE_HEALTH + HEALTH_STEP * max(0, wave - HEALTH_FROM + 1))


def round_kind(wave: int) -> str:
    return "boss" if wave % 10 == 0 else "dogs" if wave % 5 == 0 else ""


def wave_kinds(wave: int, rng, boss: str = "tyrant") -> List[Tuple[str, bool]]:
    """(kind, upstairs) for every enemy of a wave (TessarionAM: zombies on the ground floor
    first, then the top floor, then Crimson Heads, Cerberus, Hunters)."""
    special = round_kind(wave)
    if special == "dogs":
        return [("cerberus", False)] * (wave_size(wave) * 2 // 3)
    out = [(boss, False)] if special == "boss" else []
    for _ in range(wave_size(wave) // (2 if special else 1)):
        roll = rng.random()
        if wave >= 9 and roll < 0.2:
            kind = rng.choice(("hunter", "hunter2"))
        elif wave >= 7 and roll < 0.4:
            kind = "cerberus"
        elif wave >= 6 and roll < 0.6:
            kind = "crimson"
        else:
            kind = "zombie" if wave < 2 or rng.random() < 0.5 else "zombie2"
        upstairs = wave >= 4 and kind != "cerberus" and rng.random() < 0.4
        out.append((kind, upstairs))
    return out


def max_alive(wave: int) -> int:
    return min(8, 4 + wave // 3)


MIN_SPAWN_DISTANCE = 450.0
SPAWN_GAP = 2.5
WAVE_BREAK = 20.0
LOCK_TYPE, LOCK_FLAG = 22, 254          # "locked from the other side"; unlock bit 254 held off
UNLOCK_FLAGS = 0x31C
MAIN_HALL_DESTS = (0x105, 0x107, 0x10B, 0x111, 0x202, 0x203, 0x204, 0x212, 0x31A)
SAVE_TIMEOUT = 40.0
RELOAD_TIMEOUT = 20.0


def wave_size(wave: int) -> int:
    return min(28, 4 + 2 * wave)


def new_stats() -> dict:
    return {"headshots": 0, "knife": 0, "hits": {}, "shots": 0, "earned": 0, "spent": 0, "taken": 0, "metres": 0.0,
            "drops": 0, "kinds": {}}


def near(a, b, r: float) -> bool:
    return a is not None and (a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2 <= r * r and abs(a[1] - b[1]) < 150


def pick_spot(jill, spots, rng) -> Tuple[Tuple[float, float, float], float]:
    far = [s for s in spots if jill is None or (s[0][0] - jill[0]) ** 2 + (s[0][2] - jill[2]) ** 2
           >= MIN_SPAWN_DISTANCE ** 2]
    return rng.choice(far or spots)


class HordeMode:
    """Driven by the bridge every tick (see GameBridge._horde_tick)."""

    def __init__(self, bridge, rng=None):
        import random
        self.b = bridge
        self.rng = rng or random.Random()
        self.stage = "idle"            # idle / saving / reloading / running
        self.since = 0.0
        self.points = 0
        self.wave = 0
        self.to_spawn = 0
        self.alive: Dict[int, int] = {}          # enemy object -> kill index
        self.next_spawn = 0.0
        self.break_until = 0.0
        self.kills = 0
        self.spawner = None
        self.pending = None
        self.queue: List[Tuple[str, bool]] = []
        self.box_open = False
        self.box_before = None
        self.probes: dict = {}
        self.last_kill = 0.0
        self.last_spots: list = []
        self.hp: Dict[int, tuple] = {}           # enemy object -> (health when made, health last seen)
        # the mode's own clock: stands still with the game (menus, the item box, the pause menu), so a long look at
        # the shop neither uses up the break nor makes the enemies count as out of reach
        self.clock, self._tick_at = 0.0, None
        self.door_at = None                      # the front door's first use
        self.boss = "tyrant"
        self.gun_level = self.knife_level = 0
        self.insta_until = 0.0
        self.stats, self.waiting = new_stats(), 0
        self._pos = self._jill_hp = self._rounds = None
        self.results = None                      # the results, for the overlay to fetch once
        self.names = None

    # ---------------------------------------------------------------- state the bridge asks about
    @property
    def active(self) -> bool:
        return self.stage != "idle"

    def hud(self) -> Optional[str]:
        if self.stage == "running":
            points = self.points_now(self.b.cur_inv) if self.box_open else self.points
            text = f"Round {self.wave}   Points {points}"
            if self.on_break():
                text = f"Round {self.wave} in {max(0, math.ceil(self.next_spawn - self.clock))} s   Points {points}"
            if self.clock < self.insta_until:
                text = f"Insta-Kill {math.ceil(self.insta_until - self.clock)} s   " + text
            if self.waiting:
                text = f"{self.waiting} item{'s' * (self.waiting != 1)} waiting   " + text
            return text
        if self.stage in ("saving", "reloading"):
            return "Main Hall defence: starting..."
        return None

    def on_break(self) -> bool:
        """Before a round's first enemy."""
        return (not self.alive and self.pending is None and bool(self.queue) and self.to_spawn == self.round_size
                and self.clock < self.next_spawn)

    def _basket(self, before, now) -> tuple:
        """What this visit to the box comes to: ([(item id, price, name)] taken out, [(item id, points, name)] put in,
        [(item id, amount)] put in that nobody buys)."""
        out, sold, odd = [], [], []
        known = {iid: (qty, self._price(iid, price), name) for iid, qty, price, name in SHOP}
        count = lambda slots, iid: sum(1 if by_piece(iid) else max(q, 1) for i, q in slots if SELL_AS.get(i, i) == iid)
        for iid in dict.fromkeys([*known, *(SELL_AS.get(i, i) for i, _q in now if i > 0)]):
            change = count(now, iid) - count(before, iid)
            if change < 0:
                qty, price, name = known[iid]
                out += [(iid, price, name)] * -(change // (1 if by_piece(iid) else qty))    # part of a stack = a whole one
            elif change > 0 and iid in known and iid not in SPECIALS:
                qty, price, name = known[iid]
                sold.append((iid, int(price * SELL * change / (1 if by_piece(iid) else qty)), name))
            elif change > 0 and iid in SELL_ONLY:
                sold.append((iid, int(SELL_ONLY[iid][0] * SELL * change), SELL_ONLY[iid][1]))
            elif change > 0:
                odd.append((iid, change))
        return out, sold, odd

    def points_now(self, inv: int) -> int:
        """The points as they will be when the box is closed."""
        if not self.box_open:
            return self.points
        out, sold, _odd = self._basket(self.box_before[1], self._shop_slots(inv))
        left = self.points + sum(p for _i, p, _n in sold)
        for iid, price, _name in out:
            if price <= left and not self._sold_out(iid):
                left -= price
        return left

    def _price(self, iid: int, price: int) -> int:
        return price_of(iid, price, self.gun_level if iid == GUN_UP else self.knife_level)

    def _sold_out(self, iid: int) -> bool:
        return (iid == GUN_UP and self.gun_level >= LEVELS) or (iid == KNIFE_UP and self.knife_level >= LEVELS)

    # ---------------------------------------------------------------- helpers
    def _u32(self, a: int) -> int:
        return struct.unpack("<I", self.b.conn.read_bytes(a, 4))[0]

    def _unlock_bit(self, flags: int, n: int, on: Optional[bool] = None) -> bool:
        a, m = flags + UNLOCK_FLAGS + n // 8, 1 << (n % 8)
        v = self.b.conn.read_bytes(a, 1)[0]
        if on is not None:
            new = v | m if on else v & ~m
            if new != v:
                self.b.conn.write_bytes(a, bytes([new]))
        return bool(v & m)

    def _kill_bit(self, flags: int, on: Optional[bool] = None) -> bool:
        from .stalker import KILL_FLAGS
        a = flags + KILL_FLAGS
        v = self.b.conn.read_bytes(a, 1)[0]
        if on is not None:
            new = v | 1 if on else v & ~1
            if new != v:
                self.b.conn.write_bytes(a, bytes([new]))
        return bool(v & 1)

    def _snapshot(self, inv: int, flags: int) -> dict:
        from . import hd_versions as hv
        from ..game_data import EQUIPPED_SLOT_OFFSET, SEED_TAG_SLOT
        conn = self.b.conn
        return {
            "inv": conn.read_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, hv.INVENTORY_SLOT_COUNT * 8).hex(),
            "equipped": conn.read_bytes(inv + EQUIPPED_SLOT_OFFSET, 8).hex(),
            "box": conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, SEED_TAG_SLOT * 8).hex(),
            # daggers / stun gun charges (TessarionAM 15:52: "not sure on defensive items")
            "defense": {str(i): struct.unpack("<i", conn.read_bytes(inv + off, 4))[0]
                        for i, off in hv.DEFENSE_COUNT_OFFSETS.items()},
            "unlock": self._unlock_bit(flags, LOCK_FLAG),
            "kill0": self._kill_bit(flags),
        }

    def box_is_shop(self, inv: int) -> bool:
        """The item box holds exactly the shop's items (in any order): the game is in the mode."""
        from . import hd_versions as hv
        raw = self.b.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, len(SHOP) * 8 + 8)
        ids = [struct.unpack_from("<i", raw, i * 8)[0] for i in range(len(SHOP) + 1)]
        shop = sorted(i for i, _q, _p, _n in SHOP)
        return ids[-1] == 0 and sorted(x for x in ids[:-1]) == shop

    def looks_like_loadout(self, inv: int) -> bool:
        """Jill holds nothing but a Handgun (the mode's loadout)."""
        from . import hd_versions as hv
        raw = self.b.conn.read_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, hv.INVENTORY_SLOT_COUNT * 8)
        ids = [struct.unpack_from("<i", raw, i * 8)[0] for i in range(hv.INVENTORY_SLOT_COUNT)]
        return HANDGUN in ids and all(i in (0, HANDGUN, HANDGUN_MAGAZINE, COMBAT_KNIFE) for i in ids)

    def restore(self, inv: int, flags: int, snap: dict):
        """Put Jill's inventory, equipped weapon and item box back as they were (also used after a
        client restart in the middle of the mode)."""
        from . import hd_versions as hv
        from ..game_data import EQUIPPED_SLOT_OFFSET
        conn = self.b.conn
        conn.write_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, bytes.fromhex(snap["inv"]))
        conn.write_bytes(inv + EQUIPPED_SLOT_OFFSET, bytes.fromhex(snap["equipped"]))
        conn.write_bytes(inv + hv.ITEM_BOX_OFFSET, bytes.fromhex(snap["box"]))
        for i, off in hv.DEFENSE_COUNT_OFFSETS.items():
            if str(i) in snap.get("defense", {}):
                conn.write_bytes(inv + off, struct.pack("<i", int(snap["defense"][str(i)])))
        self._unlock_bit(flags, LOCK_FLAG, bool(snap.get("unlock")))
        self._kill_bit(flags, bool(snap.get("kill0")))

    def _set_locks(self, on: bool):
        locks = self.b.horde_locks
        locks.clear()
        if on:
            for dest in MAIN_HALL_DESTS:
                locks[f"{MAIN_HALL:x}->{dest:x}"] = (LOCK_TYPE, LOCK_FLAG)

    def _models(self, on: bool):
        from .stalker import shared_lists
        shared_lists(self.b.conn).set_owner_extra("horde", {MAIN_HALL: MODELS + [BOSS_MODELS[self.boss]]} if on else {})
        self._shop_names(on)

    def _shop_names(self, on: bool):
        """In the box everything has its price behind its name; the three items that stand for something else are called
        what they are."""
        from .item_names import ItemNames
        if self.names is None or self.names.conn is not self.b.conn:
            self.names = ItemNames(self.b.conn)
        names = {iid: f"{name}: " + ("sold out" if self._sold_out(iid) else str(self._price(iid, price)))
                 for iid, _q, price, name in SHOP} if on else {}
        try:
            self.names.set(names)
        except Exception:
            log.debug("Main Hall defence: the shop's names failed", exc_info=True)

    def _jump_main_hall(self) -> bool:
        try:
            return bool(self.b._get_jumper().arm(MAIN_HALL, DINING_ROOM))
        except Exception as exc:
            log.warning("Main Hall defence: the room reload failed (%s).", exc)
            return False

    # ---------------------------------------------------------------- start / stop
    def door_used(self, inv: int, flags: int, now: float):
        """The front door's message opened (bridge: message opened in the Main Hall at the door). It asks first: a
        second use within DOOR_AGAIN seconds starts or leaves. Between rounds the first use starts the next one."""
        if self.stage not in ("idle", "running"):
            return
        again = self.door_at is not None and now - self.door_at <= DOOR_AGAIN
        self.door_at = None if again else now
        if again:
            if self.stage == "idle":
                self._start(inv, flags, now)
            else:
                self.leave(inv, flags, "You left the Main Hall defence.")
        elif self.stage == "idle":
            self.b.notices.append("Use the front door again to start the Main Hall defence.")
        elif self.on_break():
            self.next_spawn = self.clock
            self.b.notices.append(f"Round {self.wave} starts now! Use the front door again to leave instead.")
        else:
            self.b.notices.append("Use the front door again to leave the Main Hall defence.")

    def _start(self, inv: int, flags: int, now: float):
        b = self.b
        if self.box_is_shop(inv):
            # never save over slot 8 / take a copy while the game still holds the mode's items
            # (2026-12-20 12:46:57: that is how TessarionAM's real items were lost)
            log.warning("Main Hall defence: not starting - the item box is still the shop.")
            return
        self.boss = self.rng.choice(sorted(BOSS_MODELS))
        snap = self._snapshot(inv, flags)
        b.state.horde = snap
        b.state.horde_backups = (list(getattr(b.state, "horde_backups", [])) + [dict(snap, time=time.time())])[-3:]
        b.state_file.save(b.state)
        saver = b._ensure_hook()
        if b.autosave_slot is not None and saver is not None:
            try:
                saver.request(b.autosave_slot)
                self.stage, self.since = "saving", now
                log.info("Main Hall defence: saving to slot %d first.", b.autosave_slot + 1)
                b.notices.append("Main Hall defence: saving first...")
                return
            except Exception as exc:
                log.warning("Main Hall defence: autosave didn't start (%s) - going on without it.", exc)
        self._reload(now)

    def _reload(self, now: float):
        self._models(True)
        self._set_locks(True)
        if not self._jump_main_hall():
            self._abort("the Main Hall couldn't be reloaded")
            return
        self.stage, self.since = "reloading", now
        log.info("Main Hall defence: reloading the Main Hall with the zombie models.")

    def _abort(self, why: str):
        log.warning("Main Hall defence stopped: %s.", why)
        self.b.notices.append(f"Main Hall defence stopped: {why}.")
        inv, flags = self.b.cur_inv, self.b._ptr(self.b.flags_ptr)
        snap = self.b.state.horde
        if snap and inv and flags:
            self.restore(inv, flags, snap)
        self._end()

    def _end(self):
        self._models(False)
        self._set_locks(False)
        self.b.state.horde = None
        self.b.state_file.save(self.b.state)
        self.stage, self.alive, self.pending, self.woken = "idle", {}, None, set()
        self.probes = {}
        self.points = self.wave = self.to_spawn = 0

    def leave(self, inv: int, flags: int, note: str):
        snap = self.b.state.horde
        if snap:
            self.restore(inv, flags, snap)
        log.info("Main Hall defence over: wave %d, %d kills, %d points.", self.wave, self.kills, self.points)
        self.b.notices.append(note)
        self._show_results()
        self._end()
        self._jump_main_hall()                 # the room comes back without its enemies

    def died(self):
        """Jill died in the mode: no DeathLink; the autosave loads (the bridge arms autoload)."""
        log.info("Main Hall defence: Jill died on wave %d (%d kills, %d points).", self.wave, self.kills,
                 self.points)
        self._show_results()
        self.b.state.horde = None              # the save that loads has everything as it was
        self.b.state_file.save(self.b.state)
        self._models(False)
        self._set_locks(False)
        self.stage, self.alive, self.pending, self.woken = "idle", {}, None, set()

    # ---------------------------------------------------------------- every tick
    def tick(self, inv: int, flags: int, number: Optional[int], jill, now: float):
        if self.stage == "saving":
            result = self.b.autosaver.poll() if self.b.autosaver else 0
            if result is None and now - self.since < SAVE_TIMEOUT:
                return
            if result == 0:
                self.b.state.autosave_made = True
                log.info("Main Hall defence: saved.")
            else:
                log.warning("Main Hall defence: the save didn't finish (%s) - going on without it.", result)
            self._reload(now)
            return
        if self.stage == "reloading":
            from .room_jump import JUMPED
            j = self.b.jumper
            flag = j.flag() if j is not None else JUMPED
            if flag == JUMPED and number == MAIN_HALL:
                j.cancel()
                self.since = now
                self.stage = "settling"
            elif now - self.since > RELOAD_TIMEOUT:
                self._abort("the Main Hall didn't reload")
            return
        if self.stage == "settling":
            if now - self.since < 1.5:
                return
            self._begin(inv, flags, now)
            return
        if self.stage == "running":
            if number != MAIN_HALL:
                # Jill left (another mod, a trap...): end the mode cleanly
                self.leave(inv, flags, "Main Hall defence ended (Jill left the hall).")
                return
            self._unlock_bit(flags, LOCK_FLAG, False)
            before, self._tick_at = self._tick_at, now
            if self.b._box_ui_open() or self.b._game_paused():
                self._shop_tick(inv)
                return
            if before is not None:
                self.clock += max(now - before, 0.0)
            self._run(inv, flags, jill, self.clock)

    def _begin(self, inv: int, flags: int, now: float):
        from . import hd_versions as hv
        from ..game_data import EQUIPPED_SLOT_OFFSET, SEED_TAG_SLOT
        conn = self.b.conn
        slots = (struct.pack("<ii", HANDGUN, HANDGUN_ROUNDS) + struct.pack("<ii", HANDGUN_MAGAZINE, SPARE_ROUNDS)
                 + struct.pack("<ii", COMBAT_KNIFE, 1) + bytes(8 * (hv.INVENTORY_SLOT_COUNT - 3)))
        conn.write_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, slots)
        conn.write_bytes(inv + EQUIPPED_SLOT_OFFSET, bytes(8))
        for off in hv.DEFENSE_COUNT_OFFSETS.values():           # no daggers / stun gun in the mode
            conn.write_bytes(inv + off, struct.pack("<i", 0))
        conn.write_bytes(inv + hv.ITEM_BOX_OFFSET, bytes(SEED_TAG_SLOT * 8))   # the box is the shop
        self._restock(inv)
        self.points, self.wave, self.kills = START_POINTS, 0, 0
        self.stage = "running"
        self.clock, self._tick_at, self.last_spots, self.hp = now, now, [], {}
        self.began, self.door_at = now, None
        self.gun_level = self.knife_level = 0
        self.insta_until, self.stats = 0.0, new_stats()
        self._pos = self._jill_hp = self._rounds = None
        self._next_wave(self.clock)
        log.info("Main Hall defence started.")
        self.b.notices.append("Main Hall defence! Equip the Handgun (you have a knife too).")
        self.b.notices.append(SHOP_TEXT)

    def _next_wave(self, now: float):
        if self.wave:
            self._earn(ROUND_POINTS)
        self.wave += 1
        self.last_kill = now
        self.queue = wave_kinds(self.wave, self.rng, self.boss)
        self.to_spawn = self.round_size = len(self.queue)
        self.next_spawn = now + (WAVE_BREAK if self.wave > 1 else 4.0)
        log.info("Main Hall defence: round %d (%d enemies).", self.wave, self.to_spawn)
        # a big round number in the middle of the screen (TessarionAM 16:07: a visual indicator)
        self.b.notices.append((f"Round {self.wave}" + {"dogs": ": Dogs", "boss": ": Boss"}.get(round_kind(self.wave), ""),
                               "banner"))

    def _run(self, inv: int, flags: int, jill, now: float):
        from .stalker import HP
        self._shop_tick(inv)
        held = self._held(inv)
        self._watch_jill(jill, held)
        saver = self.b.autosaver
        # a spawn on its way
        if self.pending is not None:
            if saver is None:
                self.pending = None
            elif saver.call_done():
                obj = saver.call_result()
                kind = self.pending[1]
                self.pending = None
                if obj:
                    self.alive[obj] = (KINDS[kind][3], now, kind)
                    self.hp.pop(obj, None)
                    self.__dict__.setdefault("woken", set()).discard(obj)      # an address used before
                    self._probe(obj, kind, jill, now, first=True)
                    log.info("Main Hall defence: %s in (%d alive, %d still to come).", kind,
                             len(self.alive), self.to_spawn - 1)
                    self.to_spawn -= 1
                    if self.queue:
                        self.queue.pop(0)
            elif now - self.pending[0] > 20:
                self.pending = None
        # kills
        for obj in list(self.alive):
            try:
                hp = struct.unpack("<i", self.b.conn.read_bytes(obj + HP, 4))[0]
                gone = not self._is_enemy(obj)
            except Exception:
                hp, gone = 0, True
            if not gone:
                self._probe(obj, self.alive[obj][2], jill, now)
                self._wake(obj, now)
                hp = self._hit(obj, hp, held)
            elif self.hp.get(obj) and not self.hp[obj][1]:
                # gone without a scratch: the game took it away, nobody killed it. No points; another one comes
                kind = self.alive.pop(obj)[2]
                self._probe_end(obj, "gone unhurt")
                self.queue.append((kind, False))
                self.to_spawn += 1
                log.info("Main Hall defence: a %s vanished unhurt - another one comes.", kind)
                continue
            if gone or hp <= 0:
                self._probe_end(obj, "gone" if gone else f"HP {hp}")
                points, _since, kind = self.alive.pop(obj)
                if held in KNIVES:
                    points = max(points, KNIFE_KILL)
                    self.stats["knife"] += 1
                elif not gone and KINDS[kind][0] == ZOMBIE and self._state(obj) == HEADSHOT_STATE:
                    points += HEADSHOT_BONUS
                    self.stats["headshots"] += 1
                    log.info("Main Hall defence: headshot (+%d).", HEADSHOT_BONUS)
                self._kill_bit(flags, False)
                self.kills += 1
                self.stats["kinds"][KINDS[kind][0]] = self.stats["kinds"].get(KINDS[kind][0], 0) + 1
                self._earn(points)
                self.last_kill = now
                self._drop(inv, now)
                log.info("Main Hall defence: %s killed (+%d, %d points).", kind, points, self.points)
            elif now - self.alive[obj][1] > STUCK_AFTER and now - self.last_kill > STUCK_AFTER:
                # out of reach somewhere: it stays, but the round goes on without it
                _p, _since, kind = self.alive.pop(obj)
                self._probe_end(obj, "out of reach")
                log.warning("Main Hall defence: a %s couldn't be reached for %d s - the round goes on "
                            "without it.", kind, STUCK_AFTER)
        if self.pending is not None:
            return
        if self.to_spawn <= 0 and not self.alive:
            self._next_wave(now)
            return
        if self.to_spawn > 0 and len(self.alive) < max_alive(self.wave) and now >= self.next_spawn:
            self._spawn(flags, jill, now)

    # ---------------------------------------------------------------- points, damage, drops
    def _earn(self, points: int):
        self.points += points
        self.stats["earned"] += points

    def _held(self, inv: int) -> int:
        from ..game_data import EQUIPPED_SLOT_OFFSET
        return struct.unpack("<i", self.b.conn.read_bytes(inv + EQUIPPED_SLOT_OFFSET, 4))[0]

    def _set_hp(self, obj: int, hp: int):
        from .stalker import HP
        self.b.conn.write_bytes(obj + HP, struct.pack("<i", hp))

    def _hit(self, obj: int, hp: int, held: int) -> int:
        """Its health now: the round's when it is new, less a better weapon's share after a hit."""
        kind = self.alive[obj][2]
        boss = kind in BOSS_MODELS
        if obj not in self.hp:                           # [health last seen, was it ever hurt]
            if hp > 0:
                hp = (zombie_health(self.wave) if KINDS[kind][0] == ZOMBIE and not KINDS[kind][2]
                      else int(hp * min(2.0, 1 + 0.05 * max(0, self.wave - HEALTH_FROM + 1))))
                self._set_hp(obj, hp)
            self.hp[obj] = [hp, False]
            return hp
        last = self.hp[obj][0]
        if hp < last:
            self.hp[obj][1] = True
            self._earn(HIT_POINTS)
            self.stats["hits"][held] = self.stats["hits"].get(held, 0) + 1
            level = self.knife_level if held in KNIVES else self.gun_level
            if hp > 0 and level:
                hp = max(1, hp - int((last - hp) * UPGRADE * level * (2 if held in KNIVES else 1)))
                self._set_hp(obj, hp)
        if hp > 1 and not boss and self.clock < self.insta_until:
            hp = 1                                       # the next hit does it
            self._set_hp(obj, hp)
        self.hp[obj][0] = hp
        return hp

    def _drop(self, inv: int, now: float):
        if self.rng.random() >= DROP_CHANCE:
            return
        self.stats["drops"] += 1
        if self.rng.random() < 0.5:
            self._max_ammo(inv)
            self.b.notices.append(("Max Ammo", "banner"))
        else:
            self.insta_until = now + INSTA_KILL_SECONDS
            self.b.notices.append(("Insta-Kill", "banner"))

    def _weapon(self):
        """The gun in Jill's hands, as the game's object."""
        try:
            return next((o for _l, o, name, state in self.b.game_units() if name.startswith("uWep") and state not in (3, 4)),
                        0)
        except Exception:
            return 0

    def _max_ammo(self, inv: int):
        """Every gun she has full, and spare rounds for each."""
        from . import hd_versions as hv
        from ..game_data import EQUIPPED_SLOT_OFFSET
        conn, base = self.b.conn, inv + hv.INVENTORY_SLOTS_OFFSET
        slots = self._inventory(inv)
        guns = [i for i, _q in slots if i in AMMO_OF]
        for k, (iid, qty) in enumerate(slots):
            if iid in AMMO_OF and qty < AMMO_OF[iid][0]:
                slots[k] = (iid, AMMO_OF[iid][0])
        for gun in dict.fromkeys(guns):
            _most, ammo, spare = AMMO_OF[gun]
            k = next((k for k, (i, _q) in enumerate(slots) if i == ammo), None) if ammo else -1
            if k is None:
                k = next((k for k, (i, _q) in enumerate(slots) if not i), None)
            if k is not None and k >= 0:
                slots[k] = (ammo, max(spare, slots[k][1] if slots[k][0] == ammo else 0))
        conn.write_bytes(base, b"".join(struct.pack("<ii", *x) for x in slots))
        held = self._held(inv)
        if held in AMMO_OF:
            most = AMMO_OF[held][0]
            conn.write_bytes(inv + EQUIPPED_SLOT_OFFSET + 4, struct.pack("<i", most))
            gun = self._weapon()
            if gun:
                conn.write_bytes(gun + WEAPON_ROUNDS, struct.pack("<i", most))
                self._rounds = (gun, most)
        log.info("Main Hall defence: Max Ammo.")

    def _watch_jill(self, jill, held: int):
        """For the results only: how far she ran, shots fired, hits taken."""
        try:
            if jill and self._pos:
                step = math.dist(jill, self._pos)
                if step < 200:
                    self.stats["metres"] += step / 100
            self._pos = jill
            hp = getattr(self.b, "last_hp", None)
            if hp is not None and self._jill_hp is not None and hp < self._jill_hp:
                self.stats["taken"] += 1
            self._jill_hp = hp
            gun = self._weapon() if held in AMMO_OF else 0
            rounds = (gun, struct.unpack("<i", self.b.conn.read_bytes(gun + WEAPON_ROUNDS, 4))[0]) if gun else None
            if rounds and self._rounds and rounds[0] == self._rounds[0] and 0 < self._rounds[1] - rounds[1] <= 3:
                self.stats["shots"] += self._rounds[1] - rounds[1]
            self._rounds = rounds
        except Exception:
            log.debug("Main Hall defence: watching Jill failed", exc_info=True)

    # ---------------------------------------------------------------- results
    def _best_file(self):
        from pathlib import Path
        path = getattr(self.b.state_file, "path", None)
        return Path(str(path)).parent / "main_hall_defence.json" if path else None

    def _show_results(self):
        """(title, [(what, value)]) for the overlay; the best run so far is kept over all seeds."""
        import json
        if not self.wave:
            return
        best, path = {}, self._best_file()
        try:
            best = json.loads(path.read_text(encoding="utf-8")) if path else {}
        except (OSError, ValueError):
            pass
        s, now = self.stats, [self.wave, self.kills]
        record = now > list(best.get("run", [0, 0]))
        if record and path:
            try:
                path.write_text(json.dumps({"run": now}), encoding="utf-8")
            except OSError:
                pass
        minutes, seconds = divmod(int(self.clock - self.began), 60)
        rows = [("Round", str(self.wave)),
                ("Kills", str(self.kills)),
                ("Headshots", str(s["headshots"])),
                ("Knife kills", str(s["knife"])),
                ("Points earned", str(s["earned"])),
                ("Points spent", str(s["spent"])),
                ("Shots fired", str(s["shots"])),
                ("Times hurt", str(s["taken"])),
                ("Time", f"{minutes}:{seconds:02d}"),
                ("Distance run", f"{s['metres']:.0f} m")]
        if s["hits"]:
            rows.append(("Favourite weapon", NAMES.get(max(s["hits"], key=s["hits"].get), "Bare hands")))
        dogs = s["kinds"].get(CERBERUS, 0)
        if dogs:
            rows.append(("Bad dogs", str(dogs)))
        rows.append(("Best run", "This one!" if record else "Round {}, {} kills".format(*best["run"])))
        self.results = ("Main Hall defence", rows)

    # ---------------------------------------------------------------- research probe
    def _probe_read(self, obj: int):
        raw = self.b.conn.read_bytes(obj + PROBE_START, PROBE_LEN)
        x, y = struct.unpack("<ff", self.b.conn.read_bytes(obj + 0x40, 8))
        z, = struct.unpack("<f", self.b.conn.read_bytes(obj + 0x48, 4))
        return raw, (x, y, z)

    def _state(self, obj: int) -> Optional[int]:
        try:
            return struct.unpack("<i", self.b.conn.read_bytes(obj + ZSTATE, 4))[0]
        except Exception:
            return None

    def _wake(self, obj: int, now: float) -> None:
        """Make a fresh zombie come for Jill straight away, and never forget her (see ZSTATE)."""
        woken = self.__dict__.setdefault("woken", set())
        entry = self.alive.get(obj)
        if entry is None or KINDS[entry[2]][0] != ZOMBIE or KINDS[entry[2]][2] or now - entry[1] < WAKE_AFTER:
            return                                       # (a Crimson Head, set 10, runs at her by itself)
        try:
            conn = self.b.conn
            action, state = struct.unpack("<ii", conn.read_bytes(obj + ZSTATE - 4, 8))
            if action != 1 or state not in (0, 1):
                return                                   # hit, down, biting...: the game's business
            fl = struct.unpack("<I", conn.read_bytes(obj + ZFLAGS, 4))[0]
            conn.write_bytes(obj + ZMEMORY, LONG)
            conn.write_bytes(obj + ZFORGETS, LONG)
            if not fl & ZAWARE:
                conn.write_bytes(obj + ZFLAGS, struct.pack("<I", fl | ZAWARE))
            if state == 0:
                conn.write_bytes(obj + ZSTATE, ZWALKING)
                if obj not in woken:
                    woken.add(obj)
                    log.info("Main Hall defence: %s set to come for Jill.", entry[2])
        except Exception as exc:
            log.warning("Main Hall defence: couldn't wake a %s (%s).", entry[2], exc)

    def _probe(self, obj: int, kind: str, jill, now: float, first: bool = False):
        try:
            p = self.probes.get(obj)
            if not first and (p is None or now - p["t"] < PROBE_EVERY or p["lines"] >= PROBE_MAX_LINES):
                return
            raw, pos = self._probe_read(obj)
            dist = (math.hypot(pos[0] - jill[0], pos[2] - jill[2]) if jill else -1.0)
            if first:
                self.probes[obj] = {"t": now, "t0": now, "raw": raw, "spawn": raw, "pos": pos,
                                    "count": {}, "lines": 0, "kind": kind}
                probe_log.info("Probe %x %s spawn at (%.0f, %.0f, %.0f), %.0f from Jill: %s", obj, kind,
                               *pos, dist, raw.hex())
                return
            changes = []
            for off in range(0, PROBE_LEN, 4):
                old, new = p["raw"][off:off + 4], raw[off:off + 4]
                if old != new:
                    n = p["count"][off] = p["count"].get(off, 0) + 1
                    if n <= PROBE_NOISY:
                        changes.append(f"+{PROBE_START + off:x} {old.hex()}->{new.hex()}")
            p.update(t=now, raw=raw, pos=pos)
            if changes:
                p["lines"] += 1
                probe_log.info("Probe %x %s t+%.1f at (%.0f, %.0f, %.0f), %.0f from Jill: %s", obj, kind,
                               now - p["t0"], *pos, dist, " ".join(changes))
        except Exception:
            log.debug("Probe read failed.", exc_info=True)

    def _probe_end(self, obj: int, why: str):
        p = self.probes.pop(obj, None)
        if p is None:
            return
        try:
            raw = self._probe_read(obj)[0]
        except Exception:
            raw = p["raw"]
        diff = [f"+{PROBE_START + off:x} {p['spawn'][off:off + 4].hex()}->{raw[off:off + 4].hex()}"
                for off in range(0, PROBE_LEN, 4) if p["spawn"][off:off + 4] != raw[off:off + 4]]
        probe_log.info("Probe %x %s end (%s): %s | vs spawn: %s", obj, p["kind"], why, raw.hex(), " ".join(diff))

    # ---------------------------------------------------------------- the shop (item box)
    def _shop_slots(self, inv: int) -> List[Tuple[int, int]]:
        """The box: the shop's own things and what was put in. (A sort keeps them in front.)"""
        from . import hd_versions as hv
        n = len(SHOP) + ROOM_TO_SELL
        raw = self.b.conn.read_bytes(inv + hv.ITEM_BOX_OFFSET, n * 8)
        return [x for x in struct.iter_unpack("<ii", raw) if x[0] > 0]

    def _inventory(self, inv: int) -> List[Tuple[int, int]]:
        from . import hd_versions as hv
        raw = self.b.conn.read_bytes(inv + hv.INVENTORY_SLOTS_OFFSET, hv.INVENTORY_SLOT_COUNT * 8)
        return [struct.unpack_from("<ii", raw, i * 8) for i in range(hv.INVENTORY_SLOT_COUNT)]

    def _restock(self, inv: int):
        from . import hd_versions as hv
        data = b"".join(struct.pack("<ii", i, q) for i, q, _p, _n in SHOP)
        self.b.conn.write_bytes(inv + hv.ITEM_BOX_OFFSET, data + bytes(8 * ROOM_TO_SELL))
        self._shop_names(True)

    def _shop_tick(self, inv: int):
        """The box screen is only read while it's open; what was taken is paid for (or handed back)
        once it closes, and then the shop is full again."""
        is_open = self.b._box_ui_open()
        if is_open and not self.box_open:
            self.box_open = True
            self.box_before = (self._inventory(inv), self._shop_slots(inv))
            self.b.notices.append(SHOP_TEXT)
            return
        if is_open or not self.box_open:
            return
        self.box_open = False
        before_inv, before_shop = self.box_before
        now_inv, now_shop = self._inventory(inv), self._shop_slots(inv)
        # 2026-12-18 17:31: matched by item id, never by slot - a box sort (or the game) moving the
        # slots charged Shotgun Shells at the Grenade Shells price and let some items go free.
        out, sold, odd = self._basket(before_shop, now_shop)
        bought, refused = [], []
        for _iid, points, _name in sold:
            self.points += points
        for iid, amount in odd:
            self._give_back(inv, iid, amount)
        for iid, cost, name in out:
            now_inv = self._inventory(inv)
            if self._sold_out(iid) or self.points < self._price_now(iid, cost):
                refused.append(name)
                self._hand_back(inv, iid, before_inv, now_inv)
                continue
            cost = self._price_now(iid, cost)
            self.points -= cost
            self.stats["spent"] += cost
            bought.append(f"{name} (-{cost})")
            if iid in SPECIALS:                         # not a thing to carry: out of the inventory, and done
                self._hand_back(inv, iid, before_inv, now_inv)
                self._special(inv, iid)
        self._restock(inv)
        if sold:
            text = ", ".join(f"{name} (+{points})" for _i, points, name in sold)
            log.info("Main Hall defence shop: sold %s; %d points now.", text, self.points)
            self.b.notices.append("Sold " + text)
        if bought:
            log.info("Main Hall defence shop: bought %s; %d points left.", ", ".join(bought), self.points)
            self.b.notices.append("Bought " + ", ".join(bought))
        if refused:
            log.info("Main Hall defence shop: not enough points for %s.", ", ".join(refused))
            self.b.notices.append(f"Not enough points for {', '.join(refused)} - put back.")

    def _price_now(self, iid: int, cost: int) -> int:
        """An upgrade taken twice in one visit: the second one costs more."""
        return next(self._price(i, p) for i, _q, p, _n in SHOP if i == iid) if iid in SPECIALS else cost

    def _give_back(self, inv: int, iid: int, amount: int):
        """What the shop doesn't buy (the knife, mixed herbs) goes back to Jill."""
        from . import hd_versions as hv
        for k, (cur, _q) in enumerate(self._inventory(inv)):
            if cur <= 0:
                self.b.conn.write_bytes(inv + hv.INVENTORY_SLOTS_OFFSET + k * 8, struct.pack("<ii", iid, amount))
                self.b.notices.append("The shop doesn't buy that - it's back in your inventory.")
                return
        self.points += NO_SALE
        self.b.notices.append(f"No room to give it back: {NO_SALE} points for it.")

    def _special(self, inv: int, iid: int):
        if iid == MAX_AMMO:
            self._max_ammo(inv)
        elif iid == GUN_UP:
            self.gun_level += 1
        else:
            self.knife_level += 1

    def _hand_back(self, inv: int, iid: int, before, now):
        """Take back from the inventory a stack of `iid` that wasn't there when the box opened."""
        from . import hd_versions as hv
        for k, (was, cur) in enumerate(zip(before, now)):
            if cur[0] == iid and cur != was:
                # the slot goes back to what it held (empty, or her smaller stack it was added to)
                self.b.conn.write_bytes(inv + hv.INVENTORY_SLOTS_OFFSET + k * 8, struct.pack("<ii", *was))
                return

    def _is_enemy(self, obj: int) -> bool:
        cls = self.b.enemy_class_of(obj)
        return bool(cls) and cls.startswith("uEm")

    def _spawn(self, flags: int, jill, now: float):
        from .stalker import Spawner
        saver = self.b._ensure_hook()
        if saver is None or not saver.call_ready() or not self.queue:
            return
        if self.spawner is None or self.spawner.conn is not self.b.conn:
            self.spawner = Spawner(self.b.conn)
        kind, upstairs = self.queue[0]
        type_id, variant, set_no, _points = KINDS[kind]
        spots = UPPER_SPOTS if upstairs else GROUND_SPOTS
        free = [s for s in spots if s not in self.last_spots] or spots      # not all through one door
        spot = pick_spot(jill, free, self.rng)
        self.last_spots = (self.last_spots + [spot])[-2:]
        (x, y, z), ang = spot
        log.debug("Main Hall defence: %s at (%.0f, %.0f, %.0f).", kind, x, y, z)
        holder = self.spawner.prepare(type_id, (x, y, z), ang, variant=variant, set_no=set_no)
        self._kill_bit(flags, False)
        saver.request_call("spawn_entry", holder, (0, 0), in_control=True)
        self.pending = (now, kind)
        self.next_spawn = now + SPAWN_GAP
