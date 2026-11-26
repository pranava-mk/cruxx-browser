"""What a new tab offers before you type. PURE: no Gtk.

Recent places: the last three places from history that are not open now.
Home grid: the sites of the Home bookmarks, sixteen at most, four to a row.
"""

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
