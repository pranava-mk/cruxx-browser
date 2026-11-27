"""Command rows for the address field. PURE: this module does not import Gtk.

Typed words can name a command. Examples: "themes" opens Settings, Themes.
"bookmarks" opens the bookmarks panel. The words are matched with
omnibox.fuzzy_score. The upstream source is AddressCommands.swift.

A command row is a dict with kind "command", a label, and either a
"section" (a settings section) or a "method" (a Window method).
"""

from . import omnibox, settingsindex, shortcuts

# A command needs this many typed letters. A shorter word is only a search.
MIN_CHARS = 3
# At most this many command rows show.
MAX_COMMANDS = 4
SETTINGS = "Settings › "

# Extra words for each settings page. The page title is always a word.
SECTION_WORDS = {
    "General": ("settings", "preferences", "default browser", "quit"),
    "Appearance": ("look", "dark mode", "light mode", "motion", "animations",
                   "reduce animations", "glass", "tab bar", "sidebar", "layout"),
    "Themes": ("wall", "wallpaper", "background", "home background"),
    "Tabs": ("sleep", "memory", "new tab position", "keep awake", "split view"),
    "Browsing": ("search engine", "search", "zoom", "video", "reading mode",
                 "links", "pages"),
    "Spaces & Pins": ("spaces", "pins", "space buttons", "restore session",
                      "session", "startup"),
    "Passwords": ("keyring", "never save", "sign-ins"),
    "Privacy": ("clear history", "clear data", "cookies", "shield", "ad blocker",
                "permissions", "tracking", "proxy"),
    "Extensions": ("add-ons", "plugins"),
    "Keyboard & Mouse": ("shortcuts", "keyboard", "keys", "hotkeys", "mouse",
                         "peek", "trackpad"),
    "About": ("version", "data folders"),
}

# (title, Window method, extra words, needs a page).
ACTIONS = (
    ("New tab", "open_tab", ("new tab",), False),
    ("New private tab", "_open_private", ("private tab", "incognito"), False),
    ("New space", "open_space_card", ("new space",), False),
    ("Reader", "toggle_reader", ("reading mode", "reader view"), True),
    ("Bookmarks", "_toggle_bookmarks", (), False),
    ("History", "_toggle_history", (), False),
    ("Downloads", "_toggle_downloads", (), False),
    ("Show Side Panel", "toggle_site_panel", ("side panel", "claude", "chatgpt"), False),
    ("Open passwords", "open_passwords", ("password manager", "saved passwords"), False),
    ("Toggle sidebar", "toggle_strip", ("sidebar", "tab strip"), False),
    ("Hidden items", "open_hidden_list", ("hidden elements", "hidden"), True),
    ("Edit site style", "edit_site_style", ("css", "stylesheet", "boost", "custom style"), True),
    ("Site information", "open_site_card", ("site info", "site card"), True),
    ("Bookmark this page", "bookmark", ("bookmark", "add bookmark"), True),
    ("Copy link", "copy_url", ("copy url", "copy address"), True),
    ("Reopen closed tab", "reopen_closed", ("undo close",), False),
    ("Capture page as picture", "capture_png", ("screenshot", "snapshot", "png"), True),
    ("Print page", "print_page", ("print", "printer", "pdf"), True),
    ("Capture page as PDF", "capture_pdf", ("save as pdf",), True),
    ("Float video", "toggle_float", ("picture in picture", "pip"), True),
    ("Pin or unpin tab", "toggle_pin", ("pin", "unpin"), True),
)


def key_of(method):
    """Return the shortcut text of METHOD, or an empty text."""
    for prefix, table in (("Ctrl+", shortcuts.PLAIN), ("Ctrl+Shift+", shortcuts.SHIFT)):
        for key, action in table.items():
            if action == method:
                return shortcuts.key_label(prefix, key)
    return ""


def _build():
    out = []
    for section in settingsindex.PAGE_TITLES:
        words = SECTION_WORDS.get(section, ())
        out.append({"kind": "command", "label": SETTINGS + section, "section": section,
                    "method": None, "symbol": "sliders", "needs_page": False,
                    "names": (section.lower(), SETTINGS.replace("›", "").strip().lower()
                              + " " + section.lower()) + words, "title": ""})
    for title, method, words, needs_page in ACTIONS:
        out.append({"kind": "command", "label": title, "section": None, "method": method,
                    "symbol": "command", "needs_page": needs_page,
                    "names": (title.lower(),) + words, "title": key_of(method)})
    return out


COMMANDS = _build()


def _tier(needle, command):
    """Return (tier, score) of NEEDLE for COMMAND, or None if it does not match.

    Tier 0: the same as a name. Tier 1: the start of a name. Tier 2: every
    typed word starts a word of a name. Tier 3: a looser match (typo, inside).
    A tier of 0 to 2 is a good match.
    """
    words = needle.split()
    best = None
    for name in command["names"]:
        if needle == name:
            found = (0, 0)
        elif name.startswith(needle):
            found = (1, 0)
        else:
            score = omnibox.fuzzy_score(needle, name)
            if score is None:
                continue
            found = (2 if score == 3 * len(words) else 3, -score)
        if best is None or found < best:
            best = found
    return best


def match(text, available=None):
    """Return the commands for typed TEXT as a list of (command, good) pairs.

    The best match is first. GOOD is true for a good match. AVAILABLE is a
    function that takes a command and returns False to hide it.
    """
    needle = " ".join((text or "").lower().split())
    if len(needle) < MIN_CHARS or omnibox.address_url(needle) is not None:
        return []
    found = []
    for index, command in enumerate(COMMANDS):
        if available is not None and not available(command):
            continue
        tier = _tier(needle, command)
        if tier is not None:
            found.append((tier[0], tier[1], index, command))
    found.sort(key=lambda item: item[:3])
    return [(item[3], item[0] <= 2) for item in found[:MAX_COMMANDS]]


def mix(text, rows, available=None, limit=8):
    """Put command rows in ROWS (from omnibox.suggestions) for TEXT.

    ROWS[0] is what Enter does for the typed text. A good command match goes
    before it. Then Enter runs the command. Other commands go after it, before
    the bookmark and history rows. The first row is the picked row.
    """
    found = match(text, available)
    if not rows or not found:
        return rows[:limit]
    offers = [dict(command) for command, _good in found]
    if found[0][1]:
        out = [offers[0], rows[0]] + offers[1:] + rows[1:]
    else:
        out = [rows[0]] + offers + rows[1:]
    return out[:limit]
