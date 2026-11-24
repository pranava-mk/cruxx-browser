"""Hidden test driver for spaces (--test-action swipe, swipe-new, swipe-back,
swipe-top, swipe-mid, space-signins, space-look).

It drives the swipe controller by method calls. No real input is used. A fake
clock gives the gestures a known speed. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging
import os

from gi.repository import GLib

from . import spaces, store
from .pintest import Driver as BaseDriver
from .pintest import Failure, check

log = logging.getLogger(__name__)
ACTIONS = ("swipe", "swipe-new", "swipe-back", "swipe-top", "swipe-mid",
           "space-signins", "space-look")
FRAME = 0.016


class Clock:
    """A clock that the test moves by hand."""

    def __init__(self, start=100.0):
        self.t = start

    def __call__(self):
        return self.t

    def tick(self, seconds=FRAME):
        self.t += seconds


class Driver(BaseDriver):
    def start(self):
        self.clock = Clock()
        self.win.swipe.now = self.clock
        self.steps = getattr(self, "run_" + self.action.replace("-", "_"))()
        GLib.timeout_add(50, self._tick)
        return False

    # helpers
    def stroke(self, travel, count=8, seconds=0.4, end=True):
        """Move the fingers by TRAVEL px along the axis in COUNT steps. Then lift."""
        ctrl = self.win.swipe
        ctrl.began()
        each = travel / count
        for _ in range(count):
            self.clock.tick(seconds / count)
            ctrl.moved_along(each)
        if end:
            ctrl.ended()

    def land(self):
        """Run the glide to its end by hand, whatever the frame clock does."""
        ctrl = self.win.swipe
        for _ in range(600):
            if ctrl.sliding is None:
                return
            self.clock.tick()
            ctrl._anim().advance(FRAME)
        raise Failure("the slide did not end")

    def open_rows(self):
        """Open every row at once. A hidden window has no frame ticks for slides."""
        from gi.repository import Gtk
        for widget in self.win.strip.items.values():
            holder = widget.holder
            if isinstance(holder, Gtk.Revealer):
                holder.set_transition_duration(0)
                holder.set_reveal_child(True)

    def at_rest(self):
        pager = self.win.swipe.pager
        return pager.offset == 0 and pager.before is None and pager.after is None

    def wash_class(self):
        context = self.win.get_style_context()
        return [i for i in range(1, 6) if context.has_class("space-%d" % i)]

    def make_spaces(self):
        win = self.win
        win.new_space("Work", "", 1)
        win.new_space("Play", "", 2)
        win.switch_space(0)
        self.clock.tick(5)
        check(len(win.spaces) == 3 and win.space_index == 0, "spaces not made")

    # swipe: two fingers move the column to the next space and back
    def run_swipe(self):
        win = self.win
        ctrl = win.swipe
        self.make_spaces()
        yield self.settled
        # Fingers left: the next space.
        self.stroke(-80)
        check(ctrl.sliding == "commit", "release did not commit")
        check(ctrl.pager.after is not None, "the next page was not built")
        self.land()
        check(win.space_index == 1, "swipe did not go to the next space")
        check(self.at_rest(), "pager not at rest after the swipe")
        check(self.wash_class() == [1], "wash colour is wrong: %r" % self.wash_class())
        # A stroke back at once goes the way it came: let go by.
        self.clock.tick(0.1)
        self.stroke(60)
        check(win.space_index == 1 and self.at_rest(), "hand coming back took a space")
        self.clock.tick(1.0)
        # Fingers right: the one before.
        self.stroke(70)
        self.land()
        check(win.space_index == 0 and self.at_rest(), "swipe back failed")
        check(self.wash_class() == [], "wash should be none in Home")
        self.clock.tick(1.0)
        # A flick that is short but quick.
        self.stroke(-30, count=3, seconds=0.06)
        self.land()
        check(win.space_index == 1, "flick did not commit")
        self.clock.tick(1.0)
        # A vertical scroll passes: the list scrolls, no space changes.
        ctrl.began()
        taken = ctrl.moved(0.0, -30.0)
        check(not taken and ctrl.tracker.state == "passed", "vertical scroll was taken")
        ctrl.ended()
        check(win.space_index == 1 and self.at_rest(), "vertical scroll moved the pager")
        # A notch of the wheel: sideways brings one space. Up and down do not.
        self.clock.tick(1.0)
        check(not ctrl._on_wheel(0.0, 1.0, self.clock()), "vertical notch was taken")
        check(ctrl._on_wheel(1.0, 0.0, self.clock()), "sideways notch not taken")
        self.land()
        check(win.space_index == 2, "wheel did not go on")
        # The same spin brings no second space.
        self.clock.tick(0.1)
        ctrl._on_wheel(1.0, 0.0, self.clock())
        self.land()
        check(win.space_index == 2, "one spin brought two spaces")
        # Mouse buttons 8 and 9 go through go().
        self.clock.tick(1.0)
        ctrl.go(-1)
        self.land()
        check(win.space_index == 1, "button back failed")
        ctrl.go(1)
        self.land()
        check(win.space_index == 2, "button forward failed")
        # Past the last space with the wheel or a button makes none.
        check(ctrl.go(1) is False and len(win.spaces) == 3, "went past the last space")
        yield self.settled

    # swipe-new: past the last space a new one is made
    def run_swipe_new(self):
        win = self.win
        ctrl = win.swipe
        check(len(win.spaces) == 1, "start with one space")
        # A stroke that is too short for the page "New space" springs back.
        self.stroke(-70)
        self.land()
        check(len(win.spaces) == 1 and self.at_rest(), "a short stroke made a space")
        self.clock.tick(1.0)
        ctrl.began()
        for _ in range(6):
            self.clock.tick(0.1)
            ctrl.moved_along(-20)
        check(ctrl.pager.after is not None, "no page New space")
        check(ctrl.pager.offset == -72.0, "toward the new page the rows lag: %r"
              % ctrl.pager.offset)
        ctrl.ended()
        self.land()
        check(len(win.spaces) == 2 and win.space_index == 1, "no new space")
        check(win.space.name == "Space 2" and win.space.shares_sign_ins,
              "new space is wrong")
        check(self.at_rest(), "pager not at rest")
        yield self.settled
        # At the limit there is no page New space and no new space.
        while len(win.spaces) < spaces.MAX_SPACES:
            win.new_space()
        self.clock.tick(1.0)
        ctrl.began()
        for _ in range(8):
            self.clock.tick(0.1)
            ctrl.moved_along(-40)
        check(ctrl.pager.after is None, "page New space shows at the limit")
        ctrl.ended()
        self.land()
        check(len(win.spaces) == spaces.MAX_SPACES and self.at_rest(), "went past the limit")
        yield self.settled

    # swipe-back: a short move springs back
    def run_swipe_back(self):
        win = self.win
        ctrl = win.swipe
        self.make_spaces()
        win.switch_space(1)
        yield self.settled
        self.stroke(-30, count=6, seconds=0.5)
        check(ctrl.sliding == "back", "short stroke did not spring back")
        self.land()
        check(win.space_index == 1 and self.at_rest(), "space changed or pager moved")
        self.clock.tick(1.0)
        self.stroke(30, count=6, seconds=0.5)
        self.land()
        check(win.space_index == 1 and self.at_rest(), "short stroke back changed the space")
        # Before the first space the rows give and come back.
        win.switch_space(0)
        self.clock.tick(1.0)
        self.stroke(120, count=6, seconds=0.6, end=False)
        check(abs(ctrl.pager.offset - 36) < 0.01, "rubber band is wrong: %r"
              % ctrl.pager.offset)
        ctrl.ended()
        self.land()
        check(win.space_index == 0 and self.at_rest(), "rubber band did not return")
        # A cancelled gesture springs back too.
        self.clock.tick(1.0)
        ctrl.began()
        for _ in range(4):
            self.clock.tick(0.1)
            ctrl.moved_along(-40)
        ctrl.ended(cancelled=True)
        self.land()
        check(win.space_index == 0 and self.at_rest(), "cancel changed the space")
        yield self.settled

    # swipe-top: two fingers up or down page the strip
    def run_swipe_top(self):
        win = self.win
        ctrl = win.swipe
        win.set_side("top")
        self.make_spaces()
        yield self.settled
        check(ctrl.vertical, "strip is not in top mode")
        # Sideways passes in the strip: the row of tabs scrolls.
        ctrl.began()
        check(not ctrl.moved(-30.0, 0.0), "sideways was taken in the strip")
        ctrl.ended()
        self.clock.tick(1.0)
        # Short of 0.6 of the strip: back.
        self.stroke(-10, count=4, seconds=0.5)
        self.land()
        check(win.space_index == 0, "short vertical stroke changed the space")
        self.clock.tick(1.0)
        self.stroke(-30, count=6, seconds=0.5)
        self.land()
        check(win.space_index == 1 and self.at_rest(), "vertical stroke failed")
        # A wheel notch up or down brings a space in the strip.
        self.clock.tick(1.0)
        check(ctrl._on_wheel(0.0, 1.0, self.clock()), "notch not taken in the strip")
        self.land()
        check(win.space_index == 2, "notch did not go on")
        yield self.settled
        self.open_rows()
        yield self.settled

    # swipe-mid: stop in the middle of a swipe. For a shot of the pager.
    def run_swipe_mid(self):
        win = self.win
        ctrl = win.swipe
        win.set_option("reduce_motion", True)
        self.make_spaces()
        for index, tabs in enumerate((("Docs", "Mail", "Maps"), ("Board", "Chat"),
                                      ("Video", "Music"))):
            win.switch_space(index)
            for name in tabs:
                win.open_tab("", title=name, background=True)
        win.switch_space(0)
        yield self.settled
        self.open_rows()
        ctrl.began()
        for _ in range(8):
            self.clock.tick(0.05)
            ctrl.moved_along(-14)
        check(ctrl.pager.after is not None and ctrl.pager.offset < -80,
              "swipe did not follow")
        yield self.settled
        yield lambda: self.win.get_mapped()

    # space-signins: a space with its own sign-ins has its own store
    def run_space_signins(self):
        win = self.win
        home = win.space
        home_tab = win.active
        check(win.context_for(home_tab) is win.persistent_ctx, "Home has no main context")
        shared = win.new_space("Shared", "", 0, True)
        tab = win.active
        check(win.context_for(tab) is win.persistent_ctx, "a shared space has its own context")
        check(not win.space_ctxs, "a context was made for a shared space")
        own = win.new_space("Own", "", 2, False)
        check(own is not None and own is not shared, "own space not made")
        tab = win.active
        tab.load(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        ctx = win.space_ctxs.get(own.id)
        check(ctx is not None and ctx is not win.persistent_ctx, "no own context")
        check(tab.view.get_context() is ctx, "the view does not use the own context")
        data, cache = store.space_store_dirs(own.id)
        check(os.path.isdir(data) and os.path.isdir(cache), "own dirs missing")
        main = os.path.join(store.data_dir(), "web")
        check(data.startswith(os.path.join(main, "spaces") + os.sep), "own dir is misplaced")
        check(oct(os.stat(data).st_mode & 0o777) == "0o700", "own data dir is not 0700")
        check(data != main and cache != os.path.join(store.cache_dir(), "web"),
              "own dirs equal the main dirs")
        check(win.context_for(tab) is ctx and win.persistent_ctx is not ctx,
              "context for tab wrong")
        # The cookie of the own store is not in the main store.
        import gi
        gi.require_version("Soup", "3.0")
        from gi.repository import Soup
        cookie = Soup.Cookie.new("session", "own", "127.0.0.1", "/", 3600)
        own_cookies = ctx.get_website_data_manager().get_cookie_manager()
        main_cookies = win.persistent_ctx.get_website_data_manager().get_cookie_manager()
        added = []
        own_cookies.add_cookie(cookie, None, lambda m, r: added.append(m.add_cookie_finish(r)))
        yield lambda: bool(added)
        seen = {}

        def got(name, manager):
            def done(m, result):
                seen[name] = [c.get_name() for c in manager.get_cookies_finish(result)]
            manager.get_cookies(self.origin + "/", None, done)

        got("own", own_cookies)
        got("main", main_cookies)
        yield lambda: len(seen) == 2
        check("session" in seen["own"], "own store lost its cookie: %r" % seen)
        check("session" not in seen["main"], "cookie leaked to the main store: %r" % seen)
        # Clearing the data covers every context.
        cleared = []
        win.clear_website_data(cleared.append)
        yield lambda: bool(cleared)
        check(cleared == [True], "clear failed")
        seen.clear()
        got("own", own_cookies)
        yield lambda: len(seen) == 1
        check("session" not in seen["own"], "clear missed the own store: %r" % seen)
        # Save and restore: the session keeps the id and the flag.
        rows = []
        for space in win.spaces:
            rows.append((space.id, space.colour, space.shares_sign_ins))
        check(rows[-1] == (own.id, 2, False), "session fields wrong")
        # Delete the space: its store goes.
        index = win.spaces.index(own)
        win.delete_space(index, confirm=False)
        check(own.id not in win.space_ctxs, "context kept after delete")
        yield lambda: not os.path.exists(data) and not os.path.exists(cache)
        check(os.path.isdir(main), "the main store went too")
        check(home in win.spaces, "Home went")
        yield self.settled

    # space-look: spaces with colours, for a shot of the dot, the wash and the capsule
    def run_space_look(self):
        win = self.win
        win.set_option("reduce_motion", True)
        win.new_space("Work", "briefcase-symbolic", 1)
        win.new_space("Games", "G", 3)
        win.switch_space(1)
        for name in ("Docs", "Mail"):
            win.open_tab("", title=name, background=True)
        yield self.settled
        self.open_rows()
        win.strip.show_capsule(win.space.name)
        win.strip.capsule.set_opacity(1.0)
        win.strip.top_capsule.set_opacity(1.0)
        yield self.settled
        yield lambda: self.win.get_mapped()

