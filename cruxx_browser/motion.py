"""Motion: springs, timed fades and the reduced-motion switch.

The numbers follow the upstream design (Design.swift, enum Motion).
Glide moves a thing between two places. Settle brings a thing in or out.
Quick is a short ease-out for fades.

The pure functions need no display. The Animator needs a widget with a
frame clock. It runs a tick callback only while a value moves. At rest it
removes the callback, so an idle window costs nothing.
"""

import math

# Spring presets: (response in seconds, damping ratio).
GLIDE = (0.34, 0.82)
SETTLE = (0.30, 0.86)
# Quick is an ease-out over this many seconds. Upstream: Motion.quick,
# Design.swift:364 (easeOut 0.14). The CSS uses QUICK_MS.
QUICK_SECONDS = 0.14
QUICK_MS = 140

# The other timings of the design, in one table. Each has its upstream cite.
# Sidebar fold with the "slide" setting: out easeOut 0.26 s, in easeIn 0.22 s
# (Design.swift:387-431).
FOLD_OUT_MS = 260
FOLD_IN_MS = 220
# The loading ring turns once in 0.85 s (TabBar.swift:2540-2595).
RING_SECONDS = 0.85
# The omnibox shakes for 0.5 s, 7 px, 3 swings (Design.swift, Shake).
SHAKE_SECONDS = 0.5
SHAKE_PX = 7
# Pin preview and link bubble fades: 0.12 s (PinPreview.swift:162, StatusLine.swift).
FADE_SHORT_MS = 120

# A value is at rest inside these limits (in px and px per second).
REST_DISTANCE = 0.5
REST_SPEED = 5.0
MAX_DT = 1 / 30
SUB_DT = 1 / 240

_reduce_setting = False
# True while the power state asks for simple motion (see power.py and the
# setting "Save power on battery").
_light_now = False


def set_reduce(on):
    """Set the "Reduce animations" setting of the browser."""
    global _reduce_setting
    _reduce_setting = bool(on)


def set_light(on):
    """Tell motion that the computer saves power now (battery or power saver)."""
    global _light_now
    _light_now = bool(on)


def _system_reduced():
    """Return True if GTK says that animations are off."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        settings = Gtk.Settings.get_default()
        if settings is None:
            return False
        return not settings.get_property("gtk-enable-animations")
    except (ImportError, ValueError):
        return False


def reduced():
    """Return True if motion must be immediate."""
    return _reduce_setting or _light_now or _system_reduced()


def ms(milliseconds):
    """Return MILLISECONDS, or 0 when motion is reduced. For Gtk.Revealer."""
    return 0 if reduced() else milliseconds


def ease_out(t):
    """Return the cubic ease-out curve at T (0 to 1)."""
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def spring_step(x, v, target, dt, response, damping,
                rest_distance=REST_DISTANCE, rest_speed=REST_SPEED):
    """Move a spring by DT seconds. Return the new (x, v).

    The spring has mass 1, stiffness (2 pi / RESPONSE) squared and damping
    4 pi DAMPING / RESPONSE, as in SwiftUI. A long DT is cut to 1/30 s.
    Sub-steps are at most 1/240 s. At rest the value snaps to TARGET.
    """
    dt = min(max(dt, 0.0), MAX_DT)
    k = (2 * math.pi / response) ** 2
    c = 4 * math.pi * damping / response
    steps = max(1, math.ceil(dt / SUB_DT - 1e-9))
    h = dt / steps
    for _ in range(steps):
        v += (-k * (x - target) - c * v) * h
        x += v * h
    if abs(x - target) < rest_distance and abs(v) < rest_speed:
        return target, 0.0
    return x, v


class Animator:
    """Drive one number on the frame clock of WIDGET.

    SETTER gets the value on each frame. The value moves by a spring
    (spring_to) or by a timed ease-out (timed_to). A new target during a
    move keeps the position. A spring keeps its speed too. With reduced
    motion, or with a widget that is not on screen, the value jumps.
    """

    def __init__(self, widget, setter, value=0.0):
        self.widget = widget
        self.setter = setter
        self.value = float(value)
        self.velocity = 0.0
        self._target = self.value
        self._mode = None
        self._preset = GLIDE
        self._from = self.value
        self._seconds = 0.0
        self._elapsed = 0.0
        self._done = None
        self._tick_id = 0
        self._last = None

    @property
    def running(self):
        return self._mode is not None

    @property
    def target(self):
        return self._target

    # starting a move
    def spring_to(self, target, preset=GLIDE, velocity=None, done=None):
        """Move to TARGET on a spring. VELOCITY replaces the speed if given."""
        if velocity is not None:
            self.velocity = float(velocity)
        self._target = float(target)
        self._done = done
        if self._jumps():
            self._arrive()
            return
        self._mode = "spring"
        self._preset = preset
        self._begin()

    def timed_to(self, target, seconds=QUICK_SECONDS, done=None):
        """Move to TARGET over SECONDS on an ease-out."""
        self._target = float(target)
        self._done = done
        if self._jumps() or seconds <= 0:
            self._arrive()
            return
        self._mode = "timed"
        self._from = self.value
        self._seconds = seconds
        self._elapsed = 0.0
        self.velocity = 0.0
        self._begin()

    def jump(self, value):
        """Stop and set VALUE at once. DONE is not called."""
        self.stop()
        self.value = float(value)
        self._target = self.value
        self.velocity = 0.0
        self.setter(self.value)

    def stop(self):
        """Stop where the value is. DONE is not called."""
        self._mode = None
        self._done = None
        self._remove_tick()

    # stepping
    def advance(self, dt):
        """Move the value by DT seconds. Return True while it still moves."""
        if self._mode == "spring":
            self.value, self.velocity = spring_step(
                self.value, self.velocity, self._target, dt, *self._preset)
            if self.value == self._target and self.velocity == 0.0:
                self._finish()
                return False
        elif self._mode == "timed":
            self._elapsed += dt
            fraction = self._elapsed / self._seconds
            if fraction >= 1.0:
                self.value = self._target
                self._finish()
                return False
            self.value = self._from + (self._target - self._from) * ease_out(fraction)
        else:
            return False
        self.setter(self.value)
        return True

    # internals
    def _jumps(self):
        return reduced() or not self.widget.get_mapped()

    def _arrive(self):
        """Go to the target now, without a tick callback."""
        self._mode = None
        self._remove_tick()
        self.value = self._target
        self.velocity = 0.0
        self.setter(self.value)
        self._call_done()

    def _finish(self):
        self._mode = None
        self.value = self._target
        self.velocity = 0.0
        self.setter(self.value)
        self._call_done()

    def _call_done(self):
        done, self._done = self._done, None
        if done is not None:
            done()

    def _begin(self):
        if not self._tick_id:
            self._last = None
            self._tick_id = self.widget.add_tick_callback(self._on_tick)

    def _remove_tick(self):
        if self._tick_id:
            self.widget.remove_tick_callback(self._tick_id)
            self._tick_id = 0

    def _on_tick(self, _widget, clock):
        now = clock.get_frame_time() / 1_000_000
        dt = 1 / 60 if self._last is None else now - self._last
        self._last = now
        if self.advance(dt):
            return True
        # GTK removes a callback that returns False.
        self._tick_id = 0
        return False


def fade(widget, show, seconds=QUICK_SECONDS):
    """Fade WIDGET in (and show it) or out (and hide it at the end)."""
    anim = getattr(widget, "_fade", None)
    if anim is None:
        anim = Animator(widget, widget.set_opacity, widget.get_opacity())
        widget._fade = anim
    if show:
        if not widget.get_visible():
            anim.jump(0.0)
            widget.show()
        anim.timed_to(1.0, seconds)
    elif widget.get_visible():
        anim.timed_to(0.0, seconds, done=widget.hide)
