"""Hidden test driver for the bookmarks bar, the downloads button and more
(--test-action bookmarks-bar, downloads-button, ...).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging

from .pintest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("bookmarks-bar", "downloads-button", "switcher", "keywords", "popups")


class Driver(BaseDriver):
    def run_bookmarks_bar(self):
        win = self.win
        yield self.loaded(win.active, self.page("start"))
        win.store.bookmarks[:] = [
            {"url": self.page("a"), "title": "Alpha page"},
            {"url": self.page("b"), "title": "Beta page"}]
        check(not win.bm_bar.get_visible(), "bar shows while off")
        win.set_option("bookmarks_bar", True)
        check(win.bm_bar.get_visible() and not win.bm_side.get_visible(), "bar not above page")
        check(len(win.bm_bar.box.get_children()) == 2, "wrong button count")
        win.set_option("bookmarks_icons_only", True)
        check(len(win.bm_bar.box.get_children()) == 2, "icons only lost buttons")
        win.set_option("bookmarks_icons_only", False)
        win.set_option("bookmarks_side", True)
        check(win.bm_side.get_visible() and not win.bm_bar.get_visible(), "bar not in column")
        win.set_option("bookmarks_side", False)
        button = win.bm_bar.box.get_children()[0]
        win.bm_bar.win.open_in_current(button.url)
        yield self.loaded(win.active, self.page("a"))
        count = len(win.tabs)
        win.open_tab(button.url)
        check(len(win.tabs) == count + 1, "no new tab")
        if self.app.opts.test_shot:
            # A shot run keeps the bar on for the picture.
            win.store.bookmarks.append({"url": self.page("c"), "title": "Gamma"})
            win.set_option("bookmarks_bar", True)
            yield self.settled
            return
        win.store.bookmarks[:] = []
        win.refresh_bookmarks()
        check(not win.bm_bar.get_visible(), "empty bar shows")
        win.set_option("bookmarks_bar", False)
        yield self.settled
        log.info("bookmarks-bar ok")

    def run_downloads_button(self):
        win = self.win
        yield self.loaded(win.active, self.page("start"))
        button = win.dl_button
        check(not button.get_visible(), "button shows with no download")
        item = {"name": "f", "progress": 0.4, "done": False, "failed": False,
                "dir": "", "download": None, "view": None}
        win.downloads.append(item)
        button.sync()
        check(button.get_visible() and button.label.get_text() == "40%", "no progress shown")
        item["done"] = True
        button.sync()
        check(button.get_visible(), "button hid at once")
        check(button._timer != 0, "no linger timer")
        win.set_option("downloads_button", True)
        check(button.get_visible() and button._timer == 0, "button not kept")
        win.set_option("downloads_button", False)
        check(button._timer != 0 or not button.get_visible(), "button state wrong")
        win.downloads.remove(item)
        win.set_option("downloads_button", True)
        button.sync()
        check(button.get_visible(), "always-on button hidden")
        button.clicked()
        check(win.panel.is_open() and win.panel.mode == "downloads", "panel not opened")
        yield self.settled

    def run_switcher(self):
        win = self.win
        sw = win.tab_switcher
        first = win.active
        yield self.loaded(first, self.page("start"))
        one = win.open_tab(self.page("a"), background=True)
        two = win.open_tab(self.page("b"), background=True)
        three = win.open_tab(self.page("c"), background=True)
        win.select_tab(one)
        win.select_tab(two)
        # A quick press goes back to the tab left last.
        sw.step(False)
        check(sw.is_active(), "no ring")
        sw.finish()
        check(win.active is one, "quick press did not go back")
        # Two presses reach the third tab of the ring.
        sw.step(False)
        sw.step(False)
        ring = list(sw.ring)
        check(ring[0] is win.active and len(ring) >= 3, "bad ring")
        target = ring[2]
        yield lambda: sw.card.get_visible()
        sw.finish()
        check(win.active is target and not sw.card.get_visible(), "walk went wrong")
        # Escape leaves the tab as it was.
        here = win.active
        sw.step(False)
        sw.finish(go=False)
        check(win.active is here, "cancel moved the tab")
        # Pins can stay out of the ring.
        win.pin_tab(three)
        win.select_tab(one)
        win.set_option("tabs_switcher_leaves_out_pins", True)
        sw.step(False)
        check(three not in sw.ring, "pin in ring")
        sw.finish(go=False)
        win.set_option("tabs_switcher_leaves_out_pins", False)
        sw.step(False)
        check(three in sw.ring, "pin missing from ring")
        sw.finish(go=False)
        yield self.settled

    def run_keywords(self):
        from . import sitesearch
        win = self.win
        yield self.loaded(win.active, self.page("start"))
        win.set_option("keywords", [{"keyword": "ex", "template": "https://example.com/s?q=%s"}])
        rows = win.prompt.offers("ex hello world")
        check(rows[0]["url"] == "https://example.com/s?q=hello%20world", "keyword not followed")
        win.set_option("search_keywords", False)
        rows = win.prompt.offers("ex hello")
        check("example.com" not in rows[0]["url"], "keyword used while off")
        win.set_option("search_keywords", True)
        rows = win.prompt.offers("yt cats")
        check("youtube.com" in rows[0]["url"], "built-in word not followed")
        rows = win.prompt.offers("red")
        check(any(r["kind"] == "site" for r in rows), "no site offer")
        check(sitesearch.problem("ex", "https://a.com/%s", win.store.settings["keywords"]),
              "duplicate allowed")
        yield self.settled

    def run_popups(self):
        win = self.win
        yield self.loaded(win.active, self.page("start"))
        tab = win.active
        check(not tab._site_may_popup(), "allowed at start")
        win.set_option("popups_allowed", ["127.0.0.1"])
        check(tab._site_may_popup(), "listed site not allowed")
        win.menu_button.get_popup().popup_at_widget  # menu exists
        win._on_menu_show()
        check(win.popup_allow_item.get_active(), "menu item not checked")
        win._on_popup_allow_toggled(type("I", (), {"get_active": lambda s: False})())
        check(not tab._site_may_popup(), "site not removed")
        try:
            win.store.set_option("popups_allowed", ["bad host"])
            check(False, "bad host saved")
        except ValueError:
            pass
        yield self.settled
