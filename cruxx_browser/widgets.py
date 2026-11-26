"""Small drawn widgets: glyphs, site marks. They read colours from CSS.

Icons are drawn with cairo. Thus they do not depend on an icon theme.
The icon shapes copy the look of the upstream SF Symbols (shape, point size,
weight). No Apple artwork is copied: every shape is drawn here from lines
and arcs.
"""

import math

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

try:
    from .theme import mix
except ImportError:  # pragma: no cover
    def mix(fg, bg, amount):
        """Return the colour FG blended over BG by AMOUNT, as "#rrggbb".

        Private copy. Use theme.mix when it exists.
        """
        def parts(value):
            return [int(value[i:i + 2], 16) for i in (1, 3, 5)]
        out = [round(f * amount + b * (1 - amount))
               for f, b in zip(parts(fg), parts(bg))]
        return "#%02x%02x%02x" % tuple(out)

# Upstream: Icons.swift:780 (clip radius is 22% of the size).
MARK_RADIUS = 0.22
# Upstream: Icons.swift:777-791 (tile ink 0.06, letter 0.56, medium weight).
MARK_TILE_ALPHA = 0.06
MARK_LETTER = 0.56
# Upstream: Icons.swift:792 (a sleeping tab is drawn at 0.45).
DIM_ALPHA = 0.45

# Upstream: Tab.swift:586 (the mark of a page with no host or title).
MARK_FALLBACK = "•"

# A continuous corner (as the iOS ".continuous" corner) starts 1.528665 radii
# before the corner point on each edge. The numbers are the standard Bezier
# fit of that curve, in radii, as pairs (distance along the edge, distance
# away from the edge). New code: upstream gets this from SwiftUI.
CONTINUOUS_REACH = 1.528665
_CONTINUOUS = (
    ((1.08849296, 0.0), (0.86840694, 0.0), (0.63149379, 0.07491139)),
    ((0.37282383, 0.16905899), (0.16906013, 0.37282401), (0.07491176, 0.63149399)),
    ((0.0, 0.86840701), (0.0, 1.08849323), (0.0, CONTINUOUS_REACH)),
)


def clamp_radius(w, h, r):
    """Return the corner radius R that fits a W by H rectangle."""
    return max(0.0, min(r, w / 2, h / 2))


def rounded_path(cr, x, y, w, h, r):
    """Add a rounded rectangle with continuous corners to the cairo path.

    The curve stays inside the rectangle. R is clamped to half the short side.
    When the corner needs more room than an edge has, the curve is scaled down.
    """
    r = clamp_radius(w, h, r)
    if r <= 0:
        cr.rectangle(x, y, w, h)
        return
    half = min(w, h) / 2
    if CONTINUOUS_REACH * r > half:
        r = half / CONTINUOUS_REACH
    # Each corner: the corner point, the unit vector of the edge that arrives
    # and the unit vector of the edge that leaves.
    corners = (
        ((x + w, y), (1, 0), (0, 1)),
        ((x + w, y + h), (0, 1), (-1, 0)),
        ((x, y + h), (-1, 0), (0, -1)),
        ((x, y), (0, -1), (1, 0)),
    )

    def point(corner, arrive, leave, along, away):
        return (corner[0] - along * r * arrive[0] + away * r * leave[0],
                corner[1] - along * r * arrive[1] + away * r * leave[1])

    cr.new_sub_path()
    for index, (corner, arrive, leave) in enumerate(corners):
        start = point(corner, arrive, leave, CONTINUOUS_REACH, 0.0)
        if index == 0:
            cr.move_to(*start)
        else:
            cr.line_to(*start)
        for c1, c2, end in _CONTINUOUS:
            cr.curve_to(*point(corner, arrive, leave, *c1),
                        *point(corner, arrive, leave, *c2),
                        *point(corner, arrive, leave, *end))
    cr.close_path()


def _color(widget):
    context = widget.get_style_context()
    return context.get_color(widget.get_state_flags())


def _set(cr, rgba, factor=1.0):
    cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha * factor)


def _hex(rgba):
    return "#%02x%02x%02x" % (round(rgba.red * 255), round(rgba.green * 255),
                              round(rgba.blue * 255))


def _ground(widget, ink):
    """Return the solid colour behind WIDGET as RGBA.

    Walk up to the first parent with a solid background. If none has one, use
    the opposite of INK (light ink on a dark ground and so on).
    """
    node = widget
    while node is not None:
        colour = node.get_style_context().get_background_color(Gtk.StateFlags.NORMAL)
        if colour.alpha >= 0.99:
            return colour
        node = node.get_parent()
    dark = (ink.red + ink.green + ink.blue) > 1.5
    return Gdk.RGBA(0.1, 0.1, 0.1, 1) if dark else Gdk.RGBA(0.96, 0.96, 0.96, 1)


def blend(widget, ink, amount):
    """Return INK blended over the ground of WIDGET by AMOUNT, as solid RGBA."""
    ground = _ground(widget, ink)
    out = Gdk.RGBA()
    out.parse(mix(_hex(ink), _hex(ground), amount))
    return out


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


# Stroke width of a symbol, as a part of its point size. Upstream uses the
# font weights regular, medium and semibold (Side.swift, TabBar.swift). The
# numbers are new: they match the look of SF Symbols at 8 to 12 points.
# No stroke is thinner than one pixel.
STROKE = {"regular": 0.080, "medium": 0.100, "semibold": 0.125}
STROKE_MIN = 1.0


def stroke_width(weight, points):
    """Return the stroke width in px of WEIGHT at POINTS (a name or a number)."""
    if isinstance(weight, (int, float)):
        return float(weight)
    return max(STROKE_MIN, STROKE[weight] * points)


class Glyph(Gtk.DrawingArea):
    """A small line icon.

    EXTENT is the point size of the matching upstream symbol (11 for the
    navigation icons). The shape scales with it. WIDTH is a weight name
    ("regular", "medium", "semibold") or a stroke width in px.

    KIND is close (xmark), plus, minus, up, down, back, forward (chevrons),
    sliders, bookmark, download (arrow into a tray), download-circle
    (arrow.down.circle), search (magnifyingglass), command, speaker,
    speaker-muted (filled, with a slash), reload (arrow.clockwise), pause,
    play (filled), fold (sidebar.left), folder or gear (gearshape).
    """

    def __init__(self, kind, size, extent, width="medium"):
        super().__init__()
        self.kind = kind
        self.extent = extent
        self.weight = width
        self.line = stroke_width(width, extent)
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def set_kind(self, kind):
        """Draw another icon."""
        if kind != self.kind:
            self.kind = kind
            self.queue_draw()

    def draw_into(self, cr, cx, cy, ink):
        """Draw the icon in colour INK, centred on CX, CY."""
        _set(cr, ink)
        cr.set_line_width(self.line)
        cr.set_line_cap(1)  # round
        cr.set_line_join(1)
        shape = _SHAPES.get(self.kind)
        if shape is not None:
            shape(cr, cx, cy, self.extent)

    def _draw(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        self.draw_into(cr, w / 2, h / 2, _color(widget))
        return False


def _line(cr, x1, y1, x2, y2):
    cr.move_to(x1, y1)
    cr.line_to(x2, y2)
    cr.stroke()


def _circle(cr, cx, cy, radius):
    cr.new_sub_path()
    cr.arc(cx, cy, radius, 0, 2 * math.pi)


def _shape_close(cr, cx, cy, p):
    e = p * 0.40
    cr.move_to(cx - e, cy - e)
    cr.line_to(cx + e, cy + e)
    cr.move_to(cx + e, cy - e)
    cr.line_to(cx - e, cy + e)
    cr.stroke()


def _shape_plus(cr, cx, cy, p):
    e = p * 0.42
    _line(cr, cx - e, cy, cx + e, cy)
    _line(cr, cx, cy - e, cx, cy + e)


def _shape_minus(cr, cx, cy, p):
    e = p * 0.42
    _line(cr, cx - e, cy, cx + e, cy)


def _shape_chevron(dx, dy):
    def draw(cr, cx, cy, p):
        long_half, short_half = p * 0.43, p * 0.23
        bx, by = -dy, dx
        # Centre the shape on the middle of its ink box.
        cr.move_to(cx - dx * short_half + bx * long_half,
                   cy - dy * short_half + by * long_half)
        cr.line_to(cx + dx * short_half, cy + dy * short_half)
        cr.line_to(cx - dx * short_half - bx * long_half,
                   cy - dy * short_half - by * long_half)
        cr.stroke()
    return draw


def _shape_sliders(cr, cx, cy, p):
    e = p * 0.45
    for index, knob in enumerate((0.3, 0.7, 0.45)):
        y = cy + (index - 1) * e * 0.8
        _line(cr, cx - e, y, cx + e, y)
        cr.arc(cx - e + 2 * e * knob, y, max(1.7, p * 0.15), 0, 2 * math.pi)
        cr.fill_preserve()
        cr.stroke()


def _shape_bookmark(cr, cx, cy, p):
    half_w, half_h = p * 0.30, p * 0.45
    cr.move_to(cx - half_w, cy - half_h)
    cr.line_to(cx + half_w, cy - half_h)
    cr.line_to(cx + half_w, cy + half_h)
    cr.line_to(cx, cy + half_h * 0.45)
    cr.line_to(cx - half_w, cy + half_h)
    cr.close_path()
    cr.stroke()


def _shape_download(cr, cx, cy, p):
    e = p * 0.45
    _line(cr, cx, cy - e, cx, cy + e * 0.35)
    cr.move_to(cx - e * 0.55, cy - e * 0.2)
    cr.line_to(cx, cy + e * 0.35)
    cr.line_to(cx + e * 0.55, cy - e * 0.2)
    cr.stroke()
    _line(cr, cx - e * 0.8, cy + e, cx + e * 0.8, cy + e)


def _shape_download_circle(cr, cx, cy, p):
    """Draw arrow.down.circle: a ring with a down arrow in it."""
    _circle(cr, cx, cy, p * 0.50)
    cr.stroke()
    _line(cr, cx, cy - p * 0.22, cx, cy + p * 0.22)
    cr.move_to(cx - p * 0.17, cy + p * 0.05)
    cr.line_to(cx, cy + p * 0.22)
    cr.line_to(cx + p * 0.17, cy + p * 0.05)
    cr.stroke()


def _shape_search(cr, cx, cy, p):
    """Draw magnifyingglass: a ring with a handle to the lower right."""
    radius = p * 0.32
    ring_x, ring_y = cx - p * 0.09, cy - p * 0.09
    _circle(cr, ring_x, ring_y, radius)
    cr.stroke()
    reach = radius * math.sqrt(0.5)
    _line(cr, ring_x + reach + p * 0.02, ring_y + reach + p * 0.02,
          cx + p * 0.42, cy + p * 0.42)


def _shape_command(cr, cx, cy, p):
    """Draw command: a square with a round loop at each corner."""
    side, loop = p * 0.17, p * 0.13
    cr.rectangle(cx - side, cy - side, 2 * side, 2 * side)
    cr.stroke()
    for sx in (-1, 1):
        for sy in (-1, 1):
            _circle(cr, cx + sx * side, cy + sy * side, loop)
            cr.stroke()


def _shape_speaker(muted):
    def draw(cr, cx, cy, p):
        """Draw speaker.wave.2.fill or speaker.slash.fill."""
        left = cx - p * 0.52
        top, mid = p * 0.20, p * 0.20
        cr.move_to(left, cy - mid)
        cr.line_to(left + p * 0.26, cy - mid)
        cr.line_to(left + p * 0.58, cy - top - p * 0.22)
        cr.line_to(left + p * 0.58, cy + top + p * 0.22)
        cr.line_to(left + p * 0.26, cy + mid)
        cr.line_to(left, cy + mid)
        cr.close_path()
        cr.fill_preserve()
        cr.stroke()
        if muted:
            _line(cr, cx + p * 0.18, cy - p * 0.24, cx + p * 0.52, cy + p * 0.24)
        else:
            for radius in (p * 0.26, p * 0.50):
                cr.new_sub_path()
                cr.arc(left + p * 0.58, cy, radius, -0.75, 0.75)
                cr.stroke()
    return draw


def _shape_reload(cr, cx, cy, p):
    """Draw arrow.clockwise: an open ring with an arrow head at the top right."""
    radius = p * 0.40
    start, end = math.radians(-25), math.radians(-75 + 360)
    cr.new_sub_path()
    cr.arc(cx, cy, radius, start, end)
    cr.stroke()
    theta = math.radians(-75)
    tip_x, tip_y = cx + radius * math.cos(theta), cy + radius * math.sin(theta)
    # Direction of travel at the end of the arc (clockwise on screen).
    tx, ty = -math.sin(theta), math.cos(theta)
    head = p * 0.27
    for sign in (-1, 1):
        angle = math.radians(140) * sign
        bx = tx * math.cos(angle) - ty * math.sin(angle)
        by = tx * math.sin(angle) + ty * math.cos(angle)
        cr.move_to(tip_x, tip_y)
        cr.line_to(tip_x + bx * head, tip_y + by * head)
        cr.stroke()


def _shape_pause(cr, cx, cy, p):
    bar, gap = p * 0.20, p * 0.13
    for x in (cx - gap / 2 - bar, cx + gap / 2):
        rounded_path(cr, x, cy - p * 0.36, bar, p * 0.72, bar * 0.3)
    cr.fill()


def _shape_play(cr, cx, cy, p):
    cr.move_to(cx - p * 0.28, cy - p * 0.38)
    cr.line_to(cx + p * 0.40, cy)
    cr.line_to(cx - p * 0.28, cy + p * 0.38)
    cr.close_path()
    cr.fill_preserve()
    cr.stroke()


def _shape_fold(cr, cx, cy, p):
    """Draw sidebar.left: a window with a column at its left."""
    half_w, half_h = p * 0.52, p * 0.40
    rounded_path(cr, cx - half_w, cy - half_h, 2 * half_w, 2 * half_h, p * 0.2)
    cr.stroke()
    _line(cr, cx - half_w * 0.35, cy - half_h, cx - half_w * 0.35, cy + half_h)


def _shape_folder(cr, cx, cy, p):
    """Draw folder: a box with a tab at its top left."""
    half_w, half_h = p * 0.50, p * 0.36
    left, right = cx - half_w, cx + half_w
    top, bottom = cy - half_h, cy + half_h
    tab = p * 0.36
    cr.move_to(left, top + p * 0.14)
    cr.line_to(left, bottom - p * 0.08)
    cr.line_to(left + p * 0.08, bottom)
    cr.line_to(right - p * 0.08, bottom)
    cr.line_to(right, bottom - p * 0.08)
    cr.line_to(right, top + p * 0.20)
    cr.line_to(right - p * 0.06, top + p * 0.14)
    cr.line_to(left + tab + p * 0.14, top + p * 0.14)
    cr.line_to(left + tab, top - p * 0.02 + p * 0.04)
    cr.line_to(left + p * 0.10, top - p * 0.02 + p * 0.04)
    cr.line_to(left, top + p * 0.14)
    cr.close_path()
    cr.stroke()


def _shape_gear(cr, cx, cy, p):
    """Draw gearshape: a ring with eight teeth and a small hole."""
    _circle(cr, cx, cy, p * 0.33)
    cr.stroke()
    _circle(cr, cx, cy, p * 0.12)
    cr.stroke()
    for index in range(8):
        angle = index * math.pi / 4
        c, s = math.cos(angle), math.sin(angle)
        _line(cr, cx + c * p * 0.33, cy + s * p * 0.33,
              cx + c * p * 0.46, cy + s * p * 0.46)


_SHAPES = {
    "close": _shape_close,
    "plus": _shape_plus,
    "minus": _shape_minus,
    "up": _shape_chevron(0, -1),
    "down": _shape_chevron(0, 1),
    "back": _shape_chevron(-1, 0),
    "forward": _shape_chevron(1, 0),
    "sliders": _shape_sliders,
    "bookmark": _shape_bookmark,
    "download": _shape_download,
    "download-circle": _shape_download_circle,
    "search": _shape_search,
    "command": _shape_command,
    "speaker": _shape_speaker(False),
    "speaker-muted": _shape_speaker(True),
    "reload": _shape_reload,
    "pause": _shape_pause,
    "play": _shape_play,
    "fold": _shape_fold,
    "folder": _shape_folder,
    "gear": _shape_gear,
}
KINDS = tuple(_SHAPES)


def fit_scale(width, height, size):
    """Return (scale, dx, dy): draw a WIDTH by HEIGHT image inside a SIZE square.

    The image keeps its aspect and is centred. Upstream: Icons.swift:600-637.
    """
    scale = min(size / width, size / height)
    return scale, (size - width * scale) / 2, (size - height * scale) / 2


def monogram(url, title=""):
    """Return the letter of a page for the fallback mark.

    Upstream: Tab.swift:577-586, in the same order. Upstream uses the title only
    for its own internal pages, which have no host. Here: a file uses the first
    letter of its name; a page with a host uses the first letter of the host
    without "www."; a page with no host (an internal page) uses the first
    character of the title. Letters are upper case. Else a bullet.
    """
    from urllib.parse import unquote, urlsplit

    from . import store
    if (url or "").startswith("file:"):
        name = unquote(urlsplit(url).path).rstrip("/").rsplit("/", 1)[-1].strip("/.")
        return name[0].upper() if name else MARK_FALLBACK
    host = store.host_of(url or "").replace("www.", "")
    if host:
        return host[0].upper()
    title = (title or "").strip()
    return title[0].upper() if title else MARK_FALLBACK


def _shrunk(icon, pixels):
    """Return ICON halved until it is under twice PIXELS wide (no blur, no alias)."""
    width, height = icon.get_width(), icon.get_height()
    import cairo
    while max(width, height) >= 2 * pixels and min(width, height) >= 2:
        width, height = max(1, width // 2), max(1, height // 2)
        half = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        ctx = cairo.Context(half)
        ctx.scale(width / icon.get_width(), height / icon.get_height())
        ctx.set_source_surface(icon, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_BILINEAR)
        ctx.paint()
        icon = half
    return icon


class Mark(Gtk.DrawingArea):
    """A site mark: the favicon in a rounded square, or a letter tile.

    The favicon keeps its aspect and sits in the middle of the square. With no
    favicon, a tile shows one letter. Every place uses the same look.
    """

    def __init__(self, size, plain=False, letter_px=None):
        super().__init__()
        self.size = size
        self.letter_px = letter_px or size * MARK_LETTER
        self.icon = None
        self.letter = ""
        # A mark of a tab that sleeps is drawn at 45% (upstream "dim").
        self.dim = False
        self._scaled = (None, 0, None)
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
        """Draw the mark faint (a tab that sleeps) or at full strength."""
        if dim != self.dim:
            self.dim = dim
            self.queue_draw()

    def _icon_at(self, device_scale):
        """Return the favicon, reduced to the device size once."""
        pixels = self.size * device_scale
        icon, cached_scale, scaled = self._scaled
        if icon is not self.icon or cached_scale != device_scale:
            scaled = _shrunk(self.icon, pixels)
            self._scaled = (self.icon, device_scale, scaled)
        return scaled

    def _draw(self, widget, cr):
        size = self.size
        ink = _color(widget)
        fade = DIM_ALPHA if self.dim else 1.0
        if self.icon is not None:
            width, height = self.icon.get_width(), self.icon.get_height()
            if width and height:
                icon = self._icon_at(widget.get_scale_factor())
                rounded_path(cr, 0, 0, size, size, size * MARK_RADIUS)
                cr.clip()
                scale, dx, dy = fit_scale(width, height, size)
                cr.translate(dx, dy)
                cr.scale(scale * width / icon.get_width(),
                         scale * height / icon.get_height())
                cr.set_source_surface(icon, 0, 0)
                cr.get_source().set_filter(3)  # best
                cr.paint_with_alpha(fade)
            return False
        rounded_path(cr, 0, 0, size, size, size * MARK_RADIUS)
        tile = blend(widget, ink, MARK_TILE_ALPHA)
        _set(cr, tile, fade)
        cr.fill()
        # The letter uses the muted step of the ink, as a solid colour.
        muted = blend(widget, ink, 0.55)
        draw_letter(widget, cr, self.letter, self.letter_px,
                    Pango.Weight.MEDIUM, size, size,
                    Gdk.RGBA(muted.red, muted.green, muted.blue, fade))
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
    """Return the letter that stands for a page. See monogram."""
    return monogram(url, title)
