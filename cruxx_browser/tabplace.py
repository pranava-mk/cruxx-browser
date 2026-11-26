"""Where a new tab goes, and which tab follows a close. PURE logic.

This module does not import Gtk or WebKit. A tab here is any object with a
"pinned" flag. The list of tabs has the pins first.
"""

PLACES = ("next", "top", "end")


def loose_start(tabs):
    """Return the index of the first tab that is not a pin."""
    for index, tab in enumerate(tabs):
        if not tab.pinned:
            return index
    return len(tabs)


def insert_index(tabs, anchor, place, from_link=False, beside=False):
    """Return the index where a new tab goes in TABS.

    PLACE is "next" (after ANCHOR), "top" (after the pins) or "end".
    A tab that a link opened in front goes to the end with "next", unless
    BESIDE is true. A new tab never goes among the pins.
    """
    start = loose_start(tabs)
    if place == "top":
        return start
    if place != "next" or (from_link and not beside) or anchor not in tabs:
        return len(tabs)
    return max(tabs.index(anchor) + 1, start)


def after_close(tabs, index, previous, go_back=False, new_after_last=False, partner=None):
    """Return the tab to select after a close, or None to open a new tab.

    TABS is the list without the closed tab. INDEX is the place of the closed
    tab. PREVIOUS is the tab seen before it. PARTNER is the other pane of a pair.
    """
    if not tabs:
        return None
    if new_after_last and all(t.pinned for t in tabs):
        return None
    if partner is not None and partner in tabs:
        return partner
    if go_back and previous in tabs:
        return previous
    return tabs[min(index, len(tabs) - 1)]


def back_closes(setting, has_opener, can_go_back):
    """Return True if Back must close the tab and go to its opener.

    This is the setting "Swipe back closes a tab that a link opened". The tab
    needs an opener that is still open, and no page to go back to.
    Upstream: Browser.swift:5384-5405 (armSwipeClose), default on (Prefs.swift:1432).
    """
    return bool(setting and has_opener and not can_go_back)
