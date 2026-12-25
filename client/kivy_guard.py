"""One failed drawing rule must not freeze the client's window (TessarionAM 2026-12-24: "My Client also crashed and I
couldn't tab into it").

Kivy keeps the rules that wait for the next frame in a linked list and runs them in Builder.sync. When one of them
raises, sync leaves the list half undone, and from then on every frame fails at the same place: the window never draws
again (his log: "Line.width: Invalid width value, must be > 0" at 15:02:18, while the window moved from one display to
the other, then the same TypeError 155,777 times). Everything else kept working.

Here a rule that fails is skipped and noted once, and the rest of the list runs."""
import logging

log = logging.getLogger("RE1HDClient")


def install() -> bool:
    from kivy.lang import builder
    if getattr(builder.BuilderBase.sync, "re1hd", False):
        return True
    if not hasattr(builder, "_delayed_start") or not hasattr(builder, "call_fn"):
        return False                                         # another kivy: left as it is
    noted = set()

    def sync(self):
        args = builder._delayed_start
        while args is not None and args is not StopIteration:
            try:
                builder.call_fn(args[:-1], None, None)
            except ReferenceError:                           # the widget is gone (kivy's own case)
                pass
            except Exception as exc:
                rule = args[3]
                where = (getattr(getattr(rule, "ctx", None), "filename", None), getattr(rule, "line", None))
                if where not in noted:
                    noted.add(where)
                    log.debug("The client's window: a drawing rule was skipped (%s line %s, %s).", *where, exc)
            args[-1], args = None, args[-1]
        builder._delayed_start = None

    sync.re1hd = True
    builder.BuilderBase.sync = sync
    return True
