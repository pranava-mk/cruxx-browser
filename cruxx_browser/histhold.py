"""Pick a page from the history of a tab. PURE logic, then a popover.

Upstream holds a swipe back or forward until a list of the pages that way
comes, and the fingers walk the list. There is no touchpad swipe over pages
here, so the list comes from a right-click on the back or forward button.
The rules of the list are the upstream ones. Upstream: Tab.swift:3374-3385
(hold 0.45, step 22), 3658-3671 (openList) and 3676-3697 (climb).
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from .widgets import Mark, monogram  # noqa: E402

# How long armed before the list. Not used while there is no swipe to hold.
HOLD = 0.45
# How far the fingers go up or down for one step through the list.
STEP = 22
# At most this many pages in the list.
LIST_MAX = 8
# A list needs at least this many pages.
LIST_MIN = 2
# Size of the mark before each page. Upstream: Stage.swift:44.
MARK_SIZE = 14


def stops(back_pages, forward_pages, back):
    """Return (pages, picked) for the held list, or None if it is too short.

    BACK_PAGES run from the oldest to the one next to the current page.
    FORWARD_PAGES run from the one next to the current page outward. Each page
    is any value. Going back the list is the nearest LIST_MAX pages and the
    nearest one is picked, at the bottom. Going forward the nearest is on top.
    """
    pages = list(back_pages[-LIST_MAX:]) if back else list(forward_pages[:LIST_MAX])
    if len(pages) < LIST_MIN:
        return None
    return pages, (len(pages) - 1 if back else 0)


def climb(climbed, delta, picked, count, inverted=True):
    """Return (picked, climbed, moved) after a scroll of DELTA pixels up or down.

    Down brings the row above under the light, up the row below. INVERTED:
    natural scrolling, where the deltas run with the fingers.
    """
    sign = 1 if inverted else -1
    climbed += -sign * delta
    moved = False
    while climbed >= STEP and picked < count - 1:
        picked += 1
        climbed -= STEP
        moved = True
    while climbed <= -STEP and picked > 0:
        picked -= 1
        climbed += STEP
        moved = True
    # At either end the fingers going on further count for nothing.
    return picked, max(-STEP, min(STEP, climbed)), moved


class HistoryList(Gtk.Popover):
    """The pages that way, as rows. GO gets the index of the page that is chosen.

    PAGES is a list of (title, url, handle). Up and Down move the choice,
    Enter or a click goes, Escape puts the list away.
    """

    def __init__(self, anchor, pages, picked, go):
        super().__init__()
        self.set_relative_to(anchor)
        self.set_modal(True)
        self.go = go
        self.picked = picked
        self.get_style_context().add_class("cruxx-pop")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.box.set_border_width(8)
        self.rows = []
        for index, (title, url, _handle) in enumerate(pages):
            row = Gtk.Label(label=title or url, xalign=0, ellipsize=Pango.EllipsizeMode.END)
            row.set_max_width_chars(36)
            row.set_tooltip_text(url)
            holder = Gtk.EventBox()
            # Upstream: Stage.swift:44 (a mark of 14 before the title).
            line = Gtk.Box(spacing=8)
            mark = Mark(MARK_SIZE)
            mark.set_content(self._icon_for(url), monogram(url, title))
            line.pack_start(mark, False, False, 0)
            line.pack_start(row, True, True, 0)
            holder.add(line)
            holder.get_style_context().add_class("cruxx-offer")
            holder.connect("button-press-event", lambda _w, e, i=index: self._pick(i, e))
            self.box.pack_start(holder, False, False, 0)
            self.rows.append(holder)
        self.add(self.box)
        self.connect("key-press-event", self._on_key)
        self.box.show_all()
        self._paint()

    def _icon_for(self, url):
        """Return the favicon of an open tab of the same host, or None."""
        finder = getattr(self.get_relative_to().get_toplevel(), "icon_for", None)
        return finder(url) if finder else None

    def _paint(self):
        for index, row in enumerate(self.rows):
            context = row.get_style_context()
            (context.add_class if index == self.picked else context.remove_class)("picked")

    def _pick(self, index, event):
        if event.button == 1:
            self.picked = index
            self._finish()
        return True

    def _finish(self):
        self.popdown()
        self.go(self.picked)

    def _on_key(self, _w, event):
        name = Gdk.keyval_name(event.keyval)
        if name in ("Up", "KP_Up"):
            self.picked = max(0, self.picked - 1)
        elif name in ("Down", "KP_Down"):
            self.picked = min(len(self.rows) - 1, self.picked + 1)
        elif name in ("Return", "KP_Enter"):
            self._finish()
        else:
            return False
        self._paint()
        return True
