"""The gradient of a space, and how strongly a space washes the column. PURE.

Upstream: SpaceGradient.swift (Copyright (c) 2026 Office Commun, MIT). Two or
three colours instead of one. The colours are mixed in OKLab. Each colour is
held to the band of lightness and chroma of the plain colours. A space
without a gradient keeps its colour, exactly as before.
"""

import math
import re

MOST = 3                      # Upstream: SpaceGradient.swift:34
DEFAULT_ANGLE = 135.0         # Upstream: SpaceGradient.swift:33
LIGHTNESS_BAND = (0.56, 0.80)  # Upstream: SpaceGradient.swift:303
MOST_CHROMA = 0.20            # Upstream: SpaceGradient.swift:304
STRENGTHS = ("subtle", "rich", "vivid")
STOPS = 24
# Upstream: Spaces.swift:85. Subtle is the wash the colours always had.
WASH_LIGHT = 0.07
WASH_DARK = 0.11
_HEX = re.compile(r"#?([0-9A-Fa-f]{6})")


# OKLab: Upstream SpaceGradient.swift:215-330. A colour is a tuple (L, a, b).
def from_rgb(r, g, b):
    def linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    lr, lg, lb = linear(r), linear(g), linear(b)
    l = (0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb) ** (1 / 3)
    m = (0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb) ** (1 / 3)
    s = (0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def from_hex(text):
    """Return the OKLab of "#RRGGBB", or None."""
    match = _HEX.fullmatch(text.strip()) if isinstance(text, str) else None
    if match is None:
        return None
    value = int(match.group(1), 16)
    return from_rgb(((value >> 16) & 255) / 255, ((value >> 8) & 255) / 255,
                    (value & 255) / 255)


def from_lch(lightness, chroma, hue):
    h = math.radians(hue)
    return (lightness, chroma * math.cos(h), chroma * math.sin(h))


def chroma_of(lab):
    return math.hypot(lab[1], lab[2])


def _linear(lab):
    big_l, a, b = lab
    l = (big_l + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (big_l - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (big_l - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def _in_gamut(lab):
    return all(-1e-6 <= c <= 1 + 1e-6 for c in _linear(lab))


def to_srgb(lab):
    """Return gamma-encoded sRGB 0..1. A colour that sRGB cannot show loses
    only as much chroma as it must."""
    if not _in_gamut(lab):
        low, high = 0.0, 1.0
        for _ in range(16):
            mid = (low + high) / 2
            if _in_gamut((lab[0], lab[1] * mid, lab[2] * mid)):
                low = mid
            else:
                high = mid
        lab = (lab[0], lab[1] * low, lab[2] * low)

    def encode(c):
        c = min(max(c, 0.0), 1.0)
        return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return tuple(encode(c) for c in _linear(lab))


def to_hex(lab):
    return "#%02X%02X%02X" % tuple(int(round(c * 255)) for c in to_srgb(lab))


def held(lab):
    """Upstream: SpaceGradient.swift:306."""
    lightness = min(max(lab[0], LIGHTNESS_BAND[0]), LIGHTNESS_BAND[1])
    chroma = chroma_of(lab)
    scale = MOST_CHROMA / chroma if chroma > MOST_CHROMA else 1.0
    return (lightness, lab[1] * scale, lab[2] * scale)


def mix(one, other, t):
    """Upstream: SpaceGradient.swift:317. The chroma goes evenly across."""
    out = [one[i] + (other[i] - one[i]) * t for i in range(3)]
    wanted = chroma_of(one) + (chroma_of(other) - chroma_of(one)) * t
    has = math.hypot(out[1], out[2])
    if has > 1e-4:
        out[1] *= wanted / has
        out[2] *= wanted / has
    return tuple(out)


def along(colours, t):
    """Upstream: SpaceGradient.swift:326."""
    if len(colours) < 2:
        return colours[0] if colours else (0.7, 0.0, 0.0)
    spot = min(max(t, 0.0), 1.0) * (len(colours) - 1)
    at = min(int(spot), len(colours) - 2)
    return mix(colours[at], colours[at + 1], spot - at)


# Swatches and presets: Upstream SpaceGradient.swift:101-130.
_HUES = (("Red", 25), ("Orange", 55), ("Amber", 85), ("Lime", 125), ("Green", 150),
         ("Teal", 185), ("Cyan", 215), ("Blue", 250), ("Indigo", 275),
         ("Violet", 300), ("Magenta", 330), ("Pink", 355))
SWATCHES = tuple((name, to_hex(from_lch(0.70, 0.14, hue))) for name, hue in _HUES) + (
    ("Graphite", to_hex(from_lch(0.62, 0.015, 260))),
    ("Sand", to_hex(from_lch(0.78, 0.045, 75))))


def swatch(name):
    return dict(SWATCHES).get(name, "#808080")


PRESETS = (
    ("Sunrise", (swatch("Amber"), swatch("Pink"))),
    ("Lagoon", (swatch("Teal"), swatch("Blue"))),
    ("Orchard", (swatch("Lime"), swatch("Teal"))),
    ("Dusk", (swatch("Indigo"), swatch("Magenta"), swatch("Orange"))),
    ("Glacier", (swatch("Cyan"), swatch("Indigo"))),
    ("Ember", (swatch("Red"), swatch("Amber"))),
)


def make(colours, angle=DEFAULT_ANGLE, grain=False):
    return {"colours": [c.upper() if c.startswith("#") else "#" + c.upper()
                        for c in colours], "angle": float(angle), "grain": bool(grain)}


def starting_from(colour):
    """Upstream: SpaceGradient.swift:133. A first gradient for a space: its
    colour into the hue beside it; Lagoon if it has none."""
    start = ("", "Blue", "Green", "Orange", "Red", "Violet")
    end = ("", "Violet", "Teal", "Pink", "Amber", "Pink")
    if not isinstance(colour, int) or isinstance(colour, bool) \
            or not 0 < colour < len(start):
        return make(PRESETS[1][1])
    return make((swatch(start[colour]), swatch(end[colour])))


def preset_index(gradient):
    """Return the index of the preset that has the colours of GRADIENT, or None."""
    if gradient:
        for index, (_name, colours) in enumerate(PRESETS):
            if list(colours) == gradient["colours"]:
                return index
    return None


def clean_strength(value):
    """Upstream: SpaceStrength.init(from:). Anything unknown is subtle."""
    return value if isinstance(value, str) and value in STRENGTHS else "subtle"


def clean_gradient(raw):
    """Return a valid gradient dict, or None. A gradient needs 2 colours that read.

    At most MOST colours. The angle is a finite number, kept 0 up to 360.
    Upstream: SpaceGradient.swift:46 (init(from:)) and :61 (usable).
    """
    if not isinstance(raw, dict):
        return None
    colours = raw.get("colours")
    if not isinstance(colours, list):
        return None
    good = [c.upper() if c.startswith("#") else "#" + c.upper()
            for c in colours if isinstance(c, str) and from_hex(c) is not None]
    if len(good) < 2:
        return None
    angle = raw.get("angle")
    if isinstance(angle, bool) or not isinstance(angle, (int, float)) \
            or not math.isfinite(angle):
        angle = DEFAULT_ANGLE
    grain = raw.get("grain")
    return {"colours": good[:MOST], "angle": round(float(angle) % 360, 2),
            "grain": grain if isinstance(grain, bool) else False}


def opacity(strength, dark):
    """Upstream: SpaceStrength.opacity, SpaceGradient.swift:174."""
    strength = clean_strength(strength)
    if strength == "rich":
        return 0.22 if dark else 0.18
    if strength == "vivid":
        return 0.40 if dark else 0.30
    return WASH_DARK if dark else WASH_LIGHT


def tone(lab, strength, dark):
    """Upstream: SpaceStrength.tone, SpaceGradient.swift:186."""
    strength = clean_strength(strength)
    if strength == "rich":
        boost, band = 1.15, (0.0, 0.72) if dark else (0.0, 1.0)
    elif strength == "vivid":
        boost, band = 1.3, (0.48, 0.58) if dark else (0.62, 1.0)
    else:
        boost, band = 1.0, (0.0, 1.0)
    chroma = chroma_of(lab)
    wanted = min(chroma * boost, max(chroma, MOST_CHROMA))
    scale = wanted / chroma if chroma > 1e-9 else 1.0
    return (min(max(lab[0], band[0]), band[1]), lab[1] * scale, lab[2] * scale)


def grain_step(strength):
    """Return the step of the noise tile (glass.make_grain) for STRENGTH.

    Upstream: SpaceStrength.grain, SpaceGradient.swift:197: 1, 1.25, 1.5 times.
    """
    return {"subtle": 1, "rich": 2, "vivid": 3}[clean_strength(strength)]


def stops(gradient, strength="subtle", dark=False, count=STOPS):
    """Return the hex colours of the gradient at COUNT even steps, or [].

    Upstream: SpaceGradient.swift:79.
    """
    gradient = clean_gradient(gradient)
    if gradient is None:
        return []
    lab = [tone(held(from_hex(c)), strength, dark) for c in gradient["colours"]]
    return [to_hex(along(lab, step / (count - 1))) for step in range(count)]


def _solid(hexcolour, alpha):
    """Return a solid GTK colour: ALPHA of HEXCOLOUR over the frame colour.

    The frame colour is the named colour "cruxx_frame" (see theme.py). The
    wash used to be see-through. Now it is a blend, so nothing shows through.
    """
    return "mix(@cruxx_frame, %s, %.3f)" % (hexcolour, alpha)


def wash_css(gradient, colour_hex, strength, dark, grain_uri=None):
    """Return the CSS rule that washes the column and the strip.

    GRADIENT is a gradient dict or None. COLOUR_HEX is the colour of the
    space when there is no gradient (or None). The rule is for the window
    class "space-look". Returns "" when there is nothing to draw. GRAIN_URI
    must come from glass.safe_uri.
    """
    alpha = opacity(strength, dark)
    gradient = clean_gradient(gradient)
    if gradient is not None:
        steps = [_solid(c, alpha) for c in stops(gradient, strength, dark)]
        # GTK takes the angle as CSS does: 0 up, 90 right, 180 down.
        image = "linear-gradient(%gdeg, %s)" % (gradient["angle"], ", ".join(steps))
    elif colour_hex and clean_strength(strength) != "subtle":
        lab = tone(from_hex(colour_hex), strength, dark)
        flat = _solid(to_hex(lab), alpha)
        image = "linear-gradient(%s, %s)" % (flat, flat)
    else:
        return ""
    layers = image
    if gradient is not None and gradient["grain"] and grain_uri:
        layers = 'url("%s"), %s' % (grain_uri, image)
    return (".space-look .cruxx-sidebar, .space-look .cruxx-strip "
            "{ background-image: %s; }\n" % layers)
