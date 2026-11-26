"""Tab sleep. PURE logic: choose which tabs to put to sleep.

This module does not import Gtk or WebKit.
A tab that is not selected for a set time loses its WebView. The tab row
stays. The next select makes a new WebView and loads the saved address.
"""

DEFAULT_AFTER_MIN = 30
CHECK_SECONDS = 60
MAX_AFTER_MIN = 7 * 24 * 60
# On battery or in the power saver profile the wait is no longer than this.
# Upstream: Sleep.swift:84-89 (sleepAfter) and Design.swift:344-346 (savingPower).
LOW_POWER_MAX_MIN = 10
# Sweep timer: every = min(60, max(5, wait / 4)) seconds.
# Upstream: Sleep.swift:93-103 (watchForSleep).
SWEEP_MAX_S = 60
SWEEP_MIN_S = 5
# Memory pressure. A warning sleeps the tabs idle for this long. A critical
# level sleeps every tab that may sleep. Upstream: Sleep.swift:105-112.
PRESSURE_WARNING_WAIT_S = 5 * 60
# GLib.MemoryMonitorWarningLevel: LOW = 50, MEDIUM = 100, CRITICAL = 255.
GLIB_LOW = 50


def clean_minutes(value):
    """Return VALUE as a number of minutes, or the default if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_AFTER_MIN
    if value != value or value < 0:
        return DEFAULT_AFTER_MIN
    return min(value, MAX_AFTER_MIN)


def wait_seconds(minutes, light=False):
    """Return how many seconds a tab may stay unused, or None for never.

    MINUTES is the setting (0 = never). If LIGHT is true (low power), the wait
    is no longer than LOW_POWER_MAX_MIN minutes. Read LIGHT at the time of use.
    """
    minutes = clean_minutes(minutes)
    if minutes == 0:
        return None
    if light:
        minutes = min(minutes, LOW_POWER_MAX_MIN)
    return minutes * 60


def sweep_seconds(wait):
    """Return the whole seconds between two sweeps for a WAIT in seconds.

    GLib.timeout_add_seconds takes whole seconds and joins its wakeups with
    other timers. Upstream: Sleep.swift:94.
    """
    return int(min(SWEEP_MAX_S, max(SWEEP_MIN_S, wait / 4)))


def pressure_wait(level):
    """Return the idle time that a GLib memory warning LEVEL asks for.

    LOW is a warning: tabs idle for 300 s sleep. MEDIUM and CRITICAL are
    critical: every tab that may sleep does, so the time is 0.
    Upstream: Sleep.swift:109 (critical ? 0 : 5 * 60).
    """
    value = int(level)
    return PRESSURE_WARNING_WAIT_S if value <= GLIB_LOW else 0


def sleepers_possible(tabs_info, settings):
    """Return True if at least one tab could sleep later.

    Only the facts that change by an event count here (a view exists, the tab
    is not shown, a pin is allowed). A sound or a download changes without an
    event, so the sweep checks those at each tick. With no such tab, and with
    sleep set to never, no sweep timer must run.
    """
    if clean_minutes(settings.get("sleep_after_min", DEFAULT_AFTER_MIN)) == 0:
        return False
    allow_pinned = bool(settings.get("sleep_pinned", False))
    for info in tabs_info:
        if info.get("selected") or not info.get("has_view"):
            continue
        if info.get("pinned") and not allow_pinned:
            continue
        return True
    return False


def candidates(tabs_info, now, settings, wait=None):
    """Return the ids of the tabs that must go to sleep now.

    TABS_INFO is a list of dicts with these keys: id, selected, last_active
    (seconds, same clock as NOW), has_view, playing, downloading, pinned,
    keep_awake. These keys are optional: loading, busy (camera, microphone,
    inspector, a page that opened the page on screen), blank.
    SETTINGS has sleep_after_min (0 = never), sleep_pinned and light (low
    power). WAIT (seconds) replaces the wait of the setting: memory pressure
    uses it. Sleep set to never keeps every tab awake, also under pressure.
    The tab left alone longest is first.
    Upstream: Sleep.swift:118-125 (sleepIdle) and :175-185 (awake).
    """
    normal = wait_seconds(settings.get("sleep_after_min", DEFAULT_AFTER_MIN),
                          bool(settings.get("light", False)))
    if normal is None:
        return []
    if wait is None:
        wait = normal
    allow_pinned = bool(settings.get("sleep_pinned", False))
    found = []
    for info in tabs_info:
        if info.get("selected") or not info.get("has_view"):
            continue
        if info.get("playing") or info.get("downloading") or info.get("keep_awake"):
            continue
        if info.get("loading") or info.get("busy") or info.get("blank"):
            continue
        if info.get("pinned") and not allow_pinned:
            continue
        last = info.get("last_active", now)
        if now - last >= wait:
            found.append((last, info["id"]))
    found.sort(key=lambda pair: pair[0])
    return [ident for _last, ident in found]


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
