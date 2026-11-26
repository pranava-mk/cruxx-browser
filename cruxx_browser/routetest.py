"""Hidden test driver for links (--test-action space-routes, little, popup-window).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 4 if a check fails.
"""

from gi.repository import Gtk

from .pintest import Driver as _Driver, check

ACTIONS = ("space-routes", "little", "popup-window")


class Driver(_Driver):
    fail_code = 4

    def local(self, name):
        """Return a page of the test server under the name localhost."""
        return self.page(name).replace("127.0.0.1", "localhost")

    # space-routes: a rule sends a link to its space
    def run_space_routes(self):
        win = self.win
        first = win.space
        second = win.new_space("Work")
        check(second is not None and win.space_index == 1, "no second space")
        win.switch_space(0)
        win.set_option("spaces_link_rules", [{"host": "localhost", "space_id": second.id}])
        win.set_option("spaces_links", True)
        yield self.settled
        count = len(win.tabs)
        # A link that opens a tab (a click or a pop-up) goes to the space of the rule.
        tab = win.open_tab(self.local("a"), clean=True, opener=win.active, link="front")
        check(win.space_index == 1 and tab in second.tabs, "link tab did not land in space 2")
        check(len(first.tabs) == count, "space 1 changed")
        yield self.loaded(tab, self.local("a"))
        # A link with no rule stays here.
        win.switch_space(0)
        plain = win.open_tab(self.page("b"), clean=True, opener=win.active, link="front")
        check(win.space_index == 0 and plain in first.tabs, "link without rule moved")
        yield self.loaded(plain, self.page("b"))
        # Same-tab navigation does not move the tab.
        plain.load(self.local("c"))
        yield self.loaded(plain, self.local("c"))
        check(plain in first.tabs and win.space_index == 0, "same-tab load moved the tab")
        # Upstream: SpaceRoutes.swift:19-22. A typed address stays where it is.
        before = len(second.tabs)
        win.open_in_current(self.local("d"), clean=True)
        check(win.space_index == 0 and len(second.tabs) == before, "typed address moved")
        yield self.loaded(plain, self.local("d"))
        # A link from another app with a rule opens in the space, not in a small window.
        win.set_option("links_little", True)
        win.open_external(self.local("f"))
        check(not win.littles and win.space_index == 1, "rule did not come before little")
        win.set_option("links_little", False)
        win.switch_space(0)
        # Switch off: no move.
        win.set_option("spaces_links", False)
        win.switch_space(0)
        before = len(second.tabs)
        win.open_tab(self.local("e"), clean=True, opener=win.active, link="front")
        check(win.space_index == 0 and len(second.tabs) == before, "rule works when off")
        win.set_option("spaces_links", True)
        # A rule of a deleted space is dropped.
        win.delete_space(1, confirm=False)
        check(win.store.settings["spaces_link_rules"] == [], "rule of a deleted space stays")
        yield self.settled

    # little: a link opens in a little window. Keep as tab moves it into the main window.
    def run_little(self):
        win = self.win
        win.set_option("links_little", True)
        win.open_external(self.page("a"))
        check(len(win.littles) == 1, "no little window")
        little = win.littles[0]
        check(little.get_visible(), "little window is not shown")
        tab = little.tab
        yield self.loaded(tab, self.page("a"))
        view = tab.view
        count = len(win.tabs)
        check(tab not in win.tabs, "little page is a tab already")
        # Close drops the page.
        win.close_little(little)
        check(not win.littles and tab.view is None, "close kept the page")
        win.open_external(self.page("b"))
        little = win.littles[0]
        tab = little.tab
        yield self.loaded(tab, self.page("b"))
        view = tab.view
        little.keep.clicked()
        check(not win.littles, "little window stays")
        check(len(win.tabs) == count + 1 and tab in win.tabs, "no new tab")
        check(tab.view is view and win.active is tab, "page reloaded or not shown")
        check(not little.get_realized() or not little.get_visible(), "little window is visible")
        check(tab.holder is None, "tab still has a holder")
        yield self.loaded(tab, self.page("b"))
        win.set_option("links_little", False)
        # The launcher: Enter in the address field opens a little window.
        win.set_option("launcher_little", True)
        win.launcher_blank = win.open_tab()
        win.open_in_current(self.page("c"), clean=True)
        check(len(win.littles) == 1, "launcher made no little window")
        win.close_little(win.littles[0])
        win.set_option("launcher_little", False)
        # The chooser: one button for each space. A pick sends the link there.
        win.new_space("Work")
        win.switch_space(0)
        win.set_option("links_ask", True)
        win.open_external(self.page("d"))
        check(win._ask_pop is not None, "no chooser")
        pop = win._ask_pop
        buttons = []

        def find(widget):
            if isinstance(widget, Gtk.Button):
                buttons.append(widget)
            elif isinstance(widget, Gtk.Container):
                widget.foreach(find)
        find(pop.get_child())
        check(len(buttons) == 2, "chooser has %d buttons" % len(buttons))
        buttons[1].clicked()
        yield lambda: win.space_index == 1 and any(
            t.stored_url == self.page("d") or t.url == self.page("d") for t in win.tabs)
        # No pick (Esc or click outside) uses the current space.
        win.switch_space(0)
        win.open_external(self.page("e"))
        win._ask_pop.popdown()
        yield lambda: any(t.stored_url == self.page("e") or t.url == self.page("e")
                          for t in win.tabs) and win.space_index == 0
        win.set_option("links_ask", False)
        yield self.settled

    # popup-window: a pop-up with a size opens in a little window, another in a tab
    def run_popup_window(self):
        win = self.win

        def pop(tab, features):
            # A script that the browser itself runs counts as a user gesture.
            self.pops = getattr(self, "pops", 0) + 1
            tab.view.run_javascript("window.open('/popped.html','p%d'%s)" % (self.pops, features),
                                    None, None, None)

        count = len(win.tabs)
        opener = win.open_tab(self.page("a"))
        yield self.loaded(opener, self.page("a"))
        pop(opener, ",'width=420,height=300'")
        yield lambda: len(win.littles) == 1
        little = win.littles[0]
        width, height = little.get_default_size()
        check((width, height) == (420, 300), "little size is %dx%d" % (width, height))
        check(len(win.tabs) == count + 1, "sized pop-up made a tab")
        win.close_little(little)
        # With the setting off, the same pop-up is a tab.
        win.set_option("tabs_popup_windows", False)
        opener._last_popup = None
        pop(opener, ",'width=420,height=300'")
        yield lambda: len(win.tabs) == count + 2
        check(not win.littles, "setting off but a little window opened")
        win.set_option("tabs_popup_windows", True)
        # A pop-up with no size is a tab.
        opener._last_popup = None
        pop(opener, "")
        yield lambda: len(win.tabs) == count + 3
        check(not win.littles, "a window with no size became a little window")
        yield self.settled
