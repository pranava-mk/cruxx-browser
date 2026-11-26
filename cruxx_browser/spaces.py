"""Spaces and split pairs. PURE logic.

This module does not import Gtk or WebKit.
A space is a set of tabs with its own pins, split pairs and active tab.
A split pair is two tabs that show side by side.
"""

import re
import uuid

from . import pinfolders, spacegrad, tabgroups

DEFAULT_NAME = "Home"
MAX_SPACES = 9
NAME_MAX = 40
RATIO_MIN = 0.15
RATIO_MAX = 0.85
RATIO_DEFAULT = 0.5
# 5: pin folders (a space has "folders", a pin row has "folder").
# 6: tab groups (a space has "groups", a loose tab row has "group").
SESSION_VERSION = 6

# The colours of a space (upstream Spaces.swift). Index 0 is "None": no wash.
# Each entry is (name, red, green, blue) with 0..255 channels.
COLOURS = (
    ("None", 115, 120, 133),
    ("Blue", 66, 133, 245),
    ("Green", 51, 168, 115),
    ("Orange", 245, 158, 51),
    ("Red", 230, 84, 102),
    ("Violet", 158, 102, 230),
)
# How much of the colour the column and the strip wear.
WASH_DARK = 0.11
WASH_LIGHT = 0.07

# Symbolic icons for a space. Each entry is (label, icon name). The names follow
# the upstream list. The picker shows only the names that the icon theme has.
ICONS = (
    ("Work", "briefcase-symbolic"), ("Office", "building-symbolic"),
    ("Desktop", "computer-symbolic"), ("Laptop", "laptop-symbolic"),
    ("Code", "utilities-terminal-symbolic"), ("Terminal", "terminal-symbolic"),
    ("AI", "starred-symbolic"), ("Thinking", "weather-clear-symbolic"),
    ("Ideas", "dialog-information-symbolic"), ("Games", "applications-games-symbolic"),
    ("Leisure", "weather-clear-night-symbolic"), ("Cafe", "cafe-symbolic"),
    ("Music", "audio-x-generic-symbolic"), ("Film", "video-x-generic-symbolic"),
    ("Art", "applications-graphics-symbolic"), ("Photos", "camera-photo-symbolic"),
    ("Home", "user-home-symbolic"), ("Reading", "accessories-dictionary-symbolic"),
    ("Studies", "x-office-document-symbolic"), ("Shopping", "emblem-shared-symbolic"),
    ("Travel", "airplane-mode-symbolic"), ("Sport", "applications-science-symbolic"),
    ("Nature", "weather-few-clouds-symbolic"), ("Personal", "emblem-favorite-symbolic"),
)
ICON_NAME_MAX = 64
ID_LENGTH = 32


class Split:
    """A pair of tabs. A is the left pane. B is the right pane."""

    def __init__(self, a, b, ratio=RATIO_DEFAULT):
        self.a = a
        self.b = b
        self.ratio = clamp_ratio(ratio)
        # The window sets these when it builds the widgets.
        self.widget = None
        self.panes = None
        self.sized = False

    def other(self, tab):
        return self.b if tab is self.a else self.a

    def has(self, tab):
        return tab is self.a or tab is self.b


class Space:
    """The tabs of one space. TABS holds objects with "pinned" and "private"."""

    def __init__(self, name=DEFAULT_NAME, icon="", colour=0, space_id=None,
                 shares_sign_ins=True, gradient=None, strength="subtle"):
        self.name = clean_name(name)
        self.icon = clean_icon(icon, self.name)
        self.colour = clean_colour(colour)
        # A gradient dict (spacegrad.clean_gradient) or None: the colour stands.
        self.gradient = spacegrad.clean_gradient(gradient)
        self.strength = spacegrad.clean_strength(strength)
        # A stable name for the space. The store of its own sign-ins uses it.
        self.id = space_id if valid_id(space_id) else new_id()
        # True: the space uses the main web store. False: it has its own.
        self.shares_sign_ins = bool(shares_sign_ins)
        self.tabs = []
        # The folders of the pinned rows (pinfolders.sanitized dicts).
        self.folders = []
        # The tab groups (tabgroups.sanitized dicts).
        self.groups = []
        self.active = None
        self.splits = []
        self.last_normal = 0
        # The tab that was active before the active one. See pins.put_down_next.
        self.previous = None


def clamp_ratio(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return RATIO_DEFAULT
    return min(RATIO_MAX, max(RATIO_MIN, float(value)))


def clean_name(text, fallback=DEFAULT_NAME):
    """Return TEXT with single spaces and a length limit. Use FALLBACK if empty."""
    text = " ".join(text.split())[:NAME_MAX] if isinstance(text, str) else ""
    return text or fallback


def first_glyph(text):
    """Return the first character of TEXT with its joiners (emoji sequences)."""
    out = ""
    join = False
    for ch in text:
        code = ord(ch)
        glue = (code in (0x200D, 0xFE0F, 0x20E3) or 0x1F3FB <= code <= 0x1F3FF)
        if not out or join or glue:
            out += ch
            join = code == 0x200D
        else:
            break
        if len(out) >= 12:
            break
    return out


_ICON_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,%d}" % (ICON_NAME_MAX - 1))
_ID = re.compile(r"[0-9a-f]{%d}" % ID_LENGTH)


def new_id():
    return uuid.uuid4().hex


def valid_id(value):
    """True if VALUE is a space id: 32 lower case hex digits. Safe in a path."""
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def clean_colour(value):
    """Return a colour index 0..5. Anything else gives 0 (none)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 <= value < len(COLOURS) else 0


def is_icon_name(text):
    """True if TEXT is the name of a symbolic icon (not a letter or emoji)."""
    return (isinstance(text, str) and text.endswith("-symbolic")
            and _ICON_NAME.fullmatch(text) is not None)


def wash_strength(colour, dark):
    """Return how much of the space colour the column wears. 0 for none."""
    if clean_colour(colour) == 0:
        return 0.0
    return WASH_DARK if dark else WASH_LIGHT


def colour_hex(colour):
    """Return the colour as "#rrggbb"."""
    _name, red, green, blue = COLOURS[clean_colour(colour)]
    return "#%02x%02x%02x" % (red, green, blue)


def clean_icon(text, name=""):
    """Return one icon character or a symbolic icon name.

    Default: first letter of NAME, upper case.
    """
    text = text.strip() if isinstance(text, str) else ""
    if is_icon_name(text):
        return text
    if text:
        return first_glyph(text)
    for ch in name or "":
        if ch.isalnum():
            return ch.upper()
    return "?"


def next_name(spaces):
    """Return a name for a new space that no other space uses."""
    used = {s.name for s in spaces}
    number = len(spaces) + 1
    while "Space %d" % number in used:
        number += 1
    return "Space %d" % number


def clean_splits(items, rows):
    """Keep the valid split dicts of ITEMS. ROWS are the tab dicts of the space.

    A pair needs two different rows in range. Pinned rows cannot pair.
    A tab is in one pair only.
    """
    out = []
    used = set()
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        a, b = item.get("a"), item.get("b")
        ok = all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(rows)
                 for i in (a, b))
        if not ok or a == b or a in used or b in used:
            continue
        if rows[a].get("pinned") or rows[b].get("pinned"):
            continue
        used.update((a, b))
        out.append({"a": a, "b": b, "ratio": clamp_ratio(item.get("ratio"))})
    return out


def _clean_space(raw, clean_tabs, used=None):
    rows = clean_tabs(raw.get("tabs"))
    active = raw.get("active")
    if not isinstance(active, int) or isinstance(active, bool) or not 0 <= active < len(rows):
        active = 0
    # Folders: validated, then each row keeps a folder id only if the folder is
    # there and the row is a pinned row. Older sessions have none.
    folders = pinfolders.sanitized(raw.get("folders"))
    known = {f["id"] for f in folders}
    for row in rows:
        row["folder"] = (pinfolders.clean_folder_id(row.get("folder"), known)
                         if row.get("pinned") and row.get("listed") else "")
    groups = tabgroups.sanitized(raw.get("groups"))
    known_groups = {g["id"] for g in groups}
    for row in rows:
        row["group"] = ("" if row.get("pinned")
                        else tabgroups.clean_group_id(row.get("group"), known_groups))
    name = clean_name(raw.get("name"))
    space_id = raw.get("id")
    if used is None:
        used = set()
    if not valid_id(space_id) or space_id in used:
        space_id = new_id()
    used.add(space_id)
    # An old session has no flag: its spaces used the one web store.
    shares = raw.get("shares_sign_ins")
    return {"name": name, "icon": clean_icon(raw.get("icon"), name), "tabs": rows,
            "active": active, "splits": clean_splits(raw.get("splits"), rows),
            "id": space_id, "colour": clean_colour(raw.get("colour")),
            "folders": folders, "groups": groups,
            "gradient": spacegrad.clean_gradient(raw.get("gradient")),
            "strength": spacegrad.clean_strength(raw.get("strength")),
            "shares_sign_ins": shares if isinstance(shares, bool) else True}


def migrate(raw, clean_tabs):
    """Return {"spaces": [...], "current": int} for a session dict RAW.

    CLEAN_TABS maps a list of raw tab rows to a list of valid tab rows.
    An old session has a flat "tabs" list. It becomes the space "Home".
    """
    if not isinstance(raw, dict):
        raw = {}
    spaces = []
    listed = raw.get("spaces")
    if isinstance(listed, list):
        used = set()
        spaces = [_clean_space(s, clean_tabs, used) for s in listed
                  if isinstance(s, dict)][:MAX_SPACES]
    if not spaces:
        spaces = [_clean_space({"name": DEFAULT_NAME, "tabs": raw.get("tabs"),
                                "active": raw.get("active")}, clean_tabs)]
    current = raw.get("current")
    if not isinstance(current, int) or isinstance(current, bool) \
            or not 0 <= current < len(spaces):
        current = 0
    return {"spaces": spaces, "current": current}


def split_rows(tabs, splits):
    """Return the split dicts to save. TABS are the saved (not private) tabs.

    A pair with a tab that is not in TABS is dropped (private tabs are not saved).
    """
    out = []
    for split in splits:
        if split.a in tabs and split.b in tabs:
            out.append({"a": tabs.index(split.a), "b": tabs.index(split.b),
                        "ratio": round(split.ratio, 4)})
    return out


def find_split(splits, tab):
    for split in splits:
        if split.has(tab):
            return split
    return None


def visible_tabs(space):
    """Return the tabs that show now in SPACE: the active pair, or the active tab."""
    if space.active is None:
        return []
    split = find_split(space.splits, space.active)
    return [split.a, split.b] if split else [space.active]


def regroup(tabs, splits):
    """Put the partner of each pair next to its first tab. Change TABS in place.

    Return True if the order changed.
    """
    before = list(tabs)
    for split in splits:
        if split.a in tabs and split.b in tabs:
            tabs.remove(split.b)
            tabs.insert(tabs.index(split.a) + 1, split.b)
    return before != tabs


def choose_partner(tabs, tab, splits):
    """Return the tab to pair with TAB: the next free tab, or None."""
    if tab not in tabs:
        return None
    start = tabs.index(tab)
    for offset in range(1, len(tabs)):
        other = tabs[(start + offset) % len(tabs)]
        if (not other.pinned and not getattr(other, "floating", False)
                and find_split(splits, other) is None):
            return other
    return None


def step(current, count, delta):
    """Return the space index DELTA steps from CURRENT, with wrap."""
    return (current + delta) % count if count else 0


def remove_space(spaces, index, current):
    """Remove spaces[INDEX]. Return the new current index, or None if refused.

    The last space cannot go.
    """
    if len(spaces) <= 1 or not 0 <= index < len(spaces):
        return None
    del spaces[index]
    if index < current:
        return current - 1
    return min(current, len(spaces) - 1)
