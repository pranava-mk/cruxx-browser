"""The heading row of a pin folder in the column.

Upstream: PinFolderViews.swift. A click folds or opens the folder. A
right-click gives Rename, New Folder Inside and Delete Folder.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from . import pinfolders  # noqa: E402
from .widgets import Glyph  # noqa: E402

INDENT = 12


class FolderRow(Gtk.EventBox):
    def __init__(self, win, folder_id, height):
        super().__init__()
        self.win = win
        self.folder_id = folder_id
        self.set_visible_window(True)
        self.set_size_request(-1, height)
        context = self.get_style_context()
        context.add_class("cruxx-row")
        context.add_class("cruxx-folder")
        box = Gtk.Box(spacing=8)
        box.set_margin_start(10)
        box.set_margin_end(7)
        # Upstream: PinFolderViews.swift (chevron.right 9 semibold, folder icon).
        self.arrow = Glyph("forward", 12, 9, "semibold")
        self.folder_glyph = Glyph("folder", 15, 12, "medium")
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.label.get_style_context().add_class("cruxx-title")
        box.pack_start(self.arrow, False, False, 0)
        box.pack_start(self.folder_glyph, False, False, 0)
        box.pack_start(self.label, True, True, 0)
        self.add(box)
        self.connect("button-press-event", self._on_press)
        self.holder = self
        self.show_all()

    def update(self, folder, depth):
        self.arrow.set_kind("forward" if folder["collapsed"] else "down")
        self.label.set_text(folder["name"])
        self.set_margin_start(depth * INDENT)

    def _on_press(self, _w, event):
        if event.button == 3:
            self._menu(event)
        elif event.button == 1:
            self.win.toggle_pin_folder(self.folder_id)
        return True

    def _menu(self, event):
        win = self.win
        menu = Gtk.Menu()
        for label, run, enabled in (
                ("Rename", self.start_rename, True),
                ("New Folder Inside", lambda: win.new_pin_folder(parent=self.folder_id),
                 pinfolders.can_make(self.folder_id, win.space.folders)),
                ("Delete Folder", lambda: win.delete_pin_folder(self.folder_id), True)):
            item = Gtk.MenuItem(label=label)
            item.set_sensitive(enabled)
            item.connect("activate", lambda _i, f=run: f())
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(self, None)
        menu.connect("selection-done", lambda m: GLib.idle_add(m.destroy))
        menu.popup_at_pointer(event)

    def _rename(self, text):
        self.win.rename_pin_folder(self.folder_id, text)

    def start_rename(self):
        """Ask for a new name in a small popover."""
        popover = Gtk.Popover.new(self)
        entry = Gtk.Entry()
        entry.set_max_length(pinfolders.NAME_MAX)
        entry.set_text(self.label.get_text())
        state = {"save": False}

        def activate(*_):
            state["save"] = True
            popover.popdown()

        def closed(*_):
            if state["save"]:
                self._rename(entry.get_text())
            GLib.idle_add(popover.destroy)

        entry.connect("activate", activate)
        popover.connect("closed", closed)
        popover.set_border_width(6)
        popover.add(entry)
        entry.show()
        popover.popup()
        entry.grab_focus()
