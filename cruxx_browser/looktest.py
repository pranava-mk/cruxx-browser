"""Hidden test driver for the Appearance and General switches
(--test-action look-dusk, look-misc).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging
import os

from . import glass, motion, store
from .pintest import Driver as BaseDriver
from .pintest import check
from .tab import WORLD, Tab

log = logging.getLogger(__name__)
ACTIONS = ("look-dusk", "look-misc")


class Driver(BaseDriver):
    def ask_js(self, tab, source, box):
        """Run SOURCE in the isolated world. Put the answer in BOX[0]."""
        box.clear()

        def done(view, result, _data=None):
            try:
                box.append(view.run_javascript_in_world_finish(result).get_js_value().to_boolean())
            except Exception as exc:  # GLib.Error
                log.error("js failed: %s", exc)
                box.append(None)

        tab.view.run_javascript_in_world(source, WORLD, None, done, None)
        return lambda: bool(box)

    def run_look_dusk(self):
        win = self.win
        probe = "document.documentElement.classList.contains('__cruxx-dusk')"
        win.set_option("look", "dark")
        win.set_option("pages_dusk", True)
        check(win.colors["mode"] == "dark" and win.dusk_on(), "dusk is off in a dark look")
        tab = win.open_tab(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        box = []
        yield self.ask_js(tab, probe, box)
        check(box[0] is True, "a light page is not darkened")
        win.set_option("look", "light")
        check(win.colors["mode"] == "light" and not win.dusk_on(), "dusk is on in a light look")
        yield lambda: True
        box2 = []
        yield self.ask_js(tab, probe, box2)
        check(box2[0] is False, "dusk stays after the look turns light")
        win.set_option("look", "dark")
        box3 = []
        yield self.ask_js(tab, probe, box3)
        check(box3[0] is True, "dusk does not come back")
        win.set_option("pages_dusk", False)
        box4 = []
        yield self.ask_js(tab, probe, box4)
        check(box4[0] is False, "dusk stays after the switch is off")
        yield self.settled

    def run_look_misc(self):
        from . import sidebar
        win = self.win
        settings = win.store.settings
        # Quit confirm
        asked = []
        win.set_option("quit_confirm", False)
        check(win.confirm_quit(lambda *a: asked.append(a) or False) and not asked,
              "quit asked while off")
        win.set_option("quit_confirm", True)
        check(not win.confirm_quit(lambda *a: asked.append(a) or False) and asked,
              "quit did not ask")
        check(win.confirm_quit(lambda *a: True), "quit refused after yes")
        win.set_option("quit_confirm", False)
        # Glass: class, grain file in the cache folder
        win.set_option("window_glass", True)
        win.set_option("window_glass_grain", 0.5)
        check(win.get_style_context().has_class("glass"), "no glass class")
        check(os.path.isfile(glass.grain_path(store.cache_dir(), 5)), "no grain tile")
        win.set_option("window_glass", False)
        check(not win.get_style_context().has_class("glass"), "glass class stays")
        # Looks: roomy rows, high contrast, give, compact
        tab = win.open_tab(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        yield self.settled
        win.set_option("sidebar_roomy", True)
        yield lambda: win._refresh_src == 0 and tab in win.strip.items
        check(win.strip.items[tab].get_size_request()[1] == sidebar.ROOMY_HEIGHT,
              "row is not roomy")
        win.set_option("sidebar_roomy", False)
        win.set_option("tabs_high_contrast", True)
        win.set_option("tabs_give", True)
        ctx = win.get_style_context()
        check(ctx.has_class("contrast") and ctx.has_class("give"), "look classes missing")
        win.set_option("tabs_compact", True)
        check(win.strip.top_inner.get_size_request()[1] == sidebar.COMPACT_HEIGHT, "not compact")
        win.set_option("tabs_compact", False)
        # Glyph: letters hide the favicon
        win.set_option("glyph", "letters")
        win.strip.update_all(win.active)
        # Pin counts
        win.set_option("tabs_pin_counts", True)
        pin = Tab(win, "https://a.example/", "(3) Chat", pinned=True)
        tile = sidebar.PinTile(win, pin, 34, 34)
        check(tile.badge.get_visible() and tile.badge.get_text() == "3", "no badge")
        win.set_option("tabs_pin_counts", False)
        tile.update(False)
        check(not tile.badge.get_visible(), "badge stays")
        # Webmail
        opened = []
        win.open_tab = lambda url="", **kw: opened.append(url)
        win.set_option("mail_webmail", "gmail")
        check(win.open_mailto("mailto:a@b.c?subject=Hi"), "mailto not opened")
        check(opened and opened[0].startswith("https://mail.google.com/"), "wrong compose page")
        win.set_option("mail_webmail", "none")
        check(not win.open_mailto("mailto:a@b.c"), "mailto opened with no webmail")
        # Power: light motion
        win.set_option("motion_light", True)
        win._power.on_battery = True
        win.apply_motion()
        check(motion.reduced(), "no simple motion on battery")
        win._power.on_battery = False
        win.apply_motion()
        check(not motion.reduced() or settings["reduce_motion"], "simple motion stays")
        # Loading line stays hidden at rest
        win.set_option("fold_loading_line", True)
        win.strip_visible = False
        win._sync_loadline()
        check(not win.loadline.get_visible() or win.active.view.is_loading(), "loadline stuck")
        win.strip_visible = True
        yield self.settled
