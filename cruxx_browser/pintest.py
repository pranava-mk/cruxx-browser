"""Hidden test driver for pins (--test-action pin-putdown, pin-home, pin-everywhere).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging

from gi.repository import GLib

log = logging.getLogger(__name__)
ACTIONS = ("pin-putdown", "pin-home", "pin-everywhere")
STEP_MS = 50
STEP_LIMIT_S = 10
# Wait before the exit so that the window draws its last state (see --test-shot).
SETTLE_MS = 800


class Failure(Exception):
    pass


def check(condition, why):
    if not condition:
        raise Failure(why)


class Driver:
    # The exit code of a failed check. A driver can use another one.
    fail_code = 5

    def __init__(self, app, action, port):
        self.app = app
        self.win = app.window
        self.action = action
        self.origin = "http://127.0.0.1:%d" % port
        self.steps = None
        self.waiting = None
        self.left = 0
        self.count = 0

    def page(self, name):
        return "%s/%s.html" % (self.origin, name)

    def start(self):
        self.steps = getattr(self, "run_" + self.action.replace("-", "_"))()
        GLib.timeout_add(STEP_MS, self._tick)
        return False

    def _tick(self):
        try:
            if self.waiting is not None:
                if self.waiting():
                    self.waiting = None
                else:
                    self.left -= 1
                    check(self.left > 0, "timeout in step %d" % self.count)
                    return True
            while True:
                self.waiting = next(self.steps)
                self.count += 1
                self.left = STEP_LIMIT_S * 1000 // STEP_MS
                if self.waiting is None or not self.waiting():
                    break
                self.waiting = None
        except StopIteration:
            GLib.timeout_add(SETTLE_MS, self.app._exit, 0)
            return False
        except Failure as exc:
            log.error("pin test failed: %s", exc)
            GLib.timeout_add(SETTLE_MS, self.app._exit, self.fail_code)
            return False
        except Exception:
            log.exception("pin test broke")
            GLib.timeout_add(SETTLE_MS, self.app._exit, 6)
            return False
        return True

    # helpers for the steps
    @staticmethod
    def loaded(tab, url):
        def done():
            view = tab.view
            return (view is not None and not view.is_loading()
                    and (view.get_uri() or "").rstrip("/") == url.rstrip("/"))
        return done

    def settled(self):
        return self.win._refresh_src == 0

    def pin_at(self, name):
        """Open a pin on a page. Wait until it loads."""
        tab = self.win.open_tab(self.page(name), pinned=True)
        return tab

    # pin-putdown: close puts the pin down, with and without "go home"
    def run_pin_putdown(self):
        win = self.win
        pin = self.pin_at("a")
        yield self.loaded(pin, self.page("a"))
        loose = win.open_tab(self.page("b"))
        yield self.loaded(loose, self.page("b"))
        win.select_tab(pin)
        pin.load(self.page("c"))
        yield self.loaded(pin, self.page("c"))
        check(pin.wandered, "pin should have wandered")
        closed_before = len(win.closed)
        win.close_tab(pin)
        check(pin in win.tabs and pin.pinned, "close removed the pin")
        check(pin.asleep, "put down pin has a view")
        check(pin.stored_url == self.page("a"), "pin did not go home")
        check(not pin.wandered, "pin still wandered")
        check(win.active is loose, "did not select the previous tab")
        check(len(win.closed) == closed_before, "a pin entered the closed list")
        # With the setting off, the pin keeps the page it was on.
        win.set_option("pins_go_home", False)
        win.select_tab(pin)
        check(not pin.asleep, "select did not wake the pin")
        yield self.loaded(pin, self.page("a"))
        pin.load(self.page("c"))
        yield self.loaded(pin, self.page("c"))
        win.select_tab(loose)
        win.select_tab(pin)
        win.close_tab(pin)
        check(pin.asleep and pin.stored_url == self.page("c"), "pin lost its page")
        check(win.active is loose, "did not select the previous tab (2)")
        win.set_option("pins_go_home", True)
        # A middle click and Ctrl+W use the same path: close_tab.
        # The only tab case: a pin that is the only tab makes a new tab.
        for tab in list(win.tabs):
            if tab is not pin:
                win.close_tab(tab)
        win.select_tab(pin)
        yield self.loaded(pin, self.page("c"))
        win.close_tab(pin)
        check(win.active is not pin and win.active in win.tabs, "no tab after the last pin")
        check(pin in win.tabs and pin.asleep, "last pin was removed")
        # Final state for a shot: one awake pin, one asleep pin.
        awake = self.pin_at("b")
        yield self.loaded(awake, self.page("b"))
        win.select_tab(win.tabs[-1])
        yield self.settled

    # pin-home: double-click goes home, Ctrl+click moves the page out
    def run_pin_home(self):
        win = self.win
        pin = self.pin_at("a")
        yield self.loaded(pin, self.page("a"))
        pin.load(self.page("c"))
        yield self.loaded(pin, self.page("c"))
        check(pin.wandered, "pin should have wandered")
        check(win.pin_go_home(pin), "go home refused")
        yield self.loaded(pin, self.page("a"))
        check(not win.pin_go_home(pin), "go home at home should do nothing")
        pin.load(self.page("a") + "#x")
        yield lambda: (pin.view.get_uri() or "").endswith("#x")
        check(not pin.wandered, "a fragment counts as another page")
        # Ctrl+click at home opens the home in a new loose tab.
        count = len(win.tabs)
        fresh = win.pin_ctrl_click(pin)
        check(fresh is not None and not fresh.pinned and len(win.tabs) == count + 1,
              "ctrl-click at home made no loose tab")
        check(fresh.url == self.page("a") or fresh.stored_url == self.page("a"),
              "loose tab has the wrong page")
        yield self.loaded(fresh, self.page("a"))
        # Ctrl+click on a wandered pin: the page leaves, the pin goes home.
        win.select_tab(pin)
        pin.load(self.page("c"))
        yield self.loaded(pin, self.page("c"))
        win.set_custom_title(pin, "Mail")
        view = pin.view
        moved = win.pin_ctrl_click(pin)
        check(moved is pin and not pin.pinned and pin.home == "", "old tab is not loose")
        check(pin.view is view and pin.url == self.page("c"), "page did not stay in the tab")
        check(view.can_go_back(), "history was lost")
        new = [t for t in win.tabs if t.pinned]
        check(len(new) == 1 and new[0] is not pin, "no new pin")
        new = new[0]
        check(new.asleep and new.home == self.page("a") and new.stored_url == self.page("a"),
              "new pin is not at home, asleep")
        check(new.title == "Mail", "new pin lost its name")
        check(win.tabs.index(new) < win.tabs.index(pin), "pin is not before the loose tab")
        # Page titles do not change a pin name. Unpin clears name and home.
        new.stored_title = "Other page"
        check(new.title == "Mail", "page title changed the pin name")
        win.unpin_tab(new)
        check(not new.pinned and new.home == "" and new.pin_title == "", "unpin kept data")
        # A private tab cannot be pinned.
        private = win.open_tab(private=True)
        win.pin_tab(private)
        private.pinned = True
        check(not private.pinned, "a private tab was pinned")
        win.close_tab(private)
        # Final state for a shot: a renamed pin and a wandered pin.
        shown = self.pin_at("b")
        yield self.loaded(shown, self.page("b"))
        win.set_custom_title(shown, "News")
        shown.load(self.page("c"))
        yield self.loaded(shown, self.page("c"))
        yield self.settled

    # pin-everywhere: the pins of the first space show in every space
    def run_pin_everywhere(self):
        win = self.win
        pin = self.pin_at("a")
        yield self.loaded(pin, self.page("a"))
        win.new_space()
        check(win.space_index == 1 and pin not in win.tabs, "new space is wrong")
        check(pin not in win.shown_tabs(), "pin shows with the setting off")
        win.set_option("pins_everywhere", True)
        check(win.shown_tabs()[0] is pin, "pin missing in the other space")
        yield lambda: pin in win.strip.items and self.settled()
        win.select_tab(pin)
        check(win.space_index == 1 and win.active is pin, "select changed the space")
        check(not pin.asleep, "pin did not wake")
        win.switch_space(0)
        win.switch_space(1)
        check(win.active is pin, "the pin was not kept active in the other space")
        win.close_tab(pin)
        check(pin.asleep and win.active is not pin and win.active in win.tabs,
              "put down in the other space failed")
        win.select_tab(pin)
        win.set_option("pins_everywhere", False)
        check(win.active in win.tabs and pin not in win.shown_tabs(),
              "setting off left the pin")
        win.set_option("pins_everywhere", True)
        win.select_tab(pin)
        win.close_tab(pin)
        yield self.settled
