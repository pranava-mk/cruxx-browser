"""The address field and the tab switcher.

There is no toolbar. The field is a floating card in the middle of the page.
It shows for Ctrl+L and for a new tab. The tab switcher (Ctrl+K) uses the
same card with a list of open tabs. See docs/design-notes.md.

Typed text stays local. Nothing is sent to the network before Enter.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from . import commands, motion, newtab, omnibox, sitesearch, store, suggestfetch  # noqa: E402
from .widgets import Glyph, Mark, letter_for, track_hover  # noqa: E402

FIELD_WIDTH = 560
# The field is lifted this far above the middle of the page.
LIFT = 30
# Text 22 high, with 14 of air above and below it. See Omnibox.swift.
FIELD_HEIGHT = 22 + 2 * 14
MAX_ROWS = 8
# On the window, the field top is this part of the window height.
# Upstream: Omnibox.swift:70 (geometry.size.height * 0.24).
HIGH = 0.24


def field_spot(area, window, offset, on_window, blank):
    """Return (x, y, width) of the field card inside the page overlay.

    AREA and WINDOW are (width, height). OFFSET is the overlay origin in
    the window. With ON_WINDOW and a page that is not blank, the card is
    centred on the whole window and higher up (Settings, the field in the
    middle of the window). Else it is centred on the page.
    Upstream: Omnibox.swift:70-72, Browser.swift:534.
    """
    if on_window and not blank:
        width = min(FIELD_WIDTH, max(0, window[0] - 28))
        return ((window[0] - width) // 2 - offset[0],
                int(window[1] * HIGH) - offset[1], width)
    width = min(FIELD_WIDTH, max(200, area[0] - 28))
    return ((area[0] - width) // 2, max(16, (area[1] - FIELD_HEIGHT) // 2 - LIFT), width)


class OfferRow(Gtk.EventBox):
    """One row of a suggestion list."""

    def __init__(self, offer, on_click):
        super().__init__()
        self.offer = offer
        self.set_visible_window(True)
        context = self.get_style_context()
        context.add_class("cruxx-offer")
        box = Gtk.Box(spacing=10)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_top(9)
        box.set_margin_bottom(9)
        if offer.get("symbol") in ("search", "sliders", "command"):
            lead = Glyph(offer["symbol"], 14, 9 if offer["symbol"] == "search" else 10, 1.3)
            lead.get_style_context().add_class("cruxx-sym")
        else:
            lead = Mark(14)
            lead.set_content(offer.get("icon"), offer.get("letter", ""))
        box.pack_start(lead, False, False, 0)
        key = Gtk.Label(label=offer["label"], xalign=0, ellipsize=Pango.EllipsizeMode.END)
        key.get_style_context().add_class("cruxx-key")
        box.pack_start(key, False, False, 0)
        if offer.get("title"):
            sub = Gtk.Label(label=offer["title"], xalign=0, ellipsize=Pango.EllipsizeMode.END)
            sub.get_style_context().add_class("cruxx-sub")
            box.pack_start(sub, True, True, 0)
        else:
            box.pack_start(Gtk.Box(), True, True, 0)
        if offer.get("kind") == "bookmark":
            mark = Glyph("bookmark", 14, 9, 1.2)
            mark.get_style_context().add_class("cruxx-sym")
            box.pack_end(mark, False, False, 0)
        self.add(box)
        track_hover(self)
        self._on_click = on_click
        self.connect("button-press-event", self._on_press)
        self.show_all()

    def _on_press(self, _w, event):
        if event.button == 1:
            self._on_click(self)
        return True

    def set_picked(self, picked):
        context = self.get_style_context()
        (context.add_class if picked else context.remove_class)("picked")


class Prompt:
    """A floating field with a list under it. Base of the two prompts."""

    placeholder = ""

    def __init__(self, win):
        self.win = win
        self.rows = []
        self.picked = 0
        self._quiet = False
        self._open = False
        self.entry = Gtk.Entry(hexpand=True)
        self.entry.set_has_frame(False)
        self.entry.connect("changed", self._on_changed)
        self.entry.connect("activate", lambda *_: self.activate_picked())
        self.entry.connect("key-press-event", self._on_key)
        self.field = Gtk.Box()
        for name in ("cruxx-card", "cruxx-field"):
            self.field.get_style_context().add_class(name)
        # GTK hides the placeholder of a focused entry. So draw our own.
        self.hint = Gtk.Label(label=self.placeholder, xalign=0)
        self.hint.get_style_context().add_class("cruxx-hint")
        self.hint.set_halign(Gtk.Align.START)
        self.hint.set_valign(Gtk.Align.CENTER)
        holder = Gtk.Overlay()
        holder.add(self.entry)
        holder.add_overlay(self.hint)
        holder.set_overlay_pass_through(self.hint, True)
        self.field.pack_start(holder, True, True, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.list_card = Gtk.Box()
        for name in ("cruxx-card", "cruxx-list"):
            self.list_card.get_style_context().add_class(name)
        self.list_card.pack_start(self.list, True, True, 0)
        self.list_card.set_no_show_all(True)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.card.set_size_request(FIELD_WIDTH, -1)
        self.card.pack_start(self.field, False, False, 0)
        self.card.pack_start(self.list_card, False, False, 0)
        self.card.set_no_show_all(True)
        self.field.show_all()

    def is_open(self):
        return self._open

    # showing
    def open(self, text="", select=True):
        # An address that is already there gets no list until the user types.
        self._quiet = True
        self.entry.set_text(text)
        self._quiet = False
        self.field.get_style_context().remove_class("refused")
        self._clear()
        self.hint.set_visible(not text)
        self._open = True
        motion.fade(self.card, True)
        self.entry.grab_focus()
        if select:
            self.entry.select_region(0, -1)
        else:
            self.entry.set_position(-1)
        if not text:
            self._refill()

    def close(self):
        self._open = False
        motion.fade(self.card, False)
        self._clear()

    def _clear(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        self.list_card.hide()

    # rows
    def offers(self, text):
        """Return the offers for TEXT. Overridden by the prompts."""
        raise NotImplementedError

    def take(self, offer):
        """Do the action of OFFER. Overridden by the prompts."""
        raise NotImplementedError

    def _on_changed(self, _entry):
        self.hint.set_visible(not self.entry.get_text())
        if self._quiet:
            return
        self.field.get_style_context().remove_class("refused")
        self._refill()

    def _refill(self):
        self._clear()
        if not self._open:
            return
        for offer in self.offers(self.entry.get_text()):
            row = OfferRow(offer, lambda r: self.take(r.offer))
            self.list.pack_start(row, False, False, 0)
            self.rows.append(row)
        if self.rows:
            self.list_card.show()
            self.list.show()
        self.picked = 0
        self._paint()

    def _paint(self):
        for index, row in enumerate(self.rows):
            row.set_picked(index == self.picked)

    def _on_key(self, _entry, event):
        name = Gdk.keyval_name(event.keyval)
        if name in ("Down", "KP_Down", "Up", "KP_Up") and self.rows:
            step = 1 if "Down" in name else -1
            # Nothing is chosen (-1) until an arrow key chooses it.
            self.picked = (len(self.rows) - 1 if self.picked < 0 and step < 0
                           else (self.picked + step) % len(self.rows))
            self._paint()
            return True
        if name == "Tab" and self.rows:
            return True
        return False

    def activate_picked(self):
        if self.rows and self.picked >= 0:
            self.take(self.rows[min(self.picked, len(self.rows) - 1)].offer)

    def refuse(self):
        self.field.get_style_context().add_class("refused")


class AddressPrompt(Prompt):
    placeholder = "Search or enter address"

    def __init__(self, win):
        super().__init__(win)
        # Suggestions from the engine: off unless the setting is on (see suggest.py).
        self.fetcher = suggestfetch.Fetcher(self._suggested)
        # The grid of the Home bookmarks, under the field of a blank tab.
        self.grid = Gtk.Grid(row_spacing=newtab.TILE_GAP, column_spacing=newtab.TILE_GAP)
        self.grid.set_no_show_all(True)
        self.card.pack_start(self.grid, False, False, 0)

    def _refill(self):
        super()._refill()
        text = self.entry.get_text()
        blank = self._blank_tab()
        if not text.strip() and blank and self.rows and self.win.store.settings["newtab_recent"]:
            # Nothing is chosen until an arrow key chooses it: Enter on an empty field opens nothing.
            self.picked = -1
            self._paint()
        self._sync_grid(not text.strip() and blank)
        if self._open and text.strip():
            tab = self.win.active
            self.fetcher.ask(self.win.store.settings, text, bool(tab and tab.private))
        else:
            self.fetcher.cancel()

    def close(self):
        self.fetcher.cancel()
        super().close()
        self._sync_grid(False)

    def _blank_tab(self):
        tab = self.win.active
        return tab is not None and self.win._is_blank(tab)

    def _sync_grid(self, on):
        """Show the Home bookmarks as tiles, or take them away. Upstream: HomeGrid.swift."""
        sites = (newtab.home_sites(self.win.store.bookmarks)
                 if on and self._open and self.win.store.settings["home_grid"] else [])
        state = tuple((s["url"], s["label"]) for s in sites)
        if state != getattr(self, "_grid_state", None):
            self._grid_state = state
            for child in self.grid.get_children():
                child.destroy()
            for index, site in enumerate(sites):
                tile = Gtk.Button()
                tile.set_relief(Gtk.ReliefStyle.NONE)
                tile.get_style_context().add_class("cruxx-tile")
                text = Gtk.Label(label=site["label"], ellipsize=Pango.EllipsizeMode.END)
                text.set_max_width_chars(14)
                tile.add(text)
                tile.set_size_request(-1, newtab.TILE_HEIGHT)
                tile.set_hexpand(True)
                tile.connect("clicked", lambda _b, url=site["url"]: self.take(
                    {"kind": "go", "url": url, "title": "", "label": url}))
                self.grid.attach(tile, index % newtab.HOME_COLUMNS, index // newtab.HOME_COLUMNS, 1, 1)
            self.grid.show_all()
        self.grid.set_visible(bool(sites))

    def _suggested(self, asked, words):
        """Add the engine rows under the others. Ignore a late reply for other text."""
        if not self._open or self.entry.get_text().strip() != asked:
            return
        have = {row.offer["label"].lower() for row in self.rows}
        engine, custom = omnibox.engine_of(self.win.store.settings)
        for word in words:
            if word.lower() in have:
                continue
            offer = {"kind": "search", "title": "", "symbol": "search", "label": word,
                     "url": omnibox.search_url(word, engine, custom)}
            row = OfferRow(offer, lambda r: self.take(r.offer))
            self.list.pack_start(row, False, False, 0)
            self.rows.append(row)
        if self.rows:
            self.list_card.show()
            self.list.show()
        self._paint()

    def offers(self, text):
        win = self.win
        if not text.strip():
            # Before you type: the last places, on a blank tab, if the setting is on.
            # Upstream: Browser.swift:8066.
            tab = win.active
            rows = []
            if win.store.settings["newtab_recent"] and self._blank_tab():
                rows = newtab.recent_places(win.store.history,
                                            [t.url for t in win.all_tabs() if t.url],
                                            bool(tab and tab.private))
            for row in rows:
                row["letter"] = letter_for(row["url"], row["title"])
                row["icon"] = win.icon_for(row["url"])
            return rows
        engine, custom = omnibox.engine_of(win.store.settings)
        rows = omnibox.suggestions(text, win.store.history, win.store.bookmarks,
                                   engine, MAX_ROWS, custom)
        rows = self._site_rows(text, rows)
        # Rows come from bookmarks and history only. No remote suggestions.
        settings = win.store.settings
        # Upstream: Browser.swift:8334-8340 (the setting "commandbar" gates the rows).
        if settings["commandbar"]:
            rows = commands.mix(text, rows, self._available, MAX_ROWS)
        else:
            rows = rows[:MAX_ROWS]
        rows = self._tab_rows(text, rows)
        for row in rows:
            if row["kind"] in ("search", "site"):
                row["symbol"] = "search"
                continue
            if row["kind"] == "command":
                continue
            if row["kind"] == "tab":
                row["letter"] = letter_for(row["url"], row["label"])
                row["icon"] = row["tab"].favicon
                continue
            row["letter"] = letter_for(row["url"], row["title"])
            row["icon"] = win.icon_for(row["url"])
        return rows

    def _tab_rows(self, text, rows):
        """Put the open tabs and pins that match above the rows of a new tab.

        Setting "newtab_arc", a blank tab only. A matching row of the list is
        not shown twice. A command on top stays on top.
        Upstream: Browser.swift:8097 and 8124-8134 (offerTabs).
        """
        win = self.win
        if not win.store.settings["newtab_arc"] or not self._blank_tab():
            return rows
        front = win.active
        found = newtab.tab_offers(text, [
            {"key": t, "label": t.title or store.host_of(t.url), "url": t.url,
             "pinned": t.pinned, "touched": t.last_active, "front": t is front}
            for t in win.shown_tabs() if t.private == front.private])
        if not found:
            return rows
        shown = {newtab.identity(o["url"]) for o in found}
        rest = [r for r in rows if r["kind"] == "command" or not r.get("url")
                or newtab.identity(r["url"]) not in shown]
        if rest and rest[0]["kind"] == "command":
            return [rest[0]] + found + rest[1:]
        return found + rest

    def _site_rows(self, text, rows):
        """Put a site shortcut row first, and site offers after it."""
        settings = self.win.store.settings
        found = sitesearch.match(
            text, settings["keywords"] if settings["search_keywords"] else [])
        if found is not None:
            template, words = found
            row = {"kind": "search", "title": "", "url": sitesearch.url_for(template, words),
                   "label": "Search %s for \u201c%s\u201d" % (sitesearch.host_of(template), words)}
            return [row] + rows[1:]
        offers = []
        for name, word, _template in sitesearch.sites_for(text)[:2]:
            offers.append({"kind": "site", "title": "", "word": word,
                           "url": "", "label": "Search %s (Tab)" % name})
        return rows[:1] + offers + rows[1:] if rows else rows

    def _on_key(self, entry, event):
        if Gdk.keyval_name(event.keyval) == "Tab":
            offer = next((r.offer for r in self.rows if r.offer["kind"] == "site"), None)
            if offer is not None:
                self.entry.set_text(offer["word"] + " ")
                self.entry.set_position(-1)
                return True
        return super()._on_key(entry, event)

    def activate_picked(self):
        """Enter takes the picked row. Shift+Enter searches with the second engine."""
        settings = self.win.store.settings
        shifted = False
        if settings["search_shift"] != "off" and self.rows:
            _ok, state = Gtk.get_current_event_state()
            shifted = bool(_ok and state & Gdk.ModifierType.SHIFT_MASK)
        offer = self.rows[min(self.picked, len(self.rows) - 1)].offer if self.rows else None
        if shifted and offer is not None and offer["kind"] == "search":
            text = self.entry.get_text().strip()
            url = omnibox.search_url(text, *omnibox.engine_of(settings, shift=True))
            self.take(dict(offer, url=url))
            return
        super().activate_picked()

    def _available(self, command):
        """Return False for a command that needs a page when no page is open."""
        if command["method"] in ("capture_png", "capture_pdf") \
                and not self.win.store.settings["pages_capture"]:
            return False
        if command["needs_page"]:
            tab = self.win.active
            return tab is not None and bool(tab.url)
        return True

    def take(self, offer):
        if offer["kind"] == "command":
            self.win.run_command(offer)
            return
        if offer["kind"] == "tab":
            self.win.hide_prompts()
            self.win.select_tab(offer["tab"])
            return
        if offer["kind"] == "site":
            self.entry.set_text(offer["word"] + " ")
            self.entry.set_position(-1)
            return
        self.win.hide_prompts()
        self.win.open_in_current(offer["url"], clean=True)
        if self.win.active and self.win.active.view:
            self.win.active.view.grab_focus()


class SwitcherPrompt(Prompt):
    placeholder = "Switch to tab"

    def offers(self, text):
        tabs = self.win.tabs
        order = omnibox.switch_rank(text, [(t.title, t.url) for t in tabs])
        rows = []
        for index in order[:MAX_ROWS]:
            tab = tabs[index]
            rows.append({"kind": "tab", "tab": tab, "label": tab.title,
                         "title": store.host_of(tab.url), "icon": tab.favicon,
                         "letter": letter_for(tab.url, tab.title)})
        if not rows:
            rows.append({"kind": "none", "label": "No open tab matches", "title": "",
                         "letter": ""})
        return rows

    def take(self, offer):
        tab = offer.get("tab")
        if tab is None:
            return
        self.win.hide_prompts()
        self.win.select_tab(tab)
