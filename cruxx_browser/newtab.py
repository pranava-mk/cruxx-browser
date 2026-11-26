"""What a new tab offers before you type. PURE: no Gtk.

Recent places: the last three places from history that are not open now.
Home grid: the sites of the Home bookmarks, sixteen at most, four to a row.
"""

import re
import urllib.parse

# Upstream: Browser.swift:8413 (recentPlaces): three, newest first.
RECENT_COUNT = 3
# Upstream: Bookmarks.swift:229 (homeSites): sixteen at most. HomeGrid.swift:27: four to a row.
HOME_MAX = 16
HOME_COLUMNS = 4
# Upstream: HomeGrid.swift:43-45: 50 tall, 8 between, corner radius 14.
TILE_HEIGHT = 50
TILE_GAP = 8


def identity(url):
    """Return the key that tells two addresses of one place apart. No fragment, no
    trailing slash, no "www.". Upstream: History.identity(for:)."""
    try:
        parts = urllib.parse.urlsplit(url or "")
    except ValueError:
        return url or ""
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return "%s%s%s" % (host, parts.path.rstrip("/"), "?" + parts.query if parts.query else "")


def recent_places(history, open_urls, private=False, count=RECENT_COUNT):
    """Return offer rows for the last COUNT places of HISTORY that are not open.

    Nothing from a private tab, which keeps no history to offer.
    Upstream: Browser.swift:8413-8420.
    """
    if private:
        return []
    open_keys = {identity(u) for u in open_urls}
    rows = []
    for entry in sorted(history, key=lambda e: e.get("last", 0), reverse=True):
        url = entry.get("url", "")
        if not url or identity(url) in open_keys:
            continue
        parts = urllib.parse.urlsplit(url)
        rows.append({"kind": "history", "url": url, "title": entry.get("title", ""),
                     "label": (parts.hostname or "") + parts.path.rstrip("/")})
        if len(rows) == count:
            break
    return rows


def home_sites(bookmarks, limit=HOME_MAX):
    """Return the bookmarks the grid shows. Our bookmarks have no folders, so the
    Home folder is the first bookmarks. Each tile keeps its saved title."""
    out = []
    for mark in bookmarks:
        url = mark.get("url", "")
        if url.startswith(("http://", "https://")):
            out.append({"url": url, "label": mark.get("title") or urllib.parse.urlsplit(url).hostname or url})
        if len(out) == limit:
            break
    return out


# At most this many open tabs and pins in the field of a new tab.
# Upstream: Browser.swift:8143-8144.
OPEN_SHOWN = 3
PINS_SHOWN = 2


def pretty(url):
    """Return URL as a host and path, without scheme and "www.". Upstream: Address.swift:151."""
    parts = urllib.parse.urlsplit(url or "")
    host = parts.hostname
    if not host:
        return url or ""
    bare = host[4:] if host.startswith("www.") else host
    return bare if parts.path in ("", "/") else bare + parts.path


def relevance(label, address, words, whole):
    """Return how well typed WORDS name a tab: 3, 2, 1 or 0. Upstream: Browser.swift:8171-8182.

    3: the name or address starts with the whole text. 2: every word starts
    a word of the name or address. 1: every word is somewhere in them.
    One letter counts only at the start of a word.
    """
    name = label.lower()
    address = pretty(address).lower() if address else ""
    if name.startswith(whole) or address.startswith(whole):
        return 3
    text = name + " " + address
    parts = [p for p in re.split(r"[^\w]+", text) if p]
    if all(any(p.startswith(w) for p in parts) for w in words):
        return 2
    if len(whole) >= 2 and all(w in text for w in words):
        return 1
    return 0


def tab_offers(typed, tabs):
    """Return the open tabs, then the pins, that answer to TYPED. Upstream: Browser.swift:8140-8161.

    TABS is a list of dicts with "key" (any handle), "label", "url",
    "pinned", "touched" and "front". The best answer is first, and between
    equals the tab looked at last. The tab in front is not offered.
    """
    whole = (typed or "").strip().lower()
    words = whole.split()
    if not words:
        return []
    scored = []
    for tab in tabs:
        if tab["front"] or not tab["url"] or tab["url"] == "about:blank":
            continue
        score = relevance(tab["label"], tab["url"], words, whole)
        if score > 0:
            scored.append((score, tab["touched"], tab))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    matching = [item[2] for item in scored]
    loose = [t for t in matching if not t["pinned"]][:OPEN_SHOWN]
    pins = [t for t in matching if t["pinned"]][:PINS_SHOWN]
    return [{"kind": "tab", "tab": t["key"], "label": t["label"], "title": pretty(t["url"]),
             "url": t["url"], "pinned": t["pinned"]} for t in loose + pins]
