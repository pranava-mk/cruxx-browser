"""Small drawn widgets: glyphs, site marks. They read colours from CSS.

Icons are drawn with cairo. Thus they do not depend on an icon theme.
"""

import math

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

# Upstream: Icons.swift Mark. Corner radius is 22% of the size.
MARK_RADIUS = 0.22
MARK_TILE_ALPHA = 0.06
MARK_LETTER = 0.56
DIM_ALPHA = 0.45


def rounded_path(cr, x, y, w, h, r):
    """Add a rounded rectangle to the cairo path."""
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _color(widget):
    context = widget.get_style_context()
    return context.get_color(widget.get_state_flags())


def _set(cr, rgba, factor=1.0):
    cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha * factor)


def draw_letter(widget, cr, text, size_px, weight, width, height, rgba):
    """Draw TEXT in the middle of the area, in the system UI font."""
    layout = PangoCairo.create_layout(cr)
    font = widget.get_style_context().get_font(widget.get_state_flags()).copy()
    font.set_absolute_size(size_px * Pango.SCALE)
    font.set_weight(weight)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    _ink, logical = layout.get_pixel_extents()
    cr.move_to((width - logical.width) / 2 - logical.x,
               (height - logical.height) / 2 - logical.y)
    _set(cr, rgba)
    PangoCairo.show_layout(cr, layout)


class Glyph(Gtk.DrawingArea):
    """A small line icon.

    KIND is close, plus, sliders, up, down, bookmark, search, command (a
    prompt mark), speaker or speaker-muted (a speaker with a cross), back,
    forward, reload, pause, play, minus or fold (a window with a column at its left).
    """

    def __init__(self, kind, size, extent, width=1.4):
        super().__init__()
        self.kind = kind
        self.extent = extent
        self.line = width
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def set_kind(self, kind):
        """Draw another icon."""
        if kind != self.kind:
            self.kind = kind
            self.queue_draw()

    def _draw_speaker(self, cr, cx, cy, e, muted):
        """Draw a speaker. The waves show sound. A cross shows mute."""
        left = cx - e
        cr.move_to(left, cy - e * 0.35)
        cr.line_to(left + e * 0.55, cy - e * 0.35)
        cr.line_to(left + e * 1.2, cy - e * 0.85)
        cr.line_to(left + e * 1.2, cy + e * 0.85)
        cr.line_to(left + e * 0.55, cy + e * 0.35)
        cr.line_to(left, cy + e * 0.35)
        cr.close_path()
        cr.stroke()
        if muted:
            cr.move_to(cx + e * 0.45, cy - e * 0.4)
            cr.line_to(cx + e, cy + e * 0.4)
            cr.move_to(cx + e, cy - e * 0.4)
            cr.line_to(cx + e * 0.45, cy + e * 0.4)
            cr.stroke()
        else:
            for radius in (e * 0.5, e * 0.95):
                cr.new_sub_path()
                cr.arc(left + e * 1.2, cy, radius, -0.8, 0.8)
                cr.stroke()

    def _draw(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cx, cy = w / 2, h / 2
        e = self.extent / 2
        _set(cr, _color(widget))
        cr.set_line_width(self.line)
        cr.set_line_cap(1)  # round
        cr.set_line_join(1)
        kind = self.kind
        if kind in ("close", "plus"):
            if kind == "close":
                cr.move_to(cx - e, cy - e)
                cr.line_to(cx + e, cy + e)
                cr.move_to(cx + e, cy - e)
                cr.line_to(cx - e, cy + e)
            else:
                cr.move_to(cx - e, cy)
                cr.line_to(cx + e, cy)
                cr.move_to(cx, cy - e)
                cr.line_to(cx, cy + e)
            cr.stroke()
        elif kind == "minus":
            cr.move_to(cx - e, cy)
            cr.line_to(cx + e, cy)
            cr.stroke()
        elif kind in ("up", "down"):
            d = -1 if kind == "up" else 1
            cr.move_to(cx - e, cy - d * e / 2)
            cr.line_to(cx, cy + d * e / 2)
            cr.line_to(cx + e, cy - d * e / 2)
            cr.stroke()
        elif kind == "sliders":
            for index, knob in enumerate((0.3, 0.7, 0.45)):
                y = cy + (index - 1) * e * 0.8
                cr.move_to(cx - e, y)
                cr.line_to(cx + e, y)
                cr.stroke()
                cr.arc(cx - e + 2 * e * knob, y, 1.7, 0, 2 * math.pi)
                cr.fill_preserve()
                cr.stroke()
        elif kind == "bookmark":
            cr.move_to(cx - e * 0.6, cy - e)
            cr.line_to(cx + e * 0.6, cy - e)
            cr.line_to(cx + e * 0.6, cy + e)
            cr.line_to(cx, cy + e * 0.5)
            cr.line_to(cx - e * 0.6, cy + e)
            cr.close_path()
            cr.stroke()
        elif kind == "download":
            cr.move_to(cx, cy - e)
            cr.line_to(cx, cy + e * 0.45)
            cr.stroke()
            cr.move_to(cx - e * 0.6, cy - e * 0.15)
            cr.line_to(cx, cy + e * 0.5)
            cr.line_to(cx + e * 0.6, cy - e * 0.15)
            cr.stroke()
            cr.move_to(cx - e * 0.8, cy + e)
            cr.line_to(cx + e * 0.8, cy + e)
            cr.stroke()
        elif kind == "search":
            cr.arc(cx - e * 0.15, cy - e * 0.15, e * 0.7, 0, 2 * math.pi)
            cr.stroke()
            cr.move_to(cx + e * 0.35, cy + e * 0.35)
            cr.line_to(cx + e, cy + e)
            cr.stroke()
        elif kind == "command":
            cr.move_to(cx - e * 0.7, cy - e * 0.7)
            cr.line_to(cx - e * 0.05, cy)
            cr.line_to(cx - e * 0.7, cy + e * 0.7)
            cr.stroke()
            cr.move_to(cx + e * 0.15, cy + e * 0.75)
            cr.line_to(cx + e * 0.85, cy + e * 0.75)
            cr.stroke()
        elif kind in ("speaker", "speaker-muted"):
            self._draw_speaker(cr, cx, cy, e, kind == "speaker-muted")
        elif kind in ("back", "forward"):
            d = -1 if kind == "back" else 1
            cr.move_to(cx - d * e * 0.45, cy - e * 0.8)
            cr.line_to(cx + d * e * 0.45, cy)
            cr.line_to(cx - d * e * 0.45, cy + e * 0.8)
            cr.stroke()
        elif kind == "reload":
            # An open circle with a small arrow head at its end.
            radius = e * 0.8
            cr.new_sub_path()
            cr.arc(cx, cy, radius, -0.3, 1.5 * math.pi)
            cr.stroke()
            tip_x, tip_y = cx + radius * math.cos(-0.3), cy + radius * math.sin(-0.3)
            cr.move_to(tip_x + e * 0.55, tip_y - e * 0.05)
            cr.line_to(tip_x, tip_y)
            cr.line_to(tip_x + e * 0.1, tip_y - e * 0.75)
            cr.stroke()
        elif kind in ("pause", "play"):
            # The player buttons are filled, like the upstream symbols.
            if kind == "pause":
                for x in (cx - e * 0.55, cx + e * 0.15):
                    cr.rectangle(x, cy - e * 0.8, e * 0.4, e * 1.6)
            else:
                cr.move_to(cx - e * 0.5, cy - e * 0.85)
                cr.line_to(cx + e * 0.75, cy)
                cr.line_to(cx - e * 0.5, cy + e * 0.85)
                cr.close_path()
            cr.fill()
        elif kind == "fold":
            rounded_path(cr, cx - e, cy - e * 0.8, 2 * e, 1.6 * e, 2.5)
            cr.stroke()
            cr.move_to(cx - e * 0.3, cy - e * 0.8)
            cr.line_to(cx - e * 0.3, cy + e * 0.8)
            cr.stroke()
        return False


class Mark(Gtk.DrawingArea):
    """A site mark: the favicon in a rounded square, or a letter tile.

    PLAIN draws the bare letter, with no tile, at LETTER_PX.
    """

    def __init__(self, size, plain=False, letter_px=None):
        super().__init__()
        self.size = size
        self.plain = plain
        self.letter_px = letter_px or size * MARK_LETTER
        self.icon = None
        self.letter = ""
        # A mark of a pin that sleeps is drawn at 45% (upstream "dim").
        self.dim = False
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def set_content(self, icon, letter):
        """Set the favicon surface (or None) and the fallback letter."""
        if icon is self.icon and letter == self.letter:
            return
        self.icon = icon
        self.letter = letter
        self.queue_draw()

    def set_dim(self, dim):
        """Draw the mark faint (a pin that sleeps) or at full strength."""
        if dim != self.dim:
            self.dim = dim
            self.queue_draw()

    def _draw(self, widget, cr):
        size = self.size
        ink = _color(widget)
        fade = DIM_ALPHA if self.dim else 1.0
        ink = Gdk.RGBA(ink.red, ink.green, ink.blue, ink.alpha * fade)
        if self.icon is not None:
            width, height = self.icon.get_width(), self.icon.get_height()
            if width and height:
                rounded_path(cr, 0, 0, size, size, size * MARK_RADIUS)
                cr.clip()
                cr.scale(size / width, size / height)
                cr.set_source_surface(self.icon, 0, 0)
                cr.get_source().set_filter(3)  # best
                cr.paint_with_alpha(fade)
            return False
        if self.plain:
            draw_letter(widget, cr, self.letter, self.letter_px,
                        Pango.Weight.MEDIUM, size, size, ink)
            return False
        rounded_path(cr, 0, 0, size, size, size * MARK_RADIUS)
        _set(cr, ink, MARK_TILE_ALPHA)
        cr.fill()
        # The letter uses the muted step of the ink.
        muted = Gdk.RGBA(ink.red, ink.green, ink.blue, ink.alpha * 0.55)
        draw_letter(widget, cr, self.letter, self.letter_px,
                    Pango.Weight.MEDIUM, size, size, muted)
        return False


def track_hover(box, extra=None):
    """Add the CSS class "hover" to BOX while the pointer is on it.

    A child with its own window (a button) does not end the hover.
    """
    box.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)

    def enter(_w, _e):
        box.get_style_context().add_class("hover")
        if extra:
            extra(True)
        return False

    def leave(_w, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        box.get_style_context().remove_class("hover")
        if extra:
            extra(False)
        return False

    box.connect("enter-notify-event", enter)
    box.connect("leave-notify-event", leave)


def track_press(box):
    """Add the CSS class "pressed" to BOX while a mouse button is down on it.

    Call it before the widget connects its own press handler. That handler can
    stop the signal. The setting "Tabs give when pressed" styles the class.
    """
    box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                   | Gdk.EventMask.LEAVE_NOTIFY_MASK)

    def down(_w, event):
        if event.button == 1:
            box.get_style_context().add_class("pressed")
        return False

    def up(*_args):
        box.get_style_context().remove_class("pressed")
        return False

    box.connect("button-press-event", down)
    box.connect("button-release-event", up)
    box.connect("leave-notify-event", up)
    box.connect("unmap", up)


def letter_for(url, title):
    """Return the letter that stands for a page.

    Use the first letter of the host. A local or numeric host says nothing,
    so use the first letter of the title there.
    """
    from . import store
    host = store.host_of(url or "")
    if host.startswith("www."):
        host = host[4:]
    if host and host[0].isalpha() and host != "localhost":
        return host[0].upper()
    for ch in title or "":
        if ch.isalnum():
            return ch.upper()
    return host[:1].upper() if host else ""
