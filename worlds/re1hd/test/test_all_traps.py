"""2026-12-16 release check (TessarionAM: "test all traps"): every trap and special the generator can
place goes through the bridge once, with Jill in the game, and is counted as delivered. Fun traps
must reach the client (fun_requests, or handled by the bridge itself)."""
import unittest

from .test_client import TrapAndDeathLinkTests
from ..client.game_bridge import EFFECT_ITEMS, FUN_TRAPS, WRONG_DOOR
from ..items import item_table


class EveryTrap(TrapAndDeathLinkTests):

    def test_every_effect_item_is_an_item(self):
        for name in EFFECT_ITEMS:
            self.assertIn(name, item_table, name)

    def test_every_trap_item_is_handled(self):
        traps = {n for n, d in item_table.items() if d.group in ("Traps", "Fun Traps")} | {"Infinite Ammo (60s)"}
        self.assertEqual(traps - EFFECT_ITEMS, set())

    def test_each_trap_is_delivered_once(self):
        for name in sorted(EFFECT_ITEMS):
            with self.subTest(trap=name):
                self.setUp()
                self.jill()
                b = self.bridge()
                b.tick([self.trap(name)])
                self.assertEqual(b.state.delivered, 1, name)
                b.room_since -= 5                              # room traps wait for the room to settle
                b.tick([self.trap(name)])                      # never applied twice
                self.assertEqual(b.state.delivered, 1, name)
                if name in FUN_TRAPS and name not in ("Fake Item Trap", "Self-Destruct Trap",
                                                      "Fake Death Link Trap"):
                    self.assertIn(name, [r[0] for r in b.fun_requests], name)


class EveryFunTrapOnTheClient(unittest.TestCase):
    """Every fun trap the bridge hands over runs in the client without an error, says nothing while
    it plays and lets its held "sent you" line through when it's over."""

    def make_ctx(self, screen_works=True):
        from ..client.screen_colour import RoomEffect

        class Effect:
            def apply(self): return screen_works
            def suspend(self): pass
            def resume(self): pass
            def remove(self): pass

        class Overlay:
            def __init__(self): self.shown = []
            def show(self, *a): self.shown.append(("show",) + a)
            def show_screen(self, *a): self.shown.append(("screen",) + a)
            def show_flash(self, *a): self.shown.append(("flash",) + a)

        class Bridge:
            current_room = 0x106
            conn = None

        class Ctx:
            pass
        ctx = Ctx()
        ctx.bridge = Bridge()
        ctx.bridge.notices, ctx.bridge.timed_notices, ctx.bridge.fun_done = [], [], []
        ctx.overlay = Overlay()
        ctx.room_effects = {n: RoomEffect(n, Effect(), lambda: 0, lambda: 0.0)
                            for n in ("Black and White Trap", "Upside Down Trap", "1996 Trap", "Mirror Trap")}
        ctx.black_and_white = ctx.room_effects["Black and White Trap"]
        return ctx

    def test_every_fun_trap(self):
        from ..client import RE1HDClient as c
        from ..client.game_bridge import FUN_TRAPS
        handed_over = sorted(FUN_TRAPS - {"Fake Item Trap", "Self-Destruct Trap", "Fake Death Link Trap"})
        for works in (True, False):
            for name in handed_over:
                with self.subTest(trap=name, screen_works=works):
                    ctx = self.make_ctx(works)
                    c.run_fun_trap(ctx, name, "Bob")
                    for effect in ctx.room_effects.values():      # walk into the next room
                        effect.tick(0x105, 0)
                    self.assertTrue(ctx.bridge.fun_done, f"{name}: its held line is never let through")
                    self.assertEqual({d[1] for d in ctx.bridge.fun_done}, {name})
                    text = " ".join(str(n) for n in ctx.bridge.notices + ctx.bridge.timed_notices)
                    self.assertNotIn("PC", text)
