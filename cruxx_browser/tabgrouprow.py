"""The heading row of a tab group in the column.

Upstream: TabGroups.swift:150 (GroupHeading, context menu at :255). A click
folds or opens the group. The right-click menu has New Tab in Group, Rename
Group, Collapse or Expand Group, Colour, Ungroup Tabs and Close Group.
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import spaces  # noqa: E402
from .pinfolderrow import FolderRow  # noqa: E402


class GroupRow(FolderRow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A group has the chevron only (upstream TabGroups.swift:205).
        self.folder_glyph.hide()
        self.folder_glyph.set_no_show_all(True)

    def update(self, group, depth=0):
        self.arrow.set_kind("forward" if group["collapsed"] else "down")
        self.label.set_text(group["name"])
        context = self.label.get_style_context()
        for index in range(1, len(spaces.COLOURS)):
            context.remove_class("tint-%d" % index)
        if group["colour"]:
            context.add_class("tint-%d" % group["colour"])
        self.group = group

    def _on_press(self, _w, event):
        if event.button == 3:
            self._menu(event)
        elif event.button == 1:
            self.win.toggle_tab_group(self.folder_id)
        return True

    def _menu(self, event):
        win, gid = self.win, self.folder_id
        menu = Gtk.Menu()
        for label, run in (
                ("New Tab in Group", lambda: win.new_tab_in_group(gid)),
                (None, None),
                ("Rename Group", self.start_rename),
                ("Expand Group" if self.group["collapsed"] else "Collapse Group",
                 lambda: win.toggle_tab_group(gid)),
                ("Colour", None),
                (None, None),
                ("Ungroup Tabs", lambda: win.remove_tab_group(gid)),
                ("Close Group", lambda: win.close_tab_group(gid))):
            if label is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            item = Gtk.MenuItem(label=label)
            if label == "Colour":
                sub = Gtk.Menu()
                for index, colour in enumerate(spaces.COLOURS):
                    entry = Gtk.MenuItem(label=colour[0])
                    entry.connect("activate", lambda _i, n=index: win.set_tab_group_colour(gid, n))
                    sub.append(entry)
                item.set_submenu(sub)
            else:
                item.connect("activate", lambda _i, f=run: f())
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(self, None)
        menu.connect("selection-done", lambda m: GLib.idle_add(m.destroy))
        menu.popup_at_pointer(event)

    def _rename(self, text):
        self.win.rename_tab_group(self.folder_id, text)
