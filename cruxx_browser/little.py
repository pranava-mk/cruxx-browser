"""The little window: one WebView in a small window of its own.

A link from another app can open here (setting "Open links from other apps in a
small window"), and so can a page that asks for a pop-up of a given size.
"Keep as tab" moves the WebView into the main window with no reload.
Close drops the page.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import linkroutes  # noqa: E402


class Pending:
    """The holder of the WebView of a pop-up until the page says how big it wants to be."""

    @staticmethod
    def attach(_tab):
        return

    @staticmethod
    def release(_tab):
        return

    @staticmethod
    def changed(_tab):
        return


class LittleWindow(Gtk.Window):
    """A small window: a thin bar (host, Keep as tab, Close) over one page."""

    def __init__(self, win, tab, size=None):
        super().__init__(title="cruxx browser")
        self.win = win
        self.tab = tab
        # Upstream: Little.swift:214 (900 by 640) and Little.swift:46 (no smaller
        # than 420 by 320). A pop-up that a page sized keeps the size it asked for.
        width, height = size or (linkroutes.LITTLE_WIDTH, linkroutes.LITTLE_HEIGHT)
        self.set_default_size(width, height)
        if size is None:
            hints = Gdk.Geometry()
            hints.min_width = linkroutes.LITTLE_MIN_WIDTH
            hints.min_height = linkroutes.LITTLE_MIN_HEIGHT
            self.set_geometry_hints(None, hints, Gdk.WindowHints.MIN_SIZE)
        self.host = Gtk.Label(xalign=0, hexpand=True)
        self.host.set_ellipsize(3)
        # Site name: 12.5 medium muted. Header height 34 (Little.swift:548,563).
        self.host.get_style_context().add_class("cruxx-little-host")
        self.keep = Gtk.Button(label="Keep as tab")
        self.keep.connect("clicked", lambda *_: win.keep_little(self))
        close = Gtk.Button()
        close.set_image(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        close.set_tooltip_text("Close")
        close.connect("clicked", lambda *_: win.close_little(self))
        bar = Gtk.Box(spacing=6)
        bar.set_border_width(4)
        bar.set_size_request(-1, 34)
        bar.pack_start(self.host, True, True, 4)
        bar.pack_start(self.keep, False, False, 0)
        bar.pack_start(close, False, False, 0)
        self.body = Gtk.Box()
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.pack_start(bar, False, False, 0)
        outer.pack_start(self.body, True, True, 0)
        self.add(outer)
        self.connect("delete-event", lambda *_: win.close_little(self) or True)
        self.connect("key-press-event", self._on_key)
        tab.holder = self
        if tab.view is None:
            tab.ensure_view()
        else:
            self.attach(tab)
        self.changed(tab)

    def _on_key(self, _widget, event):
        name = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or ""
        ctrl = event.state & Gtk.accelerator_get_default_mod_mask() == Gdk.ModifierType.CONTROL_MASK
        if name == "Escape" or (ctrl and name == "w"):
            self.win.close_little(self)
            return True
        return False

    # holder interface (see Tab.ensure_view)
    def attach(self, tab):
        tab.view.show()
        # The page closes itself (window.close): drop the window then.
        tab.holder_close = tab.view.connect("close", lambda *_: self.win.close_little(self))
        self.body.pack_start(tab.view, True, True, 0)

    def release(self, tab):
        view = tab.view
        if view is not None:
            handler = getattr(tab, "holder_close", 0)
            if handler:
                view.disconnect(handler)
                tab.holder_close = 0
            if view.get_parent() is self.body:
                self.body.remove(view)

    def changed(self, tab):
        self.host.set_text(tab.host or tab.title or "")
