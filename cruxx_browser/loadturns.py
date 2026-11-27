"""Pages out of sight load a few at a time. PURE: no Gtk, no WebKit.

A page out of sight starts to load only while fewer than LIMIT others out of sight
are loading. The others wait in the order of the request. A page in sight never
waits. A page that comes into sight starts at once. A turn ends when the page stops
loading, 2 s after it began if the load never started, or 20 s after it began.

Upstream: LoadTurns.swift:1-140 (commit 0c0bcb0). Upstream is MIT,
Copyright (c) 2026 Office Commun.
"""

import os

# Upstream: LoadTurns.swift:41-44. Half of the processors, from 2 to 8.
MIN_TURNS = 2
MAX_TURNS = 8
# Upstream: LoadTurns.swift:100. (seconds, only if the load never started)
ENDS = ((2.0, True), (20.0, False))


def default_limit(cores=None):
    """Return how many background pages may load at once."""
    cores = cores if cores else (os.cpu_count() or 4)
    return min(MAX_TURNS, max(MIN_TURNS, cores // 2))


class LoadTurns:
    """The queue. LATER(seconds, call) returns a handle. CANCEL(handle) stops it."""

    def __init__(self, limit, later, cancel):
        self.limit = limit
        self._later = later
        self._cancel = cancel
        # key -> {"started": bool, "ends": [handle]}
        self._turns = {}
        # (key, load, alive) in order
        self._waiting = []

    @property
    def loading_count(self):
        return len(self._turns)

    @property
    def waiting_count(self):
        return len(self._waiting)

    def start(self, key, load, in_sight, alive=lambda: True):
        """Run LOAD for KEY now, or when a turn is free.

        LOAD returns True if it asked for a page. IN_SIGHT is True if KEY shows now.
        A request again for KEY replaces the one that waits.
        """
        self._waiting = [w for w in self._waiting if w[0] is not key]
        self._finish(key, more=False)
        if in_sight:
            load()
        elif len(self._turns) < self.limit:
            self._run(key, load)
        else:
            self._waiting.append((key, load, alive))
        self._next()

    def shown(self, key):
        """KEY came into sight: load it at once and give its turn to another."""
        self._finish(key)
        for index, item in enumerate(self._waiting):
            if item[0] is key:
                del self._waiting[index]
                item[1]()
                return

    def started(self, key):
        """The page of KEY began to load."""
        turn = self._turns.get(key)
        if turn is not None:
            turn["started"] = True

    def finish(self, key):
        """The page of KEY stopped loading, or KEY is gone."""
        self._finish(key)

    def drop(self, key):
        """KEY has a new load that does not use a turn. Forget its turn and its wait."""
        self._waiting = [w for w in self._waiting if w[0] is not key]
        self._finish(key)

    def _run(self, key, load):
        turn = {"started": False, "ends": []}
        self._turns[key] = turn
        for after, unless in ENDS:
            def end(unless=unless):
                if self._turns.get(key) is not turn or (unless and turn["started"]):
                    return False
                self._finish(key)
                return False
            turn["ends"].append(self._later(after, end))
        if not load():
            self._finish(key)

    def _finish(self, key, more=True):
        turn = self._turns.pop(key, None)
        if turn is None:
            return
        for handle in turn["ends"]:
            self._cancel(handle)
        if more:
            self._next()

    def _next(self):
        # Gone keys give their turn back.
        self._waiting = [w for w in self._waiting if w[2]()]
        while len(self._turns) < self.limit and self._waiting:
            key, load, _alive = self._waiting.pop(0)
            self._run(key, load)
