"""Bring bookmarks and history over from other browsers. No Gtk.

The sources are the profiles of Firefox and of the Chromium family on Linux,
and a bookmarks file that a browser exported (Netscape HTML). A database is
never opened in place. A copy goes to a private temporary folder. The copy is
opened read only. Every address passes security.loadable. Every list has a cap.
"""

import html.parser
import json
import os
import shutil
import sqlite3
import tempfile

from . import security

BOOKMARK_CAP = 5000
HISTORY_CAP = 5000
TITLE_MAX = 200
URL_MAX = 2048
FILE_MAX = 512 * 1024 * 1024
HTML_MAX = 32 * 1024 * 1024

FIREFOX_ROOTS = (".mozilla/firefox", ".config/mozilla/firefox",
                 ".var/app/org.mozilla.firefox/.mozilla/firefox",
                 "snap/firefox/common/.mozilla/firefox")
CHROMIUM_ROOTS = (
    ("Chromium", ".config/chromium"), ("Google Chrome", ".config/google-chrome"),
    ("Brave", ".config/BraveSoftware/Brave-Browser"), ("Vivaldi", ".config/vivaldi"),
    ("Microsoft Edge", ".config/microsoft-edge"), ("Opera", ".config/opera"),
)


def clean_entry(url, title):
    """Return {"url", "title"} for a source entry, or None if the address is not fit."""
    if not isinstance(url, str) or not url or len(url) > URL_MAX:
        return None
    if not url.startswith(("http://", "https://")) or not security.loadable(url):
        return None
    if not isinstance(title, str):
        title = ""
    title = "".join(ch for ch in title if ch.isprintable())[:TITLE_MAX]
    return {"url": url, "title": title}


def find_sources(home=None):
    """Return a list of {"name", "kind", "path"} for the profiles found on this computer.

    KIND is "firefox" or "chromium". PATH is the profile folder.
    """
    home = home or os.path.expanduser("~")
    found = []
    for rel in FIREFOX_ROOTS:
        root = os.path.join(home, rel)
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            path = os.path.join(root, name)
            if os.path.isfile(os.path.join(path, "places.sqlite")):
                found.append({"name": "Firefox: " + name, "kind": "firefox", "path": path})
    for title, rel in CHROMIUM_ROOTS:
        root = os.path.join(home, rel)
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            path = os.path.join(root, name)
            if not (name == "Default" or name.startswith("Profile ")):
                continue
            if os.path.isfile(os.path.join(path, "Bookmarks")) or \
                    os.path.isfile(os.path.join(path, "History")):
                found.append({"name": "%s: %s" % (title, name), "kind": "chromium",
                              "path": path})
    return found


# ---- Chromium bookmarks (JSON) ----

def parse_chromium_bookmarks(data, cap=BOOKMARK_CAP):
    """Return the entries in the parsed Chromium "Bookmarks" file DATA."""
    out = []

    def walk(node, depth):
        if len(out) >= cap or depth > 40 or not isinstance(node, dict):
            return
        if node.get("type") == "url":
            entry = clean_entry(node.get("url"), node.get("name"))
            if entry:
                out.append(entry)
        for child in node.get("children") or ():
            walk(child, depth + 1)

    roots = data.get("roots") if isinstance(data, dict) else None
    if isinstance(roots, dict):
        for key in sorted(roots):
            walk(roots[key], 0)
    return out


# ---- Netscape HTML ----

class _BookmarkHTML(html.parser.HTMLParser):
    def __init__(self, cap):
        super().__init__(convert_charrefs=True)
        self.cap = cap
        self.out = []
        self._href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and len(self.out) < self.cap:
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            entry = clean_entry(self._href, "".join(self._text).strip())
            if entry:
                self.out.append(entry)
            self._href = None


def parse_bookmarks_html(text, cap=BOOKMARK_CAP):
    """Return the entries in a Netscape bookmarks file (the HTML that browsers export)."""
    parser = _BookmarkHTML(cap)
    try:
        parser.feed(text[:HTML_MAX])
        parser.close()
    except (ValueError, AssertionError):
        pass
    return parser.out


# ---- databases ----

def _open_copy(path, tmp):
    """Copy the database PATH (and its -wal file) into TMP. Return a read only connection."""
    if not os.path.isfile(path) or os.path.islink(path) or os.path.getsize(path) > FILE_MAX:
        raise OSError("not a usable database file")
    target = os.path.join(tmp, "db.sqlite")
    shutil.copyfile(path, target)
    wal = path + "-wal"
    if (os.path.isfile(wal) and not os.path.islink(wal)
            and os.path.getsize(wal) <= FILE_MAX):
        shutil.copyfile(wal, target + "-wal")
    conn = sqlite3.connect("file:%s?mode=ro" % target.replace("?", "%3f"), uri=True)
    conn.text_factory = lambda raw: raw.decode("utf-8", "replace")
    return conn


def _query(path, sql, params=()):
    tmp = tempfile.mkdtemp(prefix="cruxx-import-")
    os.chmod(tmp, 0o700)
    try:
        conn = _open_copy(path, tmp)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def firefox_bookmarks(profile, cap=BOOKMARK_CAP):
    rows = _query(os.path.join(profile, "places.sqlite"),
                  "SELECT p.url, b.title FROM moz_bookmarks b JOIN moz_places p ON p.id = b.fk "
                  "WHERE b.type = 1 ORDER BY b.dateAdded DESC LIMIT ?", (cap * 2,))
    return _clean_rows(rows, cap)


def firefox_history(profile, cap=HISTORY_CAP):
    rows = _query(os.path.join(profile, "places.sqlite"),
                  "SELECT url, title, visit_count, last_visit_date FROM moz_places "
                  "WHERE visit_count > 0 AND last_visit_date IS NOT NULL "
                  "ORDER BY last_visit_date DESC LIMIT ?", (cap * 2,))
    # Firefox keeps microseconds since 1970.
    return _history_rows(rows, cap, lambda v: v / 1_000_000)


def chromium_bookmarks(profile, cap=BOOKMARK_CAP):
    path = os.path.join(profile, "Bookmarks")
    try:
        if os.path.islink(path) or os.path.getsize(path) > HTML_MAX:
            return []
        with open(path, "r", encoding="utf-8") as handle:
            return parse_chromium_bookmarks(json.load(handle), cap)
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        # RecursionError: a file with very deep JSON. It is not usable.
        return []


def chromium_history(profile, cap=HISTORY_CAP):
    rows = _query(os.path.join(profile, "History"),
                  "SELECT url, title, visit_count, last_visit_time FROM urls "
                  "WHERE visit_count > 0 ORDER BY last_visit_time DESC LIMIT ?", (cap * 2,))
    # Chromium keeps microseconds since 1601.
    return _history_rows(rows, cap, lambda v: v / 1_000_000 - 11644473600)


def _clean_rows(rows, cap):
    out = []
    for url, title in rows:
        entry = clean_entry(url, title)
        if entry:
            out.append(entry)
        if len(out) >= cap:
            break
    return out


def _history_rows(rows, cap, to_seconds):
    out = []
    for url, title, visits, last in rows:
        entry = clean_entry(url, title)
        if entry is None or not isinstance(visits, int) or not isinstance(last, (int, float)):
            continue
        seconds = to_seconds(last)
        if not 0 < seconds < 4_000_000_000:
            continue
        entry["visits"] = max(1, min(visits, 1_000_000))
        entry["last"] = seconds
        out.append(entry)
        if len(out) >= cap:
            break
    return out


def read_source(source, bookmarks=True, history=True):
    """Return (bookmarks, history) lists from the source dict of find_sources."""
    if source["kind"] == "firefox":
        return (firefox_bookmarks(source["path"]) if bookmarks else [],
                firefox_history(source["path"]) if history else [])
    return (chromium_bookmarks(source["path"]) if bookmarks else [],
            chromium_history(source["path"]) if history else [])


def read_html_file(path):
    """Return the entries of the exported bookmarks file PATH (empty if it is not usable)."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > HTML_MAX:
            return []
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return parse_bookmarks_html(handle.read())
    except OSError:
        return []


def merge_bookmarks(existing, new):
    """Return the entries of NEW that are not in EXISTING (by address), without repeats."""
    seen = {b["url"] for b in existing}
    out = []
    for entry in new:
        if entry["url"] not in seen:
            seen.add(entry["url"])
            out.append({"url": entry["url"], "title": entry["title"]})
    return out


def merge_history(existing, new, cap):
    """Return the history list EXISTING with NEW merged in. Newest entries stay under CAP."""
    by_url = {e["url"]: e for e in existing}
    for entry in new:
        have = by_url.get(entry["url"])
        if have is None:
            by_url[entry["url"]] = {"url": entry["url"], "title": entry["title"],
                                    "visits": entry["visits"], "last": entry["last"]}
        else:
            have["visits"] += entry["visits"]
            have["last"] = max(have["last"], entry["last"])
            if not have["title"]:
                have["title"] = entry["title"]
    merged = sorted(by_url.values(), key=lambda e: e["last"])
    return merged[-cap:]
