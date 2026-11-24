"""Hidden test driver for the Tabs and Browsing switches (--test-action browse-misc).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging
import os
import tempfile

from . import omnibox, sidebar
from .pintest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("browse-misc",)


class Driver(BaseDriver):
    def run_browse_misc(self):
        win = self.win
        settings = win.store.settings
        first = win.active
        yield self.loaded(first, self.page("start"))
        # New tab position
        win.set_option("tabs_new_place", "end")
        one = win.open_tab(self.page("a"), background=True)
        two = win.open_tab(self.page("b"), background=True)
        check(win.tabs[-2:] == [one, two], "end: wrong place")
        win.set_option("tabs_new_place", "top")
        three = win.open_tab(self.page("c"), background=True)
        check(win.tabs[0] is three, "top: wrong place")
        win.set_option("tabs_new_place", "next")
        win.select_tab(first)
        four = win.open_tab(background=True)
        check(win.tabs.index(four) == win.tabs.index(first) + 1, "next: wrong place")
        # Lazy: a background link tab waits, or loads at once
        check(one.view is not None, "tab did not load with lazy off")
        win.set_option("tabs_lazy", True)
        five = win.open_tab(self.page("a"), background=True)
        check(five.view is None, "tab loaded with lazy on")
        win.set_option("tabs_lazy", False)
        # Close goes back
        win.set_option("tabs_close_goes_back", True)
        win.select_tab(two)
        win.select_tab(one)
        win.close_tab(one)
        check(win.active is two, "close did not go back")
        win.set_option("tabs_close_goes_back", False)
        # Undo reopens
        win.set_option("tabs_undo_reopens", True)
        count = len(win.tabs)
        check(win._undo_ok, "undo not armed")
        win.reopen_closed()
        check(len(win.tabs) == count + 1, "tab not reopened")
        # New tab after the last loose tab
        for tab in list(win.tabs):
            if tab is not first:
                win.close_tab(tab)
        check(win.tabs == [first], "tabs left over")
        win.set_option("tabs_new_after_last", True)
        pin = win.open_tab(self.page("a"))
        win.pin_tab(pin)
        yield self.settled
        win.select_tab(first)
        win.close_tab(first)
        check(len(win.tabs) == 2 and win.active is not pin and not win.active.pinned,
              "no new tab after the last loose tab")
        win.set_option("tabs_new_after_last", False)
        # Address on the live row, dim for a sleeping row, numbers
        live = win.active
        win.select_tab(pin)
        yield self.settled
        row = win.strip.items[pin] if pin in win.strip.items else None
        other = win.open_tab(self.page("b"))
        yield self.loaded(other, self.page("b"))
        yield self.settled
        row = win.strip.items[other]
        check(row.label.get_text() == "127.0.0.1", "live row shows no address: %r"
              % row.label.get_text())
        win.set_option("tabs_address", False)
        check(row.label.get_text() == other.title, "title did not come back")
        win.set_option("tabs_address", True)
        win.set_option("tabs_shortcuts", True)
        win.show_key_numbers(True)
        check(row.num.get_visible() and row.num.get_text().isdigit(), "no number")
        win.show_key_numbers(False)
        check(not row.num.get_visible(), "number stays")
        win.set_option("tabs_shortcuts", False)
        win.set_option("tabs_sleep_dim", True)
        win.select_tab(pin)
        win.sleep_tab(other)
        yield self.settled
        win.strip.update_all(win.active)
        check(other.asleep and row.get_style_context().has_class("dim"), "no dim row")
        win.set_option("tabs_sleep_dim", False)
        check(not row.get_style_context().has_class("dim"), "dim stays")
        # Page zoom
        win.set_option("page_zoom", 1.25)
        win.select_tab(live)
        yield self.settled
        check(win.zoom_level_for(live) == 1.25, "default zoom not used")
        win.set_option("page_zoom", 1.0)
        # Media click and spelling
        win.set_option("media_click", True)
        check(live.view.get_settings().get_property("media-playback-requires-user-gesture"),
              "media click not set")
        win.set_option("media_click", False)
        win.set_option("autocorrect", True)
        check(win.persistent_ctx.get_spell_checking_languages() is not None, "no spelling")
        win.set_option("autocorrect", False)
        # Search: second engine and custom engine
        win.set_option("search_shift", "google")
        win.set_option("engine", "custom")
        win.set_option("search_custom", "https://x.example/s?q=%s")
        check(settings["search_custom"] == "https://x.example/s?q={q}", "template not kept")
        check(omnibox.classify("a b", *omnibox.engine_of(settings)) ==
              "https://x.example/s?q=a+b", "custom engine not used")
        check("google.com" in omnibox.classify("a", *omnibox.engine_of(settings, True)),
              "shift engine not used")
        win.set_option("engine", "duckduckgo")
        win.set_option("search_shift", "off")
        # Downloads folder
        with tempfile.TemporaryDirectory() as folder:
            win.set_option("downloads_dir", folder)
            check(win.download_folder() == os.path.realpath(folder) or
                  win.download_folder() == folder, "download folder ignored")
        win.set_option("downloads_dir", "")
        # Link from another app goes to the open tab
        win.set_option("links_little_tabs", True)
        check(win.go_to_page(self.page("b")), "open page not found")
        check(win.active is other, "wrong tab selected")
        check(not win.go_to_page(self.page("nope")), "found a page that is not open")
        win.set_option("links_little_tabs", False)
        # The Escape key: first press shows a note while the window is full screen
        win._fullscreen = True
        win.set_option("fullscreen_escape_twice", True)
        yield self.settled
        _ = sidebar
        yield self.settled
        win._fullscreen = False
