"""A page that failed on its name lookup is asked for again, a little later each time.

Waits: 1 s, 3 s, 8 s, while the tab is in sight. At once when the network comes
back. A tab out of sight waits until the user looks at it. The tries stop at the
first page that arrives, when they are used up, or when the tab goes elsewhere.
Nothing that would send data again is tried: not a form, not a POST.

The policy and the state are PURE: LATER, CANCEL, IN_SIGHT and LOAD are given by
the caller. Only watch_network() uses Gio.
Upstream: DNSRetry.swift:1-170 (commit 8dfbc0f). Upstream is MIT,
Copyright (c) 2026 Office Commun.
"""

import urllib.parse
import weakref

# Upstream: DNSRetry.swift:21.
DELAYS = (1.0, 3.0, 8.0)


def delay_after(done):
    """Return the wait before the next try when DONE tries are made, or None."""
    return DELAYS[done] if 0 <= done < len(DELAYS) else None


def may_retry(url, method="GET", form=False, guessed=False, known=True):
    """True if a page may be asked for again by itself. Upstream: DNSRetry.swift:46-54.

    Only a GET or HEAD of a web address with a dot in the name, never a form.
    An address typed without a scheme (GUESSED) to a site never seen (not KNOWN)
    is a typing error, not a site that is down.
    """
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme.lower() not in ("http", "https"):
        return False
    if len([p for p in host.split(".") if p]) < 2:
        return False
    if (method or "GET").upper() not in ("GET", "HEAD") or form:
        return False
    return (not guessed) or known


# Every Retry that waits, for a network change and for a view that comes into sight.
_ALL = weakref.WeakSet()


class Retry:
    """The tries of one tab. Upstream: DNSRetry.swift:63 (DNSRetry)."""

    def __init__(self, later, cancel, in_sight, load, is_failed):
        self._later = later
        self._cancel = cancel
        self._in_sight = in_sight
        self._load = load
        # IS_FAILED(url) is True while the tab still shows the failure of URL.
        self._is_failed = is_failed
        self.url = None
        self.done = 0
        self.eligible = False
        self._timer = None
        self.waiting_for_sight = False
        self.next_wait = None
        # (url, method, form) of the last navigation of the tab.
        self.asked = None

    @property
    def pending(self):
        return self._timer is not None or self.waiting_for_sight

    def going(self, url, method="GET", form=False):
        """The tab goes to URL. Any page but the one in the tries ends the tries."""
        self.asked = (url, method, form)
        if self.url is not None and self.url != url:
            self.stop()

    def failed(self, url, guessed=False, known=True):
        """The page URL failed on its lookup. Return the text for the page."""
        from . import errorpage
        if self.url == url:
            pass
        else:
            self.stop()
            self.url = url
            self.done = 0
            ask = self.asked if self.asked and self.asked[0] == url else None
            self.eligible = may_retry(url, ask[1] if ask else "GET", ask[2] if ask else False,
                                      guessed, known)
        self._cancel_timer()
        self.next_wait = delay_after(self.done) if self.eligible else None
        if self.next_wait is None:
            self.waiting_for_sight = False
            _ALL.discard(self)
            return errorpage.DNS_GAVE_UP
        _ALL.add(self)
        if self._in_sight():
            self._timer = self._later(self.next_wait, self._fire_timer)
        else:
            self.waiting_for_sight = True
        return errorpage.DNS_TRYING

    def stop(self):
        """No more tries: a page came, or the tab went elsewhere, or it closed."""
        self._cancel_timer()
        self.waiting_for_sight = False
        self.next_wait = None
        self.url = None
        self.eligible = False
        _ALL.discard(self)

    def _cancel_timer(self):
        if self._timer is not None:
            self._cancel(self._timer)
            self._timer = None

    def _fire_timer(self):
        # The timer is still set here: fire() needs it to see a try that waits.
        self.fire()
        return False

    def fire(self):
        """The time came, the tab was looked at, or the network changed."""
        if not self.pending:
            return
        self._cancel_timer()
        if self.url is None or not self._is_failed(self.url):
            self.stop()
            return
        if not self._in_sight():
            self.waiting_for_sight = True
            return
        self.waiting_for_sight = False
        self.done += 1
        self._load(self.url)

    def shown(self):
        """The tab came into sight. A try that waited for this goes now."""
        if self.waiting_for_sight:
            self.fire()


def network_changed():
    """The network changed or came back: each try that waits for its time goes now."""
    for retry in list(_ALL):
        if retry._timer is not None and retry._in_sight():
            retry.fire()


_monitor = None


def watch_network():
    """Start one Gio.NetworkMonitor watch for the process. Call it before the first try."""
    global _monitor
    if _monitor is not None:
        return
    from gi.repository import Gio
    _monitor = Gio.NetworkMonitor.get_default()
    # Upstream: DNSRetry.swift:222-234. The first answer is not a change.
    _monitor.connect("network-changed", lambda _m, available: available and network_changed())
