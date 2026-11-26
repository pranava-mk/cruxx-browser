"""Rules that send a link to a space, and the size of a small window. Pure logic.

A rule is {"host": ..., "space_id": ...}. The host is a lower case host name
("example.com") or a name for all its sub-sites ("*.example.com"). A rule with
"*." does not match the bare name: add a rule for the bare name too.
This module does not import Gtk or WebKit.
"""

from . import spaces

MAX_RULES = 200
HOST_MAX = 253
LABEL_MAX = 63
# The size of a small window that a page asks for (a pop-up with a size).
WIDTH_MIN, WIDTH_MAX = 200, 1600
HEIGHT_MIN, HEIGHT_MAX = 150, 1200
LITTLE_WIDTH, LITTLE_HEIGHT = 720, 540


def _ascii_name(name):
    """Return NAME as lower case ASCII (punycode for a non-ASCII name), or None."""
    try:
        name.encode("ascii")
        return name.lower()
    except UnicodeEncodeError:
        pass
    try:
        return name.lower().encode("idna").decode("ascii")
    except UnicodeError:
        return None


def clean_host(value):
    """Return VALUE as a rule host, or None if it is not one."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    star = text.startswith("*.")
    if star:
        text = text[2:]
    text = _ascii_name(text)
    if not text or len(text) > HOST_MAX or "*" in text:
        return None
    labels = text.split(".")
    for part in labels:
        if (not part or len(part) > LABEL_MAX or part.startswith("-") or part.endswith("-")
                or not all(c.isascii() and (c.isalnum() or c == "-") for c in part)):
            return None
    return ("*." if star else "") + text


def clean_rules(value):
    """Return VALUE as a clean list of rules, or None if bad.

    A host that is twice in the list keeps its first rule.
    """
    if not isinstance(value, list) or len(value) > MAX_RULES:
        return None
    out = []
    seen = set()
    for item in value:
        if not isinstance(item, dict):
            return None
        host = clean_host(item.get("host"))
        space_id = item.get("space_id")
        if host is None or not spaces.valid_id(space_id):
            return None
        if host not in seen:
            seen.add(host)
            out.append({"host": host, "space_id": space_id})
    return out


def clean_other(value):
    """Return VALUE as a space id, or "" (stay where you are). None if bad."""
    if value == "" or spaces.valid_id(value):
        return value
    return None


def match(host, rules):
    """Return the space id of the rule for HOST, or None.

    An exact rule wins over a "*." rule. Of two "*." rules the longer wins.
    """
    name = _ascii_name(host.strip().rstrip(".")) if isinstance(host, str) else None
    if not name:
        return None
    # A rule for "example.com" also fits "www.example.com".
    bare = name[4:] if name.startswith("www.") else name
    best = None
    best_len = -1
    for rule in rules:
        pattern = rule["host"]
        if pattern == name or pattern == bare:
            return rule["space_id"]
        if pattern.startswith("*.") and name.endswith(pattern[1:]) and len(pattern) > best_len:
            best = rule["space_id"]
            best_len = len(pattern)
    return best


def drop_missing(rules, ids):
    """Return RULES without the rules of a space whose id is not in IDS."""
    return [r for r in rules if r["space_id"] in ids]


def clamp_size(width, height):
    """Return (width, height) for a small window, inside the limits.

    A bad or empty size gives None. A page cannot ask for a huge window.
    """
    for value in (width, height):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            return None
    if width <= 0 or height <= 0:
        return None
    return (min(WIDTH_MAX, max(WIDTH_MIN, int(width))),
            min(HEIGHT_MAX, max(HEIGHT_MIN, int(height))))


def asked_size(width, height, main_width, main_height):
    """Return the clamped size that a pop-up asked for, or None if it asked for none.

    A pop-up with no size features gets the size of the window of its opener from
    WebKit. That size means "no size asked": the page opens as a tab.
    """
    size = clamp_size(width, height)
    if size is None:
        return None
    if abs(width - main_width) <= 2 and abs(height - main_height) <= 2:
        return None
    return size
