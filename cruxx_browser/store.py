"""Pure persistence logic: XDG paths, atomic JSON, history, bookmarks,
session, settings and hidden-element rules.

This module does not import Gtk or WebKit.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import urllib.parse

from . import (diskq, importer, keymap, linkroutes, panelsites, pins, popups, privacy, security, sidefold, sitesearch, sitestyles, sleep, spaces, tabplace,
               theme, wall, webmail)

log = logging.getLogger(__name__)

APP_DIR = "cruxx-browser"
HISTORY_CAP = 20000
BOOKMARKS_TOTAL_CAP = 20000
HIDDEN_CAP = 200
SELECTOR_MAX = 512
SELECTOR_BAD = set("{}<;@\\")
DEFAULT_SETTINGS = {
    "engine": "duckduckgo",
    "shield_enabled": True,
    "shield_paused_hosts": [],
    "permissions": {},
    "sleep_after_min": 30,
    "sleep_pinned": False,
    "keep_awake_enabled": False,
    "keep_awake_hosts": [],
    "split_enabled": False,
    "reduce_motion": False,
    "pins_go_home": True,
    "pins_everywhere": False,
    "space_buttons": False,
    "restore_session": True,
    "zoom_by_host": {},
    "wall": dict(wall.DEFAULT_WALL),
    "peek_modifier": "alt",
    "passwords_enabled": True,
    "password_never": [],
    "quit_confirm": False,
    "look": "system",
    "pages_dusk": False,
    "sidebar_slides": True,
    "fold_loading_line": False,
    "tabs_compact": False,
    "sidebar_roomy": False,
    "glyph": "icon",
    "tabs_high_contrast": False,
    "tabs_pin_counts": False,
    "tabs_give": False,
    "downloads_button": False,
    "search_keywords": True,
    "keywords": [],
    "popups_allowed": [],
    "spaces_links": False,
    "spaces_link_rules": [],
    "spaces_link_other": "",
    "links_ask": False,
    "links_little": False,
    "launcher_little": False,
    "tabs_popup_windows": True,
    "tabs_switcher_behind_first": False,
    "tabs_switcher_leaves_out_pins": False,
    "bookmarks_bar": False,
    "bookmarks_side": False,
    "bookmarks_icons_only": False,
    "motion_light": False,
    "scrollbars_fade": True,
    "mail_webmail": "none",
    "downloads_dir": "",
    "downloads_ask": False,
    "tabs_new_place": "next",
    "tabs_front_beside": False,
    "tabs_new_after_last": False,
    "tabs_close_goes_back": False,
    "tabs_lazy": False,
    "tabs_undo_reopens": False,
    "tabs_sleep_dim": False,
    "tabs_shortcuts": False,
    "tabs_address": True,
    "tabs_click_address_only": False,
    "search_shift": "off",
    "search_custom": "",
    "media_click": False,
    "fullscreen_escape_twice": False,
    "autocorrect": False,
    "passwords_fill": True,
    "reader_follows": False,
    "links_little_tabs": False,
    "page_zoom": 1.0,
    "spaces": True,
    "spaces_command_numbers": False,
    "pins_command_new_tab": True,
    "pins_links_new_tab": False,
    "privacy_click_ids": True,
    "privacy_gpc": True,
    "privacy_https_first": False,
    "privacy_proxy": "system",
    "privacy_proxy_host": "",
    "privacy_proxy_port": 0,
    "links_peek_stays": False,
    "links_option_split": False,
    "wheel_smooth": False,
    "shortcut_keys": {},
    "sidebar_hides": False,
    "sidebar_fold_icons": False,
    "sidebar_narrow_icons": False,
    "sidebar_fold_button": False,
    "sidebar_width": sidefold.DEFAULT_WIDTH,
    "helm_back_hidden": False,
    "helm_forward_hidden": False,
    "helm_reload_hidden": False,
    "toolbar_left": False,
    "foot_profile_hidden": False,
    "tabs_reading": False,
    # Upstream: Prefs.swift:1415 (never), :1438 (true), :1432 (true), :1382-1383
    # (cards on, not in full screen), :1437 (off), :1384 (off). Autoscroll: off.
    "tabs_close_after": 0,
    "autoscroll": False,
    "notifications_ask": True,
    "search_suggest": False,
    "tabs_swipe_back_closes": True,
    "layout_cards": True,
    "layout_cards_full": False,
    "address_shown": False,
    "address_width": sidefold.ADDRESS_DEFAULT,
    # Upstream: Prefs.swift:1379 (sidebar.player, on).
    "sidebar_player": True,
    # Upstream: Prefs.swift:1605 (sites.styles, on). Off keeps every style.
    "sites_styles": True,
    # Upstream: Prefs.swift:1557 (float.minimize, on), :1560 (float.away, off),
    # :1561 (float.leave, on).
    # Upstream: Prefs.swift:1578 (reader.twins, off).
    "reader_twins": False,
    # Upstream: Prefs.swift:1544 (newtab.recent, off), :1426 (home.grid, on).
    "newtab_recent": False,
    # Upstream: Prefs.swift:1539 (field.window, off), :1545 (newtab.arc, off),
    # :1536 (commandbar, on), :1548 (swipe.history, on), :1603 (pages.capture, on).
    "field_window": False,
    "newtab_arc": False,
    "commandbar": True,
    "swipe_history": True,
    "pages_capture": True,
    # Upstream: Prefs.swift:1456 (sites.keep false means protection on). Here the key
    # says "prevent tracking" and is on, as upstream and as our hardening.
    "sites_keep": True,
    # Upstream: Prefs.swift:1372 (sidebar.doorsUp, off).
    "sidebar_doors_up": False,
    # Upstream: Prefs.swift:1519 (pins.list, off). Folders in rows (pins.folders) are not done.
    "pins_list": False,
    # Upstream: Prefs.swift:1521 (pins.folders, on). Live folders are not done.
    "pins_folders": True,
    # Upstream: Prefs.swift:1074 (panel.sites, on) and :1076 (panel.site, "").
    "panel_sites": True,
    "panel_site": "",
    "home_grid": True,
    "float_minimize": True,
    "float_leave": True,
    "float_away": False,
    "style_editor_width": sitestyles.EDITOR_FIRST[0],
    "style_editor_height": sitestyles.EDITOR_FIRST[1],
}
# Search engines that the omnibox knows. A test keeps this in step.
ENGINES = ("duckduckgo", "google", "brave", "startpage", "kagi", "bing", "ecosia",
           "qwant", "custom")
SLEEP_CHOICES = (0, 15, 30, 60, 120)
PEEK_MODIFIERS = ("alt", "shift", "alt+shift", "alt+ctrl", "off")
GLYPHS = ("icon", "letters")
BOOL_OPTIONS = ("shield_enabled", "restore_session", "sleep_pinned",
                "keep_awake_enabled", "split_enabled", "passwords_enabled",
                "reduce_motion", "pins_go_home", "pins_everywhere",
                "space_buttons", "quit_confirm", "pages_dusk", "sidebar_slides",
                "fold_loading_line", "tabs_compact", "sidebar_roomy",
                "tabs_high_contrast", "tabs_pin_counts", "tabs_give", "motion_light",
                "scrollbars_fade", "downloads_ask", "tabs_front_beside",
                "tabs_new_after_last", "tabs_close_goes_back", "tabs_lazy",
                "tabs_undo_reopens", "tabs_sleep_dim", "tabs_shortcuts", "tabs_address",
                "tabs_click_address_only", "media_click", "fullscreen_escape_twice",
                "autocorrect", "passwords_fill", "reader_follows", "links_little_tabs",
                "spaces", "spaces_command_numbers", "pins_command_new_tab",
                "pins_links_new_tab", "privacy_click_ids", "privacy_gpc",
                "privacy_https_first", "links_peek_stays", "links_option_split",
                "wheel_smooth", "search_keywords", "downloads_button", "tabs_switcher_behind_first",
                "tabs_switcher_leaves_out_pins", "bookmarks_bar", "bookmarks_side",
                "bookmarks_icons_only", "sidebar_hides", "sidebar_fold_icons",
                "sidebar_narrow_icons", "sidebar_fold_button", "helm_back_hidden",
                "helm_forward_hidden", "helm_reload_hidden", "toolbar_left",
                "foot_profile_hidden", "tabs_reading", "spaces_links", "links_ask",
                "links_little", "launcher_little", "tabs_popup_windows", "autoscroll",
                "notifications_ask", "search_suggest", "tabs_swipe_back_closes",
                "layout_cards", "layout_cards_full", "address_shown", "sidebar_player", "sites_styles", "float_minimize", "float_leave",
                "float_away", "reader_twins", "newtab_recent", "field_window", "newtab_arc", "commandbar", "swipe_history", "pages_capture", "sites_keep", "sidebar_doors_up",
                "home_grid", "pins_list", "pins_folders", "panel_sites")
# Choice settings: key -> allowed values.
CHOICES = {"look": theme.LOOKS, "glyph": GLYPHS, "mail_webmail": webmail.PROVIDERS,
           "peek_modifier": PEEK_MODIFIERS, "engine": ENGINES,
           "tabs_new_place": tabplace.PLACES,
           "privacy_proxy": privacy.PROXY_MODES, "search_shift": ("off",) + ENGINES}
ZOOM_CHOICES = (0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
PATH_MAX = 4096
CUSTOM_MAX = 500
NEVER_MAX = 500
ZOOM_MIN = 0.3
ZOOM_MAX = 5.0


def clean_zoom(value):
    """Return VALUE as a zoom level (rounded, in range), or None if not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return round(min(ZOOM_MAX, max(ZOOM_MIN, float(value))), 2)


def clean_never(value):
    """Return the list of origins in VALUE that are valid. Drop the others."""
    out = []
    if isinstance(value, list):
        for item in value:
            if (isinstance(item, str) and len(item) <= 300
                    and security.permission_origin(item) == item and item not in out):
                out.append(item)
    return out[:NEVER_MAX]


def clean_dir(value):
    """Return VALUE as a download folder: "" or an absolute path. None if bad."""
    if not isinstance(value, str) or len(value) > PATH_MAX or "\0" in value:
        return None
    if value and not os.path.isabs(value):
        return None
    return os.path.normpath(value) if value else ""


def clean_custom(value):
    """Return VALUE as a custom search template, or None if bad.

    The template needs one {q} or %s mark and must be an http or https address.
    An empty text is good: it means no custom engine.
    """
    if not isinstance(value, str) or len(value) > CUSTOM_MAX:
        return None
    text = value.strip()
    if not text:
        return ""
    text = text.replace("%s", "{q}")
    if (text.count("{q}") != 1 or not re.match(r"^https?://[^\s{}]+$", text.replace("{q}", "x"))
            or any(c.isspace() or ord(c) < 32 for c in text)):
        return None
    return text


def check_option(key, value):
    """Return the clean VALUE for the setting KEY. Raise ValueError if bad."""
    if key == "downloads_dir":
        if clean_dir(value) is not None:
            return clean_dir(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key == "popups_allowed":
        if popups.clean_hosts(value) is not None:
            return popups.clean_hosts(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key == "spaces_link_rules":
        if linkroutes.clean_rules(value) is not None:
            return linkroutes.clean_rules(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key == "spaces_link_other":
        if linkroutes.clean_other(value) is not None:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "panel_site":
        if isinstance(value, str) and panelsites.clean_site(value) == value:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "keywords":
        if sitesearch.clean_keywords(value) is not None:
            return sitesearch.clean_keywords(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key == "search_custom":
        if clean_custom(value) is not None:
            return clean_custom(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key == "privacy_proxy_host":
        if value == "" or privacy.clean_proxy_host(value) is not None:
            return privacy.clean_proxy_host(value) or ""
        raise ValueError("bad value for setting %r" % (key,))
    if key == "privacy_proxy_port":
        if privacy.clean_proxy_port(value) is not None:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "shortcut_keys":
        if isinstance(value, dict) and keymap.clean_custom(value) == value:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "sidebar_width":
        if isinstance(value, int) and sidefold.clean_width(value) == value:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key in ("style_editor_width", "style_editor_height"):
        low = sitestyles.EDITOR_LEAST[0 if key.endswith("width") else 1]
        high = sitestyles.EDITOR_MOST[0 if key.endswith("width") else 1]
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "tabs_close_after":
        if sleep.clean_close_hours(value) == value and not isinstance(value, bool):
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "address_width":
        if (isinstance(value, int) and not isinstance(value, bool)
                and sidefold.clean_address_width(value) == value):
            return value
        raise ValueError("bad value for setting %r" % (key,))
    if key == "page_zoom":
        if (isinstance(value, (int, float)) and not isinstance(value, bool)
                and float(value) in ZOOM_CHOICES):
            return float(value)
        raise ValueError("bad value for setting %r" % (key,))
    if key in CHOICES:
        if isinstance(value, str) and value in CHOICES[key]:
            return value
    elif key == "wall":
        if isinstance(value, dict):
            return wall.clean_wall(value)
    elif key == "password_never":
        if isinstance(value, list):
            return clean_never(value)
    elif key in BOOL_OPTIONS:
        if isinstance(value, bool):
            return value
    elif key == "sleep_after_min":
        if (isinstance(value, (int, float)) and not isinstance(value, bool)
                and value in SLEEP_CHOICES):
            return int(value)
    raise ValueError("bad value for setting %r" % (key,))


def _site_key(name):
    """Return NAME in lower case, without dots at the ends or a "www."."""
    name = (name or "").lower().strip(".")
    if name.startswith("www.") and len(name) > 4:
        name = name[4:]
    return name


def data_matches(record, host):
    """Return True if the website data record name RECORD belongs to HOST.

    A record can be a cookie domain (".example.com") or a host name. It
    matches only when it is HOST or "." and HOST. A parent domain or a sub
    domain of HOST does not match. Both names lose a leading "www.".
    """
    record = _site_key(record)
    host = _site_key(host)
    if not record or not host:
        return False
    return record == host


def _xdg(var, fallback):
    return os.environ.get(var) or os.path.expanduser(fallback)


def data_dir():
    return os.path.join(_xdg("XDG_DATA_HOME", "~/.local/share"), APP_DIR)


def cache_dir():
    return os.path.join(_xdg("XDG_CACHE_HOME", "~/.cache"), APP_DIR)


def config_dir():
    return os.path.join(_xdg("XDG_CONFIG_HOME", "~/.config"), APP_DIR)


def make_private_dir(path):
    """Create PATH and its parents. The leaf gets mode 0700."""
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def space_store_dirs(space_id):
    """Return (data, cache) directories of the own sign-ins of a space.

    Raise ValueError if SPACE_ID is not a space id. An id is hex only, so it
    cannot reach outside the directory "spaces".
    """
    if not spaces.valid_id(space_id):
        raise ValueError("bad space id")
    return (os.path.join(data_dir(), "web", "spaces", space_id),
            os.path.join(cache_dir(), "web", "spaces", space_id))


def _inside(path, root, base):
    """True if PATH lies under ROOT, and ROOT is "web/spaces" under BASE.

    All three are compared by real path. A link in "web" or "spaces" that
    leads away from BASE makes the answer False.
    """
    expected = os.path.join(os.path.realpath(base), "web", "spaces")
    root = os.path.realpath(root)
    return root == expected and os.path.realpath(path).startswith(root + os.sep)


def remove_space_store(space_id):
    """Delete the own web data and cache of a space. Return the paths removed.

    A path goes only if it is a real directory (not a link) that lies under
    our own "web/spaces" directory. A link or a stray path stays untouched.
    """
    removed = []
    roots = (os.path.join(data_dir(), "web", "spaces"),
             os.path.join(cache_dir(), "web", "spaces"))
    bases = (data_dir(), cache_dir())
    for path, root, base in zip(space_store_dirs(space_id), roots, bases):
        if os.path.islink(path) or not os.path.isdir(path):
            if os.path.islink(path):
                log.warning("space store is a link, not removed")
            continue
        if not _inside(path, root, base):
            log.warning("space store is outside its directory, not removed")
            continue
        try:
            shutil.rmtree(path)
            removed.append(path)
        except OSError as exc:
            log.warning("space store removal failed: %s", exc)
    return removed


def write_json_atomic(path, obj):
    """Write OBJ as JSON to PATH now. Use a temp file and a rename.

    A waiting background write of PATH is dropped, so it cannot come later.
    """
    make_private_dir(os.path.dirname(path))
    diskq.write_now(path, json.dumps(obj).encode("utf-8"))


# PATH -> the new name of the file that read_json moved aside last. The store
# reads it once, to tell the user (see Store.recovered).
LAST_MOVED = {}
KEEP_MOVED = 3


def _prune_moved(path, suffix):
    """Keep the KEEP_MOVED newest copies "PATH.SUFFIX-<time>". Delete the others."""
    directory, name = os.path.split(path)
    prefix = name + "." + suffix + "-"
    try:
        old = sorted(n for n in os.listdir(directory) if n.startswith(prefix))
    except OSError:
        return
    # The time is in seconds, so the order of the names is the order of the time.
    for extra in sorted(old, key=lambda n: (len(n), n))[:-KEEP_MOVED]:
        try:
            os.unlink(os.path.join(directory, extra))
        except OSError:
            pass


def read_json(path, default, suffix="corrupt"):
    """Read JSON from PATH. Move a corrupt file aside. Return DEFAULT then.

    The copy is "PATH.SUFFIX-<time>". Only the newest KEEP_MOVED copies stay.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except OSError as exc:
        # Read errors (permissions, I/O) say nothing about the content.
        # Keep the file where it is.
        log.warning("data file not readable: %s: %s", os.path.basename(path), exc)
        return default
    except (ValueError, UnicodeDecodeError, RecursionError, TypeError):
        try:
            moved = "%s.%s-%d" % (path, suffix, int(time.time()))
            os.replace(path, moved)
            LAST_MOVED[path] = moved
            _prune_moved(path, suffix)
        except OSError:
            pass
        log.warning("corrupt data file moved aside: %s", os.path.basename(path))
        return default


def registrable_host(host):
    """Return the key for HOST: lower case, without a leading "www.".

    There is no public suffix list. Thus the key is the full host name and
    not the last two labels. A key does not cover a sibling host name.
    """
    host = (host or "").lower().strip(".")
    if host.startswith("www.") and len(host) > 4:
        host = host[4:]
    return host


def host_of(url):
    try:
        return urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""


def valid_selector(sel):
    """Return True if SEL is a safe CSS selector string."""
    return (isinstance(sel, str) and 0 < len(sel) <= SELECTOR_MAX
            and not any(ch in SELECTOR_BAD for ch in sel)
            and "/*" not in sel and "*/" not in sel
            and not any(ord(ch) < 32 for ch in sel))


URL_MAX = 2048
TITLE_MAX = 300


def cap_title(title):
    """Return TITLE cut to TITLE_MAX characters. A title can come from any page."""
    return title[:TITLE_MAX] if isinstance(title, str) else ""


def _clean_list(items, shape, allow_empty_url=False, capped=False):
    """Keep the dicts in ITEMS that match SHAPE (key -> type tuple).

    Drop an entry when its "url" may not be loaded (see security.loadable).
    An empty URL is only kept when ALLOW_EMPTY_URL is true (blank tabs).
    With CAPPED (history and session) the title is cut to TITLE_MAX. A URL
    longer than URL_MAX is dropped with its entry, or becomes "" for a tab.
    """
    out = []
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        ok = all(isinstance(item.get(k), t) and not isinstance(item.get(k), bool)
                 if t is not bool else isinstance(item.get(k), bool)
                 for k, t in shape.items())
        if ok and "url" in shape:
            url = item["url"]
            ok = (allow_empty_url and url == "") or security.loadable(url)
        if ok and capped:
            item = dict(item)
            if "title" in item:
                item["title"] = cap_title(item["title"])
            if len(item.get("url", "")) > URL_MAX:
                if not allow_empty_url:
                    continue
                item["url"] = ""
        if ok:
            out.append({k: item[k] for k in shape})
    return out


_HISTORY_SHAPE = {"url": str, "title": str, "visits": int, "last": (int, float)}
_BOOKMARK_SHAPE = {"url": str, "title": str}
_TAB_SHAPE = {"url": str, "title": str, "pinned": bool, "custom_title": str,
              "home": str, "pin_title": str, "listed": bool, "folder": str, "group": str}


def _capped_tab(tab):
    """Return a copy of the session row TAB with a short title and URL."""
    row = dict(tab, title=cap_title(tab.get("title", "")))
    if len(row.get("url", "")) > URL_MAX:
        row["url"] = ""
    return row


class Store:
    """All persistent data. Load once, flush when dirty."""

    def __init__(self, read_only=False):
        # A read only store refuses every write with no error. Test runs use it.
        self.read_only = read_only
        self.dir = data_dir()
        self.cfg = config_dir()
        make_private_dir(self.dir)
        make_private_dir(self.cfg)
        self.on_dirty = None
        # Called with the file name when a write fails (any thread). The window
        # shows a toast. See Window._on_write_error.
        self.on_write_error = None
        # Set when session.json was corrupt and moved aside: the new path.
        self.recovered = ""
        self._digests = {}
        self.history = _clean_list(
            read_json(self._p("history.json"), []), _HISTORY_SHAPE, capped=True)
        self.bookmarks = _clean_list(
            read_json(self._p("bookmarks.json"), []), _BOOKMARK_SHAPE)
        self.settings = self._load_settings()
        self.hidden = self._load_hidden()
        self.styles = sitestyles.clean_styles(read_json(self._p("styles.json"), {}),
                                              registrable_host)
        self.history_dirty = False

    @property
    def history(self):
        return self._history

    @history.setter
    def history(self, rows):
        self._history = rows
        self._index_history()

    def _index_history(self):
        """Make the table url -> entry. The first entry of a URL wins."""
        index = {}
        for entry in self._history:
            index.setdefault(entry["url"], entry)
        self._by_url = index

    def _p(self, name):
        return os.path.join(self.cfg if name == "settings.json" else self.dir, name)

    # settings
    def _load_settings(self):
        raw = read_json(self._p("settings.json"), {})
        out = {k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
               for k, v in DEFAULT_SETTINGS.items()}
        if not isinstance(raw, dict):
            return out
        for key, allowed in CHOICES.items():
            if isinstance(raw.get(key), str) and raw[key] in allowed:
                out[key] = raw[key]
        if isinstance(raw.get("shield_enabled"), bool):
            out["shield_enabled"] = raw["shield_enabled"]
        hosts = raw.get("shield_paused_hosts")
        if isinstance(hosts, list):
            out["shield_paused_hosts"] = [h for h in hosts if isinstance(h, str)]
        out["password_never"] = clean_never(raw.get("password_never"))
        out["panel_site"] = panelsites.clean_site(raw.get("panel_site"))
        for key, clean in (("downloads_dir", clean_dir), ("search_custom", clean_custom)):
            cleaned = clean(raw.get(key))
            if cleaned is not None:
                out[key] = cleaned
        host = raw.get("privacy_proxy_host")
        if host == "" or privacy.clean_proxy_host(host) is not None:
            out["privacy_proxy_host"] = privacy.clean_proxy_host(host) or ""
        port = raw.get("privacy_proxy_port")
        if privacy.clean_proxy_port(port) is not None:
            out["privacy_proxy_port"] = port
        if (out["privacy_proxy"] in ("http", "socks") and privacy.proxy_uri(
                out["privacy_proxy"], out["privacy_proxy_host"],
                out["privacy_proxy_port"]) is None):
            # A custom proxy with bad fields: use the system proxy.
            out["privacy_proxy"] = "system"
        out["shortcut_keys"] = keymap.clean_custom(raw.get("shortcut_keys"))
        hosts = popups.clean_hosts(raw.get("popups_allowed"))
        if hosts is not None:
            out["popups_allowed"] = hosts
        rules = linkroutes.clean_rules(raw.get("spaces_link_rules"))
        if rules is not None:
            out["spaces_link_rules"] = rules
        if linkroutes.clean_other(raw.get("spaces_link_other")) is not None:
            out["spaces_link_other"] = raw["spaces_link_other"]
        words = sitesearch.clean_keywords(raw.get("keywords"))
        if words is not None:
            out["keywords"] = words
        zoom = raw.get("page_zoom")
        if (isinstance(zoom, (int, float)) and not isinstance(zoom, bool)
                and float(zoom) in ZOOM_CHOICES):
            out["page_zoom"] = float(zoom)
        width = sidefold.clean_width(raw.get("sidebar_width"))
        if width is not None:
            out["sidebar_width"] = width
        for key in ("style_editor_width", "style_editor_height"):
            try:
                out[key] = check_option(key, raw.get(key))
            except ValueError:
                pass
        out["tabs_close_after"] = sleep.clean_close_hours(raw.get("tabs_close_after"))
        awidth = sidefold.clean_address_width(raw.get("address_width"))
        if awidth is not None:
            out["address_width"] = awidth
        for key in BOOL_OPTIONS:
            if isinstance(raw.get(key), bool):
                out[key] = raw[key]
        out["wall"] = wall.clean_wall(raw.get("wall"))
        out["sleep_after_min"] = sleep.clean_minutes(raw.get("sleep_after_min", 30))
        awake = raw.get("keep_awake_hosts")
        if isinstance(awake, list):
            out["keep_awake_hosts"] = [h for h in awake if isinstance(h, str)]
        zooms = raw.get("zoom_by_host")
        if isinstance(zooms, dict):
            for host, level in zooms.items():
                level = clean_zoom(level)
                if isinstance(host, str) and level is not None and level != 1.0:
                    out["zoom_by_host"][host] = level
        perms = raw.get("permissions")
        if isinstance(perms, dict):
            for host, kinds in perms.items():
                if isinstance(host, str) and isinstance(kinds, dict):
                    out["permissions"][host] = {
                        k: v for k, v in kinds.items()
                        if isinstance(k, str) and isinstance(v, bool)}
        return out

    def _write(self, path, obj):
        """Write OBJ to PATH as JSON. Do nothing in a read only store."""
        if self.read_only:
            return
        try:
            write_json_atomic(path, obj)
        except OSError:
            self._write_failed(path)
            raise

    def _write_failed(self, path):
        """Tell the window that a write failed. Never raise."""
        if self.on_write_error is not None:
            try:
                self.on_write_error(os.path.basename(path))
            except Exception:
                log.exception("write error hook failed")

    def _write_later(self, path, obj):
        """Queue OBJ as JSON for PATH. The background writer writes it.

        Do nothing in a read only store, or if the bytes are the same as the
        last bytes queued for PATH. A failed write forgets the bytes, so the
        next save tries again.
        """
        if self.read_only:
            return
        data = json.dumps(obj).encode("utf-8")
        digest = hashlib.blake2b(data, digest_size=16).digest()
        if self._digests.get(path) == digest:
            return
        self._digests[path] = digest
        diskq.put(path, data, self._background_failed)

    def _background_failed(self, path):
        # Forget the bytes, so that the next save tries again.
        self._digests.pop(path, None)
        self._write_failed(path)

    def save_settings(self):
        self._write(self._p("settings.json"), self.settings)

    def set_option(self, key, value):
        """Check and save one setting. Undo the change if the write fails."""
        value = check_option(key, value)
        before = self.settings[key]
        self.settings[key] = value
        try:
            self.save_settings()
        except OSError:
            self.settings[key] = before
            raise

    def add_password_never(self, origin):
        """Stop offers to save passwords for ORIGIN."""
        current = self.settings["password_never"]
        if origin not in current:
            self.set_option("password_never", current + [origin])

    def remove_password_never(self, origin):
        self.set_option("password_never",
                        [o for o in self.settings["password_never"] if o != origin])

    def zoom_for(self, host):
        return self.settings["zoom_by_host"].get(registrable_host(host), 1.0)

    def set_zoom(self, host, level):
        """Save the zoom LEVEL for HOST. A level of 1.0 removes the entry."""
        site = registrable_host(host)
        level = clean_zoom(level)
        if not site or level is None:
            return
        zooms = self.settings["zoom_by_host"]
        before = zooms.get(site)
        if level == 1.0:
            zooms.pop(site, None)
        else:
            zooms[site] = level
        try:
            self.save_settings()
        except OSError:
            if before is None:
                zooms.pop(site, None)
            else:
                zooms[site] = before
            raise

    def forget_permission(self, origin, kind=None):
        """Remove one saved answer, or all answers of ORIGIN if KIND is None."""
        perms = self.settings["permissions"]
        if origin not in perms:
            return
        before = dict(perms[origin])
        if kind is None:
            del perms[origin]
        else:
            perms[origin].pop(kind, None)
            if not perms[origin]:
                del perms[origin]
        try:
            self.save_settings()
        except OSError:
            perms[origin] = before
            raise

    def keep_awake(self, host):
        return registrable_host(host) in self.settings["keep_awake_hosts"]

    def set_keep_awake(self, host, on):
        site = registrable_host(host)
        hosts = self.settings["keep_awake_hosts"]
        if on and site and site not in hosts:
            hosts.append(site)
        elif not on and site in hosts:
            hosts.remove(site)
        else:
            return
        self.save_settings()

    def shield_paused(self, host):
        return registrable_host(host) in self.settings["shield_paused_hosts"]

    def set_shield_paused(self, host, paused):
        site = registrable_host(host)
        hosts = self.settings["shield_paused_hosts"]
        before = list(hosts)
        if paused and site not in hosts:
            hosts.append(site)
        elif not paused and site in hosts:
            hosts.remove(site)
        try:
            self.save_settings()
        except OSError:
            hosts[:] = before
            raise

    def permission(self, origin, kind):
        return self.settings["permissions"].get(origin, {}).get(kind)

    def remember_permission(self, origin, kind, allowed):
        kinds = self.settings["permissions"].setdefault(origin, {})
        before = kinds.get(kind)
        kinds[kind] = bool(allowed)
        try:
            self.save_settings()
        except OSError:
            if before is None:
                kinds.pop(kind, None)
            else:
                kinds[kind] = before
            raise

    # history
    def add_visit(self, url, title):
        if not url.startswith(("http://", "https://")) or len(url) > URL_MAX:
            return
        title = cap_title(title)
        now = time.time()
        entry = self._by_url.get(url)
        if entry is not None:
            entry["visits"] += 1
            entry["last"] = now
            if title:
                entry["title"] = title
        else:
            entry = {"url": url, "title": title or "", "visits": 1, "last": now}
            self._history.append(entry)
            self._by_url[url] = entry
            if len(self._history) > HISTORY_CAP:
                self._history.sort(key=lambda e: e["last"])
                del self._history[:len(self._history) - HISTORY_CAP]
                self._index_history()
        self._history_changed()

    def _history_changed(self):
        """Mark the history as changed. Tell the app, so it arms its timer."""
        self.history_dirty = True
        if self.on_dirty is not None:
            self.on_dirty()

    def remove_history(self, url):
        self.history = [e for e in self._history if e["url"] != url]
        self._history_changed()

    def clear_history(self):
        self.history = []
        self._history_changed()

    def flush(self):
        """Queue the history for the background writer if it changed."""
        if self.history_dirty:
            self._write_later(self._p("history.json"), self._history)
            self.history_dirty = False

    def close(self):
        """Queue what is dirty. Wait until every queued write is on disk."""
        self.flush()
        diskq.drain()

    def import_entries(self, bookmarks, history):
        """Merge imported BOOKMARKS and HISTORY lists. Return (added, merged) counts.

        The lists come from importer.py. Every entry is checked again here.
        """
        fresh = importer.merge_bookmarks(
            self.bookmarks, [e for e in bookmarks if importer.clean_entry(e["url"], e["title"])])
        # One cap for all bookmarks, not for each import.
        fresh = fresh[:max(0, BOOKMARKS_TOTAL_CAP - len(self.bookmarks))]
        old_bookmarks = self.bookmarks
        self.bookmarks = old_bookmarks + fresh
        before = len(self.history)
        good = [e for e in history if importer.clean_entry(e["url"], e["title"])]
        self.history = importer.merge_history(self.history, good, HISTORY_CAP)
        self._history_changed()
        try:
            self._write(self._p("bookmarks.json"), self.bookmarks)
        except OSError:
            self.bookmarks = old_bookmarks
            raise
        return len(fresh), max(0, len(self.history) - before)

    # bookmarks
    def add_bookmark(self, url, title):
        if not url.startswith(("http://", "https://")):
            return False
        if any(b["url"] == url for b in self.bookmarks):
            return False
        self.bookmarks.append({"url": url, "title": title or ""})
        try:
            self._write(self._p("bookmarks.json"), self.bookmarks)
        except OSError:
            self.bookmarks.pop()
            raise
        return True

    def remove_bookmark(self, url):
        before = self.bookmarks
        self.bookmarks = [b for b in before if b["url"] != url]
        try:
            self._write(self._p("bookmarks.json"), self.bookmarks)
        except OSError:
            # Memory must stay as the disk is.
            self.bookmarks = before
            raise

    # session
    def load_session(self):
        """Return the session. Old flat files become the space "Home".

        The keys "tabs" and "active" are those of the current space.
        """
        session_path = self._p("session.json")
        raw = read_json(session_path, {}, suffix="bad")
        self.recovered = LAST_MOVED.pop(session_path, "")
        if not isinstance(raw, dict):
            raw = {}

        def clean_tabs(rows):
            if isinstance(rows, list):
                # Older sessions have no custom title. Version 2 has no pin home.
                rows = [pins.clean_pin_row(dict(
                            r, custom_title=r["custom_title"][:200]
                            if isinstance(r.get("custom_title"), str) else "",
                            listed=r.get("listed") is True and r.get("pinned") is True,
                            folder=r["folder"] if isinstance(r.get("folder"), str) else "",
                            group=r["group"] if isinstance(r.get("group"), str) else ""))
                        for r in rows if isinstance(r, dict)]
            return _clean_list(rows, _TAB_SHAPE, allow_empty_url=True, capped=True)

        found = spaces.migrate(raw, clean_tabs)
        side = raw.get("side") if raw.get("side") in ("left", "top") else "left"
        now = found["spaces"][found["current"]]
        return {"tabs": now["tabs"], "active": now["active"], "side": side,
                "spaces": found["spaces"], "current": found["current"]}

    def save_session(self, tabs, active, side, space_rows=None, current=0):
        """Write the session. SPACE_ROWS is a list of space dicts (name, icon,
        colour, id, shares_sign_ins, tabs, active, splits). Without it, TABS and
        ACTIVE make the space "Home".
        """
        if space_rows is None:
            space_rows = [{"name": spaces.DEFAULT_NAME, "icon": "H", "tabs": tabs,
                           "active": active, "splits": [], "id": spaces.new_id(),
                           "colour": 0, "shares_sign_ins": True}]
        space_rows = [dict(row, tabs=[_capped_tab(t) for t in row.get("tabs", [])])
                      for row in space_rows]
        self._write_later(self._p("session.json"),
                          {"version": spaces.SESSION_VERSION, "side": side,
                           "current": current, "spaces": space_rows})

    # site styles (sitestyles.py)
    def style_written(self, host):
        """Return the CSS written for HOST, on or off."""
        return self.styles.get(registrable_host(host), "")

    def set_style(self, host, css):
        """Keep CSS for HOST. Nothing but white space forgets the site.

        Return True if it was kept. Change memory only if the write works.
        """
        site = registrable_host(host)
        css = sitestyles.clean_css(css)
        if not site or css is None:
            return False
        if css and site not in self.styles and len(self.styles) >= sitestyles.HOSTS_MAX:
            return False
        if self.styles.get(site, "") == css:
            return True
        updated = dict(self.styles)
        if css:
            updated[site] = css
        else:
            updated.pop(site, None)
        self._write(self._p("styles.json"), updated)
        self.styles = updated
        return True

    # hidden rules
    def _load_hidden(self):
        raw = read_json(self._p("hidden.json"), {})
        out = {}
        if isinstance(raw, dict):
            for host, sels in raw.items():
                if isinstance(host, str) and isinstance(sels, list):
                    good = [s for s in sels if valid_selector(s)][:HIDDEN_CAP]
                    if good:
                        out[host] = good
        return out

    def add_hidden(self, host, selector):
        """Save SELECTOR for HOST. Return True if it was stored."""
        site = registrable_host(host)
        if not site or not valid_selector(selector):
            return False
        sels = self.hidden.get(site, [])
        if selector in sels:
            return True
        if len(sels) >= HIDDEN_CAP:
            return False
        # Write a changed copy first. Change memory only if the write works.
        updated = dict(self.hidden)
        updated[site] = sels + [selector]
        self._write(self._p("hidden.json"), updated)
        self.hidden = updated
        return True

    def clear_hidden(self, host):
        site = registrable_host(host)
        if site in self.hidden:
            updated = {k: v for k, v in self.hidden.items() if k != site}
            self._write(self._p("hidden.json"), updated)
            self.hidden = updated

    def remove_hidden(self, host, selector):
        """Remove one saved SELECTOR of HOST."""
        site = registrable_host(host)
        sels = self.hidden.get(site, [])
        if selector not in sels:
            return
        updated = dict(self.hidden)
        rest = [s for s in sels if s != selector]
        if rest:
            updated[site] = rest
        else:
            del updated[site]
        self._write(self._p("hidden.json"), updated)
        self.hidden = updated

    def clear_all_hidden(self):
        self._write(self._p("hidden.json"), {})
        self.hidden = {}
