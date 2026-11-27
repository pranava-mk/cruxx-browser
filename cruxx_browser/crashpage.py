"""A page process that ended: the reason, the crash counter and the notice.

PURE: this module does not import Gtk or WebKit.
Upstream: Dialogs.swift:384-420 (pageProcessEnded), Tab.swift:2010 (recoverFromCrash),
Tab.swift:4147-4200 (CrashCount, PageEnd). Upstream is MIT, Copyright (c) 2026 Office Commun.
"""

# Upstream: Tab.swift:4152. A page may be loaded again this many times in the window.
WINDOW_S = 60.0
MAX_RELOADS = 2

# WebKit nick of the reason -> kind of end. TERMINATED_BY_API is our own call
# (sleep, closing a view). It must never show a notice, so it has no kind.
_KINDS = {
    "crashed": "crash",
    "exceeded-memory-limit": "memory",
}


def end_kind(nick):
    """Return "crash" or "memory" for a WebKit reason nick, or None to ignore it.

    An unknown nick counts as a crash: a new WebKit may add reasons. Only the
    nick "terminated-by-api" is ignored.
    """
    nick = str(nick or "")
    if nick == "terminated-by-api":
        return None
    return _KINDS.get(nick, "crash")


def message(kind):
    """Return the text for a page that kept dying. Upstream: Tab.swift:4181."""
    if kind == "memory":
        return "This page kept running out of memory."
    return "This page kept crashing."


class CrashCount:
    """How often one page died lately. Upstream: Tab.swift:4147-4157 (CrashCount)."""

    def __init__(self):
        self.times = []

    def another(self, now):
        """Count one more death at time NOW (seconds). True if a reload is still worth it."""
        self.times = [t for t in self.times if now - t < WINDOW_S] + [now]
        return len(self.times) <= MAX_RELOADS

    @property
    def gave_up(self):
        return len(self.times) > MAX_RELOADS
