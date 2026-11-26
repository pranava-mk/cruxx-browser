"""Settings window: pages on the left, a find field above them.

The pages, groups and rows come from settingsindex.py. The find field filters
the same list. Each control saves through Window.set_option or the Store, and
applies at once. A row with a parent shows only while its parent counts.
"""

import logging
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import (__version__, defaults, floatvideo, importer, keymap, linkroutes, omnibox, popups, privacy,  # noqa: E402
               settingsindex as index, shortcuts, sidefold, sitesearch, sleep, store, wall, webmail)
from .forms import button, choice, confirm, label, switch  # noqa: E402

log = logging.getLogger(__name__)

# Page titles in the order of the navigation list. Other modules use this.
SECTIONS = index.PAGE_TITLES
FIND_PAGE = "Find results"
PEEK_TEXT = {"alt": "Alt+click", "shift": "Shift+click", "alt+shift": "Alt+Shift+click",
             "alt+ctrl": "Alt+Ctrl+click", "off": "Off"}
ISSUES_URL = "https://github.com/pranava-mk/cruxx-browser/issues"
RELEASES_URL = "https://github.com/pranava-mk/cruxx-browser/releases"
LAUNCHER_COMMAND = "cruxx-browser --launcher"
WALL_TEXT = (("off", "Off"), ("omarchy", "Omarchy wallpaper"), ("color", "Colour"),
             ("gradient", "Gradient"), ("picture", "Picture"))
SLEEP_TEXT = {0: "Never", 15: "15 minutes", 30: "30 minutes", 60: "1 hour",
              120: "2 hours"}
# Upstream: Prefs.swift:62-70 (TabLife titles).
CLOSE_TEXT = {0: "Never", 12: "After 12 hours", 24: "After a day", 168: "After a week",
              720: "After a month"}
LIT_MS = 1400
LOOK_TEXT = (("system", "Omarchy theme"), ("light", "Light"), ("dark", "Dark"))
GLYPH_TEXT = (("icon", "Icon of the site"), ("letters", "A letter"))
SLIDER_DELAY_MS = 200


def _icon(names):
    """Return a small image for the first of NAMES that the icon theme has."""
    theme = Gtk.IconTheme.get_default()
    for name in names:
        if theme.has_icon(name):
            image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
            image.set_pixel_size(14)
            return image
    return None


def _page_names(ident):
    for page_id, _title, icons, _block in index.PAGES:
        if page_id == ident:
            return icons
    return ()


class SettingsWindow(Gtk.Window):
    def __init__(self, win):
        super().__init__(title="Settings")
        self.win = win
        self.set_transient_for(win)
        self.set_default_size(860, 600)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.get_style_context().add_class("cruxx-settings")
        self.page = "general"
        self.query = ""
        self.pages = {}
        self.scrolls = {}
        self.rows = {}
        self.cards = []
        self._lit_source = 0
        self.note = label("", "cruxx-note")
        self._wall_rows = {}
        self._build_rail()
        self.stack = Gtk.Stack()
        self.heading = Gtk.Box(spacing=10)
        self.heading_icon = Gtk.Box()
        self.heading_text = label("", "cruxx-pagehead")
        self.heading.pack_start(self.heading_icon, False, False, 0)
        self.heading.pack_start(self.heading_text, False, False, 0)
        self.heading.set_margin_start(24)
        self.heading.set_margin_top(18)
        self.heading.set_margin_bottom(14)
        for page_id, title, _icons, _block in index.PAGES:
            holder = Gtk.ScrolledWindow()
            holder.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            self.scrolls[page_id] = holder
            self.stack.add_named(holder, title)
            self._fill(page_id)
        self.found_holder = Gtk.ScrolledWindow()
        self.found_holder.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stack.add_named(self.found_holder, FIND_PAGE)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.pack_start(self.heading, False, False, 0)
        right.pack_start(self.stack, True, True, 0)
        root = Gtk.Box()
        root.pack_start(self.rail, False, False, 0)
        split = Gtk.Box()
        split.get_style_context().add_class("cruxx-divider")
        split.set_size_request(1, -1)
        root.pack_start(split, False, False, 0)
        root.pack_start(right, True, True, 1)
        self.add(root)
        self._capture = None
        self.connect("key-press-event", self._on_key)
        root.show_all()
        # show_all shows the rows that do not count. Hide them again.
        self._changed()
        self._set_heading()

    # ---- the rail ----
    def _build_rail(self):
        self.rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.rail.get_style_context().add_class("cruxx-rail")
        self.rail.set_size_request(196, -1)
        title = label("Settings", "cruxx-railtitle")
        title.set_margin_start(18)
        title.set_margin_top(16)
        title.set_margin_bottom(10)
        self.rail.pack_start(title, False, False, 0)
        self.find_entry = Gtk.SearchEntry()
        self.find_entry.set_placeholder_text("Find a setting")
        self.find_entry.get_style_context().add_class("cruxx-findfield")
        self.find_entry.set_margin_start(8)
        self.find_entry.set_margin_end(8)
        self.find_entry.set_margin_bottom(10)
        self.find_entry.connect("search-changed", self._on_find)
        self.find_entry.connect("stop-search", lambda *_: self._clear_find())
        self.rail.pack_start(self.find_entry, False, False, 0)
        self.nav = Gtk.ListBox()
        self.nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav.get_style_context().add_class("cruxx-nav")
        self.nav_rows = {}
        self.badges = {}
        block = 0
        for page_id, title_text, icons, page_block in index.PAGES:
            if page_block != block:
                block = page_block
                gap = Gtk.ListBoxRow()
                gap.set_selectable(False)
                gap.set_activatable(False)
                gap.get_style_context().add_class("cruxx-navgap")
                line = Gtk.Box()
                line.get_style_context().add_class("cruxx-divider")
                line.set_size_request(-1, 1)
                line.set_margin_top(7)
                line.set_margin_bottom(7)
                gap.add(line)
                self.nav.add(gap)
            item = Gtk.ListBoxRow()
            item.page_id = page_id
            box = Gtk.Box(spacing=9)
            image = _icon(icons)
            if image is not None:
                box.pack_start(image, False, False, 0)
            box.pack_start(label(title_text), True, True, 0)
            badge = label("", "cruxx-badge")
            badge.set_no_show_all(True)
            box.pack_end(badge, False, False, 0)
            item.add(box)
            self.badges[page_id] = badge
            self.nav_rows[page_id] = item
            self.nav.add(item)
        self.nav.connect("row-selected", self._on_nav)
        self.rail.pack_start(self.nav, True, True, 0)

    def _on_nav(self, _list, item):
        page_id = getattr(item, "page_id", None) if item is not None else None
        if page_id is None:
            return
        if self.query:
            self.find_entry.set_text("")
            self.query = ""
        self.page = page_id
        self.stack.set_visible_child_name(index.page_title(page_id))
        self._set_heading()

    def show_section(self, name=None):
        page_id = index.page_named(name) or self.page or "general"
        self._clear_find()
        self.nav.select_row(self.nav_rows[page_id])
        self.page = page_id
        self.stack.set_visible_child_name(index.page_title(page_id))
        self._set_heading()
        self.present()

    def _set_heading(self):
        for child in self.heading_icon.get_children():
            child.destroy()
        if self.query:
            self.heading_text.set_text("Settings matching “%s”" % self.query)
            return
        image = _icon(_page_names(self.page))
        if image is not None:
            self.heading_icon.add(image)
            image.show()
        self.heading_text.set_text(index.page_title(self.page))

    # ---- keys ----
    def _on_key(self, _w, event):
        if self._capture is not None:
            return self._capture(event)
        ctrl = event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SUPER_MASK
                              | Gdk.ModifierType.MOD4_MASK)
        if event.keyval == Gdk.KEY_Escape:
            if self.query:
                self._clear_find()
                return True
            self.destroy()
            return True
        if ctrl and event.keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.find_entry.grab_focus()
            self.find_entry.select_region(0, -1)
            return True
        # Ctrl+1 to Ctrl+9 go to a page.
        if ctrl and 49 <= event.keyval <= 57 and event.keyval - 49 < len(index.PAGES):
            self.show_section(index.PAGE_IDS[event.keyval - 49])
            return True
        return False

    # ---- finding ----
    def _clear_find(self):
        if self.find_entry.get_text():
            self.find_entry.set_text("")
        if self.query:
            self.query = ""
            self._leave_find()

    def _leave_find(self):
        for page_id, badge in self.badges.items():
            badge.hide()
            self.nav_rows[page_id].get_style_context().remove_class("empty")
        self.nav.select_row(self.nav_rows[self.page])
        self.stack.set_visible_child_name(index.page_title(self.page))
        self._set_heading()

    def _on_find(self, entry):
        text = " ".join(entry.get_text().split())
        if text == self.query:
            return
        self.query = text
        if not text:
            self._leave_find()
            return
        found = index.find(text)
        counts = index.result_counts(found)
        for page_id, badge in self.badges.items():
            count = counts.get(page_id, 0)
            badge.set_text(str(count))
            badge.set_visible(count > 0)
            context = self.nav_rows[page_id].get_style_context()
            (context.remove_class if count else context.add_class)("empty")
        self.nav.unselect_all()
        self._show_found(found)
        self.stack.set_visible_child_name(FIND_PAGE)
        self._set_heading()

    def _show_found(self, found):
        for child in self.found_holder.get_children():
            child.destroy()
        self._drop_rows("found")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        body.set_border_width(24)
        body.set_margin_top(0)
        if not found:
            card = self._card()
            card.pack_start(label("No setting called that. Try other words, like dark, tabs "
                                  "or video.", "cruxx-empty", wrap=True), False, False, 0)
            body.pack_start(card, False, False, 0)
        settings = [i for i in found if i.kind != index.NOTE]
        notes = [i for i in found if i.kind == index.NOTE]
        for grp in index.GROUPS:
            rows = [i for i in settings if i.group == grp.id]
            if not rows:
                continue
            body.pack_start(self._group_link(grp, rows[0]), False, False, 0)
            body.pack_start(self._card_of(rows, "found"), False, False, 0)
        if notes:
            head = Gtk.Box(spacing=6)
            image = _icon(("emblem-ok-symbolic",))
            if image is not None:
                head.pack_start(image, False, False, 0)
            head.pack_start(label("Always on, nothing to set", "cruxx-group"), False, False, 0)
            body.pack_start(head, False, False, 0)
            body.pack_start(self._card_of(notes, "found"), False, False, 0)
        self.found_holder.add(body)
        self.found_holder.show_all()
        self._refresh("found")

    def _group_link(self, grp, first):
        page = index.page_title(grp.page)
        link = Gtk.Button()
        link.set_relief(Gtk.ReliefStyle.NONE)
        link.get_style_context().add_class("cruxx-grouplink")
        box = Gtk.Box(spacing=6)
        image = _icon(grp.icons)
        if image is not None:
            box.pack_start(image, False, False, 0)
        box.pack_start(label("%s  ›  %s" % (page, grp.title), "cruxx-group"),
                       False, False, 0)
        link.add(box)
        link.set_halign(Gtk.Align.START)
        link.set_tooltip_text("Open %s at %s" % (page, grp.title))
        link.connect("clicked", lambda *_: self.go_to(grp.page, first.id))
        return link

    def go_to(self, page_id, item_id=None):
        """Open page PAGE_ID. Light the row ITEM_ID for a moment."""
        self.query = ""
        self.find_entry.set_text("")
        self.show_section(page_id)
        if item_id is None:
            return
        entry = self.rows.get(("page", item_id))
        if entry is None:
            return
        widget = entry[0]
        widget.get_style_context().add_class("lit")
        GLib.idle_add(self._scroll_to, page_id, widget)
        if self._lit_source:
            GLib.source_remove(self._lit_source)
        self._lit_source = GLib.timeout_add(LIT_MS, self._unlight, widget)

    def _scroll_to(self, page_id, widget):
        holder = self.scrolls[page_id]
        child = holder.get_child()
        if child is None or not widget.get_mapped():
            return False
        child = child.get_child() if isinstance(child, Gtk.Viewport) else child
        point = widget.translate_coordinates(child, 0, 0)
        if point is not None:
            adjustment = holder.get_vadjustment()
            adjustment.set_value(max(0, point[1] - 40))
        return False

    def _unlight(self, widget):
        self._lit_source = 0
        widget.get_style_context().remove_class("lit")
        return False

    # ---- pages ----
    def _fill(self, page_id):
        holder = self.scrolls[page_id]
        adjustment = holder.get_vadjustment()
        keep = adjustment.get_value() if holder.get_child() is not None else 0
        for child in holder.get_children():
            child.destroy()
        self._drop_rows("page", page_id)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        body.set_border_width(24)
        body.set_margin_top(0)
        shown = index.visible_groups(page_id)
        if not shown:
            card = self._card()
            card.pack_start(label("Nothing to set here yet.", "cruxx-empty"), False, False, 0)
            body.pack_start(card, False, False, 0)
        for grp in shown:
            block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            head = Gtk.Box(spacing=6)
            image = _icon(grp.icons)
            if image is not None:
                head.pack_start(image, False, False, 0)
            head.pack_start(label(grp.title, "cruxx-group"), False, False, 0)
            head.set_margin_start(2)
            block.pack_start(head, False, False, 0)
            block.pack_start(self._card_of(index.items_in(grp.id), "page", page_id), False,
                             False, 0)
            body.pack_start(block, False, False, 0)
        if page_id == "privacy":
            self.note = label(self.note.get_text(), "cruxx-note")
            body.pack_start(self.note, False, False, 0)
        if page_id == "passwords" and self.win.passwords.notice():
            body.pack_start(label(self.win.passwords.notice(), "cruxx-note", wrap=True),
                            False, False, 0)
        holder.add(body)
        holder.show_all()
        self._refresh("page")
        if keep:
            GLib.idle_add(adjustment.set_value, keep)

    def _drop_rows(self, scope, page_id=None):
        self.rows = {key: value for key, value in self.rows.items()
                     if not (key[0] == scope and (page_id is None or value[2] == page_id))}
        self.cards = [c for c in self.cards
                      if not (c[1] == scope and (page_id is None or c[2] == page_id))]

    def _card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("cruxx-card")
        return card

    def _card_of(self, items, scope, page_id=None):
        card = self._card()
        rows = []
        for it in items:
            widget = self._row(it)
            card.pack_start(widget, False, False, 0)
            rows.append((widget, it))
            self.rows[(scope, it.id)] = (widget, it, page_id)
        self.cards.append((card, scope, page_id, rows))
        return card

    def _refresh(self, scope):
        """Show the rows that count. Mark the first visible row of each card."""
        settings = self.win.store.settings
        for card, card_scope, _page, rows in self.cards:
            if card_scope != scope:
                continue
            first = True
            for widget, it in rows:
                counts = index.applies(it, settings)
                context = widget.get_style_context()
                if scope == "found":
                    widget.set_visible(True)
                    widget.set_sensitive(counts)
                    (context.remove_class if counts else context.add_class)("off")
                else:
                    widget.set_visible(counts)
                    widget.set_sensitive(True)
                if widget.get_visible():
                    (context.add_class if first else context.remove_class)("first")
                    first = False

    def _changed(self):
        """A setting changed. Show or hide the rows that depend on it."""
        self._refresh("page")
        self._refresh("found")

    def _row(self, it):
        """Return the row widget: title and detail, and the control."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("cruxx-setrow")
        top = Gtk.Box(spacing=12)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.pack_start(label(it.title, "cruxx-rowtitle", wrap=True), False, False, 0)
        if it.detail:
            text.pack_start(label(it.detail, "cruxx-rowdetail", wrap=True), False, False, 0)
        top.pack_start(text, True, True, 0)
        box.pack_start(top, False, False, 0)
        if it.kind == index.NOTE:
            pill = label(it.pill, "cruxx-pill")
            pill.set_valign(Gtk.Align.CENTER)
            top.pack_end(pill, False, False, 0)
            return box
        control = self._control(it)
        if control is None:
            return box
        if it.kind == index.WIDE:
            control.set_halign(Gtk.Align.FILL)
            box.pack_start(control, False, False, 0)
        else:
            control.set_valign(Gtk.Align.CENTER)
            top.pack_end(control, False, False, 0)
        return box

    # ---- controls ----
    def _opt(self, key):
        return self.win.store.settings[key]

    def _set(self, key, value):
        self.win.set_option(key, value)
        self._changed()

    def _control(self, it):
        method = getattr(self, "_c_" + it.id.replace(".", "_"), None)
        if method is not None:
            return method()
        if len(it.keys) == 1 and isinstance(store.DEFAULT_SETTINGS.get(it.keys[0]), bool):
            key = it.keys[0]
            return switch(self._opt(key), lambda on: self._set(key, on))
        return None

    def _c_note_panel(self):
        return switch(self._opt("panel_sites"), lambda on: self._set("panel_sites", on))

    def _c_search_engine(self):
        engines = [(name, omnibox.engine_label(name)) for name in store.ENGINES]
        return choice(engines, self._opt("engine"), lambda v: self._set("engine", v))

    def _c_search_shift(self):
        items = [("off", "Off")] + [(n, omnibox.engine_label(n)) for n in store.ENGINES
                                    if n != "custom"]
        return choice(items, self._opt("search_shift"), lambda v: self._set("search_shift", v))

    def _c_search_custom(self):
        entry = Gtk.Entry(hexpand=True)
        entry.set_max_length(store.CUSTOM_MAX)
        entry.set_placeholder_text("https://example.com/search?q={q}")
        entry.set_text(self._opt("search_custom"))

        def save(*_args):
            text = entry.get_text()
            if store.clean_custom(text) is None:
                self._say("Use an http or https address with one {q} for the words.")
                return False
            self._set("search_custom", text)
            entry.set_text(self._opt("search_custom"))
            return False

        entry.connect("activate", save)
        entry.connect("focus-out-event", save)
        return entry

    def _c_privacy_popups(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        entry = Gtk.Entry(hexpand=True)
        entry.set_max_length(popups.HOST_MAX)
        entry.set_placeholder_text("example.com")
        add = Gtk.Button(label="Allow")
        form = Gtk.Box(spacing=6)
        form.pack_start(entry, True, True, 0)
        form.pack_start(add, False, False, 0)

        def draw():
            for child in rows.get_children():
                child.destroy()
            for host in self._opt("popups_allowed"):
                line = Gtk.Box(spacing=8)
                remove = Gtk.Button(label="Remove")
                remove.connect("clicked", lambda _b, h=host: drop(h))
                line.pack_start(Gtk.Label(label=host, xalign=0), True, True, 0)
                line.pack_start(remove, False, False, 0)
                rows.pack_start(line, False, False, 0)
            rows.show_all()

        def drop(host):
            self._set("popups_allowed", [h for h in self._opt("popups_allowed") if h != host])
            draw()

        def save(*_args):
            host = popups.clean_host(entry.get_text())
            if host is None:
                self._say("Type a site name, like example.com.")
                return
            current = self._opt("popups_allowed")
            if host not in current and len(current) < popups.MAX_HOSTS:
                self._set("popups_allowed", current + [host])
            entry.set_text("")
            draw()

        add.connect("clicked", save)
        entry.connect("activate", save)
        draw()
        box.pack_start(rows, False, False, 0)
        box.pack_start(form, False, False, 0)
        return box

    def _c_spaces_links(self):
        """The switch, the list of rules (site and space) and the space for other links."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tick = Gtk.CheckButton(label="Send links to the space of their site")
        tick.set_active(self._opt("spaces_links"))
        tick.connect("toggled", lambda t: self._set("spaces_links", t.get_active()))
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        entry = Gtk.Entry(hexpand=True)
        entry.set_max_length(linkroutes.HOST_MAX)
        entry.set_placeholder_text("example.com (and its sub-sites)")
        combo = Gtk.ComboBoxText()
        add = Gtk.Button(label="Add")
        form = Gtk.Box(spacing=6)
        form.pack_start(entry, True, True, 0)
        form.pack_start(combo, False, False, 0)
        form.pack_start(add, False, False, 0)
        other = Gtk.ComboBoxText()
        other_line = Gtk.Box(spacing=8)
        other_line.pack_start(Gtk.Label(label="Other links from other apps", xalign=0),
                              True, True, 0)
        other_line.pack_start(other, False, False, 0)

        def names():
            return {sp.id: sp.name for sp in self.win.spaces}

        def fill():
            combo.remove_all()
            other.remove_all()
            other.append("", "Stay where you are")
            for sp in self.win.spaces:
                combo.append(sp.id, sp.name)
                other.append(sp.id, sp.name)
            combo.set_active(self.win.space_index)
            other.set_active_id(self._opt("spaces_link_other"))
            if other.get_active_id() is None:
                other.set_active_id("")

        def draw():
            for child in rows.get_children():
                child.destroy()
            known = names()
            for rule in self._opt("spaces_link_rules"):
                line = Gtk.Box(spacing=8)
                remove = Gtk.Button(label="Remove")
                remove.connect("clicked", lambda _b, h=rule["host"]: drop(h))
                line.pack_start(Gtk.Label(label=rule["host"], xalign=0), True, True, 0)
                line.pack_start(Gtk.Label(label=known.get(rule["space_id"], "?")),
                                False, False, 0)
                line.pack_start(remove, False, False, 0)
                rows.pack_start(line, False, False, 0)
            rows.show_all()

        def drop(host):
            self._set("spaces_link_rules",
                      [r for r in self._opt("spaces_link_rules") if r["host"] != host])
            draw()

        def save(*_args):
            host = linkroutes.clean_host(entry.get_text())
            if host is None:
                self._say("Type a site name, like example.com.")
                return
            space_id = combo.get_active_id()
            current = self._opt("spaces_link_rules")
            if (space_id and len(current) < linkroutes.MAX_RULES
                    and not any(r["host"] == host for r in current)):
                self._set("spaces_link_rules", current + [{"host": host, "space_id": space_id}])
            entry.set_text("")
            draw()

        other.connect("changed", lambda w: w.get_active_id() is not None
                      and self._opt("spaces_link_other") != w.get_active_id()
                      and self._set("spaces_link_other", w.get_active_id()))
        add.connect("clicked", save)
        entry.connect("activate", save)
        fill()
        draw()
        for widget in (tick, rows, form, other_line):
            box.pack_start(widget, False, False, 0)
        return box

    def _c_search_keywordeditor(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        word = Gtk.Entry()
        word.set_max_length(sitesearch.WORD_MAX)
        word.set_placeholder_text("yt")
        word.set_width_chars(8)
        template = Gtk.Entry(hexpand=True)
        template.set_max_length(sitesearch.TEMPLATE_MAX)
        template.set_placeholder_text("https://www.youtube.com/results?search_query=%s")
        add = Gtk.Button(label="Add")
        form = Gtk.Box(spacing=6)
        for widget in (word, template, add):
            form.pack_start(widget, widget is template, True, 0)

        def draw():
            for child in rows.get_children():
                child.destroy()
            for entry in self._opt("keywords"):
                line = Gtk.Box(spacing=8)
                name = Gtk.Label(label="%s  \u2192  %s" % (
                    entry["keyword"], sitesearch.host_of(entry["template"])), xalign=0)
                name.set_tooltip_text(entry["template"])
                remove = Gtk.Button(label="Remove")
                remove.connect("clicked", lambda _b, e=entry: drop(e))
                line.pack_start(name, True, True, 0)
                line.pack_start(remove, False, False, 0)
                rows.pack_start(line, False, False, 0)
            rows.show_all()

        def drop(entry):
            self._set("keywords", [e for e in self._opt("keywords") if e != entry])
            draw()

        def save(*_args):
            current = self._opt("keywords")
            why = sitesearch.problem(word.get_text(), template.get_text(), current)
            if why:
                self._say(why)
                return
            fresh = {"keyword": word.get_text().strip(), "template": template.get_text().strip()}
            self._set("keywords", current + [fresh])
            word.set_text("")
            template.set_text("")
            draw()

        add.connect("clicked", save)
        template.connect("activate", save)
        draw()
        box.pack_start(rows, False, False, 0)
        box.pack_start(form, False, False, 0)
        return box

    def _c_pageZoom(self):
        items = [(str(z), "%d%%" % round(z * 100)) for z in store.ZOOM_CHOICES]
        return choice(items, str(self._opt("page_zoom")),
                      lambda v: self._set("page_zoom", float(v)))

    def _c_tabs_newPlace(self):
        return choice([("next", "After the tab you are on"), ("top", "Top of the row"),
                       ("end", "End of the row")], self._opt("tabs_new_place"),
                      lambda v: self._set("tabs_new_place", v))

    def _c_downloads_folder(self):
        box = Gtk.Box(spacing=6)
        chooser = Gtk.FileChooserButton.new("Save to", Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.set_filename(self.win.download_folder())

        def picked(_button):
            path = chooser.get_filename()
            if path:
                self._set("downloads_dir", path)

        chooser.connect("file-set", picked)

        def reset(*_args):
            self._set("downloads_dir", "")
            chooser.set_filename(self.win.download_folder())

        box.pack_start(chooser, False, False, 0)
        box.pack_start(button("Default", reset), False, False, 0)
        return box

    def _c_tabs_layout(self):
        return choice([("left", "Left"), ("top", "Top")], self.win.side, self.win.set_side)

    def _ticks(self, entries):
        """Return a row of check boxes. ENTRIES holds (key, text). A tick means shown."""
        box = Gtk.Box(spacing=18)
        for key, text in entries:
            tick = Gtk.CheckButton(label=text)
            tick.set_active(not self._opt(key))
            tick.connect("toggled", lambda t, k=key: self._set(k, not t.get_active()))
            box.pack_start(tick, False, False, 0)
        return box

    def _c_helm_shown(self):
        return self._ticks((("helm_back_hidden", "Back"), ("helm_forward_hidden", "Forward"),
                            ("helm_reload_hidden", "Reload")))

    def _c_sites_styles(self):
        """The switch, and the sites that have a style, each to take off for good."""
        box = Gtk.Box(spacing=10)
        hosts = sorted(self.win.store.styles)
        if hosts:
            menu = Gtk.MenuButton(label="1 site" if len(hosts) == 1 else "%d sites" % len(hosts))
            pop = Gtk.Popover()
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            inner.set_border_width(8)
            for host in hosts:
                inner.pack_start(button("Remove style of " + host,
                                        lambda h=host: self._remove_style(h)), False, False, 0)
            inner.show_all()
            pop.add(inner)
            menu.set_popover(pop)
            box.pack_start(menu, False, False, 0)
        box.pack_start(switch(self._opt("sites_styles"),
                              lambda on: self._set("sites_styles", on)), False, False, 0)
        return box

    def _remove_style(self, host):
        self.win.set_site_style(host, "")
        self._changed()

    def _c_float_own(self):
        items = [("never", "Never"), ("tabs", "Switching tabs"), ("tabsOrApps", "Tabs or apps")]

        def pick(value):
            values = floatvideo.own_values(value)
            if values is not None:
                self._set("float_leave", values[0])
                self._set("float_away", values[1])

        return choice(items, floatvideo.own_of(self._opt("float_leave"), self._opt("float_away")),
                      pick)

    def _c_foot_shown(self):
        # The browser has no bookmarks button under the column: only the space button.
        return self._ticks((("foot_profile_hidden", "Space button"),))

    def _c_tabs_sleep(self):
        current = self._opt("sleep_after_min")
        items = [(str(m), SLEEP_TEXT[m]) for m in store.SLEEP_CHOICES]
        if current not in store.SLEEP_CHOICES:
            items.append((str(int(current)), "%d minutes" % current))
        return choice(items, str(int(current)),
                      lambda v: self._set("sleep_after_min", int(v)))

    def _c_tabs_close_after(self):
        items = [(str(h), CLOSE_TEXT[h]) for h in sleep.CLOSE_CHOICES]
        return choice(items, str(self._opt("tabs_close_after")),
                      lambda v: self._set("tabs_close_after", int(v)))

    def _c_address_width(self):
        spin = Gtk.SpinButton.new_with_range(sidefold.ADDRESS_MIN, sidefold.ADDRESS_MAX, 10)
        spin.set_value(self._opt("address_width"))
        spin.connect("value-changed", lambda s: self._set("address_width", int(s.get_value())))
        return spin

    def _c_links_peek(self):
        return choice([(k, PEEK_TEXT[k]) for k in store.PEEK_MODIFIERS],
                      self._opt("peek_modifier"),
                      lambda v: self._set("peek_modifier", v))

    def _c_look(self):
        return choice(list(LOOK_TEXT), self._opt("look"), lambda v: self._set("look", v))

    def _c_glyph(self):
        return choice(list(GLYPH_TEXT), self._opt("glyph"), lambda v: self._set("glyph", v))

    def _c_mail_webmail(self):
        return choice([(k, webmail.TITLES[k]) for k in webmail.PROVIDERS],
                      self._opt("mail_webmail"), lambda v: self._set("mail_webmail", v))

    def _slider(self, key):
        """Return a 0 to 1 slider for the setting KEY. It saves after a short pause."""
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        scale.set_draw_value(False)
        scale.set_value(self._opt(key))
        scale.set_size_request(180, -1)
        state = {"source": 0}

        def save():
            state["source"] = 0
            self._set(key, round(scale.get_value(), 2))
            return False

        def moved(_scale):
            if state["source"]:
                GLib.source_remove(state["source"])
            state["source"] = GLib.timeout_add(SLIDER_DELAY_MS, save)

        scale.connect("value-changed", moved)
        scale.connect("destroy", lambda *_: state["source"] and GLib.source_remove(state["source"]))
        return scale

    def _c_window_glass_clear(self):
        return self._slider("window_glass_clear")

    def _c_window_glass_grain(self):
        return self._slider("window_glass_grain")

    # Default browser and default mail handler: xdg-settings and xdg-mime.
    @staticmethod
    def _run(argv, done):
        """Run ARGV with no shell. Call DONE(ok, output) on the main loop."""
        try:
            proc = Gio.Subprocess.new(
                argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            done(False, "")
            return

        def finished(_proc, result):
            try:
                _ok, out, _err = proc.communicate_utf8_finish(result)
            except GLib.Error:
                done(False, "")
                return
            done(proc.get_successful(), out or "")

        proc.communicate_utf8_async(None, None, finished)

    def _default_row(self, get, make, ours_text, other_text):
        box = Gtk.Box(spacing=10)
        status = label("", "cruxx-rowdetail")
        action = button("Make default", lambda: None)
        box.pack_start(status, False, False, 0)
        box.pack_start(action, False, False, 0)
        if not defaults.desktop_installed():
            status.set_text("Not installed. Run make install-user first.")
            action.set_sensitive(False)
            return box

        def show(ok, out):
            if status.get_parent() is None:
                return
            ours = ok and defaults.is_ours(out)
            status.set_text(ours_text if ours else other_text)
            action.set_sensitive(not ours)

        def check():
            self._run(get(), show)

        def make_it():
            action.set_sensitive(False)
            self._run(make(), lambda ok, _out: check() if ok else status.set_text(
                "Could not set it."))

        action.connect("clicked", lambda *_: make_it())
        check()
        return box

    def _c_general_default(self):
        return self._default_row(defaults.browser_get, defaults.browser_set,
                                 "This browser is the default", "Another browser is the default")

    def _c_mail_default(self):
        return self._default_row(defaults.mail_get, defaults.mail_set,
                                 "This browser opens email links", "Another app opens email links")

    # Bring things over: bookmarks and history of other browsers on this computer.
    def _c_general_import(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sources = importer.find_sources()
        top = Gtk.Box(spacing=8)
        pick = Gtk.ComboBoxText()
        for number, source in enumerate(sources):
            pick.append(str(number), source["name"])
        if sources:
            pick.set_active(0)
        else:
            pick.append("none", "No other browser found")
            pick.set_active(0)
            pick.set_sensitive(False)
        status = label("", "cruxx-rowdetail", wrap=True)
        go = button("Import", lambda: None)
        go.set_sensitive(bool(sources))
        file_button = button("Bookmarks file…", lambda: None)
        top.pack_start(pick, True, True, 0)
        top.pack_start(go, False, False, 0)
        top.pack_start(file_button, False, False, 0)
        box.pack_start(top, False, False, 0)
        box.pack_start(status, False, False, 0)

        def apply(bookmarks, history):
            try:
                added, merged = self.win.store.import_entries(bookmarks, history)
            except OSError:
                status.set_text("Could not save the imported data.")
                return False
            status.set_text("Added %d bookmarks and %d history entries." % (added, merged))
            if self.win.panel.is_open():
                self.win.panel.populate()
            go.set_sensitive(bool(sources))
            return False

        def failed():
            status.set_text("Could not read that data.")
            go.set_sensitive(bool(sources))
            return False

        def work(source):
            # Always post a result or an error. The status must not stay at "Reading…".
            try:
                marks, visits = importer.read_source(source)
            except Exception as exc:  # noqa: BLE001 - any failure must reach the user
                log.warning("import failed: %s", type(exc).__name__)
                GLib.idle_add(failed)
                return
            GLib.idle_add(apply, marks, visits)

        def work_file(path):
            try:
                marks = importer.read_html_file(path)
            except Exception as exc:  # noqa: BLE001
                log.warning("import failed: %s", type(exc).__name__)
                marks = []
            GLib.idle_add(done_file, marks)

        def done_file(marks):
            if marks:
                apply(marks, [])
            else:
                status.set_text("No bookmarks found in that file.")
            file_button.set_sensitive(True)
            return False

        def start(*_):
            number = pick.get_active_id()
            if number is None or not number.isdigit() or int(number) >= len(sources):
                return
            go.set_sensitive(False)
            status.set_text("Reading…")
            threading.Thread(target=work, args=(sources[int(number)],), daemon=True).start()

        def choose(*_):
            chooser = Gtk.FileChooserNative.new(
                "Choose a bookmarks file", self, Gtk.FileChooserAction.OPEN, "Open", "Cancel")
            filt = Gtk.FileFilter()
            filt.set_name("Bookmarks (HTML)")
            filt.add_pattern("*.html")
            filt.add_pattern("*.htm")
            chooser.add_filter(filt)
            path = chooser.get_filename() if chooser.run() == Gtk.ResponseType.ACCEPT else None
            chooser.destroy()
            if path:
                # Parse in a thread. A big file must not freeze the window.
                file_button.set_sensitive(False)
                status.set_text("Reading…")
                threading.Thread(target=work_file, args=(path,), daemon=True).start()

        go.connect("clicked", start)
        file_button.connect("clicked", choose)
        return box

    def _c_downloads_open(self):
        return button("Open Downloads", lambda: self.win.panel.toggle("downloads"))

    def _c_passwords_open(self):
        return button("Open passwords", self.win.open_passwords)

    def _c_clear_history(self):
        return button("Clear history", self._clear_history)

    def _c_clear_cookies(self):
        return button("Clear cookies and site data…", self._clear_data)

    def _c_clear_cache(self):
        return button("Clear cache", lambda: self.win.clear_website_cache(
            lambda ok: self._say("Cache cleared." if ok else "Could not clear the cache.")))

    def _c_privacy_proxy(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mode = choice([("system", "System settings"), ("http", "HTTP proxy"),
                       ("socks", "SOCKS5 proxy")], self._opt("privacy_proxy"), lambda v: apply())
        host = Gtk.Entry()
        host.set_placeholder_text("Host name or IP address")
        host.set_max_length(privacy.PROXY_HOST_MAX)
        host.set_text(self._opt("privacy_proxy_host"))
        port = Gtk.Entry()
        port.set_placeholder_text("Port")
        port.set_max_length(5)
        port.set_width_chars(7)
        port.set_text(str(self._opt("privacy_proxy_port") or ""))
        problem = label("", "cruxx-note", wrap=True)
        fields = Gtk.Box(spacing=8)
        for widget in (mode, host, port):
            fields.pack_start(widget, widget is host, widget is host, 0)

        def apply(*_args):
            kind = mode.get_active_id() or "system"
            host.set_sensitive(kind != "system")
            port.set_sensitive(kind != "system")
            number = port.get_text().strip()
            # isascii: "²".isdigit() is True, and int() refuses it.
            try:
                number = int(number) if number.isascii() and number.isdigit() else 0
            except ValueError:
                number = 0
            text = privacy.proxy_problem(kind, host.get_text(), number)
            problem.set_text(text or "")
            if text:
                return
            if kind != "system":
                self.win.set_option("privacy_proxy_host", privacy.clean_proxy_host(host.get_text()))
                self.win.set_option("privacy_proxy_port", number)
            self.win.set_option("privacy_proxy", kind)

        host.connect("activate", apply)
        port.connect("activate", apply)
        host.connect("focus-out-event", lambda *_: apply() or False)
        port.connect("focus-out-event", lambda *_: apply() or False)
        host.set_sensitive(self._opt("privacy_proxy") != "system")
        port.set_sensitive(self._opt("privacy_proxy") != "system")
        box.pack_start(fields, False, False, 0)
        box.pack_start(problem, False, False, 0)
        return box

    def _c_launcher_on(self):
        box = Gtk.Box(spacing=8)
        box.pack_start(label(LAUNCHER_COMMAND, "cruxx-key", selectable=True), False, False, 0)

        def copy():
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(LAUNCHER_COMMAND, -1)
            self._say("Command copied.")

        box.pack_start(button("Copy", copy), False, False, 0)
        return box

    def _open_page(self, url):
        self.win.open_tab(url)
        self.win.present()

    def _c_about_feedback(self):
        return button("Open the issues page", lambda: self._open_page(ISSUES_URL))

    def _c_about_notes(self):
        return button("Open the release notes", lambda: self._open_page(RELEASES_URL))

    def _c_clear_hidden(self):
        return button("Clear hidden-element rules", self._clear_hidden)

    # The wall rows: one choice, then the rows of the chosen kind.
    def _wall_set(self, **changes):
        spec = dict(self._opt("wall"))
        spec.update(changes)
        self.win.set_option("wall", spec)
        self._wall_visible()

    def _wall_visible(self):
        kind = self._opt("wall")["kind"]
        for name, widget in self._wall_rows.items():
            widget.set_visible(kind == name)

    def _color_button(self, key):
        widget = Gtk.ColorButton()
        color = Gdk.RGBA()
        color.parse(self._opt("wall")[key])
        widget.set_rgba(color)
        widget.connect("color-set", lambda w: self._wall_set(**{key: _hex(w.get_rgba())}))
        return widget

    def _line(self, text, control, note=None):
        box = Gtk.Box(spacing=12)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        words.pack_start(label(text, "cruxx-rowtitle", wrap=True), False, False, 0)
        if note:
            words.pack_start(label(note, "cruxx-rowdetail", wrap=True), False, False, 0)
        box.pack_start(words, True, True, 0)
        control.set_valign(Gtk.Align.CENTER)
        box.pack_end(control, False, False, 0)
        return box

    def _c_home_theme(self):
        spec = self._opt("wall")
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        holder.pack_start(self._line("Style", choice(
            list(WALL_TEXT), spec["kind"], lambda v: self._wall_set(kind=v))),
            False, False, 0)
        rows = {"color": self._line("Colour", self._color_button("color"))}
        gradient = Gtk.Box(spacing=8)
        gradient.pack_start(self._color_button("from"), False, False, 0)
        gradient.pack_start(self._color_button("to"), False, False, 0)
        angle = Gtk.SpinButton.new_with_range(0, 359, wall.ANGLE_STEP)
        angle.set_value(spec["angle"])
        angle.set_tooltip_text("Angle in degrees. 0 goes up, 90 goes right.")
        angle.connect("value-changed", lambda w: self._wall_set(angle=int(w.get_value())))
        gradient.pack_start(angle, False, False, 0)
        rows["gradient"] = self._line("Gradient: two colours and an angle", gradient)
        chooser = Gtk.FileChooserButton(
            title="Choose a picture", action=Gtk.FileChooserAction.OPEN)
        images = Gtk.FileFilter()
        images.set_name("Pictures")
        images.add_pixbuf_formats()
        chooser.add_filter(images)
        if spec["picture"]:
            chooser.set_filename(spec["picture"])
        chooser.connect("file-set", lambda w: self._wall_set(picture=w.get_filename() or ""))
        chooser.set_size_request(220, -1)
        rows["picture"] = self._line(
            "Picture", chooser, "A picture file up to 50 MB. A bad file turns the wall off.")
        self._wall_rows = {}
        for name in ("color", "gradient", "picture"):
            holder.pack_start(rows[name], False, False, 0)
            self._wall_rows[name] = rows[name]
        holder.show_all()
        self._wall_visible()
        holder.connect("map", lambda *_: self._wall_visible())
        return holder

    def _list(self, entries, empty, remove_text="Remove"):
        """Return a box of rows. ENTRIES is a list of (text, note, callback)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        if not entries:
            box.pack_start(label(empty, "cruxx-rowdetail"), False, False, 0)
        for text, note, callback in entries:
            box.pack_start(self._line(text, button(remove_text, callback), note),
                           False, False, 0)
        return box

    def _c_shield_paused(self):
        entries = [(host, None, lambda h=host: self._unpause(h))
                   for host in self._opt("shield_paused_hosts")]
        return self._list(entries, "None")

    def _c_privacy_forget(self):
        perms = self._opt("permissions")
        entries = []
        for origin in perms:
            kinds = ", ".join("%s: %s" % (k, "allow" if v else "deny")
                              for k, v in sorted(perms[origin].items()))
            entries.append((origin, kinds, lambda o=origin: self._forget(o)))
        return self._list(entries, "None")

    def _c_passwords_never(self):
        entries = [(origin, None, lambda o=origin: self._allow_offers(o))
                   for origin in self._opt("password_never")]
        return self._list(entries, "None")

    def _c_shortcuts_table(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Find a key")
        grid_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        problem = label("", "cruxx-note", wrap=True)

        def custom():
            return self._opt("shortcut_keys")

        def save(new):
            if self.win.set_option("shortcut_keys", new):
                problem.set_text("")
            else:
                problem.set_text("Could not save the keys.")
            fill()

        def stop():
            self._capture = None

        def change(action):
            def key(event):
                name = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or ""
                if name in ("Escape", "escape"):
                    stop()
                    fill()
                    return True
                if name in ("Control_L", "Control_R", "Shift_L", "Shift_R", "Super_L",
                            "Super_R", "Alt_L", "Alt_R", "Meta_L", "Meta_R"):
                    return True
                cmd, shift, alt = shortcuts.modifiers(event.state)
                combo = keymap.from_event(name, shift, cmd, shortcuts.super_held(event.state))
                if alt or combo is None:
                    problem.set_text("This key is not allowed. Use Ctrl or Super with a letter.")
                    return True
                new, text = keymap.bind(custom(), action, combo)
                if text:
                    problem.set_text(text)
                    return True
                stop()
                save(new)
                return True

            self._capture = key
            problem.set_text("Press the new key. Esc cancels.")
            fill(waiting=action)

        def fill(*_args, waiting=None):
            for child in grid_holder.get_children():
                child.destroy()
            grid = Gtk.Grid(column_spacing=14, row_spacing=6)
            words = search.get_text().strip().lower()
            table = keymap.effective(custom())
            row = 0
            for action in keymap.ACTIONS:
                name = shortcuts.LABELS[action]
                combo = table[action]
                if words and words not in name.lower() and words not in keymap.label(combo).lower():
                    continue
                grid.attach(label(name, "muted", wrap=True), 0, row, 1, 1)
                key_button = button("Press a key…" if action == waiting else keymap.label(combo),
                                    lambda a=action: change(a), "cruxx-key")
                grid.attach(key_button, 1, row, 1, 1)
                grid.attach(button("Clear", lambda a=action: save(keymap.bind(custom(), a, "")[0])),
                            2, row, 1, 1)
                grid.attach(button("Reset", lambda a=action: save(keymap.reset(custom(), a))),
                            3, row, 1, 1)
                row += 1
            if not row:
                grid.attach(label("No key found", "cruxx-rowdetail"), 0, 0, 1, 1)
            grid_holder.pack_start(grid, False, False, 0)
            grid.show_all()

        search.connect("search-changed", fill)
        box.pack_start(search, False, False, 0)
        box.pack_start(grid_holder, False, False, 0)
        box.pack_start(problem, False, False, 0)
        box.pack_start(button("Reset all keys", lambda: save(keymap.reset(custom()))),
                       False, False, 0)
        box.pack_start(label("Fixed keys", "cruxx-note"), False, False, 4)
        fixed = Gtk.Grid(column_spacing=24, row_spacing=7)
        for number, (keys, action) in enumerate(shortcuts.SPECIAL):
            fixed.attach(label(keys, "cruxx-key"), 0, number, 1, 1)
            fixed.attach(label(action, "muted", wrap=True), 1, number, 1, 1)
        if self.win.opts.dev:
            fixed.attach(label("F12: Web inspector (--dev)", "cruxx-note"), 0, 9999, 2, 1)
        box.pack_start(fixed, False, False, 0)
        fill()
        return box

    def _c_about_version(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for text in ("Version " + __version__,
                     "Design from Search by Office Commun (MIT)",
                     "No telemetry. The app makes no network requests by itself."):
            box.pack_start(label(text, "muted", wrap=True), False, False, 0)
        return box

    def _c_about_folders(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for title, path in (("Data", store.data_dir()), ("Config", store.config_dir()),
                            ("Cache", store.cache_dir())):
            box.pack_start(label(title, "cruxx-note"), False, False, 0)
            box.pack_start(label(path, "muted", ellipsize=True, selectable=True),
                           False, False, 2)
        return box

    # ---- actions ----
    def refresh_passwords(self):
        self._fill("passwords")
        if self.query:
            self._rebuild_found()

    def _rebuild_found(self):
        text = self.query
        self.query = ""
        self.find_entry.set_text(text)

    def _say(self, text):
        self.note.set_text(text)

    def _allow_offers(self, origin):
        try:
            self.win.store.remove_password_never(origin)
        except OSError:
            pass
        self.refresh_passwords()

    def _unpause(self, host):
        try:
            self.win.store.set_shield_paused(host, False)
        except OSError:
            pass
        for tab in self.win.all_tabs():
            if tab.view is not None:
                tab.tune_shield(tab.host)
        self._fill("privacy")

    def _forget(self, origin):
        try:
            self.win.store.forget_permission(origin)
        except OSError:
            pass
        self._fill("privacy")

    def _clear_history(self):
        self.win.store.clear_history()
        try:
            self.win.store.flush()
        except OSError:
            pass
        if self.win.panel.is_open():
            self.win.panel.populate()
        self._say("History cleared.")

    def _clear_data(self):
        if not confirm(self, "Clear all cookies and site data?",
                       "You will be signed out of all sites. This cannot be undone.",
                       "Clear"):
            return
        self.win.clear_website_data(
            lambda ok: self._say("Site data cleared." if ok else "Could not clear data."))

    def _clear_hidden(self):
        try:
            self.win.store.clear_all_hidden()
        except OSError:
            self._say("Could not clear the rules.")
            return
        if self.win.active is not None:
            self.win.reapply_hidden(self.win.active)
        self._say("Hidden-element rules cleared.")


def _hex(color):
    """Return a Gdk.RGBA as a #rrggbb text."""
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in (color.red, color.green, color.blue))
