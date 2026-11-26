"""Video float helpers. PURE logic: this module does not import Gtk.

The window moves a WebView into a small window. On Hyprland, the window
then floats, resizes, moves to a corner and stays on top. These functions
build the names and the hyprctl argument lists. No shell is ever used.
"""

import json
import re
import secrets
import urllib.parse

FLOAT_W = 480
FLOAT_H = 270
MARGIN = 24
PREFIX = "cruxx float "
_TOKEN = re.compile(r"[a-z0-9]{8,64}")


def new_token():
    """Return a random token. It has only the characters a-z and 0-9."""
    return secrets.token_hex(6)


def valid_token(token):
    return isinstance(token, str) and bool(_TOKEN.fullmatch(token))


def title_for(token):
    if not valid_token(token):
        raise ValueError("bad token")
    return PREFIX + token


def selector(token):
    """Return the Hyprland window selector for the float window of TOKEN."""
    return "title:^%s$" % title_for(token)


def steps(token, x=None, y=None, width=FLOAT_W, height=FLOAT_H):
    """Return the dispatch steps as a list of (lua_text, legacy_args).

    Each step has a Lua call and the older dispatcher name as a fallback.
    The move step is left out if X or Y is None.
    """
    for number in (width, height) + tuple(v for v in (x, y) if v is not None):
        if isinstance(number, bool) or not isinstance(number, int):
            raise ValueError("bad number")
    win = selector(token)
    out = [
        ('hl.dsp.window.float({ window = "%s", action = "on" })' % win,
         ["setfloating", win]),
        ('hl.dsp.window.resize({ window = "%s", x = %d, y = %d })' % (win, width, height),
         ["resizewindowpixel", "exact %d %d,%s" % (width, height, win)]),
    ]
    if x is not None and y is not None:
        out.append(('hl.dsp.window.move({ window = "%s", x = %d, y = %d })' % (win, x, y),
                    ["movewindowpixel", "exact %d %d,%s" % (x, y, win)]))
    out.append(('hl.dsp.window.pin({ window = "%s" })' % win, ["pin", win]))
    return out


def argv(*parts):
    """Return the hyprctl argument list for a dispatch. Never a shell text."""
    return ["hyprctl", "dispatch"] + list(parts)


def corner_position(monitors_json, width=FLOAT_W, height=FLOAT_H, margin=MARGIN):
    """Return (x, y) for the bottom right of the focused monitor, or None.

    MONITORS_JSON is the text of `hyprctl monitors -j`.
    """
    try:
        monitors = json.loads(monitors_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(monitors, list):
        return None
    good = [m for m in monitors if isinstance(m, dict)]
    pick = next((m for m in good if m.get("focused") is True), good[0] if good else None)
    if pick is None:
        return None
    try:
        scale = float(pick.get("scale", 1)) or 1.0
        mx, my = int(pick["x"]), int(pick["y"])
        mw, mh = int(pick["width"] / scale), int(pick["height"] / scale)
        reserved = pick.get("reserved") or [0, 0, 0, 0]
        right, bottom = int(reserved[2]), int(reserved[3])
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return (max(mx, mx + mw - right - width - margin),
            max(my, my + mh - bottom - height - margin))


# Float the video on its own. Upstream: SettingsIndex.swift:939-995 (FloatOwn).
OWN_CHOICES = ("never", "tabs", "tabsOrApps")


def own_of(leave, away):
    """Return the choice for the two settings. Away alone reads as the nearest one."""
    return "tabsOrApps" if away else ("tabs" if leave else "never")


def own_values(choice):
    """Return (float_leave, float_away) for CHOICE, or None if it is not one."""
    if choice not in OWN_CHOICES:
        return None
    return (choice != "never", choice == "tabsOrApps")


# Sites whose video is the point of the site. On its own, only these float.
# Upstream: Float.swift:989-1000 (Players.known): a host suffix and, for a few
# shops that also stream, the path that separates the film from the product page.
PLAYERS = (
    ("youtube.com", None), ("youtu.be", None), ("netflix.com", None),
    ("primevideo.com", None), ("amazon.com", "/gp/video"), ("amazon.fr", "/gp/video"),
    ("amazon.co.uk", "/gp/video"), ("amazon.de", "/gp/video"),
    ("disneyplus.com", None), ("tv.apple.com", None), ("twitch.tv", None),
    ("vimeo.com", None), ("dailymotion.com", None), ("max.com", None), ("hbomax.com", None),
    ("canalplus.com", None), ("mycanal.fr", None), ("arte.tv", None), ("france.tv", None),
    ("tf1.fr", None), ("6play.fr", None), ("crunchyroll.com", None), ("plex.tv", None),
    ("peacocktv.com", None), ("hulu.com", None), ("paramountplus.com", None),
    ("molotov.tv", None), ("ocs.fr", None), ("mubi.com", None), ("criterionchannel.com", None),
    ("ted.com", None), ("nebula.tv", None), ("curiositystream.com", None),
)


def knows_player(url, extra=()):
    """Return True if URL is of a site that streams video. Upstream: Players.knows.

    EXTRA holds more hosts (a test uses it for a local server).
    """
    try:
        parts = urllib.parse.urlsplit(url or "")
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    if host in extra:
        return True
    path = (parts.path or "").lower()
    for name, needle in PLAYERS:
        if host == name or host.endswith("." + name):
            if needle is None or path.startswith(needle):
                return True
    return False


# The minimize button. Upstream: Float.swift:895-950 (tuckAway, untuck): a
# window wider than 230 tucks to 220 wide, with the same shape.
TUCK_WIDE = 220
TUCK_MIN_FROM = 230


def tuck_size(width, height):
    """Return the size of the tucked window, or None if it is too small to tuck."""
    if (isinstance(width, bool) or isinstance(height, bool)
            or not isinstance(width, int) or not isinstance(height, int)):
        return None
    if width <= TUCK_MIN_FROM or height <= 0:
        return None
    return (TUCK_WIDE, max(1, round(TUCK_WIDE * height / max(width, 1))))
