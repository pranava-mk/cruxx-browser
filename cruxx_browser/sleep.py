"""Tab sleep. PURE logic: choose which tabs to put to sleep.

This module does not import Gtk or WebKit.
A tab that is not selected for a set time loses its WebView. The tab row
stays. The next select makes a new WebView and loads the saved address.
"""

DEFAULT_AFTER_MIN = 30
CHECK_SECONDS = 60
MAX_AFTER_MIN = 7 * 24 * 60


def clean_minutes(value):
    """Return VALUE as a number of minutes, or the default if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_AFTER_MIN
    if value != value or value < 0:
        return DEFAULT_AFTER_MIN
    return min(value, MAX_AFTER_MIN)


def candidates(tabs_info, now, settings):
    """Return the ids of the tabs that must go to sleep now.

    TABS_INFO is a list of dicts with these keys: id, selected, last_active
    (seconds, same clock as NOW), has_view, playing, downloading, pinned,
    keep_awake. SETTINGS has sleep_after_min (0 = never) and sleep_pinned.
    """
    minutes = clean_minutes(settings.get("sleep_after_min", DEFAULT_AFTER_MIN))
    if minutes == 0:
        return []
    wait = minutes * 60
    allow_pinned = bool(settings.get("sleep_pinned", False))
    out = []
    for info in tabs_info:
        if info.get("selected") or not info.get("has_view"):
            continue
        if info.get("playing") or info.get("downloading") or info.get("keep_awake"):
            continue
        if info.get("pinned") and not allow_pinned:
            continue
        if now - info.get("last_active", now) >= wait:
            out.append(info["id"])
    return out


# Setting "Close tabs you leave alone": hours, 0 = never.
# Upstream: Prefs.swift:55-60 (TabLife: never, 12, 24, 168, 720 hours).
CLOSE_CHOICES = (0, 12, 24, 168, 720)


def clean_close_hours(value):
    """Return VALUE if it is one of CLOSE_CHOICES. Else return 0 (never)."""
    if isinstance(value, bool) or not isinstance(value, int) or value not in CLOSE_CHOICES:
        return 0
    return value


def close_candidates(tabs_info, now, hours):
    """Return the ids of the tabs that must close now because nobody went to them.

    TABS_INFO is a list of dicts with these keys: id, selected, last_active
    (seconds, same clock as NOW), playing, downloading, pinned, blank, named,
    private. HOURS is the setting (0 = never). A pin, a tab in front, a named
    tab, a private tab, a blank tab, a tab that plays sound and a tab with a
    download stay.
    Upstream: Closing.swift:40-53 (stays) and :55-70 (closeLeftAlone).
    """
    hours = clean_close_hours(hours)
    if hours == 0:
        return []
    wait = hours * 3600
    out = []
    for info in tabs_info:
        if info.get("selected") or info.get("pinned") or info.get("playing"):
            continue
        if info.get("named") or info.get("private"):
            continue
        if info.get("downloading") or info.get("blank"):
            continue
        if now - info.get("last_active", now) >= wait:
            out.append(info["id"])
    return out
