"""Rules that send a link to a space, and the size of a small window. Pure logic.

Upstream: SpaceRoutes.swift (the rules) and Windows.swift:350-354 (the size of a
pop-up). A rule is {"host": ..., "space_id": ...}. The host is a site name in
lower case, with no "www." ("example.com"). A rule for a site covers its
sub-sites too, and the longest site wins. A rule that an older version saved as
"*.example.com" is read as "example.com".
This module does not import Gtk or WebKit.
"""

import ipaddress
import urllib.parse

from . import spaces

MAX_RULES = 200
HOST_MAX = 253
LABEL_MAX = 63
# A pop-up that has a size gets it, not smaller than this, not larger than the
# screen. A missing width or height is the default.
# Upstream: Windows.swift:351-352.
WIDTH_MIN, HEIGHT_MIN = 200, 150
POPUP_WIDTH, POPUP_HEIGHT = 480, 600
# The little window for a link from another app, and the least size by hand.
# Upstream: Little.swift:214 (900 by 640) and Little.swift:46 (420 by 320).
LITTLE_WIDTH, LITTLE_HEIGHT = 900, 640
LITTLE_MIN_WIDTH, LITTLE_MIN_HEIGHT = 420, 320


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
    """Return VALUE as the site a rule keeps, or None if it is not one.

    Upstream: SpaceRoutes.swift:62-90 (site, clean). "https://www.Notion.so/x",
    "notion.so" and "*.notion.so" are all "notion.so". A name has no empty
    label, and one with no dot is only ever "localhost". An IPv6 address stays
    as it is. The checks of each label are more strict than upstream's.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if text.startswith("*."):
        text = text[2:]
    if "://" in text:
        try:
            text = urllib.parse.urlsplit(text).hostname or ""
        except ValueError:
            return None
    return _clean_name(text)


def _clean_name(host):
    """Return HOST as a site (no "www.", no end dot), or None. Upstream: clean()."""
    host = host.strip("[]")
    if host.endswith("."):
        host = host[:-1]
    if host.startswith("www.") and "." in host[4:]:
        host = host[4:]
    if not host or len(host) > HOST_MAX:
        return None
    if ":" in host:
        try:
            return str(ipaddress.IPv6Address(host))
        except ValueError:
            return None
    host = _ascii_name(host)
    if not host or len(host) > HOST_MAX or "*" in host:
        return None
    for part in host.split("."):
        if (not part or len(part) > LABEL_MAX or part.startswith("-") or part.endswith("-")
                or not all(c.isascii() and (c.isalnum() or c == "-") for c in part)):
            return None
    if "." not in host and host != "localhost":
        return None
    return host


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

    Upstream: SpaceRoutes.swift:97-102 (match). The rule whose site is the host
    or a domain of it. The longest such site wins. An IPv6 host matches only
    its own rule.
    """
    name = _clean_name(host.strip().lower()) if isinstance(host, str) else None
    if not name:
        return None
    best = None
    best_len = -1
    for rule in rules:
        site = rule["host"]
        if (name == site or (":" not in name and name.endswith("." + site))) and len(site) > best_len:
            best = rule["space_id"]
            best_len = len(site)
    return best


def drop_missing(rules, ids):
    """Return RULES without the rules of a space whose id is not in IDS."""
    return [r for r in rules if r["space_id"] in ids]


def popup_size(width, height, screen_width, screen_height):
    """Return (width, height) for a pop-up that a page sized.

    Upstream: Windows.swift:350-354 (Browsers.popupFrame). A missing or bad
    value is the default (480 by 600). The size is at least 200 by 150 and never
    more than the screen. Bad numbers (NaN, infinity) are the default.
    """
    def pick(value, default, least, most):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0 \
                or value == float("inf"):
            value = default
        return int(min(max(value, least), max(least, most)))
    return (pick(width, POPUP_WIDTH, WIDTH_MIN, screen_width),
            pick(height, POPUP_HEIGHT, HEIGHT_MIN, screen_height))


def asked_size(width, height, main_width, main_height, screen_width, screen_height):
    """Return the size of the pop-up window that a page asked for, or None.

    Upstream: Browser.swift:9222 (a pop-up has a width or a height). WebKitGTK
    gives a pop-up with no size the size of the window of its opener. That
    means "no size asked": the page opens as a tab.
    """
    def given(value):
        return (not isinstance(value, bool) and isinstance(value, (int, float))
                and value > 0 and value != float("inf"))
    if not given(width) and not given(height):
        return None
    if (given(width) and given(height) and abs(width - main_width) <= 2
            and abs(height - main_height) <= 2):
        return None
    return popup_size(width, height, screen_width, screen_height)
