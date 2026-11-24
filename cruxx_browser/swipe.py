"""The swipe between spaces. PURE logic.

This module does not import Gtk. It reads (dx, dy, time) samples and tells
what the gesture is and where it ends. The numbers follow the upstream
file SpaceSwipe.swift. See spaceswipe.py for the part that uses Gtk.

Sign rule: along the axis of the spaces, a negative travel (fingers left or
up) brings the next space. A positive travel brings the one before.
"""

from collections import namedtuple

# Scroll deltas of a touchpad are in "scroll units". One unit is about this
# many pixels of finger travel. (Wayland sends 1/10 of the pixel value.)
DELTA_PX = 10.0

# The first motion that counts: less than this stays undecided.
LOCK_PX = 6.0
# Across must beat along by this factor, or the gesture is a scroll.
AXIS_RATIO = 1.5
# Distance that brings the next space in the column. In the strip: a share of its height.
ENOUGH_COLUMN = 50.0
ENOUGH_STRIP_SHARE = 0.6
# A flick: this fast, over at least this far, in the way of the travel.
FLICK_SPEED = 300.0
FLICK_MIN_TRAVEL = 12.0
# How long the speed looks back (seconds).
SAMPLE_WINDOW = 0.08
SPEED_MIN_SPAN = 0.008
# After a space comes: no new space from a notch for REST seconds. A stroke that
# goes back the way it came is let go by for BACK seconds.
REST = 0.4
BACK = 0.2
# A notch of the wheel closer than this to the one before does nothing.
NOTCH_GAP = 0.3
# Toward the page "New space" the rows go heavily, and the stroke must be longer.
NEW_STRETCH = 0.6
NEW_DISTANCE = 2.0
# Past the first space (or past the last, with no new page) the rows give a little.
EDGE_STRETCH = 0.3
# A gesture that is silent for this long is over, with no stop event.
STALE = 0.6

Decision = namedtuple("Decision", "step speed offset")

IDLE, UNDECIDED, TAKEN, PASSED, IGNORED = "idle", "undecided", "taken", "passed", "ignored"


def enough_for(vertical, page):
    """Return the travel that brings the next space. PAGE is the size of a page."""
    return page * ENOUGH_STRIP_SHARE if vertical else ENOUGH_COLUMN


def resist(travel, here, count, can_new):
    """Return the offset that TRAVEL gives at space HERE of COUNT spaces.

    Before the first space and past the last the rows follow less. Toward the
    page "New space" (CAN_NEW) they follow a little more, for it not to come
    by chance.
    """
    if travel > 0 and here <= 0:
        return travel * EDGE_STRETCH
    if travel < 0 and here >= count - 1:
        return travel * (NEW_STRETCH if can_new else EDGE_STRETCH)
    return travel


def decide(travel, speed, here, count, can_new, enough):
    """Return the step (-1, 0 or 1) that a gesture ends with.

    TRAVEL and SPEED are along the axis (negative: toward the next space).
    The step is 0 if the rows spring back.
    """
    step = 1 if travel < 0 else -1
    target = here + step
    if target < 0:
        return 0
    if target >= count:
        # The page "New space": a longer stroke and no flick.
        if can_new and abs(travel) >= enough * NEW_DISTANCE:
            return step
        return 0
    flick = (abs(travel) >= FLICK_MIN_TRAVEL and abs(speed) >= FLICK_SPEED
             and (speed < 0) == (travel < 0))
    return step if abs(travel) >= enough or flick else 0


def speed_of(samples, now=None):
    """Return the speed in px/s of SAMPLES, a list of (time, offset)."""
    if not samples:
        return 0.0
    last_time = samples[-1][0]
    kept = [s for s in samples if last_time - s[0] <= SAMPLE_WINDOW]
    first, last = kept[0], kept[-1]
    span = last[0] - first[0]
    if span <= SPEED_MIN_SPAN:
        return 0.0
    return (last[1] - first[1]) / span


class SwipeTracker:
    """The state of one gesture. Feed it samples. Ask it for the offset and the end."""

    def __init__(self, vertical=False, page=232.0):
        # VERTICAL: the spaces lie one above the other (the strip).
        self.vertical = vertical
        self.page = float(page)
        self.state = IDLE
        self.here = 0
        self.count = 1
        self.can_new = False
        self.switched_at = -1e9
        self.last_step = 0
        self.notched_at = -1e9
        self._reset()

    def _reset(self):
        self.gathered_step = 0.0
        self.gathered_aside = 0.0
        self.samples = []
        self.early = False
        self.offset = 0.0
        self.travel = 0.0

    @property
    def enough(self):
        return enough_for(self.vertical, self.page)

    @property
    def active(self):
        """True while the gesture belongs to the swipe (taken or let go by)."""
        return self.state in (TAKEN, IGNORED)

    # one gesture
    def begin(self, now, here, count, can_new):
        """Start a gesture at space HERE of COUNT spaces. CAN_NEW: a new one may follow."""
        self._reset()
        self.here = here
        self.count = max(1, count)
        self.can_new = bool(can_new)
        self.state = UNDECIDED
        # Just after a space came: a stroke back the way it came is the hand returning.
        self.early = self.last_step != 0 and now <= self.switched_at + BACK

    def feed(self, dx, dy, now):
        """Take one sample. Return True if the swipe keeps this event."""
        if self.state in (IDLE, PASSED):
            return False
        if self.state == IGNORED:
            return True
        step, aside = (dy, dx) if self.vertical else (dx, dy)
        self.gathered_step += step
        self.gathered_aside += aside
        if self.state == UNDECIDED:
            if abs(self.gathered_step) + abs(self.gathered_aside) <= LOCK_PX:
                return False
            if abs(self.gathered_step) > abs(self.gathered_aside) * AXIS_RATIO:
                self.state = TAKEN
            else:
                # A scroll of the rows: let it pass for the rest of the gesture.
                self.state = PASSED
                return False
            if self.early:
                self.early = False
                went = 1 if self.gathered_step < 0 else -1
                if went != self.last_step:
                    self.state = IGNORED
                    return True
        travel = self.gathered_step
        self.travel = travel
        self.offset = resist(travel, self.here, self.count, self.can_new)
        self.samples.append((now, self.offset))
        del self.samples[:-64]
        return True

    def end(self, now, cancelled=False):
        """Finish the gesture. Return a Decision, or None if the swipe did not take it."""
        taken = self.state == TAKEN
        self.state = IDLE
        if not taken:
            return None
        speed = speed_of(self.samples)
        step = 0 if cancelled else decide(
            self.travel, speed, self.here, self.count, self.can_new, self.enough)
        return Decision(step, speed, self.offset)

    def reset(self):
        self.state = IDLE
        self._reset()

    # after a switch
    def switched(self, now, step):
        """Tell that a space came. STEP is 1 (the next) or -1 (the one before)."""
        self.switched_at = now
        self.last_step = step

    def in_rest(self, now):
        return now < self.switched_at + REST

    # a notch of a mouse wheel
    def notch(self, now):
        """Return True if a notch at NOW may bring a space. Every notch counts as one."""
        rested = now - self.notched_at > NOTCH_GAP and not self.in_rest(now)
        self.notched_at = now
        return rested
