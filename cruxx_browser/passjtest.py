"""Hidden test driver for settings pass J (--test-action settings-pass-j).

It drives Window methods and checks the state. It sends no input events and no
network request (pages come from 127.0.0.1). It exits 0 if all is right and 4
if a check fails.
"""

import logging
import os

from gi.repository import Gdk, Gtk

from . import spacegrad
from .passhtest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("settings-pass-j",)


class Driver(BaseDriver):
    fail_code = 4

    def run_settings_pass_j(self):
        win = self.win
        win.set_option("reduce_motion", True)
        first = win.active
        yield self.loaded(first, self.page("start"))
        yield self.settled
        # 1. Keys in the tab switcher: Ctrl+M mutes, Ctrl+W closes the marked card.
        second = win.open_tab(self.page("a"), background=True)
        third = win.open_tab(self.page("b"), background=True)
        yield self.settled
        win.select_tab(first)
        switcher = win.tab_switcher
        switcher.step(False)
        check(switcher.is_active() and len(switcher.ring) == 3, "no ring of three")
        marked = switcher.ring[switcher.index]
        check(switcher.act("m") and marked.muted, "Ctrl+M did not mute")
        check(switcher.card.get_visible(), "card hidden after a key")
        switcher.move(1)
        marked = switcher.ring[switcher.index]
        check(switcher.act("w"), "Ctrl+W refused")
        check(marked not in win.shown_tabs(), "Ctrl+W did not close the card")
        check(switcher.is_active() or len(switcher.ring) < 2, "ring state wrong")
        switcher.finish(go=False)
        check(not switcher.act("w"), "key acts with no switcher")
        # 2. Space gradient: set, draw, clear.
        space = win.space
        space.gradient = spacegrad.make(spacegrad.PRESETS[3][1], 90, True)
        space.strength = "rich"
        win.refresh()
        yield self.settled
        context = win.get_style_context()
        check(context.has_class("space-look"), "no space-look class")
        check(win.strip._wash_provider is not None and "linear-gradient(90deg" in win.strip._wash_css,
              "gradient css missing")
        check("url(" in win.strip._wash_css, "grain missing")
        space.gradient = None
        space.strength = "subtle"
        win.refresh()
        yield self.settled
        check(not context.has_class("space-look") and win.strip._wash_provider is None,
              "gradient stayed")
        yield self.settled
        # 3. Pin folders: make, nest, fold, move, delete.
        win.set_option("pins_list", True)
        win.set_option("pins_folders", True)
        pin = win.open_tab(self.page("c"), pinned=True, background=True)
        other = win.open_tab(self.page("a"), pinned=True, background=True)
        win.select_tab(first)
        win.set_pin_listed(pin, True)
        win.set_pin_listed(other, True)
        yield self.settled
        check(win.takes_folder(pin), "pin row cannot take a folder")
        check(not win.takes_folder(first), "loose tab takes a folder")
        made = win.new_pin_folder(holding=pin)
        check(made and pin.folder == made, "no folder made")
        yield self.settled
        strip = win.strip
        check(len(strip.folder_rows) == 1, "no folder heading")
        kids = strip.listed_box.get_children()
        check(kids[0] is strip.folder_rows[made], "heading not first")
        check(strip.items[pin].holder in kids, "pin hidden in open folder")
        inner = win.new_pin_folder(parent=made)
        deep = win.new_pin_folder(parent=inner)
        check(inner and deep and not win.new_pin_folder(parent=deep), "depth limit not held")
        win.toggle_pin_folder(made)
        yield self.settled
        check(strip.items[pin].holder not in strip.listed_box.get_children(),
              "pin shows in a folded folder")
        check(strip.items[other].holder in strip.listed_box.get_children(), "loose pin hidden")
        win.toggle_pin_folder(made)
        check(win.rename_pin_folder(made, "  Work  stuff "), "rename refused")
        check(win.space.folders[0]["name"] == "Work stuff", "name not cleaned")
        check(win.move_pin_to_folder(other, inner) and other.folder == inner, "move refused")
        win.delete_pin_folder(inner)
        check(other.folder == made, "pin did not go up a level")
        check(all(f["parent"] in ("", made) for f in win.space.folders), "child folder not up")
        win.set_option("pins_folders", False)
        yield self.settled
        check(not strip.folder_rows, "headings with setting off")
        win.set_option("pins_folders", True)
        win.unpin_tab(pin)
        check(pin.folder == "", "unpin kept the folder")
        yield self.settled
        # 4. Tab groups: make, fold, colour, ungroup, close.
        one = win.open_tab(self.page("a"), background=True)
        two = win.open_tab(self.page("b"), background=True)
        yield self.settled
        gid = win.new_tab_group(one)
        check(gid and one.group == gid, "no group made")
        check(win.add_to_tab_group(two, gid), "add to group refused")
        check(not win.add_to_tab_group(other, gid), "pin joined a group")
        yield self.settled
        check(gid in strip.group_rows, "no group heading")
        kids = strip.rows_box.get_children()
        check(kids.index(strip.group_rows[gid]) < kids.index(strip.items[one].holder),
              "heading not before members")
        win.select_tab(first)
        win.toggle_tab_group(gid)
        yield self.settled
        check(strip.items[one].holder not in strip.rows_box.get_children(), "member in folded group")
        win.toggle_tab_group(gid)
        check(win.rename_tab_group(gid, " Reading  list ") and win.space.groups[0]["name"] == "Reading list",
              "group rename failed")
        check(win.set_tab_group_colour(gid, 2) and win.space.groups[0]["colour"] == 2, "colour failed")
        win.remove_tab_group(gid)
        check(one.group == "" and not win.space.groups, "ungroup failed")
        gid = win.new_tab_group(one)
        win.add_to_tab_group(two, gid)
        win.close_tab_group(gid)
        yield self.settled
        check(one not in win.tabs and two not in win.tabs and not win.space.groups, "close group failed")
        # 5. Website in the side panel (a local page, no network).
        panel = win.site_panel
        local = self.page("a")
        check(not panel.show_site("file:///etc/passwd"), "bad site accepted")
        check(panel.show_site(local) and panel.is_open() and panel.view is not None,
              "panel did not open")
        check(win.store.settings["panel_site"] == local, "site not kept")
        yield lambda: panel.current_url().startswith(local[:20]) and not panel.view.is_loading()
        check(panel.view.get_context() is win.space_context(win.space), "wrong context")
        panel.close()
        check(not panel.is_open() and panel.view is None, "panel did not close")
        check(panel.toggle() and panel.is_open(), "toggle did not open the last site")
        win.set_option("panel_sites", False)
        check(not panel.is_open() and not panel.toggle(), "panel works with the setting off")
        win.set_option("panel_sites", True)
        yield self.settled
