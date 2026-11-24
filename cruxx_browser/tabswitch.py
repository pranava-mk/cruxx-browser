"""The Ctrl+Tab switcher: tabs in the order you used them.

Upstream: TabSwitcher.swift. Hold Ctrl and press Tab to walk the ring. Let go
of Ctrl to go to the tab that is marked. A quick press goes back to the tab
you were on before.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .widgets import Mark, letter_for

MAX_TABS = 10
SHOW_AFTER_MS = 150


def ring_order(tabs, current, previous, behind_first, leaves_out_pins):
    """Return the tabs of the ring. The current tab is first.

    TABS are objects with last_active and pinned. PREVIOUS is the tab that the
    user left last. Without BEHIND_FIRST that tab keeps the second place, so
    a quick press goes back to it. Else the most recent tab is second, and a
    link that opened behind the page is the most recent.
    """
    pool = [t for t in tabs if t is current or not (leaves_out_pins and t.pinned)]
    rest = sorted((t for t in pool if t is not current),
                  key=lambda t: -t.last_active)
    if not behind_first and previous in rest:
        rest.remove(previous)
        rest.insert(0, previous)
    ring = ([current] if current in pool else []) + rest
    return ring[:MAX_TABS]


class SwitchCard(Gtk.Box):
    """The list of the ring. The marked row has the class "live"."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.get_style_context().add_class("cruxx-card")
        self.get_style_context().add_class("cruxx-switchcard")
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.set_size_request(360, -1)
        self.set_no_show_all(True)
        self.rows = []

    def fill(self, ring):
        for row in self.rows:
            row.destroy()
        self.rows = []
        for tab in ring:
            row = Gtk.Box(spacing=8)
            row.get_style_context().add_class("cruxx-row")
            mark = Mark(18)
            mark.set_content(tab.favicon, letter_for(tab.url, tab.title))
            label = Gtk.Label(label=tab.title or tab.url or "New tab", xalign=0,
                              ellipsize=Pango.EllipsizeMode.END)
            row.pack_start(mark, False, False, 0)
            row.pack_start(label, True, True, 0)
            self.pack_start(row, False, False, 0)
            self.rows.append(row)
        self.show_all()

    def mark(self, index):
        for number, row in enumerate(self.rows):
            ctx = row.get_style_context()
            if number == index:
                ctx.add_class("live")
            else:
                ctx.remove_class("live")


class TabSwitcher:
    def __init__(self, win):
        self.win = win
        self.card = SwitchCard()
        self.ring = []
        self.index = 0
        self._timer = 0

    def is_active(self):
        return bool(self.ring)

    def step(self, backwards):
        """Move the mark one tab on. The first call makes the ring."""
        win = self.win
        if not self.ring:
            settings = win.store.settings
            ring = ring_order(win.shown_tabs(), win.active, win.space.previous,
                              settings["tabs_switcher_behind_first"],
                              settings["tabs_switcher_leaves_out_pins"])
            if len(ring) < 2 or ring[0] is not win.active:
                return
            self.ring = ring
            self.index = 0
            self._timer = GLib.timeout_add(SHOW_AFTER_MS, self._reveal)
        self.index = (self.index + (-1 if backwards else 1)) % len(self.ring)
        if self.card.get_visible():
            self.card.mark(self.index)

    def _reveal(self):
        self._timer = 0
        if self.ring:
            self.card.fill(self.ring)
            self.card.mark(self.index)
            self.card.show()
        return False

    def finish(self, go=True):
        """End the walk. Go to the marked tab if GO is true."""
        if not self.ring:
            return
        target = self.ring[self.index]
        self.ring = []
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self.card.hide()
        if go and target in self.win.shown_tabs():
            self.win.select_tab(target)
