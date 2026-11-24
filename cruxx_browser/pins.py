"""Pin rules. PURE logic.

This module does not import Gtk or WebKit.
A pin is a tab with a home address and a name of its own.
Closing a pin puts it down: the page goes, the pin stays.
"""

import urllib.parse

from . import security

URL_MAX = 8192
TITLE_MAX = 200


def bare(url):
    """Return URL with no fragment and no trailing slash, for a page compare."""
    if not isinstance(url, str):
        return ""
    text = url.strip()
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        return text
    text = urllib.parse.urlunsplit(parts._replace(fragment=""))
    while text.endswith("/"):
        text = text[:-1]
    return text


def same_page(one, other):
    """Return True if ONE and OTHER are the same page. A fragment does not count."""
    return bool(bare(one)) and bare(one) == bare(other)


def wandered(home, url):
    """Return True if a pin with address HOME shows another page, URL."""
    if not home or not url:
        return False
    return not same_page(home, url)


def put_down_next(tabs, tab, previous):
    """Return the tab to select after TAB is put down, or None.

    TABS is the list that shows. PREVIOUS is the tab that was active before TAB.
    Use PREVIOUS if it still shows. Else use the next tab, or the one before.
    """
    if tab not in tabs:
        return None
    if previous is not None and previous is not tab and previous in tabs:
        return previous
    index = tabs.index(tab)
    if index + 1 < len(tabs):
        return tabs[index + 1]
    if index > 0:
        return tabs[index - 1]
    return None


def clean_home(value):
    """Return VALUE if it is an address that a pin may keep. Else an empty text."""
    if isinstance(value, str) and 0 < len(value) <= URL_MAX and security.loadable(value):
        return value
    return ""


def clean_pin_title(value):
    """Return VALUE as a pin name: single spaces, at most TITLE_MAX characters."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:TITLE_MAX]


def clean_pin_row(row):
    """Return ROW (a saved tab dict) with valid "home" and "pin_title".

    A saved pin from an older session (version 2) has no home. Its address
    is its home. A tab that is not pinned has neither.
    """
    out = dict(row)
    if row.get("pinned") is True:
        url = row.get("url")
        home = clean_home(row.get("home"))
        out["home"] = home or clean_home(url)
        out["pin_title"] = clean_pin_title(row.get("pin_title"))
    else:
        out["home"] = ""
        out["pin_title"] = ""
    return out


def unread_count(title):
    """Return the unread count at the front of TITLE as badge text, or None.

    "(3) Chat" gives "3". "(12+) Chat" gives "12+". More than 99 gives "99+".
    A number further along ("Dune (2021)") is no count.
    """
    if not isinstance(title, str):
        return None
    text = title.strip()
    if not text.startswith("("):
        return None
    close = text.find(")")
    if close < 0:
        return None
    inside = text[1:close].strip()
    more = inside.endswith("+")
    if more:
        inside = inside[:-1]
    if not 1 <= len(inside) <= 5 or not (inside.isascii() and inside.isdigit()):
        return None
    number = int(inside)
    if number <= 0:
        return None
    if number > 99:
        return "99+"
    return "%d+" % number if more else str(number)
