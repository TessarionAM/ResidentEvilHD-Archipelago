"""
Archipelago client for Resident Evil HD Remaster (Steam).

Start it from the Archipelago Launcher ("Resident Evil HD Remaster Client"),
connect to the server, and play. It:
  * sends a check whenever you pick up a detected pickup, a map, or enter a room for
    the first time (and takes the vanilla item back out of your inventory);
  * puts every item you receive into the item box (ammo stacks); the Lock Pick goes to its
    hidden slot, the Book of Curses and starting items straight to Jill; traps hit Jill;
  * remembers what it delivered (and keeps a record in box slot 256 so loading an older
    save re-sends exactly what that save is missing) - nothing is lost or doubled;
  * Death Link and door skip, if switched on.

Commands (type in the client):
  /status            what the client knows right now
  /delivered         list received items and which were delivered
  /redeliver N       deliver again from item N (normally automatic after a reload)
  /learned           pickups the client learned while you played (become checks after an update)
  /overlay on|off    on-screen messages
  /doorskip on|off   skip door animations
  /borderless on|off borderless fullscreen (game in Windowed mode; messages stay visible)
  /sortbox [on|off]  sort the item box now (keys first, stacks merged); on|off = automatically
  /box               what's arrived in the item box since you last stood by one
  /keys              key items you've received and whether they're in the game yet
  /tracker on|off    show/hide the Tracker and Key Map tabs
  /inlogic (/stuck)  checks you can reach right now with the items you have
  /autosave          save to the autosave slot now (in a save room; option autosave)
  /autoload [on|off] after a death, load the autosave by itself (needs autosave); no word = status
  /escaped           backup: tell the server you finished (normally automatic)
"""

import asyncio
import time
from pathlib import Path

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, logger, server_loop
from NetUtils import ClientStatus, SlotType

from ..game_data import DELIVERY_QUANTITY, GOAL_ROOM_NUMBER, ROOM_NUMBERS
ROOM_NAME_OF = {nb: name for name, nb in ROOM_NUMBERS.items()}
# Game rooms that aren't rooms in the world's logic (2026-11-15: the Key Map showed no name there).
ROOM_NAME_OF.setdefault(0x200, "Kitchen Elevator")
from ..items import item_table, RETIRED_ITEMS
from ..locations import all_location_ids
from .game_bridge import EFFECT_ITEMS, FUN_TRAPS, STARS_EMBLEM, WRONG_DOOR, EndingWatcher, GameBridge, ResultGoalWatcher, RocketGoalWatcher, Incoming, StateFile
from .held_traps import HeldTraps
from .hd_delivery import Journal
from .overlay import Overlay, item_colour, message_parts
from ..game_data import AMMO_IDS, ammo_amount, ammo_key
from ..items import item_table as _items
from ..options import AMMO_NAMES
ITEM_NAME_OF = {d.game_id: n for n, d in _items.items() if d.game_id is not None}

GAME = "Resident Evil HD Remaster"
ITEM_ID_TO_GAME_ID = {data.code: data.game_id for data in item_table.values()}
LOCATION_NAME_TO_ID = dict(all_location_ids)
from ..data import EXTRA_CHECKS as _EXTRA
NOTE_CHECKS = frozenset(e[2] for e in _EXTRA if e[0] in ("map", "file"))
LOCATION_ID_TO_NAME = {v: k for k, v in LOCATION_NAME_TO_ID.items()}
MAP_IDS = frozenset(LOCATION_NAME_TO_ID[e[2]] for e in _EXTRA if e[0] == "map" and e[2] in LOCATION_NAME_TO_ID)
NOTE_IDS = frozenset(LOCATION_NAME_TO_ID[n] for n in NOTE_CHECKS if n in LOCATION_NAME_TO_ID)      # maps and files


def item_quantity(name: str):
    """How many of this item one delivery gives (e.g. Shotgun Shells -> 6), for messages."""
    data = item_table.get(name)
    return DELIVERY_QUANTITY.get(data.game_id) if data and data.game_id is not None else None


RESEARCH_COMMANDS = ("learned", "boxdebug", "filtertest", "unitwatch", "probe", "flag", "files", "flagwatch", "horde", "where",
                     "enemywatch", "enemies", "modeltest", "spawntest", "stalker")


class RE1HDCommandProcessor(ClientCommandProcessor):
    def __init__(self, ctx):
        super().__init__(ctx)
        self._show_research(False)

    def _show_research(self, on: bool):
        every = type(self).commands
        self.commands = dict(every) if on else {k: v for k, v in every.items() if k not in RESEARCH_COMMANDS}

    def _cmd_research(self, setting: str = ""):
        """Commands for finding out how the game works and for tracking down bugs: /research on | off. Not needed to play,
        and some change the game, so keep a spare save."""
        if setting.lower() not in ("on", "off"):
            logger.info("Usage: /research on  or  /research off")
            return
        self._show_research(setting.lower() == "on")
        logger.info("Research commands: " + (", ".join("/" + c for c in RESEARCH_COMMANDS) if setting.lower() == "on" else "off"))

    def _cmd_status(self):
        """Show the game connection and delivery status."""
        ctx: RE1HDContext = self.ctx
        b = ctx.bridge
        logger.info(f"Game connected: {bool(b and b.conn)}")
        logger.info(f"Items received from server: {len(ctx.items_received)}")
        if b:
            logger.info(f"Items delivered into the game: {b.state.delivered}")
            if b.state.undeliverable:
                logger.info(f"Items that couldn't be delivered: {b.state.undeliverable}")
        logger.info(f"Checks sent: {len(ctx.checked_locations)} of {len(ctx.server_locations)}")
        if b:
            logger.info(f"Door skip: {'on' if b.door_skip else 'off'}   Borderless: {'on' if b.borderless else 'off'}   "
                        f"Autosave: {'slot ' + str(b.autosave_slot + 1) if b.autosave_slot is not None else 'off'}"
                        f"   Game-thread routine: {'ready' if b.autosaver else 'not installed'}")
            logger.info(b.autoload_status())

    def _cmd_delivered(self):
        """List received items and whether they've been delivered."""
        ctx: RE1HDContext = self.ctx
        done = ctx.bridge.state.delivered if ctx.bridge else 0
        for i, item in enumerate(ctx.incoming()):
            logger.info(f"{i:>3}: {'delivered' if i < done else 'waiting  '}  {item.label}")

    def _cmd_redeliver(self, index: str = ""):
        """After loading an OLDER save, deliver received items again starting from number N (see /delivered)."""
        ctx: RE1HDContext = self.ctx
        if not ctx.bridge or not index.isdigit():
            logger.info("Usage: /redeliver N   (N from /delivered)")
            return
        ctx.bridge.redeliver_from(int(index))
        logger.info(f"Will deliver again from item {int(index)}.")

    def _cmd_learned(self):
        """Show pickups the client has learned while you played (they become checks after an update)."""
        ctx: RE1HDContext = self.ctx
        if not ctx.bridge or not ctx.bridge.mapper:
            logger.info("Connect first.")
            return
        data = ctx.bridge.mapper.data
        for name, m in sorted(data["mappings"].items()):
            logger.info(f"  {name}: +{m['offset']:#x} bit {m['bit']} ({m['how']})")
        logger.info(f"{len(data['mappings'])} learned, {len(data['observations'])} waiting for elimination. "
                    f"Report learned_pickups.json (see the README) so they can become checks.")

    def _cmd_overlay(self, setting: str = ""):
        """Turn the on-screen messages over the game on or off: /overlay on | off"""
        ctx = self.ctx
        if setting.lower() not in ("on", "off"):
            logger.info(f"On-screen messages are {'on' if ctx.overlay.enabled else 'off'}. Use /overlay on or /overlay off.")
            return
        ctx.overlay.enabled = setting.lower() == "on"
        if ctx.overlay.enabled:
            ctx.overlay.start()
            ctx.overlay.show("On-screen messages on.")
        logger.info(f"On-screen messages {setting.lower()}.")

    def _cmd_doorskip(self, setting: str = ""):
        """Skip the door-opening animations: /doorskip on | off (no BhdTool needed)"""
        ctx = self.ctx
        if setting.lower() not in ("on", "off") or ctx.bridge is None:
            logger.info("Use /doorskip on or /doorskip off (after connecting).")
            return
        ctx.bridge.door_skip = setting.lower() == "on"
        logger.info(ctx.bridge.set_door_skip(ctx.bridge.door_skip))

    def _cmd_sortbox(self, setting: str = ""):
        """Sort the item box now (keys first, stacks merged). /sortbox auto on|off = also on entering a box room."""
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        if setting.lower() in ("on", "off"):
            b.box_auto_sort = setting.lower() == "on"
            logger.info(f"Automatic item box sort {setting.lower()}.")
            return
        logger.info(b.sort_box("by command"))

    def _cmd_shortcut(self, *words: str):
        """Key Map shortcut to a typewriter room: /shortcut <room>, e.g. /shortcut dining room. The
        next door Jill goes through takes her there (once she has visited it). The same again cancels it."""
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        from .shortcuts import LABELS, SHORTCUTS
        wanted = " ".join(words).strip().lower()
        name = next((n for n in SHORTCUTS if wanted in (n.lower(), LABELS.get(n, n).lower())), None)
        if name is None:
            logger.info("Use /shortcut <room>: " + ", ".join(n.lower() for n in SHORTCUTS))
            return
        logger.info(b.request_shortcut(name))

    def _cmd_itembox(self, setting: str = "", key: str = ""):
        """Open the item box wherever Jill is. /itembox key F1-F12|off = the hotkey (default F7).
        /itembox mode off|save_rooms|anywhere = change where it works, for this session."""
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        if setting.lower() == "mode":
            modes = {"off": 0, "save_rooms": 1, "anywhere": 2}
            if key.lower() not in modes:
                logger.info("Use /itembox mode off | save_rooms | anywhere (for this session).")
                return
            b.box_anywhere = modes[key.lower()]
            logger.info(f"Item box anywhere: {key.lower()} (until the client restarts).")
            return
        if setting.lower() == "key":
            from .window_mode import VK_CODES
            key = key.upper()
            if key == "OFF":
                b.box_hotkey = None
                logger.info("Item box hotkey off.")
            elif key in VK_CODES:
                b.box_hotkey = key
                logger.info(f"Item box hotkey: {key} (while the game window is in front).")
            else:
                logger.info("Use /itembox key F1..F12, or /itembox key off.")
            return
        logger.info(b.open_item_box())

    def _cmd_adopt(self):
        """The loaded save IS this seed's (the client thinks it isn't): mark it as this seed's."""
        if self.ctx.bridge is None:
            logger.info("Connect first.")
            return
        self.ctx.bridge.adopt_save = True
        logger.info("OK - the loaded save will be treated as this seed's. Its pickups count as checks.")

    def _cmd_bosses(self):
        """Boss Rush: which bosses are dead (read from the game)."""
        bridge = getattr(self.ctx, "bridge", None)
        if bridge is None or not bridge.boss_rush:
            logger.info("Boss Rush isn't on in this seed.")
            return
        if not bridge.bosses_dead:
            logger.info("Boss Rush: load your game first.")
            return
        for line in bridge.bosses_status():
            logger.info("  " + line)

    def _cmd_unstick(self):
        """Stuck after loading a save (camera fixed, no inventory, "Close the menu first")? Try this."""
        if self.ctx.bridge is None:
            logger.info("Connect first.")
            return
        logger.info(self.ctx.bridge.unstick())

    def _cmd_boxdebug(self, setting: str = ""):
        """Item box research log in the client log: /boxdebug on|off (off by default)."""
        if self.ctx.bridge is None:
            logger.info("Connect first.")
            return
        self.ctx.bridge.box_debug = setting.lower() != "off"
        logger.info(f"Box debug log {'on' if self.ctx.bridge.box_debug else 'off'}.")

    def _cmd_testtrap(self, *name: str):
        """Try a trap on yourself right now (nothing is sent anywhere): /testtrap Mirror Trap.
        The start of a name is enough (/testtrap 1996). Without a name it lists them.
        /testtrap substitute <screen trap> plays what a PC that can't show that trap would get."""
        from .game_bridge import EFFECT_ITEMS
        if name and name[0].lower() == "substitute":
            wanted = " ".join(name[1:]).strip().lower()
            screen = [n for n in sorted(SCREEN_TRAPS) if n.lower().startswith(wanted)] if wanted else []
            if len(screen) != 1 or self.ctx.bridge is None:
                logger.info("Use /testtrap substitute <name>, one of: " + ", ".join(sorted(SCREEN_TRAPS)))
                return
            substitute_screen_trap(self.ctx, screen[0], "Test")
            return
        wanted = " ".join(name).strip().lower()
        match = [n for n in sorted(EFFECT_ITEMS - {STARS_EMBLEM}) if n.lower() == wanted or n.lower().startswith(wanted)] if wanted else []
        if len(match) != 1:
            logger.info("Use /testtrap <name>, one of: " + ", ".join(sorted(EFFECT_ITEMS - {STARS_EMBLEM})))
            return
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        ok = b._apply_trap(Incoming(-1, None, f"{match[0]} from Test", trap=match[0]))
        logger.info(f"{match[0]}: {'done' if ok else 'not possible right now (is Jill in the game?)'}")

    def _cmd_filtertest(self, *args: str):
        """Test the game's own filters now: /filtertest motionblur | off"""
        b = self.ctx.bridge
        if b is None or b.conn is None:
            logger.info("Connect to the game first.")
            return
        f = b.filters()
        what = args[0].lower() if args else ""
        if what == "off":
            f.stop()
            logger.info("Filters: removing every test filter.")
        elif what == "motionblur":
            ok = f.start(what)
            logger.info("Filters: %s %s.", what, "requested" if ok else f"not possible ({f.error})")
        else:
            logger.info("Use /filtertest motionblur | off")

    def _cmd_unitwatch(self, setting: str = ""):
        """Research: log the game's units appearing and going, once a second (/unitwatch on | off)."""
        b = self.ctx.bridge
        if b is None or b.conn is None:
            logger.info("Connect to the game first.")
            return
        f = b.filters()
        if f.conn is None:
            f._ready()
        b.unit_watch.on = setting.lower() == "on"
        b.unit_watch.last = None
        logger.info("Unit watch %s.", "on" if b.unit_watch.on else "off")

    def _cmd_probe(self, setting: str = "on"):
        """Research (test build): /probe on | off - for 3 minutes logs weapons' ammo fields, the
        Tyrant's unit state and the game's state words, so the Samurai Edge / Tyrant fixes can be built."""
        b = self.ctx.bridge
        if b is None or b.conn is None:
            logger.info("Connect to the game first.")
            return
        f = b.filters()
        if f.conn is None:
            f._ready()
        if getattr(b, "game_probe", None) is None:
            logger.info("The probe isn't available yet - load your save first.")
            return
        if setting.lower() == "off":
            b.game_probe.stop()
            logger.info("Probe off.")
        else:
            b.game_probe.start()
            logger.info("Probe on for 3 minutes.")

    def _cmd_tracker(self, setting: str = ""):
        """Show or hide the Tracker and Key Map tabs: /tracker on | off"""
        ctx = self.ctx
        if setting.lower() not in ("on", "off"):
            logger.info(f"Tracker tabs are {'on' if ctx.tracker_enabled else 'off'}. Use /tracker on or /tracker off.")
            return
        ctx.tracker_enabled = setting.lower() == "on"
        if getattr(ctx, "ui", None) is not None and hasattr(ctx.ui, "show_trackers"):
            ctx.ui.show_trackers(ctx.tracker_enabled)
        logger.info(f"Tracker tabs {setting.lower()}.")

    def _cmd_gamemap(self, setting: str = ""):
        """The Key Map's door colours and the stalker on the game's own map: /gamemap on | off"""
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        if setting.lower() in ("on", "off"):
            b.game_map_on = setting.lower() == "on"
        logger.info(f"Door colours on the game's map are {'on' if b.game_map_on else 'off'}. Use /gamemap on or /gamemap off.")

    def _cmd_box(self):
        """What has arrived in the item box since you last stood in an item box room."""
        b = self.ctx.bridge
        if b is None:
            logger.info("Connect first.")
            return
        from .game_bridge import box_summary
        logger.info("Nothing new in the item box." if not b.state.box_unseen
                    else "New in the item box: " + box_summary(b.state.box_unseen, limit=50))

    def _cmd_keys(self):
        """Every key / progression item you've received, and whether it's in the game yet."""
        ctx: RE1HDContext = self.ctx
        done = ctx.bridge.state.delivered if ctx.bridge else 0
        rows = [(i, ctx.item_names.lookup_in_game(n.item)) for i, n in enumerate(ctx.items_received)
                if n.flags & 0b001]
        if not rows:
            logger.info("No key items received yet.")
            return
        for i, name in rows:
            logger.info(f"  {name:32s} {'in the game' if i < done else 'waiting to be delivered'}")

    def _cmd_inlogic(self):
        """List the checks you can reach right now with the items you have (the seed's logic)."""
        ctx: RE1HDContext = self.ctx
        if ctx.slot is None:
            logger.info("Connect to the server first.")
            return
        from ..logic_tracker import in_logic
        received, active, checked, box_gate = ctx.tracker_inputs()
        found = in_logic(received, active, checked, box_gate)
        if not found:
            logger.info("Nothing in logic right now that you haven't checked. If you're stuck, "
                        "report it with your client log (see the README) - the seed or the logic may be wrong.")
            return
        logger.info(f"{len(found)} check(s) in logic that you haven't done yet:")
        for n in found:
            logger.info(f"   {n}")

    def _cmd_stuck(self):
        """Same as /inlogic: what you can reach right now."""
        self._cmd_inlogic()

    def _cmd_borderless(self, setting: str = ""):
        """Borderless fullscreen (keeps the on-screen messages visible): /borderless on | off"""
        ctx = self.ctx
        if setting.lower() not in ("on", "off") or ctx.bridge is None:
            logger.info("Use /borderless on or /borderless off (after connecting). "
                        "Set the game to Windowed mode first.")
            return
        logger.info(ctx.bridge.set_borderless(setting.lower() == "on"))

    def _cmd_autoload(self, setting: str = ""):
        """After a death, load the autosave by itself: /autoload on | off (no word = show the setting)."""
        ctx = self.ctx
        if ctx.bridge is None:
            logger.info("Connect first.")
            return
        if setting.lower() in ("on", "off"):
            logger.info(ctx.bridge.set_autoload(setting.lower() == "on"))
        else:
            logger.info(ctx.bridge.autoload_status())

    def _cmd_autosave(self):
        """Save to your autosave slot now (you must be in a save room)."""
        ctx = self.ctx
        if ctx.bridge is None:
            logger.info("Connect first.")
            return
        logger.info(ctx.bridge.autosave_now())

    def _cmd_flag(self, offset: str = "", bit: str = "", value: str = ""):
        """Research (2026-12-16): read or set one game flag. /flag 0x22a 0 shows +0x22a bit 0;
        /flag 0x22a 0 on (or off) sets it."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None or not offset or not bit:
            logger.info("Use /flag <offset> <bit> [on|off], e.g. /flag 0x22a 0")
            return
        logger.info(ctx.bridge.research_flag(int(offset, 0), int(bit), value.lower() or None))

    def _cmd_files(self):
        """Research (2026-12-18): show which file flags are on and which file each one is."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.research_files())

    def _cmd_flagwatch(self, onoff: str = ""):
        """Research (2026-12-16): log every story / pickup / kill flag the game changes
        (+0x200..+0x340) while you play. /flagwatch on, /flagwatch off."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        ctx.bridge.flag_watch = onoff.lower() != "off"
        ctx.bridge.flag_watch_last = None
        logger.info("Flag watch " + ("on: every change goes to the client log." if ctx.bridge.flag_watch else "off."))

    def _cmd_horde(self, action: str = ""):
        """Main Hall defence (test build): /horde on lets the Main Hall front door start it in this
        seed, /horde off, /horde (status)."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        a = action.lower()
        if a in ("on", "off"):
            ctx.bridge.horde_enabled = a == "on"
        on = ctx.bridge.horde_enabled
        logger.info("Main Hall defence: " + ("on - use the Main Hall front door to start it."
                                             if on else "off."))

    def _cmd_where(self):
        """Research: write Jill's room and position to the client log."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        pos = ctx.bridge._jill_position()
        room = ctx.bridge.current_room
        logger.info("Jill is in room %s at %s.", f"{room:#x}" if room else "?",
                    tuple(round(v) for v in pos) if pos else "?")

    def _cmd_enemywatch(self, onoff: str = ""):
        """Research (2026-12-17): log the enemies in each room (class, HP, position) while you
        play. Read-only. /enemywatch on, /enemywatch off."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.set_enemy_watch(onoff.lower() != "off"))

    def _cmd_enemies(self):
        """Research (2026-12-17): list the enemies in this room now (read-only)."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.enemy_report())

    def _cmd_modeltest(self, which: str = ""):
        """Stalker test (2026-12-17): add Lisa's (or the Tyrant's) model to every room's model list
        except the 5 safe rooms. /modeltest lisa | tyrant | both | off"""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.stalker_command("modeltest", which.lower()))

    def _cmd_spawntest(self, type_id: str = "19", force: str = ""):
        """Stalker test (2026-12-17): make Lisa (19) or the Tyrant (49) appear at the door you came
        in through. Needs /modeltest first and a door. /spawntest 19"""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.stalker_command("spawntest", type_id, force.lower()))

    def _cmd_stalker(self, action: str = "status", which: str = ""):
        """Stalker test (2026-12-17): /stalker on [lisa|tyrant], /stalker off, /stalker next (move it
        one room now), /stalker col size0|push|normal (collision test), /stalker (where is it)."""
        ctx: RE1HDContext = self.ctx
        if ctx.bridge is None:
            logger.info("Start the game first.")
            return
        logger.info(ctx.bridge.stalker_command(action.lower(), which.lower()))

    def _cmd_escaped(self):
        """Tell the server you finished your goal (backup if it isn't detected automatically)."""
        ctx: RE1HDContext = self.ctx
        if ctx.slot is None:
            logger.info("Connect to the server first.")
            return
        Utils.async_start(ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}]))
        ctx.finished_game = True
        logger.info("Goal sent - well done!")


class RE1HDContext(CommonContext):
    game = GAME
    items_handling = 0b111          # receive items from others, our own, and starting items
    command_processor = RE1HDCommandProcessor

    def __init__(self, server_address, password):
        super().__init__(server_address, password)
        self.bridge: GameBridge | None = None
        self.overlay = Overlay()
        self.goal = 1                       # slot_data "goal": 1 = complete_game, 0 = mansion_escape
        self.ending = RocketGoalWatcher()
        self.result_goal = ResultGoalWatcher()
        self.reset_seen = EndingWatcher()
        self.items_beside = True                # the Items tracker shows beside the inventory
        self.tracker_enabled = True             # /tracker on|off
        self.held_traps = HeldTraps(self._fun_trap_of, self._print_json_now)
        from .screen_colour import RoomEffect
        from .screen_warp import ScreenWarp, UPSIDE_DOWN, RETRO_1996, MIRROR
        game_pid = lambda: getattr(getattr(self.bridge, "conn", None), "pid", 0)
        # one-room screen effects, by trap name (2026-12-16)
        from .game_picture import LEFT_RIGHT, RETRO, UP_DOWN, PictureTrap
        picture = lambda: self.bridge and self.bridge.picture()

        def turned_picture(mode, other):              # by the game itself, else as before over the screen
            return PictureTrap(mode, picture, ScreenWarp(other, game_pid))
        # Black and White and Fish Eye were scrapped (TessarionAM, 2026-12-20 17:47).
        self.room_effects = {"Upside Down Trap": RoomEffect("Upside Down Trap",
                                                            turned_picture(LEFT_RIGHT | UP_DOWN, UPSIDE_DOWN)),
                             # (TessarionAM 2026-12-20 15:40: "our version of 1996 is way better" - kept)
                             "1996 Trap": RoomEffect("1996 Trap", turned_picture(RETRO, RETRO_1996)),
                             "Mirror Trap": RoomEffect("Mirror Trap", turned_picture(LEFT_RIGHT, MIRROR))}

    def _fun_trap_of(self, args: dict):
        """The fun trap's name if this PrintJSON announces one sent to us, else None."""
        if self.slot is None or args.get("type") not in ("ItemSend", "ItemCheat"):
            return None
        if args.get("receiving") != self.slot:
            return None
        net = args.get("item")
        item_id = net.get("item") if isinstance(net, dict) else (net[0] if net else None)
        if item_id is None:
            return None
        name = self.item_names.lookup_in_slot(item_id, self.slot)
        return name if name in FUN_TRAPS or name == WRONG_DOOR else None

    def on_deathlink(self, data: dict):
        super().on_deathlink(data)
        if self.bridge is not None:
            self.bridge.deaths_to_apply += 1

    def on_print_json(self, args: dict):
        if self.held_traps.hold(args):
            return                       # a fun trap for us: announced once the prank is over
        self._print_json_now(args)

    def _print_json_now(self, args: dict):
        super().on_print_json(args)
        try:
            if self.slot is None:
                return
            if self._spare_emblem_line(args):
                return                       # its junk item is announced on delivery instead
            msg = message_parts(args, self.slot,
                                lambda item, slot: self._shown_name(self.item_names.lookup_in_slot(item, slot), slot),
                                lambda slot: self.player_names.get(slot, f"player {slot}"),
                                self.item_quantity)
            if msg and not getattr(self, "quiet_line", False):
                self.overlay.show(msg[1], msg[0])
            self._note_box(args)
        except Exception:
            logger.debug("Overlay message failed", exc_info=True)

    def _note_box(self, args: dict):
        """A map or file was picked up: the game's own message box says what was hidden there."""
        net = args.get("item")
        if self.bridge is None or args.get("type") != "ItemSend" or net is None:
            return
        item, location, finder = ((net.get("item"), net.get("location"), net.get("player")) if isinstance(net, dict)
                                  else (net[0], net[1], net[2]))
        if finder != self.slot or LOCATION_ID_TO_NAME.get(location) not in NOTE_CHECKS:
            return
        to = args.get("receiving")
        name = self.item_names.lookup_in_slot(item, to)
        self.bridge.note_box(*self._note_words(name, to), LOCATION_ID_TO_NAME[location])

    def _shown_name(self, name: str, to: int) -> str:
        """What the player sees in the game: a file that is a hint in this seed goes by that name."""
        if to != self.slot or self.bridge is None:
            return name
        hint = (self.bridge.hints.get("files") or {}).get(name)       # one part of a diary has its own name here
        return f"{hint[0]} Hint" if hint else self.bridge.file_titles().get(name, name)

    def _note_words(self, name: str, to: int) -> tuple:
        name = self._shown_name(name, to)
        return (name if to == self.slot else f"{self.player_names.get(to, 'a friend')}'s {name}", to == self.slot)

    def _map_holds(self):
        """What the map and file checks hold, for the game's own message boxes (client/note_box.py)."""
        maps, files = {}, {}
        for i in NOTE_IDS:
            it = self.locations_info.get(i)
            if it is not None:
                (maps if i in MAP_IDS else files)[LOCATION_ID_TO_NAME[i]] = self._note_words(
                    self.item_names.lookup_in_slot(it.item, it.player), it.player)
        self.bridge.map_holds, self.bridge.file_holds = maps, files

    def _spare_emblem_line(self, args: dict) -> bool:
        """True for the server's line about a spare Stars Emblem sent to us (TessarionAM,
        2026-12-17: don't announce an emblem the player doesn't get - only the junk item)."""
        stars = getattr(self, "stars", {})
        if not stars or args.get("type") != "ItemSend" or args.get("receiving") != self.slot:
            return False
        it = args.get("item")
        code = it.get("item") if isinstance(it, dict) else getattr(it, "item", None)
        if code is None or self.item_names.lookup_in_slot(code, self.slot) != STARS_EMBLEM:
            return False
        got = sum(1 for n in self.items_received if self.item_names.lookup_in_game(n.item) == STARS_EMBLEM)
        return got > stars["required"]

    async def server_auth(self, password_requested: bool = False):
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    def on_package(self, cmd: str, args: dict):
        if cmd == "LocationInfo" and self.bridge is not None:
            self._map_holds()
        if cmd == "RoomInfo":
            # CommonContext (0.6.7) never stores the seed name itself. Without it every seed
            # shared one delivery record ("state_None_1.json"), so a new seed thought its items
            # were already delivered (seed test 2, 2026-11-11).
            self.seed_name = args.get("seed_name")
        if cmd == "Connected":
            self.overlay.start()
            self.overlay.show(f"Connected to Archipelago as {self.player_names.get(self.slot, 'you')}.")
            folder = Path(Utils.user_path("re1hd_client"))
            folder.mkdir(parents=True, exist_ok=True)
            if not self.seed_name:
                logger.error("The server didn't send a seed name - not delivering items, to be safe. "
                             "Please reconnect.")
                return
            stem = f"{self.seed_name}_{self.slot}"
            self.bridge = GameBridge(StateFile(folder / f"state_{stem}.json"),
                                     Journal(folder / f"journal_{stem}.jsonl"),
                                     learned_file=folder / "learned_pickups.json")
            import zlib
            self.bridge.seed_tag = (zlib.crc32(stem.encode()) & 0x7FFFFFFF) | 1   # never 0
            logger.info(f"New pickups learned while you play are saved in {folder / 'learned_pickups.json'}")
            logger.info(f"Delivery record: {folder / ('state_' + stem + '.json')}")
            self.goal = args.get("slot_data", {}).get("goal", 0)   # worlds before 0.5.0 only had mansion_escape
            logger.info("Goal: " + ("complete the game (helicopter ending)" if self.goal == 1
                                    else "escape the mansion (reach the Garden Shed)"))
            self.bridge.destination = args.get("slot_data", {}).get("received_item_destination", 0)
            sd = args.get("slot_data", {})
            self.bridge.random_start = bool(sd.get("random_starting_inventory", 0))
            self.bridge.boss_rush = bool(sd.get("boss_rush", 0))
            self.bridge.start_room = int(sd.get("start_room", 0) or 0)
            self.bridge.start_room_name = sd.get("start_room_name", "") or ""
            from .. import logic_tracker as _lt
            from ..data import START as _START
            _lt.ORIGIN = self.bridge.start_room_name if self.bridge.start_room else _START
            maps = sorted(NOTE_IDS & (set(args.get("missing_locations", ())) | set(args.get("checked_locations", ()))))
            if maps:                                    # create_as_hint 0: only we look, nobody gets a hint
                Utils.async_start(self.send_msgs([{"cmd": "LocationScouts", "locations": maps, "create_as_hint": 0}]))
            self.bridge.gate_open = bool(sd.get("gate_open", 0))
            self.bridge.crimson_trigger = bool(sd.get("crimson_trigger", 0))
            self.bridge.documents = set(sd.get("documents", ()))
            self.bridge.gun_license = bool(sd.get("gun_license", 0))
            # which bosses have a soul (seeds from before 2026-12-24: Yawn and the Black Tiger)
            from ..data import SOULS_WITH_SHUFFLED_DOORS
            self.bridge.souls = tuple(sd.get("souls", SOULS_WITH_SHUFFLED_DOORS)) if sd.get("boss_souls", 0) else ()
            self.bridge.abilities = tuple(sd.get("abilities", ()))
            self.bridge.extras = tuple(sd.get("extras", ()))
            self.bridge.manual_reload = bool(sd.get("manual_reload", 0))
            from .lab_codes import typeable
            self.bridge.lab_codes = typeable(sd.get("lab_codes") or {})
            self.bridge.dog_statues = dict(sd.get("dog_statues") or {})
            self.arsenal = tuple(sd.get("arsenal") or ())
            self.bridge.puzzles = dict(sd.get("puzzles") or {})
            self.bridge.guns = {int(k): dict(v) for k, v in (sd.get("guns") or {}).items()}
            self.bridge.clock_picture = tuple(sd.get("clock_picture") or ())
            self.bridge.dog_sign = tuple(sd.get("dog_sign") or ())
            self.bridge.hints = dict(sd.get("hints") or {})
            self.bridge.alone = sum(p.type == SlotType.player for p in self.slot_info.values()) < 2
            self.bridge._hints_told.clear()             # the server keeps them: asking twice changes nothing
            self.bridge.tyrant_stalker = bool(sd.get("tyrant_stalker", 0))
            from . import stalker as _stalker
            down = float(sd.get("tyrant_stalker_down_time", 120) or 120)
            _stalker.DOWN_TIME = (down, down)
            self.bridge.crimson_traps = bool(sd.get("crimson_head_traps", 0))
            self.bridge.enemy_seed = str(sd.get("enemy_seed", "") or "")
            self.bridge.enemy_mode = str(sd.get("enemy_mode", "ungrouped") or "ungrouped")
            self.bridge.horde_enabled = bool(sd.get("main_hall_defence", 0))
            self.bridge.own_name = self.player_names.get(self.slot, "")   # Fake Item Trap wording
            self.blue_herb_spots = list(sd.get("blue_herb_spots", ()))
            self.slot_data_keys = set(sd)
            self.stars = sd.get("stars_emblems") or {}
            if self.stars:
                logger.info(f"Stars Emblems: collect {self.stars['required']} of {self.stars['total']} "
                            f"to receive the {self.stars['reward']}.")
            if self.bridge.start_room:
                logger.info(f"Random start room: {self.bridge.start_room_name}. On a new game "
                            "the client moves Jill there about ten seconds in.")
            if self.bridge.boss_rush:
                logger.info("Boss Rush: the Signal Rockets come once all seven bosses are "
                            "dead. /bosses shows which are left.")
            self.bridge.room_entries_on = bool(sd.get("first_room_entries", 0))
            # door lock randomiser (0.9.0): the client writes the locks, the tracker / Key Map show them
            self.bridge.set_door_locks(sd.get("door_locks") or {}, sd.get("key_uses") or {})
            from .. import door_locks as _door_locks
            _door_locks.apply_to_tracker(sd.get("door_locks") or {}, sd.get("door_shuffle") or {},
                                         codes=bool(sd.get("lab_codes")), dogs=bool(sd.get("dog_statues")))
            self.bridge.set_door_shuffle(sd.get("door_shuffle") or {})   # door randomiser (0.9.12)
            self.bridge.trap_damage_percent = int(sd.get("damage_trap_amount", 25))
            self.bridge.trap_can_kill = bool(sd.get("damage_trap_can_kill", 0))
            self.bridge.death_link_kill = sd.get("death_link_effect", 1) == 1
            self.bridge.door_skip = bool(sd.get("door_skip", 0))
            self.bridge.box_auto_sort = bool(sd.get("item_box_auto_sort", 0))
            self.bridge.shortcuts_on = bool(sd.get("key_map_shortcuts", 0))   # seeds before 0.9.9: off
            self.bridge.box_anywhere = box_anywhere_mode(sd)
            self.bridge.ammo_mode = int(sd.get("ammo_amounts", 0))      # seeds before 0.9.35: vanilla
            self.bridge.ammo_custom = {int(k): v for k, v in (sd.get("ammo_custom") or {}).items()}
            if self.bridge.ammo_mode:
                desc = {1: "1 up to the game's amount", 2: "scarce (1 up to a third of the game's amount)",
                        3: "custom (" + ", ".join(f"{n} {self.bridge.ammo_custom[_items[n].game_id][0]}-"
                                                  f"{self.bridge.ammo_custom[_items[n].game_id][1]}"
                                                  for n in AMMO_NAMES if _items[n].game_id in self.bridge.ammo_custom) + ")"}
                logger.info("Ammo amounts: " + desc.get(self.bridge.ammo_mode, "?") + " - each ammo item is rolled once.")
            res = int(sd.get("game_resolution", 0))
            if res:
                from .game_config import set_resolution
                logger.info(set_resolution(res))
            from ..options import ItemBoxButton
            self.bridge.box_button = ItemBoxButton.name_lookup.get(sd.get("item_box_button", 0), "off")
            if sd.get("borderless_fullscreen"):
                logger.info(self.bridge.set_borderless(True))
            self.bridge.start_box = [tuple(x) for x in sd.get("start_box", [])]
            if sd.get("autosave"):
                self.bridge.autosave_slot = int(sd.get("autosave_slot", 8)) - 1
                logger.info(f"Autosave is on: walking into a save room saves to slot {sd.get('autosave_slot', 8)}.")
            choice = self.bridge.state.autoload_choice
            self.bridge.autoload = bool(sd.get("autoload_after_death")) if choice is None else choice
            logger.info(self.bridge.autoload_status())     # always said, on or off (2026-11-15)
            if sd.get("death_link"):
                Utils.async_start(self.update_death_link(True))
                logger.info("Death Link is on.")
            logger.info("Items you receive go to: " + ("Jill's inventory (the item box if it's full)"
                                                        if self.bridge.destination == 1 else "the item box"))

    def item_quantity(self, name: str, finder=None, location=None):
        """For on-screen messages: how much of this item a delivery gives. Ammo with ammo_amounts
        on: the amount rolled for exactly this item (same key as its delivery)."""
        data = item_table.get(name)
        gid = data.game_id if data else None
        if gid in AMMO_IDS and self.bridge is not None and self.bridge.ammo_mode and finder is not None:
            if location is None or location < 0:
                return None                       # starting items: no message carries their index
            return str(ammo_amount(gid, self.bridge.ammo_mode,
                                   ammo_key(self.seed_name or "", self.slot or 0, finder, location, -1),
                                   self.bridge.ammo_custom))
        return item_quantity(name)

    def incoming(self):
        """The received items in delivery order. Stars Emblems (2026-12-16): the reward item is put
        in right after the emblem that completes the count. items_received only grows, so that
        spot never moves and the delivery record (a count of items) stays right."""
        out = []
        stars, emblems = getattr(self, "stars", {}), 0
        for i, net in enumerate(self.items_received):
            name = self.item_names.lookup_in_game(net.item)
            sender = self.player_names.get(net.player, f"player {net.player}")
            message = ""
            key = ammo_key(self.seed_name or "", self.slot or 0, net.player, net.location, i)
            if name == STARS_EMBLEM and stars:
                emblems += 1
                if emblems > stars["required"]:
                    # a spare (TessarionAM, 2026-12-17: "a spare" felt cheap) becomes a junk item,
                    # the same one every time for this item
                    junk = spare_emblem_junk(key, getattr(self, "arsenal", ()))
                    # shown like any received item - the player never hears of the emblem
                    line = ([("You found your ", None), (junk, item_colour(0)), (".", None)], "found") \
                        if net.player == self.slot else \
                        ([(f"{sender} sent you ", None), (junk, item_colour(0)), (".", None)], "received")
                    out.append(Incoming(len(out), item_table[junk].game_id,
                                        f"{junk} (spare Stars Emblem) from {sender}", key=key, message=line))
                    continue
                message = emblem_message(emblems, stars["required"], stars["reward"])
            # location -2 = starting inventory (Archipelago's convention): handed straight to Jill
            out.append(Incoming(len(out), ITEM_ID_TO_GAME_ID.get(net.item), f"{name} from {sender}",
                                starting=net.location == -2,
                                trap=name if name in EFFECT_ITEMS or name in RETIRED_ITEMS else None,
                                key=key, message=message))
            if message and emblems == stars["required"]:
                reward = stars["reward"]
                out.append(Incoming(len(out), item_table[reward].game_id, f"{reward} from your Stars Emblems"))
        return out

    # ------------------------------------------------------------------ tracker tabs
    def update_blue_herb_logic(self) -> None:
        """Every 2 s: is a Blue Herb in logic? (Poison Traps wait for one - game_bridge.
        _blue_herb_available.) Spots: this world's checks holding one of our Blue Herbs (slot data)
        and Blue Herb pickups that aren't checks."""
        now = time.time()
        if self.bridge is None or self.slot is None or now - getattr(self, "_blue_at", 0.0) < 2.0:
            return
        self._blue_at = now
        try:
            from ..logic_tracker import in_logic
            from ..data import PICKUPS
            received, active, checked, box_gate = self.tracker_inputs()
            spots = set(self.blue_herb_spots) | {n for _r, n, item, _q in PICKUPS
                                                 if item == "Blue Herb" and n not in active}
            if "blue_herb_spots" not in getattr(self, "slot_data_keys", ()):
                self.bridge.blue_herb_in_logic = True      # seed from before 0.9.35: never hold
                return
            self.bridge.blue_herb_in_logic = bool(spots & set(in_logic(received, active, checked, box_gate)))
        except Exception:
            logger.debug("Blue Herb logic check failed", exc_info=True)

    def tracker_inputs(self):
        names = {v: k for k, v in LOCATION_NAME_TO_ID.items()}
        checked = {names[i] for i in self.checked_locations if i in names}
        active = checked | {names[i] for i in self.missing_locations if i in names}
        received = [self.item_names.lookup_in_game(n.item) for n in self.items_received]
        if self.bridge is not None and not self.bridge.random_start:
            received.append("Handgun")            # Jill's own, from the start (data.GUN)
        stars = getattr(self, "stars", {})
        if stars and received.count(STARS_EMBLEM) >= stars["required"]:
            received.append(stars["reward"])
        if self.bridge is not None and self.bridge.gun_license:
            from ..data import LICENSE_ON
            received.append(LICENSE_ON)           # "a gun" needs the Gun License in this seed
        if self.bridge is not None:
            from ..data import ability_marker
            received += [ability_marker(n) for n in self.bridge.abilities]
            received += [ability_marker(n) for n in self.bridge.extras]
            received += [ability_marker(n) for n in self.bridge.souls]
            if "Samurai Edge" in getattr(self, "arsenal", ()):
                received.append(ability_marker("Samurai Edge"))      # it is "a gun" in this seed
            if self.bridge.lab_codes:
                from ..data import KEYPAD
                received.append(ability_marker(KEYPAD))      # the keypad's digits are in a file in this seed
            from ..data import CLOCK, KNIGHTS
            received += [ability_marker(m) for k, m in (("knights", KNIGHTS), ("clock", CLOCK)) if k in self.bridge.puzzles]
        from ..data import box_gate_for
        box_gate = (True if self.bridge is None
                    else box_gate_for(self.bridge.destination == 0, int(self.bridge.box_anywhere or 0)))
        # checks the game won't let you do any more once you hold an item (data.GONE_WHEN)
        from ..tracker import drop_gone
        return received, drop_gone(active, checked, received), checked, box_gate

    def make_gui(self):
        ui = super().make_gui()
        ctx = self
        try:
            from .kivy_guard import install
            install()
        except Exception:
            logger.debug("The window guard couldn't be set up", exc_info=True)

        class RE1HDManager(ui):
            base_title = "Resident Evil HD Remaster Client"

            def build(self):
                container = super().build()
                self.tracker_tabs, self.tracker_labels, self.key_map, self.items_view = [], [], None, None
                try:                 # never let the tracker stop the client from starting
                    if ctx.tracker_enabled:
                        self.show_trackers(True)
                    from kivy.clock import Clock
                    Clock.schedule_interval(lambda dt: self.refresh_trackers(), 2.0)
                except Exception:
                    logger.exception("The tracker tabs couldn't be built (the client still works; /inlogic too):")
                return container

            def show_trackers(self, on: bool):
                from kivy.uix.label import Label
                from kivy.uix.scrollview import ScrollView
                if on and not self.tracker_tabs:
                    label = Label(text="Connect to see the tracker.", markup=True, size_hint_y=None,
                                  halign="left", valign="top", padding=(12, 12))
                    label.bind(width=lambda l, w: setattr(l, "text_size", (w, None)),
                               texture_size=lambda l, ts: setattr(l, "height", ts[1]))
                    scroll = ScrollView()
                    scroll.add_widget(label)
                    self.tracker_tabs.append(self.add_client_tab("Tracker", scroll))
                    self.tracker_labels = [label]
                    try:                         # the picture tracker (2026-12-22)
                        from .item_tracker_view import ItemTrackerView
                        self.items_view = ItemTrackerView(
                            remember=Path(Utils.user_path("re1hd_client")) / "item_pictures.txt")
                        self.tracker_tabs.append(self.add_client_tab("Items", self._items_tab()))
                    except Exception:
                        logger.exception("The Items tab couldn't be built (the Tracker tab still works):")
                        self.items_view = None
                    try:
                        from .key_map_view import KeyMapView
                        self.key_map = KeyMapView(on_shortcut=self.use_shortcut)
                        self.tracker_tabs.append(self.add_client_tab("Key Map", self.key_map))
                    except Exception:
                        logger.exception("The Key Map tab couldn't be built (the Tracker tab still works):")
                        self.key_map = None
                    self.refresh_trackers()
                elif not on and self.tracker_tabs:
                    for tab in self.tracker_tabs:
                        self.remove_client_tab(tab)
                    self.tracker_tabs, self.tracker_labels, self.key_map, self.items_view = [], [], None, None

            def _items_tab(self):
                """The Items tab: a window of its own, beside the inventory, and how see-through both are."""
                from kivy.uix.boxlayout import BoxLayout
                from kivy.uix.button import Button
                from kivy.uix.label import Label as Text
                from kivy.uix.slider import Slider
                box, row = BoxLayout(orientation="vertical"), BoxLayout(size_hint_y=None, height=34, spacing=4)
                fade = BoxLayout(size_hint_y=None, height=30, spacing=4)
                look = ctx.overlay.tracker_look
                shown = Text(text=f"Background {look['opacity']}%", size_hint_x=None, width=170)
                slider = Slider(min=0, max=100, step=5, value=look["opacity"])

                def opacity(_s, value):
                    shown.text = f"Background {int(value)}%"
                    ctx.overlay.tracker_opacity(int(value))
                slider.bind(value=opacity)
                self.opacity_slider = slider
                fade.add_widget(shown)
                fade.add_widget(slider)
                self.pop_button, self.beside_button = Button(text="Pop out"), Button(text="Beside the inventory: on")

                def pop(_b):
                    ctx.overlay.popped_out = not ctx.overlay.popped_out
                    ctx.overlay.tracker("popout", ctx.overlay.popped_out)
                    self.refresh_trackers()

                def beside(_b):
                    ctx.items_beside = not ctx.items_beside
                    self.refresh_trackers()
                self.pop_button.bind(on_release=pop)
                self.beside_button.bind(on_release=beside)
                row.add_widget(self.pop_button)
                row.add_widget(self.beside_button)
                self.show_buttons = {}
                for what in ("maps", "files"):
                    b = Button(size_hint_x=0.5, text=f"{what.title()}: {'on' if look[what] else 'off'}")

                    def show(button, what=what):
                        ctx.overlay.tracker_show(what, not look[what])
                        button.text = f"{what.title()}: {'on' if look[what] else 'off'}"
                        self.refresh_trackers()
                    b.bind(on_release=show)
                    self.show_buttons[what] = b
                    row.add_widget(b)
                box.add_widget(row)
                box.add_widget(fade)
                box.add_widget(self.items_view)
                return box

            def use_shortcut(self, name: str):
                if ctx.bridge is None:
                    logger.info("Connect and load your save first.")
                    return
                message = ctx.bridge.request_shortcut(name)
                logger.info(message)
                ctx.overlay.show(message, "info")
                self.refresh_trackers()

            def refresh_trackers(self):
                if not self.tracker_tabs or ctx.slot is None:
                    return
                try:
                    from ..tracker import tracker_text
                    received, active, checked, box_gate = ctx.tracker_inputs()
                    b = ctx.bridge
                    bosses = b.bosses_dead if b is not None and b.boss_rush else None
                    self.tracker_labels[0].text = tracker_text(received, active, checked, box_gate, bosses)
                    if getattr(self, "items_view", None) is not None:
                        if b is not None:
                            self.items_view.found_game(getattr(b.conn, "exe_path", None))
                        shown = list(received)
                        if b is not None and not b.random_start:
                            shown.append("Combat Knife")          # Jill's own, like the Handgun
                        from ..data import hint_names
                        hinted = {f: f"{h[0]} Hint" for f, h in (b.hints.get("files") or {}).items()} if b else {}
                        self.items_view.update(shown, b.documents if b is not None else (),
                                               getattr(ctx, "stars", {}), bool(b and b.gun_license),
                                               b.souls if b is not None else (),
                                               ctx.overlay.tracker_look["maps"], ctx.overlay.tracker_look["files"],
                                               {**hinted, **hint_names(b.lab_codes, b.dog_statues, b.puzzles)} if b is not None else {},
                                               b.state.deaths if b is not None else None)
                        self.pop_button.text = "Close the window" if ctx.overlay.popped_out else "Pop out"
                        self.beside_button.text = "Beside the inventory: " + ("on" if ctx.items_beside else "off")
                        if ctx.overlay.popped_out or ctx.items_beside:
                            ctx.overlay.tracker("data", self.items_view.parts, self.items_view.pixels)
                    if getattr(self, "key_map", None) is not None:
                        number = ctx.bridge.current_room if ctx.bridge is not None else None
                        unlocked = ctx.bridge.unlocked_flags if ctx.bridge is not None else frozenset()
                        pos = ctx.bridge.jill_pos if ctx.bridge is not None else None
                        found = ctx.bridge.door_shuffler.s.get("discovered", {}) if ctx.bridge is not None else {}
                        stalker = ctx.bridge.stalker_info() if ctx.bridge is not None else None
                        self.key_map.update(received, active, checked, box_gate, ROOM_NAME_OF.get(number),
                                            unlocked, number, pos, found, bosses, stalker)
                        b = ctx.bridge
                        if b is not None:
                            b.key_map_state = self.key_map.state           # for the game's own map (game_map.py)
                        self.key_map.set_shortcuts(bool(b and b.shortcuts_on),
                                                   b.shortcuts_unlocked if b else frozenset(),
                                                   (b.shortcut.target_name or (b.shortcut_jump[0] if b.shortcut_jump else None))
                                                   if b else None)
                except Exception:
                    logger.debug("Tracker refresh failed", exc_info=True)

        return RE1HDManager


# how long each PC-side prank lasts: Archipelago's "sent you <trap>" line waits until then
ROOM_EFFECT_TEXT = {"Upside Down Trap": "The right way up again.",
                    "1996 Trap": "Back to the present.",
                    "Mirror Trap": "Back the right way round."}
# 2026-12-16 (TessarionAM): nobody is left out. If a screen trap can't play on this PC (older
# Windows 10, exclusive fullscreen), the first of these that can play is used instead. The Black and
# White Trap was the one substitute; since it was scrapped (2026-12-20 17:47) there is none, and the
# To Be Continued prank below plays instead (the player is never told their PC can't run a trap).
SUBSTITUTES: tuple = ()
SCREEN_TRAPS = ("Upside Down Trap", "1996 Trap", "Mirror Trap")
PRANK_SECONDS = {"To Be Continued Trap": 6.5}


# Every module the client imports only when it first needs it (TessarionAM, 2026-12-15 10:47): the
# apworld was replaced on disk while the client ran, and the first Fake Crash Trap then failed with
# "zipimport: bad local file header" - Python reads a lazily imported module from the .apworld zip
# at that moment. Loading them all at start keeps a running client working whatever happens to the
# file (the new version is used from the next start).
PRELOAD = ("filters", "crimson_trap", "fun_effects", "vignette", "window_mode", "key_map_view", "item_tracker_view", "game_icons", "boss_pictures", "shortcuts", "game_config",
           "box_sort", "door_data", "wrong_door", "held_traps", "overlay", "screen_colour", "screen_warp",
           "box_sound", "armor_room", "clock", "books", "gallery", "gun_stats", "enemy_watch", "stalker", "enemy_rando", "enemy_rooms", "enemy_spots", "enemy_groups", "enemy_sounds", "documents", "souls", "license", "note_box", "ammo_shown", "always_there", "altar_pickups", "hint_titles", "dog_statues", "abilities", "lab_codes", "tracker_window", "horde", "hd_versions", "room_jump", "kivy_guard", "file_names", "item_names", "turned_controls", "yawn_view", "fresh_spawn", "game_picture", "file_hints", "read_hook", "enemy_fixes", "barry_shells", "herbs", "manual_reload", "scene_saves", "game_map", "map_key", "skull", "lab_timer")
PRELOAD_WORLD = ("data", "hints", "items", "options", "door_locks", "logic_tracker", "tracker", "item_tracker", "game_data",
                 "door_table", "map_layout", "map_position", "map_render")


def preload_modules():
    import importlib
    package = __name__.rsplit(".", 1)[0]                 # ...re1hd.client
    world = package.rsplit(".", 1)[0]                    # ...re1hd
    for names, base in ((PRELOAD, package), (PRELOAD_WORLD, world)):
        for name in names:
            try:
                importlib.import_module(f"{base}.{name}")
            except Exception:                            # e.g. no GUI toolkit: loaded later, as before
                logger.debug("Preload of %s.%s failed", base, name, exc_info=True)


def play_screen_trap(ctx, name: str, sender: str, instead_of: str = "") -> bool:
    """One of the screen traps; False = it can't play on this PC. Like the other fun traps, nothing
    is said while it plays (TessarionAM, 2026-12-16): when it ends (next room), the message says
    what it was and Archipelago's held "sent you" line is let through."""
    effect = ctx.room_effects.get(name)
    if effect is None or not effect.start(ctx.bridge.current_room):
        return False

    def ended():
        # name only the trap that really played (TessarionAM, 2026-12-16: never tell the player
        # their PC can't run something - substitute and name what they got)
        ctx.bridge.notices.append((f"{ROOM_EFFECT_TEXT[name]} That was {sender}'s {name}.", "info"))
        ctx.bridge.fun_done.append((time.time(), instead_of or name, name if instead_of else None))
    effect.on_end = ended
    return True


def substitute_screen_trap(ctx, name: str, sender: str):
    """The trap couldn't play here: play another one that can, so the player isn't left out."""
    for other in SUBSTITUTES:
        if other != name and play_screen_trap(ctx, other, sender, instead_of=name):
            logger.info("%s couldn't play on this PC - %s instead.", name, other)
            return
    logger.info("%s couldn't play on this PC, nor any substitute.", name)
    ctx.bridge.fun_done.append((time.time() + 6.5, name, "To Be Continued Trap"))
    ctx.overlay.show_screen([(3.5, "To Be Continued...", ""),
                             (2.0, "To Be Continued...", f"...just kidding. (To Be Continued Trap from {sender})")])


def run_fun_trap(ctx, name: str, sender: str):
    """Fun traps that happen on the PC (fun_effects.py, overlay.py, room_effects)."""
    from . import fun_effects
    pid = getattr(getattr(ctx.bridge, "conn", None), "pid", 0)
    done = lambda delay=0.0: ctx.bridge.fun_done.append((time.time() + delay, name))
    if name == "Critical Damage Flash":            # part of the Critical Damage Trap (no held line)
        from .vignette import danger_flash
        if not danger_flash():                     # glow fading in from the edges; else red frame
            ctx.overlay.show_flash("danger")
        return
    if name == "Fake Crash Trap":
        def after():
            ctx.bridge.notices.append((f"Gotcha! That crash was a Fun Trap from {sender}.", "info"))
            done()                                 # announced once the error box is closed
        if not fun_effects.fake_crash(pid, after):
            after()
        return
    if name == "To Be Continued Trap":
        ctx.overlay.show_screen([(3.5, "To Be Continued...", ""),
                                 (2.0, "To Be Continued...", f"...just kidding. (from {sender})")])
    elif name in ctx.room_effects:
        if not play_screen_trap(ctx, name, sender):
            substitute_screen_trap(ctx, name, sender)
        return                                     # the message comes when the effect ends
    done(PRANK_SECONDS.get(name, 0.0))


def version_tuple(text) -> tuple:
    try:
        return tuple(int(p) for p in str(text).split(".")[:3])
    except ValueError:
        return (0, 0, 0)


def emblem_message(count: int, required: int, reward: str) -> str:
    """The overlay line for the count-th Stars Emblem received (spares become junk instead)."""
    if count < required:
        left = required - count
        return f"Stars Emblem {count}/{required}: ({left} more for the {reward})"
    return f"Stars Emblem {count}/{required}: you've earned the {reward}!"


SPARE_EMBLEM_JUNK = ("Green Herb", "Red Herb", "Blue Herb", "First Aid Spray", "Handgun Magazine",
                     "Shotgun Shells", "Magnum Rounds", "Grenade Shells", "Acid Shells", "Incendiary Shells")


def spare_emblem_junk(key: str, arsenal=()) -> str:
    """The junk item a spare Stars Emblem becomes: fixed per received item (key), so a reload or a
    client restart gives the same one."""
    import hashlib
    from ..data import AMMO, ARSENAL
    fits = [n for n in SPARE_EMBLEM_JUNK if not arsenal or n not in AMMO or any(n in ARSENAL[g] for g in arsenal)]
    return fits[int(hashlib.sha256(("spare:" + key).encode()).hexdigest(), 16) % len(fits)]


def box_anywhere_mode(slot_data: dict) -> int:
    """item_box_anywhere: 0 off, 1 save rooms, 2 anywhere. Seeds made before world 0.7.5 had an
    on/off switch, stored as 1 = ON (anywhere). Read as the new choice, that 1 meant "save rooms
    only" (seed test 5, 2026-11-12: TessarionAM's whole seed suddenly had the box in save rooms only)."""
    value = int(slot_data.get("item_box_anywhere", 0))
    if version_tuple(slot_data.get("world_version", "0")) < (0, 7, 5):
        return 2 if value else 0
    return value


def show_beside(ctx) -> None:
    """The Items tracker beside the inventory: there while the inventory is open."""
    if not ctx.items_beside and not getattr(ctx, "_beside_shown", False):
        return
    rect = ctx.bridge.inventory_rect() if ctx.items_beside and not ctx.bridge.horde_active() else None
    ctx._beside_shown = rect is not None
    if rect != getattr(ctx, "_beside_rect", None):
        ctx._beside_rect = rect
        ctx.overlay.tracker("beside", rect)


def turned(effects) -> int:
    """How the picture is turned right now (turned_controls.LEFT_RIGHT | UP_DOWN)."""
    from .turned_controls import LEFT_RIGHT, UP_DOWN
    mode = 0
    for name, ways in (("Mirror Trap", LEFT_RIGHT), ("Upside Down Trap", LEFT_RIGHT | UP_DOWN)):
        if effects[name].active and not effects[name].suspended:
            mode ^= ways
    return mode


async def game_loop(ctx: RE1HDContext):
    """Every 0.1 s: talk to the game, send new checks."""
    while not ctx.exit_event.is_set():
        try:
            if ctx.bridge is not None:
                # trap pacing: a room trap waits while another is on screen (game_bridge.ROOM_TRAPS)
                ctx.bridge.room_effect_busy = any(e.active for e in ctx.room_effects.values())
                ctx.update_blue_herb_logic()
                if len(ctx.checked_locations) != getattr(ctx, "_checked_seen", -1):
                    ctx._checked_seen = len(ctx.checked_locations)
                    ctx.bridge.server_checked = {LOCATION_ID_TO_NAME[i] for i in ctx.checked_locations
                                                 if i in LOCATION_ID_TO_NAME}
                if len(ctx.checked_locations | ctx.missing_locations) != len(ctx.bridge.seed_checks):
                    ctx.bridge.seed_checks = frozenset(LOCATION_ID_TO_NAME.get(i, i) for i in
                                                       ctx.checked_locations | ctx.missing_locations)
                on = ctx.bridge.tick(ctx.incoming())
                if ctx.bridge.jill_died:
                    ctx.bridge.jill_died = False
                    if "DeathLink" in ctx.tags:
                        await ctx.send_death(f"{ctx.player_names.get(ctx.slot, 'Jill')} died in the mansion.")
                ctx.overlay.set_hud(ctx.bridge.horde_hud())
                results = ctx.bridge.horde_results()
                if results:
                    ctx.overlay.show_results(*results)
                show_beside(ctx)
                while ctx.bridge.hints_read and ctx.slot is not None:
                    player, location = ctx.bridge.hints_read.pop(0)
                    await ctx.send_msgs([{"cmd": "CreateHints", "locations": [location], "player": player}])
                while ctx.bridge.notices:
                    note = ctx.bridge.notices.pop(0)
                    text, kind = note if isinstance(note, tuple) else (note, "info")
                    if kind == "banner":
                        ctx.overlay.show_banner(text)
                    else:
                        ctx.overlay.show(text, kind)
                while ctx.bridge.fun_requests:
                    request = ctx.bridge.fun_requests.pop(0)
                    try:
                        run_fun_trap(ctx, *request)
                    except Exception:
                        # never lose a received trap silently: say it arrived, and let its
                        # "sent you" line through (2026-12-15: a failed Fake Crash just vanished)
                        logger.exception("The %s couldn't play on the PC:", request[0])
                        ctx.overlay.show(f"{request[0]} from {request[1]} (it couldn't play - see the log).",
                                         "info")
                        ctx.bridge.fun_done.append((time.time(), request[0]))
                now = time.time()
                due = [d for d in ctx.bridge.fun_done if d[0] <= now]
                ctx.bridge.fun_done = [d for d in ctx.bridge.fun_done if d[0] > now]
                for entry in due:
                    trap, shown = entry[1], (entry[2] if len(entry) > 2 else None)
                    shown_id = item_table[shown].code if shown in item_table else None
                    ctx.quiet_line = len(entry) > 3 and entry[3]       # the screen already said it
                    try:
                        ctx.held_traps.release(trap, shown_id)
                    finally:
                        ctx.quiet_line = False
                ctx.held_traps.expire(now)
                for effect in ctx.room_effects.values():
                    effect.tick(ctx.bridge.current_room, getattr(getattr(ctx.bridge, "conn", None), "pid", 0))
                    if hasattr(effect.effect, "tick"):
                        effect.effect.tick()
                ctx.bridge.turn_controls(turned(ctx.room_effects))
                # while the screen is being copied (only if the game can't turn its own picture, client/game_picture.py)
                # keep our messages out of the copy, or they'd show twice and flicker (2026-12-16)
                ctx.overlay.exclude_from_capture(any(e.active and getattr(e.effect, "old_way", False)
                                                     for e in ctx.room_effects.values()))
                if not ctx.finished_game and ctx.slot is not None:
                    if ctx.goal == 1:
                        # read the inventory LIVE: after the ending the client stops its normal tick
                        # (Jill isn't in the game), so last_inv still held the Heliport inventory and
                        # the ending was never seen (seed test 5, 2026-11-12 07:43)
                        # only when the Signal Rockets are used at the Heliport (TessarionAM 2026-12-20)
                        # 2026-12-22: the goal waits for the results screen (after the Heliport
                        # Tyrant and the ending); the rockets are only the fallback
                        now_t = time.time()
                        rockets = ctx.bridge.rockets_state_now()
                        if ctx.ending.update(ctx.bridge.current_room, rockets, now_t) \
                                and ctx.result_goal.rockets_at is None:
                            ctx.result_goal.rockets_used(now_t)
                            logger.debug("Signal Rockets fired - the goal is sent at the results screen.")
                        if rockets is not None and rockets[0]:
                            ctx.result_goal.rockets_held()
                        ended = ctx.reset_seen.update(ctx.bridge.current_room,
                                                      ctx.result_goal.rockets_at is not None
                                                      and ctx.bridge.inventory_empty_now(), now_t)
                        done = ctx.result_goal.update(ctx.bridge.result_screen_now(), now_t, ended)
                        message = "You escaped on the helicopter - game complete! Goal complete."
                    else:
                        done = ctx.bridge.current_room == GOAL_ROOM_NUMBER
                        message = "You reached the Garden Shed - you escaped the mansion! Goal complete."
                    if done:
                        await ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])
                        ctx.finished_game = True
                        logger.info(message)
                        ctx.overlay.show(message.split(" - ")[0] + "!", "info")
                if on is not None:
                    ids = {LOCATION_NAME_TO_ID[n] for n in on} & ctx.missing_locations
                    new = ids - ctx.locations_checked
                    if new:
                        ctx.locations_checked |= new
                        await ctx.send_msgs([{"cmd": "LocationChecks", "locations": list(new)}])
        except Exception:
            logger.exception("Problem in the game loop (the client keeps running):")
        until = time.monotonic() + 0.1
        try:
            while ctx.bridge is not None and time.monotonic() < until:
                beside = getattr(ctx, "_beside_shown", False)
                if beside:                       # gone the moment the inventory starts to close
                    show_beside(ctx)
                if not ctx.bridge.quick_note() and not beside:
                    break
                await asyncio.sleep(0.01)
        except Exception:
            logger.debug("Between two ticks", exc_info=True)
        await asyncio.sleep(max(0.0, until - time.monotonic()))


def launch(*args):
    async def main(parsed):
        preload_modules()
        ctx = RE1HDContext(parsed.connect, parsed.password)
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
        if gui_enabled:
            ctx.run_gui()
        ctx.run_cli()
        loop_task = asyncio.create_task(game_loop(ctx), name="RE1HD game loop")
        await ctx.exit_event.wait()
        ctx.server_address = None
        loop_task.cancel()
        await ctx.shutdown()

    parser = get_base_parser(description="Resident Evil HD Remaster client.")
    parsed, _ = parser.parse_known_args(args)
    Utils.init_logging("RE1HDClient", exception_logger="Client")
    asyncio.run(main(parsed))
