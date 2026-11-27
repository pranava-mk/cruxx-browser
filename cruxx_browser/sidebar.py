"""The tab column (left) and the tab strip (top).

Sizes follow the upstream design. See docs/design-notes.md.
A row widget is made once for each tab. A change of title or icon updates
the row in place. The list is never rebuilt.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import glass, motion, pinfolders, sidefold, spacegrad, spaces, store  # noqa: E402
from .pager import Pager  # noqa: E402
from .pinfolderrow import INDENT, FolderRow  # noqa: E402
from .tabgrouprow import GroupRow  # noqa: E402
from . import tabgroups  # noqa: E402
from .pins import unread_count  # noqa: E402
from .widgets import Glyph, Mark, blend, letter_for, rounded_path, track_hover, track_press  # noqa: E402

SIDE_WIDTH = sidefold.DEFAULT_WIDTH
SIDE_PAD = 10
# The strip of icons has less room at each side.
ICON_PAD = 8
GRIP_WIDTH = 4
# Upstream: Tab.swift:296 (ReadingFill: the ink at 0.055). The 0.15 s ease of
# the fill is left out: it would need a timer that runs while the page scrolls.
READ_ALPHA = 0.055
ROW_HEIGHT = 28
ROOMY_HEIGHT = 36
ROW_GAP = 2
PIN_SIZE = 34
# With "Roomier tabs" a pinned square is bigger. Upstream: Side.swift square(roomy:), 444a16e.
PIN_SIZE_ROOMY = 44


def pin_size(settings):
    """Return the side of a pinned square in the column."""
    return PIN_SIZE_ROOMY if settings["sidebar_roomy"] else PIN_SIZE
PIN_GAP = 4
# Times of the slides, in ms. See motion.py.
ROW_SLIDE_MS = 160
BAR_SLIDE_MS = 200
TOP_HEIGHT = 36
COMPACT_HEIGHT = 32
TAB_WIDTH = 186
TOP_PIN_WIDTH = 30
TOP_PLUS_WIDTH = 30

# Row metrics for each mode: left pad, mark, gap, right pad.
SIDE_ROW = {"lead": 10, "mark": 15, "gap": 8, "trail": 7}
TOP_ROW = {"lead": 11, "mark": 15, "gap": 6, "trail": 7}


DND_TARGET = "application/x-cruxx-tab"


def _targets():
    return [Gtk.TargetEntry.new(DND_TARGET, Gtk.TargetFlags.SAME_APP, 0)]


drop_targets = _targets


def make_source(widget, win, tab):
    """Let the user drag the row of TAB. Only inside this application."""
    widget.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, _targets(), Gdk.DragAction.MOVE)
    widget.connect("drag-begin", lambda _w, _ctx: win.drag_begin(tab))
    widget.connect("drag-end", lambda _w, _ctx: win.drag_end())
    widget.connect("drag-data-get", lambda _w, _c, sel, _i, _t: sel.set(sel.get_target(), 8, b"tab"))


def make_dest(widget, win, pin, tab=None, horizontal=False):
    """Accept a dragged tab on WIDGET. Drop before or after TAB, or at the end."""

    def motion(_w, ctx, _x, _y, stamp):
        if win.dragging is None:
            return False
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, stamp)
        return True

    def drop(w, ctx, x, y, stamp):
        if win.dragging is None:
            return False
        if horizontal:
            after = x > w.get_allocated_width() / 2
        else:
            after = y > w.get_allocated_height() / 2
        win.drop_tab(tab, after, pin)
        Gtk.drag_finish(ctx, True, False, stamp)
        return True

    widget.drag_dest_set(0, _targets(), Gdk.DragAction.MOVE)
    widget.connect("drag-motion", motion)
    widget.connect("drag-drop", drop)


class TabRow(Gtk.EventBox):
    """One tab: mark, title and a close button that shows on hover."""

    def __init__(self, win, tab, metrics, width=-1):
        super().__init__()
        self.win = win
        self.tab = tab
        self.set_visible_window(True)
        roomy = width == -1 and win.store.settings["sidebar_roomy"]
        self.set_size_request(width, ROOMY_HEIGHT if roomy else ROW_HEIGHT)
        make_source(self, win, tab)
        make_dest(self, win, False, tab, horizontal=width != -1)
        self._entry = None
        self.icons = False
        self.fraction = 0.0
        self._metrics = metrics
        context = self.get_style_context()
        context.add_class("cruxx-row")
        box = Gtk.Box(spacing=metrics["gap"])
        self.box = box
        box.set_margin_start(metrics["lead"])
        box.set_margin_end(metrics["trail"])
        self.mark = Mark(metrics["mark"])
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.label.get_style_context().add_class("cruxx-title")
        # The number of the key Ctrl+1 to Ctrl+9. It shows while Ctrl is held.
        self.num = Gtk.Label()
        self.num.get_style_context().add_class("cruxx-num")
        self.num.set_no_show_all(True)
        self._live = False
        self._hover = False
        self.close = Gtk.EventBox()
        self.close.set_visible_window(True)
        self.close.set_size_request(15, 15)
        self.close.set_valign(Gtk.Align.CENTER)
        self.close.add(Glyph("close", 15, 8, "semibold"))
        self.close.get_style_context().add_class("cruxx-close")
        self.close.connect("button-press-event", self._on_close_press)
        box.pack_start(self.num, False, False, 0)
        box.pack_start(self.mark, False, False, 0)
        box.pack_start(self.label, True, True, 0)
        box.pack_end(self.close, False, False, 0)
        # A speaker shows while the tab plays sound or is muted. A click mutes.
        self.audio = Gtk.EventBox()
        self.audio.set_visible_window(False)
        self.audio.set_size_request(15, 15)
        self.audio.set_valign(Gtk.Align.CENTER)
        self.audio_glyph = Glyph("speaker", 15, 8, "regular")
        self.audio.add(self.audio_glyph)
        # The slot has no_show_all, so show_all does not reach the glyph.
        # Show the glyph here. The slot alone then controls what shows.
        self.audio_glyph.show()
        self.audio.get_style_context().add_class("cruxx-audio")
        self.audio.set_no_show_all(True)
        self.audio.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.audio.connect("button-press-event", self._on_audio_press)
        box.pack_end(self.audio, False, False, 0)
        # A small note while the video of this tab floats in its own window.
        self.float_mark = Gtk.Label(label="floating")
        self.float_mark.get_style_context().add_class("cruxx-float-mark")
        self.float_mark.set_no_show_all(True)
        box.pack_end(self.float_mark, False, False, 0)
        self.add(box)
        track_press(self)
        self.connect("button-press-event", self._on_press)
        track_hover(self, self._on_hover)
        # "Show how far you have read": the fill is drawn on the row ground,
        # under the mark and the title. It is solid, so it must not cover them.
        self.connect("draw", self._draw_read)
        self.close.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self._shown = None
        self.show_all()
        self.update(False)

    def _on_hover(self, on):
        """The live row shows its address. Under the pointer it shows its title."""
        self._hover = bool(on)
        if self._live and self.win.store.settings["tabs_address"]:
            self.update(self._live)

    def set_icons(self, on):
        """Show only the mark (the strip of icons), or the mark and the title."""
        on = bool(on)
        if on == self.icons:
            return
        self.icons = on
        self.label.set_visible(not on)
        self.close.set_visible(not on)
        self.box.set_halign(Gtk.Align.CENTER if on else Gtk.Align.FILL)
        self.box.set_margin_start(0 if on else self._metrics["lead"])
        self.box.set_margin_end(0 if on else self._metrics["trail"])
        if on:
            self.num.set_visible(False)
        self._shown = None
        self.update(self._live)

    def _draw_read(self, widget, cr):
        """Fill the row from the left in proportion to how far the page is read.

        Upstream: Tab.swift:288-300 (ReadingFill), drawn over the wash of the live row
        and clipped to its round shape (Side.swift:2581-2588).
        """
        if self.fraction <= 0:
            return False
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        context = widget.get_style_context()
        color = context.get_color(widget.get_state_flags())
        # Draw the CSS ground first, then the fill, then the children.
        Gtk.render_background(context, cr, 0, 0, width, height)
        Gtk.render_frame(context, cr, 0, 0, width, height)
        cr.save()
        rounded_path(cr, 0, 0, width, height, 9)
        cr.clip()
        cr.rectangle(0, 0, width * self.fraction, height)
        # A solid colour: the ink blended over the row, not see-through.
        fill = blend(widget, color, READ_ALPHA)
        cr.set_source_rgba(fill.red, fill.green, fill.blue, 1)
        cr.fill()
        cr.restore()
        child = widget.get_child()
        if child is not None:
            widget.propagate_draw(child, cr)
        return True

    def set_number(self, number):
        """Show NUMBER (1 to 9) before the mark, or hide the number if it is 0."""
        self.num.set_visible(bool(number) and not self.icons)
        if number:
            self.num.set_text(str(number))

    def _on_close_press(self, _w, event):
        if event.button in (8, 9):
            return False
        if event.button == 1:
            self.win.close_tab(self.tab)
        return True

    def _on_audio_press(self, _w, event):
        if event.button in (8, 9):
            return False
        if event.button == 1:
            self.win.toggle_mute(self.tab)
        return True

    def _on_press(self, _w, event):
        if event.button in (8, 9):
            # The mouse buttons for the spaces. The pager takes them.
            return False
        if event.button == 1 and event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            self.start_rename()
        elif event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            if self.win.active is self.tab and self.win.store.settings[
                    "tabs_click_address_only"]:
                # The live row edits its address. No site card.
                self.win.focus_omnibox()
            elif self.win.active is self.tab and self._on_mark(event):
                # A click on the mark of the selected row opens the site card.
                self.win.open_site_card(self.tab)
            else:
                self.win.select_tab(self.tab)
        elif event.button == 2:
            self.win.close_tab(self.tab)
        elif event.button == 3:
            self.win.tab_menu(self.tab, event)
        return True

    def _on_mark(self, event):
        if not self.mark.get_visible():
            return False
        origin = self.mark.translate_coordinates(self, 0, 0)
        if origin is None:
            return False
        alloc = self.mark.get_allocation()
        return (origin[0] <= event.x <= origin[0] + alloc.width
                and origin[1] <= event.y <= origin[1] + alloc.height)

    def start_rename(self):
        """Show an entry in place of the title. Enter saves, Esc cancels."""
        if self._entry is not None:
            return
        entry = Gtk.Entry()
        entry.set_max_length(200)
        entry.set_text(self.tab.title)
        entry.connect("activate", lambda *_: self._finish(True))
        entry.connect("focus-out-event", lambda *_: self._finish(False) or False)
        entry.connect("key-press-event", self._on_entry_key)
        self._entry = entry
        self.label.hide()
        self.box.pack_start(entry, True, True, 0)
        self.box.reorder_child(entry, 1)
        entry.show()
        entry.grab_focus()

    def _on_entry_key(self, _entry, event):
        if event.keyval == Gdk.KEY_Escape:
            self._finish(False)
            return True
        return False

    def _finish(self, save):
        entry = self._entry
        if entry is None:
            return
        self._entry = None
        text = entry.get_text()
        self.box.remove(entry)
        self.label.show()
        if save:
            self.win.set_custom_title(self.tab, text)

    def update(self, live):
        tab = self.tab
        paired = self.win.pair_state(tab)
        settings = self.win.store.settings
        glyph = settings["glyph"]
        self._live = live
        address = (live and settings["tabs_address"] and not self._hover
                   and store.host_of(tab.url))
        shown = address or tab.title
        dim = bool(settings["tabs_sleep_dim"] and tab.asleep and not live)
        fraction = tab.read_fraction if live and settings["tabs_reading"] else 0.0
        if fraction != self.fraction:
            self.fraction = fraction
            self.queue_draw()
        state = (shown, tab.favicon, tab.url, live, tab.private, tab.blocked_popups,
                 paired, tab.floating, tab.playing, tab.muted, glyph, dim)
        if state == self._shown:
            return
        self._shown = state
        if self.label.get_text() != shown:
            self.label.set_text(shown)
        blank = not tab.url or tab.url == "about:blank"
        self.mark.set_visible(not blank)
        self.float_mark.set_visible(tab.floating and not self.icons)
        self.audio.set_visible((tab.playing or tab.muted) and not self.icons)
        self.audio_glyph.set_kind("speaker-muted" if tab.muted else "speaker")
        self.audio.set_tooltip_text("Unmute this tab" if tab.muted else "Mute this tab")
        # The mark dims in the mark, as for pins (Upstream: Icons.swift:792).
        self.mark.set_dim(dim)
        self.mark.set_content(tab.favicon if glyph == "icon" else None,
                              letter_for(tab.url, tab.title))
        context = self.get_style_context()
        for name, on in (("live", live), ("private", tab.private),
                         ("paired", bool(paired)), ("dim", dim)):
            (context.add_class if on else context.remove_class)(name)
        tip = tab.title + ("\n" + tab.url if tab.url else "")
        if self.get_tooltip_text() != tip:
            self.set_tooltip_text(tip)


class PinTile(Gtk.EventBox):
    """A pinned tab: a square with the favicon or a letter."""

    def __init__(self, win, tab, width, height):
        super().__init__()
        self.win = win
        self.tab = tab
        self.set_visible_window(True)
        self.set_size_request(width, height)
        make_source(self, win, tab)
        make_dest(self, win, True, tab, horizontal=True)
        self.get_style_context().add_class("cruxx-pin")
        self.mark = Mark(20 if width > PIN_SIZE and height > PIN_SIZE else 16)
        # The unread count hangs from the top right corner of the mark.
        self.badge = Gtk.Label()
        self.badge.get_style_context().add_class("cruxx-badge-pin")
        self.badge.set_halign(Gtk.Align.CENTER)
        self.badge.set_valign(Gtk.Align.CENTER)
        self.badge.set_margin_start(18)
        self.badge.set_margin_bottom(14)
        self.badge.set_no_show_all(True)
        overlay = Gtk.Overlay()
        overlay.add(self.mark)
        overlay.add_overlay(self.badge)
        overlay.set_overlay_pass_through(self.badge, True)
        # The speaker: the page plays sound or was muted. A click mutes it.
        # Upstream: SideIcons.swift CornerSpeaker, TabBar.swift (4c7cd29).
        self.speaker = Gtk.EventBox()
        self.speaker.set_visible_window(False)
        self.speaker.set_size_request(13, 13)
        self.speaker.set_halign(Gtk.Align.END)
        self.speaker.set_valign(Gtk.Align.END)
        self.speaker.set_margin_end(3)
        self.speaker.set_margin_bottom(3)
        self.speaker_glyph = Glyph("speaker", 13, 7, "regular")
        self.speaker.add(self.speaker_glyph)
        self.speaker_glyph.show()
        self.speaker.get_style_context().add_class("cruxx-audio")
        self.speaker.set_no_show_all(True)
        self.speaker.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.speaker.connect("button-press-event", self._on_speaker_press)
        overlay.add_overlay(self.speaker)
        self.add(overlay)
        track_press(self)
        self.connect("button-press-event", self._on_press)
        track_hover(self)
        self._shown = None
        self.show_all()
        self.update(False)

    def _on_speaker_press(self, _w, event):
        if event.button in (8, 9):
            return False
        if event.button == 1:
            self.win.toggle_mute(self.tab)
        return True

    def _on_press(self, _w, event):
        if event.button in (8, 9):
            return False
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if event.button == 1 and event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            if ctrl:
                return True
            # A pin that wandered goes home. A pin at home gets a new name.
            if not self.win.pin_go_home(self.tab):
                self.start_rename()
        elif event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            if ctrl:
                self.win.pin_ctrl_click(self.tab)
            else:
                self.win.select_tab(self.tab)
        elif event.button == 2:
            self.win.close_tab(self.tab)
        elif event.button == 3:
            self.win.tab_menu(self.tab, event)
        return True

    def start_rename(self):
        """Ask for a new title in a small popover."""
        popover = Gtk.Popover.new(self)
        entry = Gtk.Entry()
        entry.set_max_length(200)
        entry.set_text(self.tab.title)
        state = {"save": False}

        def activate(*_):
            state["save"] = True
            popover.popdown()

        def closed(*_):
            if state["save"]:
                self.win.set_custom_title(self.tab, entry.get_text())
            GLib.idle_add(popover.destroy)

        entry.connect("activate", activate)
        popover.connect("closed", closed)
        popover.set_border_width(6)
        popover.add(entry)
        entry.show()
        popover.popup()
        entry.grab_focus()

    def update(self, live):
        tab = self.tab
        settings = self.win.store.settings
        glyph = settings["glyph"]
        count = unread_count(tab.page_title) if settings["tabs_pin_counts"] else None
        state = (tab.title, tab.favicon, tab.url, live, tab.private, tab.floating,
                 tab.asleep, glyph, count, tab.playing, tab.muted)
        if state == self._shown:
            return
        self._shown = state
        self.speaker.set_visible(bool(tab.playing or tab.muted))
        self.speaker_glyph.set_kind("speaker-muted" if tab.muted else "speaker")
        self.speaker.set_tooltip_text("Unmute this tab" if tab.muted else "Mute this tab")
        self.mark.set_dim(tab.asleep)
        self.mark.set_content(tab.favicon if glyph == "icon" else None,
                              letter_for(tab.url, tab.title))
        if count is not None:
            self.badge.set_text(count)
        self.badge.set_visible(count is not None)
        context = self.get_style_context()
        (context.add_class if live else context.remove_class)("live")
        (context.add_class if tab.floating else context.remove_class)("floating")
        self.set_tooltip_text(tab.title + (" (floating)" if tab.floating else ""))


class PlayerRow(Gtk.EventBox):
    """What plays in another tab: its mark, title, a pause or play, and a cross.

    Upstream: Player.swift:114-164 (PlayerRow). A card's hairline, 9 px radius,
    the height of a tab row. A click on the row goes to the tab.
    """

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.tab = None
        self._shown = None
        self.set_visible_window(True)
        self.set_size_request(-1, ROW_HEIGHT)
        self.get_style_context().add_class("cruxx-player")
        self.set_tooltip_text("Go to the tab")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_press)
        track_hover(self, lambda _on: self._sync_cross())
        box = Gtk.Box(spacing=8)
        box.set_margin_start(10)
        box.set_margin_end(7)
        self.mark = Mark(15)
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.label.get_style_context().add_class("cruxx-title")
        self.cross = self._button("close", "Put away", lambda: self.tab.hand_pause())
        self.toggle = self._button("pause", "Pause", self._toggle)
        box.pack_start(self.mark, False, False, 0)
        box.pack_start(self.label, True, True, 0)
        box.pack_end(self.toggle, False, False, 0)
        box.pack_end(self.cross, False, False, 0)
        self.add(box)
        box.show_all()
        self.cross.set_no_show_all(True)
        self.cross.hide()

    def _button(self, kind, tip, act):
        eb = Gtk.EventBox()
        eb.set_visible_window(False)
        eb.set_size_request(15, 15)
        eb.set_valign(Gtk.Align.CENTER)
        eb.add(Glyph(kind, 15, 8 if kind == "close" else 10, "semibold" if kind == "close" else "regular"))
        eb.set_tooltip_text(tip)
        eb.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)

        def pressed(_w, event):
            if event.button == 1 and self.tab is not None:
                act()
                self.win.sync_player()
            return event.button != 8 and event.button != 9

        eb.connect("button-press-event", pressed)
        return eb

    def _toggle(self):
        if self.tab.stilled:
            self.tab.play_again()
        else:
            self.tab.still()

    def _sync_cross(self):
        hover = "hover" in [c for c in self.get_style_context().list_classes()]
        self.cross.set_visible(bool(self.tab and self.tab.stilled and hover))

    def _on_press(self, _w, event):
        if event.button == 1 and self.tab is not None:
            self.win.select_tab(self.tab)
        return event.button == 1

    def sync(self, tab):
        """Show TAB, or hide the row if TAB is None."""
        self.tab = tab
        self.set_visible(tab is not None)
        if tab is None:
            self._shown = None
            return
        settings = self.win.store.settings
        state = (tab.title, tab.favicon, tab.url, tab.stilled, settings["glyph"])
        if state == self._shown:
            return
        self._shown = state
        self.label.set_text(tab.title)
        self.mark.set_content(tab.favicon if settings["glyph"] == "icon" else None,
                              letter_for(tab.url, tab.title))
        self.toggle.get_child().set_kind("play" if tab.stilled else "pause")
        self.toggle.set_tooltip_text("Play" if tab.stilled else "Pause")
        self._sync_cross()


class KeepLine(Gtk.EventBox):
    """The line between what is kept and the tabs that come and go, with Clear at its end.

    Upstream: Side.swift:2656-2699 (KeepLine). 18 px high. Clear shows under the
    pointer and closes the loose tabs under the line. Pins stay.
    """

    HEIGHT = 18

    def __init__(self, win):
        super().__init__()
        self.set_visible_window(False)
        self.set_size_request(-1, self.HEIGHT)
        box = Gtk.Box(spacing=6)
        box.set_margin_start(10)
        box.set_margin_end(10)
        line = Gtk.Box()
        line.get_style_context().add_class("cruxx-divider")
        line.set_size_request(-1, 1)
        line.set_valign(Gtk.Align.CENTER)
        self.clear = Gtk.Button(label="Clear")
        self.clear.set_relief(Gtk.ReliefStyle.NONE)
        self.clear.get_style_context().add_class("cruxx-keep")
        self.clear.set_tooltip_text("Close the tabs under the line. Pins stay. "
                                    "Ctrl+Shift+T brings them back.")
        self.clear.set_no_show_all(True)
        self.clear.connect("clicked", lambda *_: win.clear_loose_tabs())
        box.pack_start(line, True, True, 0)
        box.pack_end(self.clear, False, False, 0)
        self.add(box)
        box.show_all()
        self.clear.hide()
        self.clears = False
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("enter-notify-event", lambda *_: self._hover(True))
        self.connect("leave-notify-event", self._on_leave)

    def _on_leave(self, _w, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self._hover(False)
        return False

    def _hover(self, on):
        self.clear.set_visible(bool(on and self.clears))


class NewRow(Gtk.EventBox):
    """The faded "New tab" row at the end of the list."""

    def __init__(self, win, wide):
        super().__init__()
        self.set_visible_window(True)
        context = self.get_style_context()
        context.add_class("cruxx-new")
        box = Gtk.Box(spacing=SIDE_ROW["gap"])
        box.set_halign(Gtk.Align.START if wide else Gtk.Align.CENTER)
        plus = Glyph("plus", 15, 10, "medium")
        box.pack_start(plus, False, False, 0)
        self.box = box
        self.wide = wide
        self.label = None
        if wide:
            self.set_size_request(-1, ROW_HEIGHT)
            box.set_margin_start(SIDE_ROW["lead"])
            self.label = Gtk.Label(label="New tab")
            box.pack_start(self.label, False, False, 0)
        else:
            self.set_size_request(TOP_PLUS_WIDTH, ROW_HEIGHT)
            self.set_tooltip_text("New tab")
        self.add(box)
        self.win = win
        make_dest(self, win, False, None)
        track_press(self)
        self.connect("button-press-event", self._on_press)
        track_hover(self)
        self.show_all()

    def set_icons(self, on):
        """Show only the plus (the strip of icons), or the plus and the words."""
        if self.label is None:
            return
        self.label.set_visible(not on)
        self.box.set_halign(Gtk.Align.CENTER if on else Gtk.Align.START)
        self.box.set_margin_start(0 if on else SIDE_ROW["lead"])
        self.set_tooltip_text("New tab" if on else None)

    def _on_press(self, _w, event):
        if event.button in (8, 9):
            return False
        if event.button == 1:
            self.win.open_tab()
        return True


def space_icon_widget(space, size=12):
    """Return the mark of SPACE: a symbolic icon if the theme has it, else a letter."""
    icon = space.icon
    if spaces.is_icon_name(icon):
        theme = Gtk.IconTheme.get_default()
        if theme is not None and theme.has_icon(icon):
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU)
            image.set_pixel_size(size)
            return image
        icon = spaces.clean_icon("", space.name)
    label = Gtk.Label(label=icon)
    return label


def _set_classes(widget, names, on_name):
    """Give WIDGET only the class ON_NAME out of NAMES (or none)."""
    context = widget.get_style_context()
    for name in names:
        if name != on_name:
            context.remove_class(name)
    if on_name:
        context.add_class(on_name)


TINTS = tuple("tint-%d" % i for i in range(1, len(spaces.COLOURS)))


def tint_of(space):
    return "tint-%d" % space.colour if space.colour else None


class SpaceDot(Gtk.EventBox):
    """One 26 by 26 button for the space on screen. A click opens the space menu.

    The mark turns over when the space changes: it slides sideways in the
    column, up or down in the strip.
    """

    SIZE = 26

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.set_visible_window(True)
        self.set_size_request(self.SIZE, self.SIZE)
        self.set_valign(Gtk.Align.CENTER)
        self.get_style_context().add_class("cruxx-spacedot")
        self.stack = Gtk.Stack()
        self.stack.set_transition_duration(220)
        self.stack.set_halign(Gtk.Align.CENTER)
        self.stack.set_valign(Gtk.Align.CENTER)
        self.stack.set_size_request(self.SIZE, self.SIZE)
        self.stack.connect("notify::transition-running", self._on_turned)
        self.add(self.stack)
        self.key = None
        self.index = 0
        self.turns = 0
        self.connect("button-press-event", self._on_press)
        track_hover(self)
        self.show_all()
        # The foot decides when the dot shows (the setting "One button per space").
        self.set_no_show_all(True)

    def sync(self, space, index, vertical):
        """Show SPACE. Turn the mark over if it is another space than before."""
        key = "%s-%s" % (space.id, space.icon)
        _set_classes(self, TINTS, tint_of(space))
        self.set_tooltip_text(
            "%s. Alt+1 to Alt+9, or two fingers %s over the tabs, switch space."
            % (space.name, "up or down" if vertical else "sideways"))
        if key == self.key:
            return
        first = self.key is None
        step = 1 if index >= self.index else -1
        self.key, self.index = key, index
        child = space_icon_widget(space)
        child.show()
        # A name is used once: the mark of the same space can come again before
        # the old one is gone.
        self.turns += 1
        self.stack.add_named(child, "%s-%d" % (key, self.turns))
        if vertical:
            kind = (Gtk.StackTransitionType.SLIDE_UP if step > 0
                    else Gtk.StackTransitionType.SLIDE_DOWN)
        else:
            kind = (Gtk.StackTransitionType.SLIDE_LEFT if step > 0
                    else Gtk.StackTransitionType.SLIDE_RIGHT)
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE if first else kind)
        # Upstream: Spaces.swift:943 (symbol swap easeOut 0.22 s).
        self.stack.set_transition_duration(motion.ms(220))
        self.stack.set_visible_child(child)
        if not self.stack.get_transition_running():
            self._drop_old()

    def _on_turned(self, stack, _pspec):
        if not stack.get_transition_running():
            self._drop_old()

    def _drop_old(self):
        """Remove the marks that are out of sight."""
        keep = self.stack.get_visible_child()
        for child in self.stack.get_children():
            if child is not keep:
                child.destroy()

    def _on_press(self, _w, event):
        if event.button in (1, 3):
            self.win.space_menu(event, self)
        return True


class SpaceButton(Gtk.EventBox):
    """The button of one space, for the setting "One button per space"."""

    SIZE = 26

    def __init__(self, win, index, space, current):
        super().__init__()
        self.win = win
        self.index = index
        self.set_visible_window(True)
        self.set_size_request(self.SIZE, self.SIZE)
        self.set_valign(Gtk.Align.CENTER)
        context = self.get_style_context()
        context.add_class("cruxx-spacebtn")
        if current:
            context.add_class("live")
            tint = tint_of(space)
            if tint:
                context.add_class(tint)
        mark = space_icon_widget(space, 11)
        mark.set_halign(Gtk.Align.CENTER)
        mark.set_valign(Gtk.Align.CENTER)
        self.add(mark)
        key = "Alt+%d" % (index + 1) if index < 9 else ""
        tip = ("%s (%s)" % (space.name, key)) if key else space.name
        self.set_tooltip_text(tip + (". Click for the space menu." if current else ""))
        self.connect("button-press-event", self._on_press, current)
        track_hover(self)
        self.show_all()

    def _on_press(self, _w, event, current):
        if event.button == 1 and not current:
            self.win.go_to_space(self.index)
        elif event.button in (1, 3):
            self.win.space_menu(event, self)
        return True


class SpaceFoot(Gtk.Box):
    """The dot, or one button for each space. It sits at the foot of the column."""

    def __init__(self, win, strip):
        super().__init__(spacing=2)
        self.win = win
        self.strip = strip
        self.dot = SpaceDot(win)
        self.buttons = []
        self._shown = None
        self._seen_id = None
        self.set_valign(Gtk.Align.CENTER)
        self.set_margin_start(6)
        self.pack_start(self.dot, False, False, 0)

    def set_icons(self, on):
        """In the strip of icons the foot has no side margin: the button stands alone."""
        self.set_margin_start(0 if on else 6)

    def anchor(self):
        """Return the widget that a popover or menu points at."""
        current = self.win.space_index
        if self.buttons and current < len(self.buttons):
            return self.buttons[current]
        return self.dot

    def sync(self, spaces_list, current, vertical, buttons_on):
        """Make the foot match the spaces. Do nothing if nothing changed."""
        space = spaces_list[current]
        state = (tuple((sp.id, sp.name, sp.icon, sp.colour) for sp in spaces_list),
                 current, vertical, buttons_on)
        if state == self._shown:
            return
        self._shown = state
        self.dot.sync(space, current, vertical)
        self.dot.set_visible(not buttons_on)
        for button in self.buttons:
            button.destroy()
        self.buttons = []
        if buttons_on:
            for index, item in enumerate(spaces_list):
                button = SpaceButton(self.win, index, item, index == current)
                self.pack_start(button, False, False, 0)
                self.buttons.append(button)
        if self._seen_id is not None and self._seen_id != space.id:
            self.strip.show_capsule(space.name)
        self._seen_id = space.id


class Helm(Gtk.Box):
    """A row of small buttons: fold the column, back, forward and reload.

    The column has one at its top and the top strip has one. The window gives
    the state with sync(). A button that can not act is grey.
    """

    def __init__(self, win, spacing=2):
        # Upstream: Design.swift:194,199 (4 px between the doors in the column,
        # 2 px in the top row) and Side.swift:2762 (26 px square button).
        super().__init__(spacing=spacing)
        self.win = win
        self.fold = self._button("fold", "Hide or show the tabs (Ctrl+S)", win.toggle_strip)
        self.back = self._button("back", "Back", win._back, lambda: win.show_history_list(True))
        self.forward = self._button("forward", "Forward", win._forward,
                                    lambda: win.show_history_list(False))
        self.reload = self._button("reload", "Reload", win.reload_or_stop)
        # Up here with "Buttons at the top": the foot doors that exist here.
        self.books = self._button("bookmark", "Bookmarks", win._toggle_bookmarks)
        self.loads = self._button("download", "Downloads", win._toggle_downloads)
        self.set_no_show_all(True)
        self.set_valign(Gtk.Align.CENTER)

    def _button(self, kind, tip, action, alt=None):
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_can_focus(False)
        button.get_style_context().add_class("cruxx-door")
        button.add(Glyph(kind, 26, 11, "medium"))
        button.set_tooltip_text(tip)
        button.connect("clicked", lambda *_: action())
        if alt is not None:
            # A right-click picks from the history (setting "swipe_history").
            button.connect("button-press-event",
                           lambda _b, e: e.button == 3 and (alt() or True))
        button.show_all()
        button.set_no_show_all(True)
        self.pack_start(button, False, False, 0)
        return button

    def sync(self, settings, can_back, can_forward, loading, icons, width=None):
        """Show the buttons that the settings keep. In the strip of icons only the fold button stays."""
        self.set_orientation(Gtk.Orientation.VERTICAL if icons else Gtk.Orientation.HORIZONTAL)
        self.fold.set_visible(bool(settings["sidebar_fold_button"]))
        self.back.set_visible(not settings["helm_back_hidden"] and not icons)
        self.forward.set_visible(not settings["helm_forward_hidden"] and not icons)
        self.reload.set_visible(not settings["helm_reload_hidden"] and not icons)
        self.back.set_sensitive(can_back)
        self.forward.set_sensitive(can_forward)
        glyph = self.reload.get_child()
        glyph.set_kind("close" if loading else "reload")
        self.reload.set_tooltip_text("Stop loading" if loading else "Reload")
        doors = [self.fold, self.back, self.forward, self.reload]
        up = bool(width and settings["sidebar_doors_up"] and not icons
                  and sidefold.doors_fit(width, sum(1 for b in doors if b.get_visible())))
        self.books.set_visible(up)
        self.loads.set_visible(up)
        self.set_visible(any(b.get_visible() for b in doors + [self.books, self.loads]))


class AddressEntry(Gtk.Entry):
    """The always-visible address entry (setting "Always show the address bar").

    It shows the address of the page. A click or focus shows the address field
    and its suggestion list (the same code as Ctrl+L), so Enter goes through the
    same omnibox. New code: upstream has no entry like it (AddressLine.swift is
    a line inside each tab row).
    """

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.set_editable(False)
        self.set_has_frame(False)
        self.set_placeholder_text("Search or enter address")
        self.set_valign(Gtk.Align.CENTER)
        self.get_style_context().add_class("cruxx-addr")
        self.set_no_show_all(True)
        self.connect("focus-in-event", self._used)
        self.connect("button-press-event", self._used)

    def _used(self, *_args):
        GLib.idle_add(self.win.address_entry_used)
        return False


class TabStrip:
    """Holds the left column and the top strip. Only one is shown."""

    def __init__(self, win, menu_button):
        self.win = win
        self.mode = "left"
        self.visible = True
        self.items = {}
        # Rows that slide shut before they go. See _remove.
        self.dying = []
        self.menu_button = menu_button
        self.spacebar = SpaceFoot(win, self)
        self._capsule_src = 0
        self._wash_css = ""
        self._wash_provider = None
        # The column: its width with the divider, if it shows only icons, and
        # if the user folded it to icons with Ctrl+S.
        self.width = SIDE_WIDTH
        self.icons = False
        self.folded = False
        self._drag = None
        self._drag_raw = None

        # Left column: scrolled list, then the settings button at the bottom.
        self.pins_flow = Gtk.FlowBox()
        self.pins_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pins_flow.set_homogeneous(True)
        self.pins_flow.set_column_spacing(PIN_GAP)
        self.pins_flow.set_row_spacing(PIN_GAP)
        self.pins_flow.set_min_children_per_line(1)
        self.pins_flow.set_max_children_per_line(
            sidefold.pins_per_line(SIDE_WIDTH, SIDE_PAD, PIN_SIZE, PIN_GAP))
        self.pins_flow.set_halign(Gtk.Align.START)
        self.pins_flow.set_valign(Gtk.Align.START)
        self.pins_flow.set_no_show_all(True)
        make_dest(self.pins_flow, win, True, None, horizontal=True)
        # The gap lies in the margin of each row. A row that slides shut takes it along.
        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        make_dest(self.rows_box, win, False, None)
        self.side_new = NewRow(win, True)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.column = column
        column.set_margin_start(SIDE_PAD)
        column.set_margin_end(SIDE_PAD)
        column.set_margin_top(12)
        column.set_margin_bottom(8)
        # Pins kept as rows, under the squares, and the line with Clear (setting "pins_list").
        self.listed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.listed_box.set_no_show_all(True)
        self.keep_line = KeepLine(win)
        self.keep_line.set_no_show_all(True)
        column.pack_start(self.pins_flow, False, False, 0)
        column.pack_start(self.listed_box, False, False, 0)
        column.pack_start(self.keep_line, False, False, 0)
        column.pack_start(self.rows_box, False, False, 0)
        self.left_scroll = Gtk.ScrolledWindow(vexpand=True)
        self.left_scroll.get_style_context().add_class("cruxx-scroll")
        self.left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.left_scroll.add(column)
        self.left_pager = Pager(self.left_scroll)
        self.left_foot = Gtk.Box()
        self.left_foot.set_margin_start(SIDE_PAD)
        self.left_foot.set_margin_bottom(SIDE_PAD)
        self.left_foot.set_margin_top(4)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        side.set_size_request(SIDE_WIDTH - 1, -1)
        side.get_style_context().add_class("cruxx-sidebar")
        self.side = side
        self.side_helm = Helm(win, 4)
        self.side_helm.set_margin_start(SIDE_PAD)
        self.side_helm.set_margin_top(8)
        side.pack_start(self.side_helm, False, False, 0)
        self.side_address = AddressEntry(win)
        self.side_address.set_margin_start(SIDE_PAD)
        self.side_address.set_margin_end(SIDE_PAD)
        self.side_address.set_margin_top(6)
        side.pack_start(self.side_address, False, False, 0)
        side.pack_start(self.left_pager, True, True, 0)
        # What plays in another tab, above the foot. Upstream: Player.swift.
        # One row for each tab that plays out of sight, the newest on top.
        # Upstream: Player.swift (Browser.players), commit 056958d.
        self.player_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.player_box.set_no_show_all(True)
        self.player_rows = []
        self.player_row = self._new_player_row()
        side.pack_start(self.player_box, False, False, 0)
        side.pack_start(self.left_foot, False, False, 0)
        # The name of a space shows for a moment over the foot, after a switch.
        self.capsule = Gtk.Label()
        self.capsule.get_style_context().add_class("cruxx-capsule")
        self.capsule.set_no_show_all(True)
        self.capsule.set_halign(Gtk.Align.START)
        self.capsule.set_valign(Gtk.Align.END)
        side_over = Gtk.Overlay()
        side_over.add(side)
        side_over.add_overlay(self.capsule)
        side_over.set_overlay_pass_through(self.capsule, True)
        # A thin handle at the inner edge of the column: drag it to set the width.
        self.grip = Gtk.EventBox()
        self.grip.set_visible_window(False)
        self.grip.set_size_request(GRIP_WIDTH, -1)
        self.grip.set_halign(Gtk.Align.END)
        self.grip.set_valign(Gtk.Align.FILL)
        self.grip.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.BUTTON1_MOTION_MASK)
        self.grip.connect("realize", self._on_grip_realize)
        self.grip.connect("button-press-event", self._on_grip_press)
        self.grip.connect("motion-notify-event", self._on_grip_motion)
        self.grip.connect("button-release-event", self._on_grip_release)
        side_over.add_overlay(self.grip)
        divider = Gtk.Box()
        divider.get_style_context().add_class("cruxx-divider")
        divider.set_size_request(1, -1)
        left_box = Gtk.Box()
        left_box.pack_start(side_over, False, False, 0)
        left_box.pack_start(divider, False, False, 0)
        # The column slides in and out when the user hides or shows it.
        self.left = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT,
                                 transition_duration=BAR_SLIDE_MS, reveal_child=True)
        # This box has no window of its own. It sees the pointer enter and leave
        # the column, for the setting "Hide the column until the pointer reaches the edge".
        self.left_events = Gtk.EventBox()
        self.left_events.set_visible_window(False)
        self.left_events.add(left_box)
        self.left.add(self.left_events)

        # Top strip: one scrolled row, then the settings button.
        self.top_box = Gtk.Box()
        self.top_box.set_margin_start(8)
        make_dest(self.top_box, win, False, None, horizontal=True)
        self.top_box.set_valign(Gtk.Align.CENTER)
        self.top_scroll = Gtk.ScrolledWindow(hexpand=True)
        self.top_scroll.get_style_context().add_class("cruxx-scroll")
        self.top_scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        self.top_scroll.add(self.top_box)
        self.top_pager = Pager(self.top_scroll, vertical=True)
        self.top_foot = Gtk.Box()
        self.top_foot.set_margin_end(8)
        self.top_foot.set_valign(Gtk.Align.CENTER)
        top_inner = Gtk.Box()
        top_inner.set_size_request(
            -1, COMPACT_HEIGHT if win.store.settings["tabs_compact"] else TOP_HEIGHT)
        self.top_inner = top_inner
        top_inner.get_style_context().add_class("cruxx-strip")
        top_inner.pack_start(self.top_pager, True, True, 0)
        top_inner.pack_start(self.top_foot, False, False, 0)
        self.top_helm = Helm(win)
        self.top_helm.set_margin_start(8)
        top_inner.pack_start(self.top_helm, False, False, 0)
        self.top_address = AddressEntry(win)
        self.top_address.set_margin_start(8)
        top_inner.pack_start(self.top_address, False, False, 0)
        self.top_capsule = Gtk.Label()
        self.top_capsule.get_style_context().add_class("cruxx-capsule")
        self.top_capsule.set_no_show_all(True)
        self.top_capsule.set_halign(Gtk.Align.END)
        self.top_capsule.set_valign(Gtk.Align.CENTER)
        top_over = Gtk.Overlay()
        top_over.add(top_inner)
        top_over.add_overlay(self.top_capsule)
        top_over.set_overlay_pass_through(self.top_capsule, True)
        self.top = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                transition_duration=BAR_SLIDE_MS, reveal_child=True)
        self.top.add(top_over)
        self.top_new = NewRow(win, False)
        self.top_new.set_valign(Gtk.Align.CENTER)
        self.top_new.set_halign(Gtk.Align.START)

        # Show the children first. Then the window may hide a whole part.
        self.left.show_all()
        self.top.show_all()
        for widget in (self.left, self.top):
            widget.set_no_show_all(True)
        self._apply_mode()

    @property
    def pager(self):
        """The pager of the mode that shows now."""
        return self.left_pager if self.mode == "left" else self.top_pager

    def attach_swipe(self, swipe):
        """Send the scroll events and the mouse buttons 8 and 9 to SWIPE.

        A scrolled window eats scroll events. Connect to it directly: a handler
        added with connect() runs before the class handler of the window.
        """
        for pager in (self.left_pager, self.top_pager):
            for widget in (pager.live, pager):
                widget.add_events(Gdk.EventMask.SMOOTH_SCROLL_MASK
                                  | Gdk.EventMask.SCROLL_MASK)
                widget.connect("scroll-event", swipe.on_scroll)
            pager.connect("button-press-event", swipe.on_button)

    # the pages of the other spaces, for the swipe
    def _page_box(self, left):
        box = Gtk.Box(orientation=(Gtk.Orientation.VERTICAL if left
                                   else Gtk.Orientation.HORIZONTAL))
        if left:
            pad = ICON_PAD if self.icons else SIDE_PAD
            box.set_spacing(10)
            box.set_margin_start(pad)
            box.set_margin_end(pad)
            box.set_margin_top(12)
            box.set_valign(Gtk.Align.START)
        else:
            box.set_margin_start(8)
            box.set_valign(Gtk.Align.CENTER)
        return box

    @staticmethod
    def _inert(box):
        """Wrap BOX in a layer that takes every event: a preview does nothing."""
        layer = Gtk.EventBox()
        layer.set_visible_window(False)
        layer.set_above_child(True)
        layer.add(box)
        return layer

    def build_page(self, index):
        """Return a preview of the tabs of space INDEX, as the strip draws them."""
        win = self.win
        space = win.spaces[index]
        tabs = win.shown_tabs_for(index)
        left = self.mode == "left"
        box = self._page_box(left)
        pins = [t for t in tabs if t.pinned]
        rest = [t for t in tabs if not t.pinned]
        made = []
        if left:
            if pins:
                flow = Gtk.FlowBox()
                flow.set_selection_mode(Gtk.SelectionMode.NONE)
                flow.set_homogeneous(True)
                flow.set_column_spacing(PIN_GAP)
                flow.set_row_spacing(PIN_GAP)
                flow.set_min_children_per_line(1)
                flow.set_max_children_per_line(self.pins_per_line())
                flow.set_halign(Gtk.Align.START)
                flow.set_valign(Gtk.Align.START)
                for tab in pins:
                    tile = PinTile(win, tab, pin_size(win.store.settings), pin_size(win.store.settings))
                    made.append((tile, tab is space.active))
                    flow.add(tile)
                box.pack_start(flow, False, False, 0)
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for tab in rest:
                row = TabRow(win, tab, SIDE_ROW)
                row.set_margin_bottom(ROW_GAP)
                row.set_icons(self.icons)
                made.append((row, tab is space.active))
                rows.pack_start(row, False, False, 0)
            new = NewRow(win, True)
            new.set_icons(self.icons)
            rows.pack_start(new, False, False, 0)
            box.pack_start(rows, False, False, 0)
        else:
            for tab in pins:
                tile = PinTile(win, tab, TOP_PIN_WIDTH, ROW_HEIGHT)
                tile.set_margin_end(ROW_GAP)
                tile.set_valign(Gtk.Align.CENTER)
                made.append((tile, tab is space.active))
                box.pack_start(tile, False, False, 0)
            for tab in rest:
                row = TabRow(win, tab, TOP_ROW, TAB_WIDTH)
                row.set_valign(Gtk.Align.CENTER)
                row.set_margin_end(ROW_GAP)
                made.append((row, tab is space.active))
                box.pack_start(row, False, False, 0)
            new = NewRow(win, False)
            new.set_valign(Gtk.Align.CENTER)
            box.pack_start(new, False, False, 0)
        layer = self._inert(box)
        # Show everything first. Then let each row hide what a live row hides
        # (the mark of a blank tab), so a preview looks like the real list.
        layer.show_all()
        for widget, live in made:
            widget._shown = None
            widget.update(live)
        return layer

    def build_new_page(self):
        """Return the page "New space": a plus mark and the words."""
        left = self.mode == "left"
        box = Gtk.Box(orientation=(Gtk.Orientation.VERTICAL if left
                                   else Gtk.Orientation.HORIZONTAL), spacing=8)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER if not left else Gtk.Align.START)
        if left:
            box.set_margin_top(80)
        plus = Glyph("plus", 26, 12, "medium")
        plus.get_style_context().add_class("cruxx-newpage")
        label = Gtk.Label(label="New space")
        label.get_style_context().add_class("cruxx-newpage")
        box.pack_start(plus, False, False, 0)
        box.pack_start(label, False, False, 0)
        layer = self._inert(box)
        layer.show_all()
        return layer

    def set_wash(self, look):
        """Give the window the class of the space colour. The column wears it.

        LOOK is a Space, a colour index, or None. A gradient, or a colour with
        a strength above subtle, adds the class "space-look" and one rule from
        spacegrad.wash_css, in a provider of its own. The rule is drawn once
        and nothing moves while it stays.
        """
        context = self.win.get_style_context()
        for index in range(1, len(spaces.COLOURS)):
            context.remove_class("space-%d" % index)
        gradient, strength = None, "subtle"
        if isinstance(look, spaces.Space):
            colour, gradient, strength = look.colour, look.gradient, look.strength
        else:
            colour = spaces.clean_colour(look)
        if colour and not (gradient and spacegrad.clean_gradient(gradient)):
            context.add_class("space-%d" % colour)
        dark = self.win.colors.get("mode") != "light"
        uri = None
        if gradient and gradient.get("grain"):
            path = glass.make_grain(store.cache_dir(), spacegrad.grain_step(strength))
            if path:
                uri = glass.safe_uri(GLib.filename_to_uri(path, None))
        css = spacegrad.wash_css(gradient, spaces.colour_hex(colour) if colour else None,
                                 strength, dark, uri)
        if css == self._wash_css:
            return
        self._wash_css = css
        screen = Gdk.Screen.get_default()
        if self._wash_provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, self._wash_provider)
            self._wash_provider = None
        if css:
            provider = Gtk.CssProvider()
            try:
                provider.load_from_data(css.encode("utf-8"))
            except GLib.Error:
                return
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self._wash_provider = provider
        (context.add_class if css else context.remove_class)("space-look")

    def show_capsule(self, name):
        """Show the name of a space for 1.4 s over the foot. Fade in and out."""
        capsule = self.capsule if self.mode == "left" else self.top_capsule
        capsule.set_text(name)
        if self.mode == "left":
            # Above the dot: the foot margin, the settings button and the gap.
            capsule.set_margin_start(SIDE_PAD + 26 + 6)
            capsule.set_margin_bottom(SIDE_PAD + 30)
        else:
            capsule.set_margin_end(8 + 26 + 4)
        if self._capsule_src:
            GLib.source_remove(self._capsule_src)
        motion.fade(capsule, True)
        self._capsule_src = GLib.timeout_add(1400, self._hide_capsule, capsule)

    def _hide_capsule(self, capsule):
        self._capsule_src = 0
        motion.fade(capsule, False)
        return False

    # mode and visibility
    def set_mode(self, mode):
        if mode == self.mode:
            return
        swipe = getattr(self.win, "swipe", None)
        if swipe is not None:
            swipe.reset()
        self.mode = mode
        for entry in list(self.items.values()):
            entry.holder.destroy()
        for slot in self.dying:
            slot.destroy()
        self.items.clear()
        self.dying.clear()
        self._apply_mode()

    def set_visible(self, visible):
        animate = visible != self.visible
        self.visible = visible
        self._apply_mode(animate)

    def _slide(self, revealer, on, animate):
        """Open or close REVEALER. Slide only if ANIMATE is true and the setting allows."""
        slide = animate and self.win.store.settings["sidebar_slides"]
        revealer.set_transition_duration(motion.ms(BAR_SLIDE_MS) if slide else 0)
        revealer.set_reveal_child(on)

    def set_compact(self, on):
        """Make the top strip shorter (setting "Shorter tab bar")."""
        self.top_inner.set_size_request(-1, COMPACT_HEIGHT if on else TOP_HEIGHT)

    # the column: width, strip of icons, handle
    def pins_per_line(self):
        pad = ICON_PAD if self.icons else SIDE_PAD
        return sidefold.pins_per_line(self.width, pad, pin_size(self.win.store.settings), PIN_GAP)

    def set_folded(self, folded):
        """Fold the column to the strip of icons (Ctrl+S with that setting), or unfold it."""
        self.folded = bool(folded)
        self.apply_column()

    def apply_column(self):
        """Give the column the width and the look that the settings and the fold ask for."""
        settings = self.win.store.settings
        if self.mode != "left":
            width, icons = SIDE_WIDTH, False
        elif self.folded:
            width, icons = sidefold.ICON_WIDTH, True
        else:
            width, icons = sidefold.resolve_width(settings["sidebar_width"],
                                                  settings["sidebar_narrow_icons"])
        self.set_column(width, icons)

    def set_column(self, width, icons):
        """Set the width (with the divider line) and the icons look of the column."""
        if width != self.width:
            self.width = width
            self.side.set_size_request(width - 1, -1)
            if getattr(self, "_helm_state", None):
                self.sync_helm(*self._helm_state)
        flipped = icons != self.icons
        self.icons = icons
        self.pins_flow.set_max_children_per_line(self.pins_per_line())
        self.grip.set_visible(self.mode == "left" and not self.folded)
        if not flipped:
            return
        pad = ICON_PAD if icons else SIDE_PAD
        for widget in (self.column,):
            widget.set_margin_start(pad)
            widget.set_margin_end(pad)
        self.left_foot.set_margin_start(pad)
        self.left_foot.set_orientation(Gtk.Orientation.VERTICAL if icons
                                       else Gtk.Orientation.HORIZONTAL)
        self.left_foot.set_spacing(4 if icons else 0)
        self.spacebar.set_icons(icons)
        for widget in self.items.values():
            if isinstance(widget, TabRow):
                widget.set_icons(icons)
        self.side_new.set_icons(icons)
        bar = getattr(self.win, "bm_side", None)
        if bar is not None:
            bar.refresh()
        self.spacebar._shown = None
        self.win.refresh()
        self.win.sync_helm()

    def _on_grip_realize(self, grip):
        window = grip.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(grip.get_display(), "col-resize"))

    def _on_grip_press(self, _grip, event):
        if event.button != 1:
            return False
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            # Upstream: Side.swift:491-495. A double click puts the width back.
            self._drag = None
            self.win.set_option("sidebar_width", sidefold.DEFAULT_WIDTH)
            self.apply_column()
            return True
        # Upstream: Side.swift:470. Taken from the strip, as if a little short of
        # the line: a short pull brings the titles back.
        start = sidefold.NARROW_LINE - sidefold.STRIP_PULL if self.icons else self.width
        self._drag = (event.x_root, start)
        self._drag_raw = None
        return True

    def _on_grip_motion(self, _grip, event):
        if self._drag is not None:
            self.drag_to(self._drag[1] + event.x_root - self._drag[0])
        return True

    def _on_grip_release(self, _grip, event):
        if event.button == 1 and self._drag is not None:
            self.end_drag()
        return True

    def drag_to(self, raw):
        """The handle is dragged to RAW px. Follow it. Snap to the icons if the setting asks."""
        self._drag_raw = sidefold.clean_width(raw)
        width, icons = sidefold.resolve_width(
            raw, self.win.store.settings["sidebar_narrow_icons"])
        self.set_column(width, icons)

    def end_drag(self):
        """The handle is let go. Keep the width."""
        raw, self._drag, self._drag_raw = self._drag_raw, None, None
        if raw is not None:
            self.win.set_option("sidebar_width", raw)

    def _new_player_row(self):
        row = PlayerRow(self.win)
        row.set_no_show_all(True)
        row.set_margin_start(SIDE_PAD)
        row.set_margin_end(SIDE_PAD)
        self.player_box.pack_start(row, False, False, 0)
        self.player_rows.append(row)
        return row

    def sync_player(self, tab):
        """Show one player row for each tab that plays out of sight.

        TAB is the newest of them, or None. The strip asks the window for the
        whole list, so the call sites stay as they are.
        """
        win = self.win
        if tab is None:
            tabs = []
        else:
            tabs = win.sounding.pick_all(win.shown_tabs(), win.visible_tabs(),
                                         win.store.settings["sidebar_player"]) or [tab]
        while len(self.player_rows) < len(tabs):
            self._new_player_row()
        for index, row in enumerate(self.player_rows):
            row.sync(tabs[index] if index < len(tabs) else None)
        self.player_box.set_visible(bool(tabs))
        self.player_box.set_margin_top(4 if tabs else 0)

    def sync_helm(self, can_back, can_forward, loading):
        """Match both rows of buttons to the settings and to the page in front."""
        settings = self.win.store.settings
        self._helm_state = (can_back, can_forward, loading)
        for helm in (self.side_helm, self.top_helm):
            helm.sync(settings, can_back, can_forward, loading,
                      helm is self.side_helm and self.icons,
                      self.width if helm is self.side_helm else None)

    def sync_address(self, shown, width, text):
        """Show or hide the address entries, set the top width and the text."""
        self.side_address.set_visible(shown and not self.icons)
        self.top_address.set_visible(shown)
        self.top_address.set_size_request(sidefold.clean_address_width(width) or sidefold.ADDRESS_DEFAULT, -1)
        for entry in (self.side_address, self.top_address):
            if entry.get_text() != text:
                entry.set_text(text)

    def place_top_helm(self, left):
        """Put the buttons at the left end of the top strip, or before its right end."""
        box = self.top_inner
        helm = self.top_helm
        box.reorder_child(self.top_address, 0)
        box.reorder_child(helm, 0 if left else 2)
        helm.set_margin_start(8 if left else 4)
        helm.set_margin_end(0 if left else 4)
        # The address entry goes before the tabs, after the buttons when they are on the left.
        box.reorder_child(self.top_address, 1 if left else 0)

    def rebuild(self):
        """Throw away every row. The next sync makes them again (a row reads its size once)."""
        swipe = getattr(self.win, "swipe", None)
        if swipe is not None:
            swipe.reset()
        for entry in list(self.items.values()):
            entry.holder.destroy()
        for slot in self.dying:
            slot.destroy()
        self.items.clear()
        self.dying.clear()

    def _apply_mode(self, animate=False):
        left = self.mode == "left"
        self.left.set_visible(left)
        self.top.set_visible(not left)
        self._slide(self.left, self.visible, animate and left)
        self._slide(self.top, self.visible, animate and not left)
        foot = self.left_foot if left else self.top_foot
        button = self.menu_button
        for widget in (button, self.spacebar):
            parent = widget.get_parent()
            if parent is not foot:
                if parent is not None:
                    parent.remove(widget)
                foot.pack_start(widget, False, False, 0)
                widget.show_all()
        button.set_direction(Gtk.ArrowType.UP if left else Gtk.ArrowType.DOWN)

    def drag_zone(self, on):
        """Show an empty pin area while a tab is dragged, so it can be pinned."""
        if on:
            self.pins_flow.set_size_request(-1, pin_size(self.win.store.settings))
            self.pins_flow.set_visible(True)
        else:
            self.pins_flow.set_size_request(-1, -1)
            self.pins_flow.set_visible(bool(self.pins_flow.get_children()))

    # content
    def sync(self, tabs, active, animate=False):
        """Make the rows match TABS. Reuse the widgets that exist.

        If ANIMATE is true, a new row slides open and a closed row slides shut.
        """
        left = self.mode == "left"
        for tab in list(self.items):
            row = self.items[tab]
            if tab not in tabs or row.pin_state != self._kind(tab, left):
                del self.items[tab]
                self._remove(row, animate and tab not in tabs)
        pins, rest, fresh, listed = [], [], [], []
        for tab in tabs:
            if tab not in self.items:
                if tab.pinned and not self._kind(tab, left)[1]:
                    widget = (PinTile(self.win, tab, pin_size(self.win.store.settings),
                                      pin_size(self.win.store.settings)) if left
                              else PinTile(self.win, tab, TOP_PIN_WIDTH, ROW_HEIGHT))
                    widget.holder = widget
                else:
                    widget = (TabRow(self.win, tab, SIDE_ROW) if left
                              else TabRow(self.win, tab, TOP_ROW, TAB_WIDTH))
                    widget.holder = self._make_slot(widget, left, animate)
                    if animate:
                        fresh.append(widget.holder)
                if not left:
                    widget.set_valign(Gtk.Align.CENTER)
                    widget.set_margin_end(ROW_GAP)
                elif not tab.pinned or self._kind(tab, left)[1]:
                    widget.set_margin_bottom(ROW_GAP)
                    widget.set_icons(self.icons)
                widget.pin_state = self._kind(tab, left)
                self.items[tab] = widget
            if tab.pinned and self._kind(tab, left)[1]:
                listed.append(self.items[tab])
            else:
                (pins if tab.pinned else rest).append(self.items[tab])
        if left:
            self._place_flow(pins)
            self._place_box(self.listed_box, self._folder_lines(listed, active))
            self._place_box(self.rows_box, self._group_lines(rest, active) + [self.side_new])
            self.pins_flow.set_visible(bool(pins))
            self.listed_box.set_visible(bool(listed))
            # The line shows with pins kept and tabs that come and go.
            # Upstream: Side.swift:1086 (showsLine).
            loose = [t for t in tabs if not t.pinned and t.url and t.url != "about:blank"]
            self.keep_line.clears = bool(loose)
            self.keep_line.set_visible(bool(self.win.store.settings["pins_list"]
                                            and (pins or listed) and (listed or loose)))
        else:
            self._place_box(self.top_box, [w.holder for w in pins + rest] + [self.top_new])
        for slot in fresh:
            GLib.idle_add(self._open_slot, slot)
        self.update_all(active)

    def _folder_lines(self, listed, active):
        """Return the widgets of the pinned rows in folder order, with the headings.

        Upstream: BrowserPinFolders.swift:46 (pinRowLines). Only with the
        settings pins_list and pins_folders and at least one folder. A pin of
        another space (shown in every space) is at the top.
        """
        win = self.win
        folders = win.space.folders if win.store.settings["pins_folders"] else []
        if not hasattr(self, "folder_rows"):
            self.folder_rows = {}
        folders = pinfolders.sanitized(folders)
        by_tab = {w.tab: w for w in listed}
        mine = set(win.space.tabs)
        order = pinfolders.lines(
            [(t, t.folder if t in mine else "") for t in by_tab], folders,
            active if active in by_tab else None)
        out, used = [], set()
        for kind, what, depth in order:
            if kind == "folder":
                row = self.folder_rows.get(what["id"])
                if row is None:
                    row = self.folder_rows[what["id"]] = FolderRow(win, what["id"], ROW_HEIGHT)
                row.update(what, depth)
                row.set_margin_bottom(ROW_GAP)
                used.add(what["id"])
                out.append(row)
            else:
                by_tab[what].set_margin_start(depth * INDENT)
                out.append(by_tab[what].holder)
        for key in [k for k in self.folder_rows if k not in used]:
            self.folder_rows.pop(key).destroy()
        if not order:
            return [w.holder for w in listed]
        return out

    def _group_lines(self, rest, active):
        """Return the widgets of the loose rows, with a heading before each group.

        Upstream: TabGroups.swift (GroupHeading). A folded group hides its
        rows, except the one in front.
        """
        if not hasattr(self, "group_rows"):
            self.group_rows = {}
        groups = self.win.space.groups
        by_tab = {w.tab: w for w in rest}
        used, out = set(), []
        for kind, what in tabgroups.lines(list(by_tab), groups, active):
            if kind == "group":
                row = self.group_rows.get(what["id"])
                if row is None:
                    row = self.group_rows[what["id"]] = GroupRow(self.win, what["id"], ROW_HEIGHT)
                row.update(what)
                row.set_margin_bottom(ROW_GAP)
                used.add(what["id"])
                out.append(row)
            else:
                out.append(by_tab[what].holder)
        for key in [k for k in self.group_rows if k not in used]:
            self.group_rows.pop(key).destroy()
        return out

    def _kind(self, tab, left):
        """Return (pinned, shown as a row). A row only in the column, with the setting on."""
        return (tab.pinned, bool(tab.pinned and tab.listed and left
                                 and self.win.store.settings["pins_list"]))

    def _make_slot(self, row, left, closed):
        """Put ROW in a revealer. It starts shut if CLOSED is true."""
        slot = Gtk.Revealer(
            transition_type=(Gtk.RevealerTransitionType.SLIDE_DOWN if left
                             else Gtk.RevealerTransitionType.SLIDE_RIGHT),
            transition_duration=0, reveal_child=not closed)
        slot.add(row)
        slot.show()
        return slot

    def _open_slot(self, slot):
        """Slide a new row open. Do nothing if the row went already."""
        if slot in self.dying or slot.get_parent() is None:
            return False
        slot.set_transition_duration(motion.ms(ROW_SLIDE_MS))
        slot.set_reveal_child(True)
        return False

    def _remove(self, row, slide):
        """Remove ROW. If SLIDE is true and it shows, slide it shut first."""
        holder = row.holder
        if holder is row or not slide or not holder.get_mapped() or not motion.ms(ROW_SLIDE_MS):
            holder.destroy()
            return
        self.dying.append(holder)
        holder.set_sensitive(False)
        holder.connect("notify::child-revealed", self._on_shut)
        holder.set_transition_duration(motion.ms(ROW_SLIDE_MS))
        holder.set_reveal_child(False)

    def _on_shut(self, slot, _pspec):
        if not slot.get_child_revealed():
            if slot in self.dying:
                self.dying.remove(slot)
            slot.destroy()

    def _place_box(self, box, widgets):
        widgets = list(widgets)
        # A row that slides shut keeps its place until it is gone.
        old = box.get_children()
        for slot in sorted((d for d in self.dying if d in old), key=old.index):
            widgets.insert(sum(1 for child in old[:old.index(slot)] if child in widgets), slot)
        for index, widget in enumerate(widgets):
            if widget.get_parent() is not box:
                box.pack_start(widget, False, False, 0)
            box.reorder_child(widget, index)
        for child in box.get_children():
            if child not in widgets:
                box.remove(child)

    def _place_flow(self, widgets):
        wanted = list(widgets)
        current = [child.get_child() for child in self.pins_flow.get_children()]
        if current == wanted:
            return
        for child in self.pins_flow.get_children():
            inner = child.get_child()
            # A destroyed tile leaves an empty child. Remove that too.
            if inner is not None:
                child.remove(inner)
            self.pins_flow.remove(child)
        for widget in wanted:
            self.pins_flow.add(widget)
        self.pins_flow.show_all()
        for child in self.pins_flow.get_children():
            child.set_can_focus(False)

    def show_numbers(self, numbers):
        """Show the key numbers on the rows. NUMBERS maps a tab to 1 to 9, or is empty."""
        for tab, widget in self.items.items():
            if isinstance(widget, TabRow):
                widget.set_number(numbers.get(tab, 0))

    def update_all(self, active):
        for tab, widget in self.items.items():
            widget.update(tab is active)
        if active in self.items:
            GLib.idle_add(self._reveal, self.items[active])

    def update(self, tab, active):
        """Update the row of TAB in place."""
        widget = self.items.get(tab)
        if widget is not None:
            widget.update(tab is active)

    def _reveal(self, widget):
        scroll = self.left_scroll if self.mode == "left" else self.top_scroll
        widget = widget.holder
        alloc = widget.get_allocation()
        if self.mode == "left":
            if widget.get_parent() is self.rows_box:
                moved = widget.translate_coordinates(self.rows_box.get_parent(), 0, 0)
                if moved is not None:
                    scroll.get_vadjustment().clamp_page(moved[1], moved[1] + alloc.height)
        else:
            scroll.get_hadjustment().clamp_page(alloc.x, alloc.x + alloc.width)
        return False
