"""The bookmarks bar: saved pages in a row above the page, or in the column.

Upstream: BookmarksBar.swift. A click opens the page in the current tab.
A middle click or Ctrl+click opens it in a new tab.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from .widgets import Mark, letter_for

BAR_HEIGHT = 30
MARK_SIZE = 16
# A bar shows at most this many marks. More would cost time and show nothing new.
MAX_SHOWN = 200
LABEL_CHARS = 22


def shown_entries(bookmarks):
    """Return the bookmarks that the bar draws, in saved order."""
    return list(bookmarks[:MAX_SHOWN])


def bar_place(settings):
    """Return "off", "bar" (above the page) or "side" (in the column)."""
    if not settings.get("bookmarks_bar"):
        return "off"
    return "side" if settings.get("bookmarks_side") else "bar"


class BookmarkBar(Gtk.EventBox):
    """A row (or a list, if VERTICAL) of bookmark buttons."""

    def __init__(self, win, vertical=False):
        super().__init__()
        self.win = win
        self.vertical = vertical
        self.get_style_context().add_class("cruxx-bmbar")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical
                           else Gtk.Orientation.HORIZONTAL, spacing=2)
        self.box.set_border_width(3)
        if vertical:
            self.scroll = Gtk.ScrolledWindow()
            self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.scroll.set_max_content_height(160)
            self.scroll.set_propagate_natural_height(True)
        else:
            self.scroll = Gtk.ScrolledWindow()
            self.scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
            self.scroll.set_size_request(-1, BAR_HEIGHT)
        self.scroll.add(self.box)
        self.add(self.scroll)
        self.set_no_show_all(True)
        self.hide()

    def refresh(self):
        """Draw the bookmarks again and show or hide the bar."""
        win = self.win
        settings = win.store.settings
        place = bar_place(settings)
        want = "side" if self.vertical else "bar"
        entries = shown_entries(win.store.bookmarks)
        for child in self.box.get_children():
            child.destroy()
        if place != want or not entries:
            self.hide()
            return
        icons_only = settings.get("bookmarks_icons_only")
        for entry in entries:
            self.box.pack_start(self._button(entry, icons_only), False, False, 0)
        self.box.show_all()
        self.scroll.show()
        self.show()

    def _button(self, entry, icons_only):
        url, title = entry["url"], entry["title"]
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("cruxx-bookmark")
        inner = Gtk.Box(spacing=6)
        mark = Mark(MARK_SIZE)
        mark.set_content(self.win.icon_for(url), letter_for(url, title))
        inner.pack_start(mark, False, False, 0)
        name = title or url
        if not icons_only:
            label = Gtk.Label(label=name, ellipsize=Pango.EllipsizeMode.END,
                              max_width_chars=LABEL_CHARS, xalign=0)
            inner.pack_start(label, True, True, 0)
        button.add(inner)
        button.set_tooltip_text(name if icons_only else url)
        button.url = url
        button.connect("button-press-event", self._press)
        return button

    def _press(self, button, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if event.button == 1 and not ctrl:
            self.win.open_in_current(button.url, clean=False)
        elif event.button == 2 or (event.button == 1 and ctrl):
            self.win.open_tab(button.url)
        elif event.button == 3:
            self._menu(button, event)
        else:
            return False
        return True

    def _menu(self, button, event):
        menu = Gtk.Menu()
        for label, action in (("Open in a new tab", lambda *_: self.win.open_tab(button.url)),
                              ("Remove bookmark", lambda *_: self._remove(button.url))):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", action)
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(event)

    def _remove(self, url):
        try:
            self.win.store.remove_bookmark(url)
        except OSError:
            self.win.toast("Could not save the bookmarks")
        self.win.refresh_bookmarks()
