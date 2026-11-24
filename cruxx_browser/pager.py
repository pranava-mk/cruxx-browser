"""A pager: one live page and, during a swipe, the pages beside it.

The live page is the real column (or the real strip). The neighbour pages are
light copies that the strip builds when a swipe starts. All pages are as big
as the pager. The offset moves them together along one axis. The pager draws
only inside its own area, so the pages outside it do not show.

This is a small container of its own. It gives each page the full size of
the pager in one pass. It does not use size requests on the pages, so it
needs no second layout pass.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402


class Pager(Gtk.Container):
    """Hold LIVE. Show a page before and after it while the offset is not 0."""

    __gtype_name__ = "CruxxPager"

    def __init__(self, live, vertical=False):
        super().__init__()
        self.set_has_window(False)
        self.set_redraw_on_allocate(True)
        self.vertical = vertical
        self.live = live
        self.before = None
        self.after = None
        self.offset = 0.0
        self.set_vexpand(not vertical)
        live.set_parent(self)

    # the container protocol
    def do_get_preferred_width(self):
        return 0, 0

    def do_get_preferred_height(self):
        return 0, 0

    def do_size_allocate(self, alloc):
        self.set_allocation(alloc)
        page = float(alloc.height if self.vertical else alloc.width)
        for child, shift in ((self.live, 0.0), (self.before, -page), (self.after, page)):
            if child is None:
                continue
            along = int(round(self.offset + shift))
            rect = Gdk.Rectangle()
            rect.x = alloc.x + (0 if self.vertical else along)
            rect.y = alloc.y + (along if self.vertical else 0)
            rect.width, rect.height = alloc.width, alloc.height
            child.size_allocate(rect)

    def do_draw(self, cr):
        alloc = self.get_allocation()
        cr.rectangle(0, 0, alloc.width, alloc.height)
        cr.clip()
        for child in self._children():
            self.propagate_draw(child, cr)
        return False

    def do_forall(self, _include_internals, callback, *data):
        for child in self._children():
            callback(child, *data)

    def do_add(self, widget):
        widget.set_parent(self)

    def do_remove(self, widget):
        widget.unparent()

    def _children(self):
        return [c for c in (self.live, self.before, self.after) if c is not None]

    @property
    def page(self):
        """The size of one page along the axis."""
        alloc = self.get_allocation()
        return float(alloc.height if self.vertical else alloc.width)

    def set_offset(self, offset):
        """Move all pages. OFFSET is in px. Negative brings the page after."""
        if offset == self.offset:
            return
        self.offset = float(offset)
        self.queue_allocate()
        self.queue_draw()

    def set_neighbours(self, before, after):
        """Show BEFORE and AFTER (widgets or None) beside the live page."""
        self.clear_neighbours()
        for name, widget in (("before", before), ("after", after)):
            if widget is None:
                continue
            setattr(self, name, widget)
            widget.set_parent(self)
            widget.show()
        self.queue_allocate()
        self.queue_draw()

    def clear_neighbours(self):
        for name in ("before", "after"):
            widget = getattr(self, name)
            if widget is not None:
                setattr(self, name, None)
                widget.unparent()
                widget.destroy()

    def reset(self):
        """Put the live page back at 0. Drop the neighbours."""
        self.offset = 0.0
        self.clear_neighbours()
        self.queue_allocate()
        self.queue_draw()


