"""The swipe between spaces: the Gtk side. See swipe.py for the rules.

Two fingers sideways over the column move the rows with the fingers, as in
Arc. In the top strip the same works up and down. A notch of a mouse wheel
brings one space. The mouse buttons 8 and 9 go to the space before and after.

The gesture is also driven by method calls (began, moved, ended). The hidden
test actions use them, so no real input is needed.
"""

import time

import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # noqa: E402

from . import motion, spaces, swipe  # noqa: E402

# Fallback page sizes before the first layout. See sidebar.py.
FALLBACK_PAGE = {False: 231.0, True: 36.0}


class SpaceSwipe:
    """The controller. WIN is the main window. Its strip holds the pagers."""

    def __init__(self, win):
        self.win = win
        self.tracker = swipe.SwipeTracker()
        self._anims = {}
        self._following = False
        # While a slide runs: "commit" (to another space) or "back".
        self.sliding = None
        self._land = None
        self._last_event = None
        self._last_time = 0.0

    # clock, so that a test can set it
    @staticmethod
    def now():
        return time.monotonic()

    # parts
    @property
    def strip(self):
        return self.win.strip

    @property
    def vertical(self):
        return self.strip.mode == "top"

    @property
    def pager(self):
        return self.strip.pager

    def page_size(self):
        size = self.pager.page
        return size if size >= 2 else FALLBACK_PAGE[self.vertical]

    def _anim(self):
        pager = self.pager
        anim = self._anims.get(pager)
        if anim is None:
            anim = motion.Animator(pager, pager.set_offset, pager.offset)
            self._anims[pager] = anim
        return anim

    @property
    def busy(self):
        """True while a finger or a slide has the pages."""
        return self.sliding is not None or self.tracker.active

    def can_new(self):
        return self.win.spaces_on and len(self.win.spaces) < spaces.MAX_SPACES

    @property
    def here(self):
        return self.win.space_index

    # the gesture, apart from where its events come from
    def began(self):
        """Start a gesture. A slide that still runs lands at once."""
        self.finish_now()
        tracker = self.tracker
        tracker.vertical = self.vertical
        tracker.page = self.page_size()
        tracker.begin(self.now(), self.here,
                      len(self.win.spaces) if self.win.spaces_on else 1, self.can_new())
        self._following = False

    def moved(self, dx, dy):
        """Feed finger travel in px (negative: toward the next space).

        Return True if the swipe keeps the event.
        """
        tracker = self.tracker
        if tracker.state == swipe.IDLE:
            return False
        kept = tracker.feed(dx, dy, self.now())
        if tracker.state == swipe.TAKEN and kept:
            if not self._following:
                self._follow()
            self.pager.set_offset(tracker.offset)
        return kept

    def moved_along(self, travel):
        """Feed travel along the axis of the spaces. For the test actions."""
        return self.moved(0.0, travel) if self.vertical else self.moved(travel, 0.0)

    def ended(self, cancelled=False):
        """The fingers lift. Return True if the swipe took the gesture."""
        tracker = self.tracker
        was = tracker.state
        decision = tracker.end(self.now(), cancelled)
        if decision is None:
            self._following = False
            return was == swipe.IGNORED
        self._release(decision)
        return True

    # the pages beside the live one
    def _follow(self):
        """The gesture is taken: build the pages beside the live page."""
        self._following = True
        self._show_neighbours(self.here - 1, self.here + 1)

    def _show_neighbours(self, before, after):
        strip = self.strip
        count = len(self.win.spaces)

        def build(index):
            if 0 <= index < count:
                return strip.build_page(index)
            if index == count and self.can_new():
                return strip.build_new_page()
            return None

        self.pager.set_neighbours(build(before), build(after))

    def _release(self, decision):
        step = decision.step
        anim = self._anim()
        anim.jump(self.pager.offset)
        if step == 0:
            self.sliding = "back"
            self._land = None
            self.strip.set_wash(self.win.space.colour)
            anim.spring_to(0, motion.GLIDE, velocity=decision.speed, done=self._settle_back)
            return
        index = self.here + step
        self._commit(index, step, decision.speed)

    def _commit(self, index, step, speed=None):
        """Slide the pages to INDEX (or to the page "New space")."""
        count = len(self.win.spaces)
        if index < count:
            self.strip.set_wash(self.win.spaces[index].colour)
        else:
            self.strip.set_wash(0)
        self.sliding = "commit"
        self._land = (index, step)
        self._anim().spring_to(-step * self.page_size(), motion.GLIDE, velocity=speed,
                               done=self._arrived)

    def _settle_back(self):
        self.sliding = None
        self._following = False
        self.pager.reset()

    def _arrived(self):
        """The pages stand where the next space is. Switch, with no extra motion."""
        index, step = self._land
        self._land = None
        self.sliding = None
        self._following = False
        win = self.win
        if index >= len(win.spaces):
            win.new_space()
        else:
            win.switch_space(index)
        # Draw the new rows before the old page goes, in the same frame.
        win.sync_now()
        self.pager.reset()
        self.tracker.switched(self.now(), step)

    def finish_now(self):
        """End a slide that runs: land at once."""
        if self.sliding is None:
            if self.pager.before is not None or self.pager.after is not None:
                self.pager.reset()
            return
        anim = self._anim()
        mode = self.sliding
        anim.stop()
        if mode == "commit" and self._land is not None:
            self._arrived()
        else:
            self._settle_back()

    def reset(self):
        """Forget the gesture and show the live page. For a change of mode."""
        for anim in self._anims.values():
            anim.stop()
        self.sliding = None
        self._land = None
        self._following = False
        self.tracker.reset()
        for pager in self._anims:
            pager.reset()
        self.pager.reset()

    # a slide that no finger started
    def slide_to(self, index):
        """Go to space INDEX with a slide of the pages. Return True if it began."""
        win = self.win
        if (not win.spaces_on or index == self.here
                or not 0 <= index < len(win.spaces)):
            return False
        self.finish_now()
        if motion.reduced() or not self.pager.get_mapped():
            win.switch_space(index)
            return True
        step = 1 if index > self.here else -1
        self._following = True
        self.tracker.reset()
        if step > 0:
            self.pager.set_neighbours(None, self.strip.build_page(index))
        else:
            self.pager.set_neighbours(self.strip.build_page(index), None)
        self._anim().jump(0.0)
        self._commit(index, step)
        return True

    # events
    @staticmethod
    def _is_touchpad(event):
        device = event.get_source_device()
        return device is not None and device.get_source() == Gdk.InputSource.TOUCHPAD

    def on_scroll(self, _widget, event):
        """Handle a scroll event over the tabs. Return True if the swipe keeps it."""
        key = (event.time, event.direction, event.x, event.y)
        if key == self._last_event and event.time:
            # The same event reached a second widget.
            return False
        self._last_event = key
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False
        now = self.now()
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = event.get_scroll_deltas()
            if not ok:
                return False
        else:
            dx = dy = 0.0
            if event.direction == Gdk.ScrollDirection.RIGHT:
                dx = 1.0
            elif event.direction == Gdk.ScrollDirection.LEFT:
                dx = -1.0
            elif event.direction == Gdk.ScrollDirection.DOWN:
                dy = 1.0
            elif event.direction == Gdk.ScrollDirection.UP:
                dy = -1.0
        if not self._is_touchpad(event):
            return self._on_wheel(dx, dy, now)
        stop = event.direction == Gdk.ScrollDirection.SMOOTH and dx == 0 and dy == 0
        tracker = self.tracker
        if tracker.state != swipe.IDLE and now - self._last_time > swipe.STALE:
            # The stop event never came. Close the old gesture first.
            self.ended(cancelled=False)
        self._last_time = now
        if stop:
            if tracker.state == swipe.IDLE:
                return False
            return self.ended()
        if tracker.state == swipe.IDLE:
            self.began()
        # The rows follow the fingers: a positive scroll delta moves the content
        # toward negative x, so the travel has the other sign.
        return self.moved(-dx * swipe.DELTA_PX, -dy * swipe.DELTA_PX)

    def _on_wheel(self, dx, dy, now):
        """A notch of a wheel. Return True if the swipe keeps it."""
        # In the column only a sideways notch counts. Up and down scroll the tabs.
        step = (dy if self.vertical else (dx if abs(dx) > abs(dy) else 0.0))
        if step == 0:
            return False
        if self.tracker.notch(now) and self.sliding is None:
            self.go(1 if step > 0 else -1)
        return True

    def go(self, step):
        """Go one space on (1) or back (-1). Do nothing past the ends."""
        target = self.here + step
        if 0 <= target < len(self.win.spaces):
            if self.slide_to(target):
                self.tracker.switched(self.now(), step)
            return True
        return False

    def on_button(self, _widget, event):
        """The mouse buttons 8 (back) and 9 (forward) over the tabs."""
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button not in (8, 9):
            return False
        self.go(-1 if event.button == 8 else 1)
        return True
