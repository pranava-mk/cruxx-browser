"""Hidden test driver for settings pass H (--test-action settings-pass-h).

It drives Window methods and checks the state. It sends no input events and no
network request (pages come from 127.0.0.1). It exits 0 if all is right and 4
if a check fails.
"""

import logging

from . import floatvideo, store
from .passftest import Driver as BaseDriver  # noqa: F401  (same exit code rule)
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("settings-pass-h",)


class Driver(BaseDriver):
    fail_code = 4

    def ask(self, tab, source):
        """Run SOURCE in the page (the main world). Return (box, done)."""
        box = {}

        def finished(view, result, _data=None):
            try:
                box["value"] = view.run_javascript_finish(result).get_js_value().to_string()
            except Exception as exc:  # the check reports the missing value
                box["error"] = str(exc)

        tab.view.run_javascript(source, None, finished, None)
        return box, lambda: bool(box)

    def run_settings_pass_h(self):
        win = self.win
        win.set_option("reduce_motion", True)
        yield self.loaded(win.active, self.page("start"))
        yield self.settled
        first = win.active
        # 1. Player: the newest tab that makes sound out of sight.
        other = win.open_tab(self.page("a"), background=True)
        yield self.loaded(other, self.page("a"))
        check(win.player_tab() is None, "player shows with no sound")
        win.sounding.heard(other, True, False)
        check(win.player_tab() is other, "player does not pick the sounding tab")
        win.sync_player()
        row = win.strip.player_row
        check(row.get_visible() and row.label.get_text() == other.title, "player row not shown")
        win.select_tab(other)
        check(win.player_tab() is None, "player shows the tab in front")
        win.select_tab(first)
        other.stilled = True
        win.sounding.heard(other, False, True)
        win.sync_player()
        check(win.player_tab() is other, "a paused tab left the player")
        check(row.toggle.get_child().kind == "play", "paused row has no play button")
        win.sounding.heard(other, False, False)
        other.stilled = False
        win.sync_player()
        check(not row.get_visible(), "player stayed after the sound stopped")
        win.sounding.heard(other, True, False)
        win.set_option("sidebar_player", False)
        check(win.player_tab() is None and not row.get_visible(), "player stayed with the setting off")
        win.set_option("sidebar_player", True)
        win.sounding.forget(other)
        win.close_tab(other)
        # 2. Site style: on the page at once, kept per host, off takes it away.
        tab = win.active
        tab.load(self.page("style").replace("style.html", "style"))
        yield self.loaded(tab, self.origin + "/style")
        yield self.settled
        host = store.registrable_host(tab.host)
        check(win.set_site_style(host, "h1{color:rgb(255, 0, 0)}"), "style not kept")
        yield self.settled
        probe = "getComputedStyle(document.getElementById('h')).color"
        box, done = self.ask(tab, probe)
        yield done
        check(box.get("value") == "rgb(255, 0, 0)", "style not on the page: %r" % box)
        win.set_option("sites_styles", False)
        box, done = self.ask(tab, probe)
        yield done
        check(box.get("value") != "rgb(255, 0, 0)", "style stayed with the setting off")
        check(win.store.style_written(host), "style was lost with the setting off")
        win.set_option("sites_styles", True)
        tab.load(self.origin + "/style?again=1")
        yield lambda: (tab.view.get_uri() or "").endswith("again=1") and not tab.view.is_loading()
        box, done = self.ask(tab, probe)
        yield done
        check(box.get("value") == "rgb(255, 0, 0)", "style not on a new load: %r" % box)
        win.set_site_style(host, "   ")
        check(not win.store.style_written(host) and host not in win.store.styles, "blank style kept")
        # 3. Floating video: minimize button and the choice of the two settings.
        check(floatvideo.own_of(True, False) == "tabs", "float own choice")
        win._start_float(tab)
        yield self.settled
        flo = win.floats[tab]
        check(flo.tuck.get_visible(), "no minimize button")
        win.set_option("float_minimize", False)
        check(not flo.tuck.get_visible(), "minimize button stayed off")
        win.set_option("float_minimize", True)
        wide = flo.get_size()[0]
        check(win.tuck_float(tab) and flo.tucked, "did not tuck")
        win.unfloat(tab)
        check(wide > 230, "float window too small to tuck")
        # 4. Reader twin: the site's own Markdown, drawn instead of the guess.
        win.set_option("reader_twins", True)
        tab.load(self.origin + "/twin")
        yield self.loaded(tab, self.origin + "/twin")
        win.select_tab(tab)
        win.toggle_reader()
        yield lambda: tab.reader
        yield self.settled
        box, done = self.ask(tab, "(document.querySelector('main h1')||{}).textContent + '|' "
                                  "+ document.querySelectorAll('li').length + '|' "
                                  "+ document.querySelectorAll('a[href^=\"javascript\"]').length")
        yield done
        check(box.get("value") == "Twin title|2|0", "twin not drawn: %r" % box)
        win.set_option("reader_twins", False)
        # 5. New tab: recent places and the Home grid.
        for name in ("a", "b", "c"):
            win.store.add_visit(self.page(name), "Page " + name)
        win.store.add_bookmark(self.page("a"), "Alpha")
        win.store.add_bookmark(self.page("b"), "Beta")
        win.set_option("newtab_recent", True)
        win.set_option("home_grid", True)
        blank = win.open_tab()
        yield self.settled
        prompt = win.prompt
        check(prompt.is_open(), "the field is not open on a blank tab")
        check(prompt.grid.get_visible() and len(prompt.grid.get_children()) == 2, "no Home grid")
        check(len(prompt.rows) == 3 and prompt.picked == -1, "no recent places, or one is chosen")
        prompt.activate_picked()
        check(win.active is blank and not blank.url, "Enter on an empty field opened something")
        win.set_option("newtab_recent", False)
        win.set_option("home_grid", False)
        prompt.close()
        prompt.open("")
        check(not prompt.rows and not prompt.grid.get_visible(), "settings off, yet rows show")
        prompt.close()
        win.close_tab(blank)
        # 6. Pinned rows: a pin shown as a row, a line with Clear, kept in the session.
        win.set_option("pins_list", True)
        pin = win.open_tab(self.page("b"), pinned=True, background=True)
        win.set_pin_listed(pin, True)
        loose = win.open_tab(self.page("c"), background=True)
        yield self.settled
        strip = win.strip
        check(strip.listed_box.get_visible() and len(strip.listed_box.get_children()) == 1,
              "no pinned row")
        check(strip.keep_line.get_visible(), "no line with Clear")
        # The store of a test run writes nothing: catch what the window hands to it.
        caught = []
        real_save = win.store.save_session
        win.store.save_session = lambda tabs, *a, **k: caught.append(tabs)
        win.save_session()
        win.store.save_session = real_save
        check(caught and any(r["listed"] for r in caught[0] if r["pinned"]),
              "listed was not kept in the session")
        win.select_tab(win.tabs[-1])
        win.clear_loose_tabs()
        yield self.settled
        check(pin in win.tabs and loose not in win.tabs, "Clear closed the wrong tabs")
        win.set_option("pins_list", False)
        yield self.settled
        check(not strip.listed_box.get_visible() and not strip.keep_line.get_visible(),
              "rows stayed with the setting off")
        win.set_option("pins_list", True)
        yield self.settled
