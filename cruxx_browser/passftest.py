"""Hidden test driver for settings pass F (--test-action settings-pass-f).

It drives Window methods and checks the state. It sends no input events and no
network request (pages come from 127.0.0.1; the suggest parser is a unit test).
It exits 0 if all is right and 4 if a check fails.
"""

import logging
import types

from . import window as window_mod
from .pintest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("settings-pass-f",)


class FakeRequest:
    """A notification request that records the answer."""

    answer = None

    def deny(self):
        self.answer = "deny"

    def allow(self):
        self.answer = "allow"


class Driver(BaseDriver):
    fail_code = 4

    def run_settings_pass_f(self):
        win = self.win
        win.set_option("reduce_motion", True)
        yield self.loaded(win.active, self.page("start"))
        yield self.settled
        # Close after: an old loose tab closes, the tab in front and a pin stay.
        old = win.open_tab(self.page("a"), background=True)
        pin = win.open_tab(self.page("b"), pinned=True, background=True)
        win.select_tab(win.tabs[0])
        yield self.settled
        old.last_active -= 3 * 86400
        pin.last_active -= 3 * 86400
        win.active.last_active -= 3 * 86400
        win.set_option("tabs_close_after", 24)
        win.sleep_tick()
        check(old not in win.tabs, "close-after kept an old tab")
        check(pin in win.tabs and win.active in win.tabs, "close-after closed a pin or the front tab")
        check(any(item["url"] == self.page("a") for item in win.closed), "closed tab is not in the undo list")
        win.set_option("tabs_close_after", 0)
        # Notifications off: denied at once, with no bar.
        win.set_option("notifications_ask", False)
        # A stand-in for the WebKit class: WebKit crashes when it frees a request that
        # Python made. Only the class checks in ask_permission see the stand-in.
        real = FakeRequest()
        saved = window_mod.WebKit2
        window_mod.WebKit2 = types.SimpleNamespace(
            PointerLockPermissionRequest=type("PointerLock", (), {}),
            UserMediaPermissionRequest=type("UserMedia", (), {}),
            NotificationPermissionRequest=FakeRequest)
        try:
            win.ask_permission(win.active, real)
        finally:
            window_mod.WebKit2 = saved
        check(real.answer == "deny" and not win.bars.get_children(), "notification was not denied")
        win.set_option("notifications_ask", True)
        # Swipe back closes a tab that a link opened and that cannot go back.
        base = win.active
        child = win.open_tab(self.page("a"), opener=base, link="front")
        yield self.loaded(child, self.page("a"))
        yield self.settled
        check(win.active is child and child.opener is base, "link tab has no opener")
        win._back()
        yield self.settled
        check(child not in win.tabs, "back did not close the link tab")
        check(win.active is base, "back did not land on the tab before")
        win.set_option("tabs_swipe_back_closes", False)
        child = win.open_tab(self.page("a"), opener=base, link="front")
        yield self.loaded(child, self.page("a"))
        win._back()
        check(child in win.tabs, "back closed the tab with the setting off")
        win.close_tab(child)
        win.set_option("tabs_swipe_back_closes", True)
        # Cards: gap on the far side and the bottom, corners.
        base = [t for t in win.tabs if not t.pinned][0]
        win.select_tab(base)
        win.set_option("layout_cards", True)
        check(win.overlay.get_margin_end() == 8 and win.overlay.get_margin_bottom() == 8,
              "no card gap")
        check(win.overlay.radius == 10, "no card corners")
        win._fullscreen = True
        win.apply_cards()
        check(win.overlay.get_margin_end() == 0, "card stays in full screen")
        win.set_option("layout_cards_full", True)
        check(win.overlay.get_margin_end() == 8, "card does not stay with the setting")
        win.set_option("layout_cards_full", False)
        win._fullscreen = False
        win.apply_cards()
        # Address entry: shows the address of the page, with no scheme.
        win.set_option("address_shown", True)
        win.set_option("address_width", 500)
        win.sync_helm()
        entry = win.strip.side_address
        check(entry.get_visible(), "no address entry in the column")
        check(entry.get_text() == self.origin[len("http://"):] + "/start.html", "wrong address: %r" % entry.get_text())
        win.set_side("top")
        yield self.settled
        top = win.strip.top_address
        check(top.get_visible() and top.get_preferred_width()[1] >= 500, "no wide address in the top strip")
        kids = win.strip.top_inner.get_children()
        check(kids.index(top) < kids.index(win.strip.top_pager), "address is not before the tabs")
        win.set_side("left")
        yield self.settled
