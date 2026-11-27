"""Main window: tab strip, stack of WebViews, omnibox and side panels."""

import logging
import os
import time

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2  # noqa: E402

from . import (capture, cleanlink, floatvideo, histhold, keymap, linkroutes, little, memory, motion, omnibox,  # noqa: E402
               pinfolders, pins, player, popups, power, privacy, reorder, security, shortcuts, sidefold, sitestyles, sleep, spacegrad, spaces, store, tabgroups, tabmenu,
               tabplace, theme, webmail)
from .bookmarkbar import BookmarkBar  # noqa: E402
from .sidepanel import SitePanel  # noqa: E402
from .downloadbutton import DownloadsButton, may_open  # noqa: E402
from . import spelllang  # noqa: E402
from .forms import confirm  # noqa: E402
from . import passwords as passwords_mod  # noqa: E402
from .addressbar import (AddressPrompt, field_spot,  # noqa: E402
                         SwitcherPrompt)
from .sidebar import TabStrip, drop_targets  # noqa: E402
from .spacepop import SpacePopover  # noqa: E402
from .spaceswipe import SpaceSwipe  # noqa: E402
from .tabswitch import TabSwitcher  # noqa: E402
from .tab import Tab, js_call, read_resource, rgba  # noqa: E402
from .wallview import WallView  # noqa: E402
from .widgets import Glyph, rounded_path  # noqa: E402

log = logging.getLogger(__name__)
CLOSED_CAP = 25
UNDO_FOCUS_GRACE_S = 0.5
# Settings that the link-click script of a tab reads. See Tab.click_config.
CLICK_KEYS = ("privacy_click_ids", "privacy_https_first", "links_option_split",
              "pins_links_new_tab", "peek_modifier", "split_enabled")
# Link bubble: fade 0.12 s and hide delay 0.12 s (StatusLine.swift:150,157).
STATUS_HIDE_MS = motion.FADE_SHORT_MS
STATUS_FADE_S = motion.FADE_SHORT_MS / 1000
ZOOM_STEP = 0.1
TOAST_MS = 2200
ESC_TWICE_S = 3.0
HYPR_DELAY_MS = 300
PEEK_SHARE = 0.8

PERMISSION_KINDS = (
    (WebKit2.GeolocationPermissionRequest, "geolocation"),
    (WebKit2.NotificationPermissionRequest, "notifications"),
    (WebKit2.ClipboardPermissionRequest, "clipboard"),
    (WebKit2.DeviceInfoPermissionRequest, "device info"),
    (WebKit2.MediaKeySystemPermissionRequest, "protected media"),
    (WebKit2.WebsiteDataAccessPermissionRequest, "cross-site cookies"),
)

# Kinds that are never saved. They are too broad to be a clear user choice.
NEVER_REMEMBER = ("this permission", "camera or microphone")


def _configure_context(ctx):
    """Harden and tune a WebContext. Sandbox first."""
    memory.apply(WebKit2)
    ctx.set_sandbox_enabled(True)
    ctx.set_process_model(WebKit2.ProcessModel.MULTIPLE_SECONDARY_PROCESSES)
    ctx.set_cache_model(WebKit2.CacheModel.WEB_BROWSER)
    return ctx


def create_persistent_context(data=None, cache=None):
    """Build a hardened context that keeps its data in DATA and its cache in CACHE.

    The default is the main web store. A space with its own sign-ins passes
    the directories of its own store (see store.space_store_dirs).
    """
    data = data or os.path.join(store.data_dir(), "web")
    cache = cache or os.path.join(store.cache_dir(), "web")
    store.make_private_dir(data)
    store.make_private_dir(cache)
    manager = WebKit2.WebsiteDataManager(
        base_data_directory=data, base_cache_directory=cache)
    manager.set_itp_enabled(True)
    cookies = manager.get_cookie_manager()
    cookies.set_accept_policy(WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)
    cookies.set_persistent_storage(
        os.path.join(data, "cookies.sqlite"), WebKit2.CookiePersistentStorage.SQLITE)
    ctx = WebKit2.WebContext.new_with_website_data_manager(manager)
    _configure_context(ctx)
    if hasattr(ctx, "set_favicon_database_directory"):
        icons = os.path.join(data, "favicons")
        store.make_private_dir(icons)
        ctx.set_favicon_database_directory(icons)
    return ctx


def create_ephemeral_context():
    ctx = _configure_context(WebKit2.WebContext.new_ephemeral())
    manager = ctx.get_website_data_manager()
    manager.set_itp_enabled(True)
    manager.get_cookie_manager().set_accept_policy(
        WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)
    return ctx


def media_kinds(request):
    """Return the kind names for a user-media request.

    Use the separate camera, microphone and screen kinds. If WebKit has no
    function to tell them apart, return one combined kind that is never saved.
    """
    tests = (("microphone", "user_media_permission_is_for_audio_device"),
             ("camera", "user_media_permission_is_for_video_device"),
             ("screen", "user_media_permission_is_for_display_device"))
    if not all(hasattr(WebKit2, fn) for _name, fn in tests):
        return ["camera or microphone"]
    kinds = [name for name, fn in tests if getattr(WebKit2, fn)(request)]
    return kinds or ["camera or microphone"]


class Panel(Gtk.Revealer):
    """Side panel for history, bookmarks and downloads."""

    def __init__(self, win):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.win = win
        self.mode = None
        self._timer = 0
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("cruxx-panel")
        box.set_size_request(320, -1)
        box.set_border_width(8)
        self.title = Gtk.Label(xalign=0)
        self.search = Gtk.SearchEntry()
        self.search.connect("search-changed", lambda *_: self.populate())
        self.list = Gtk.ListBox()
        self.list.connect("row-activated", self._activated)
        self.list.connect("key-press-event", self._key)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.list)
        self.clear = Gtk.Button(label="Clear history")
        self.clear.connect("clicked", self._clear)
        for widget in (self.title, self.search, scroll, self.clear):
            box.pack_start(widget, widget is scroll, True, 0)
        self.add(box)
        box.show_all()

    def toggle(self, mode):
        if self.get_reveal_child() and self.mode == mode:
            self.close()
            return
        self.mode = mode
        self.set_transition_duration(motion.ms(motion.FOLD_OUT_MS))
        self.title.set_text(mode.capitalize())
        self.clear.set_visible(mode == "history")
        self.search.set_text("")
        self.set_reveal_child(True)
        self.populate()
        self.search.grab_focus()

    def close(self):
        self.set_transition_duration(motion.ms(motion.FOLD_IN_MS))
        self.set_reveal_child(False)

    def is_open(self):
        return self.get_reveal_child()

    def schedule(self):
        """Refresh a download list at most four times a second."""
        if self.mode == "downloads" and self.is_open() and not self._timer:
            self._timer = GLib.timeout_add(250, self._tick)

    def _tick(self):
        self._timer = 0
        self.populate()
        return False

    def populate(self):
        for child in self.list.get_children():
            child.destroy()
        needle = self.search.get_text().strip().lower()
        if self.mode == "downloads":
            for item in reversed(self.win.downloads):
                if needle in item["name"].lower():
                    self._add_download(item)
        else:
            if self.mode == "history":
                items = sorted(self.win.store.history, key=lambda e: -e["last"])
            else:
                items = self.win.store.bookmarks
            shown = 0
            for entry in items:
                if needle and needle not in (entry["title"] + " " + entry["url"]).lower():
                    continue
                self._add_entry(entry)
                shown += 1
                if shown >= 500:
                    break
        self.list.show_all()

    def _add_entry(self, entry):
        row = Gtk.ListBoxRow()
        row.url = entry["url"]
        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        label.set_text(entry["title"] or entry["url"])
        label.set_tooltip_text(entry["url"])
        row.add(label)
        self.list.add(row)

    def _add_download(self, item):
        row = Gtk.ListBoxRow()
        row.url = None
        row.item = item
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        label.set_text(item["name"])
        bar = Gtk.ProgressBar()
        bar.set_fraction(1.0 if item["done"] else item["progress"])
        state = "failed" if item["failed"] else "done" if item["done"] else "downloading"
        status = Gtk.Label(xalign=0)
        status.set_text(state)
        status.get_style_context().add_class("error" if item["failed"] else "muted")
        box.pack_start(label, False, False, 0)
        box.pack_start(bar, False, False, 0)
        box.pack_start(status, False, False, 0)
        if item["done"] or item["failed"]:
            # Agent B, pass M: Open, Show in folder, Retry.
            buttons = Gtk.Box(spacing=6)
            if item["done"]:
                for text, action in (("Open", self.win.open_download),
                                     ("Show in folder", self.win.show_download)):
                    button = Gtk.Button(label=text)
                    button.connect("clicked", lambda _b, act=action: act(item))
                    buttons.pack_start(button, False, False, 0)
            elif item.get("uri"):
                button = Gtk.Button(label="Retry")
                button.connect("clicked", lambda *_: self.win.retry_download(item))
                buttons.pack_start(button, False, False, 0)
            box.pack_start(buttons, False, False, 0)
        row.add(box)
        self.list.add(row)

    def _activated(self, _list, row):
        if row.url:
            self.win.open_in_current(row.url)

    def _key(self, _list, event):
        if event.keyval != Gdk.KEY_Delete:
            return False
        row = self.list.get_selected_row()
        if row is None:
            return True
        if self.mode == "history":
            self.win.store.remove_history(row.url)
        elif self.mode == "bookmarks":
            self.win.store.remove_bookmark(row.url)
            self.win.refresh_bookmarks()
        elif self.mode == "downloads":
            self.win.forget_download(row.item)
        self.populate()
        return True

    def _clear(self, _button):
        self.win.store.clear_history()
        self.populate()


class CardOverlay(Gtk.Overlay):
    """The page area. With a radius it draws clipped to rounded corners (the page as a card)."""

    radius = 0

    def do_draw(self, cr):
        if not self.radius:
            return Gtk.Overlay.do_draw(self, cr)
        cr.save()
        rounded_path(cr, 0, 0, self.get_allocated_width(), self.get_allocated_height(), self.radius)
        cr.clip()
        result = Gtk.Overlay.do_draw(self, cr)
        cr.restore()
        return result


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, opts, data):
        super().__init__(application=app, title="cruxx browser")
        self.set_default_size(1200, 800)
        # The window is always opaque: no RGBA visual.
        self.opts = opts
        self.store = data
        self.shield = app.shield
        # The tabs live in the spaces. See the properties "tabs" and "active".
        self.spaces = [spaces.Space()]
        self.sounding = player.Sounding()
        self.style_editor = None
        self.space_index = 0
        self.closed = []
        self.downloads = []
        self._bm_queued = 0
        self.finished_cb = None
        self.failed_cb = None
        self.side = "left"
        self.strip_visible = not data.settings["sidebar_hides"]
        # Ctrl+S folded the column to the strip of icons (kept for this window only).
        self.strip_folded = False
        self.hover = sidefold.EdgeHover()
        self._hover_src = 0
        self._fullscreen = False
        self._undo_ok = False
        self._undo_at = 0.0
        self._esc_armed = 0.0
        self._ctrl_held = False
        self._status_src = 0
        self._refresh_src = 0
        self._save_src = 0
        self._provider = None
        # Private tab data. It lives in memory for this window only.
        self.private_paused = set()
        self.private_grants = {}
        self.dragging = None
        self.private_awake = set()
        self.private_zoom = {}
        self._settings_win = None
        self.sleep_override_min = None
        self._external_open = False
        self.peek = None
        self.peek_source = None
        self.floats = {}
        self.player_hosts = set()
        self._lifted_away = None
        self._away_pending = False
        self.littles = []
        # The blank tab that --launcher opened. Its address may open in a little window.
        self.launcher_blank = None
        self._popups = set()
        self._ask_pop = None
        self._toast_src = 0
        self._animate = False
        self._no_anim = False
        self._find_open = False
        self.omarchy_colors = theme.load()
        self.colors = theme.apply_look(self.omarchy_colors, data.settings["look"])
        self._apply_theme()
        self._power = power.Watch(self.apply_motion)
        self.apply_motion()
        self.apply_looks()
        self.connect("delete-event", self._on_delete)
        Gtk.Settings.get_default().connect(
            "notify::gtk-enable-animations", lambda *_: self.apply_motion())
        self._theme_watcher = theme.Watcher(self._on_theme_changed)
        self.ephemeral_ctx = create_ephemeral_context()
        try:
            self.persistent_ctx = create_persistent_context()
        except OSError as exc:
            # The data folder is full or read only (R-12). Open the window anyway,
            # with a context that keeps nothing.
            log.warning("data folder not writable: %s", exc)
            self.persistent_ctx = create_ephemeral_context()
            GLib.idle_add(self.toast, "Data folder not writable. Sign-ins will not stay.")
        self._write_toast_at = 0.0
        self.store.on_write_error = self._on_write_error
        security.set_tracking_prevention(self.persistent_ctx, self.store.settings["sites_keep"])
        # The contexts of the spaces with their own sign-ins, by space id.
        # A context is made when the first view of its space needs it.
        self.space_ctxs = {}
        for ctx in (self.persistent_ctx, self.ephemeral_ctx):
            ctx.connect("download-started", self._on_download_started)
        self.apply_spelling()
        self.apply_proxy()
        self.swipe = SpaceSwipe(self)
        self._build()
        self.strip.attach_swipe(self.swipe)
        self.connect("key-press-event", self._on_key)
        # A focus change ends the chance of Ctrl+Z to reopen a tab.
        self.connect("set-focus", self._undo_over)
        self.connect("key-release-event", self._on_key_release)
        self.connect("focus-out-event", lambda *_: self.show_key_numbers(False) or self.tab_switcher.finish() or False)
        self.connect("window-state-event", self._on_state)
        self.connect("notify::is-active", self._on_active_changed)
        self.passwords = passwords_mod.Passwords(self)
        # The sweep timer starts only when a tab could sleep (see _sleep_rearm).
        self._sleep_src = 0
        self._sleep_every = 0
        self._sleep_ready = True
        self._watch_memory()
        self._sleep_rearm()

    # spaces: the current space holds the tabs that the strip shows
    @property
    def space(self):
        return self.spaces[self.space_index]

    @property
    def tabs(self):
        return self.space.tabs

    @property
    def active(self):
        return self.space.active

    @active.setter
    def active(self, tab):
        self.space.active = tab

    def all_tabs(self):
        return [tab for space in self.spaces for tab in space.tabs]

    def shown_tabs(self):
        """Return the tabs that the strip shows for this space.

        With the setting "pins_everywhere", the pins of the first space show
        first in every other space. They are the same Tab objects.
        """
        return self.shown_tabs_for(self.space_index)

    def shown_tabs_for(self, index):
        """Return the tabs that the strip shows for the space INDEX."""
        tabs = self.spaces[index].tabs
        if index == 0 or not self.store.settings["pins_everywhere"]:
            return tabs
        return [t for t in self.spaces[0].tabs if t.pinned] + tabs

    def visible_tabs(self):
        """Return the tabs that show now. A split pair gives two tabs."""
        return spaces.visible_tabs(self.space)

    # construction
    def _build(self):
        # The settings button replaces the old toolbar menu.
        self.menu_button = Gtk.MenuButton()
        self.menu_button.set_relief(Gtk.ReliefStyle.NONE)
        self.menu_button.get_style_context().add_class("cruxx-door")
        self.menu_button.add(Glyph("gear", 26, 12, "medium"))
        self.menu_button.set_tooltip_text("Menu")
        self._build_menu()
        self.strip = TabStrip(self, self.menu_button)
        self.prompt = AddressPrompt(self)
        self.switcher = SwitcherPrompt(self)

        self.bars = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.stack = Gtk.Stack()
        # A floated tab leaves an empty page. This note shows in its place.
        self.float_hint = Gtk.Label(
            label="The video is floating. Press Ctrl+Shift+P to bring it back.")
        self.float_hint.get_style_context().add_class("muted")
        self.float_hint.show()
        self.stack.add_named(self.float_hint, "floating")
        # A blank tab has no WebView until its first load. This empty page shows
        # in its place. Upstream: Browser.swift:3434-3452 (warmBlank).
        self.blank_hint = Gtk.Box()
        self.blank_hint.show()
        self.stack.add_named(self.blank_hint, "blank")
        self.panel = Panel(self)
        self.site_panel = SitePanel(self)
        # Floating things lie over the page, in this order from the bottom.
        self.overlay = CardOverlay()
        self.overlay.add(self.stack)
        # The wall lies over a blank tab. A click goes through to the page.
        self.wall = WallView()
        self.wall.on_kind_change = self._sync_wall
        self.dl_button = DownloadsButton(self)
        self.tab_switcher = TabSwitcher(self)
        self.toast_label = Gtk.Label()
        self.toast_label.get_style_context().add_class("cruxx-status")
        self.toast_label.set_halign(Gtk.Align.CENTER)
        self.toast_label.set_valign(Gtk.Align.END)
        self.toast_label.set_margin_bottom(48)
        self._build_peek()
        self.scrim = Gtk.EventBox()
        self.scrim.set_visible_window(True)
        self.scrim.get_style_context().add_class("cruxx-scrim")
        self.scrim.connect("button-press-event", lambda *_: self.hide_prompts() or True)
        # While a tab is dragged, this zone lies over the page. A drop splits.
        self.dropzone = Gtk.EventBox()
        self.dropzone.set_visible_window(True)
        self.dropzone.get_style_context().add_class("cruxx-dropzone")
        self.dropzone.drag_dest_set(0, drop_targets(), Gdk.DragAction.MOVE)
        self.dropzone.connect("drag-motion", self._on_zone_motion)
        self.dropzone.connect("drag-drop", self._on_zone_drop)
        self.status = Gtk.Label(ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.status.get_style_context().add_class("cruxx-status")
        self.status.set_halign(Gtk.Align.START)
        self.status.set_valign(Gtk.Align.END)
        self.status.set_margin_start(10)
        self.status.set_margin_end(10)
        self.status.set_margin_bottom(10)
        self.find_bar = self._build_find_bar()
        # A thin line along the page top shows the load while the tabs are folded away.
        self.loadline = Gtk.ProgressBar()
        self.loadline.get_style_context().add_class("cruxx-loadline")
        self.loadline.set_valign(Gtk.Align.START)
        for widget in (self.wall, self.scrim, self.dropzone, self.status, self.find_bar,
                       self.peek_layer, self.toast_label, self.loadline, self.dl_button, self.tab_switcher.card,
                       self.prompt.card, self.switcher.card):
            widget.set_no_show_all(True)
            widget.hide()
            self.overlay.add_overlay(widget)
        for widget in (self.wall, self.status, self.toast_label, self.loadline):
            self.overlay.set_overlay_pass_through(widget, True)
        self.overlay.connect("size-allocate", self._size_peek)
        self.overlay.connect("get-child-position", self._place_child)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.pack_start(self.strip.top, False, False, 0)
        self.bm_bar = BookmarkBar(self)
        self.bm_side = BookmarkBar(self, vertical=True)
        right.pack_start(self.bm_bar, False, False, 0)
        right.pack_start(self.bars, False, False, 0)
        self.strip.side.pack_start(self.bm_side, False, False, 0)
        self.strip.side.reorder_child(self.bm_side, 1)
        self.strip.side.reorder_child(self.strip.side_address, 1)
        right.pack_start(self.overlay, True, True, 0)
        root = Gtk.Box()
        self.root = root
        root.pack_start(self.strip.left, False, False, 0)
        root.pack_start(right, True, True, 0)
        root.pack_start(self.panel, False, False, 0)
        root.pack_start(self.site_panel, False, False, 0)
        # With "Hide the column until the pointer reaches the edge", the column
        # lies over the page in this overlay. A zone at the edge wakes it.
        # Upstream: Fold.swift:376-409 (hiddenEdge 28 px, columnDwell 50 ms, grace 65 ms).
        self.edge_overlay = Gtk.Overlay()
        self.edge_overlay.add(root)
        # The pointer is watched in the capture phase: the page still gets
        # every press at the edge. Upstream lets presses through the band too
        # (Fold.swift:378-381).
        self.edge_motion = Gtk.EventControllerMotion.new(self.edge_overlay)
        self.edge_motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.edge_motion.connect("motion", self._on_edge_motion)
        self.edge_motion.connect("leave", lambda *_: self._edge_at(False))
        self.at_edge = False
        self.strip.left_events.connect("enter-notify-event", self._on_edge, "column")
        self.strip.left_events.connect("leave-notify-event", self._on_edge, "away")
        self.strip.left_events.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK
                                          | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.add(self.edge_overlay)
        self.edge_overlay.show_all()
        self._layout()
        self.apply_wall()
        self.refresh_bookmarks()

    def _place_child(self, overlay, widget, rect):
        """Put a prompt card in the middle of the page, a little high."""
        if widget not in (self.prompt.card, self.switcher.card):
            return False
        area = overlay.get_allocation()
        offset = overlay.translate_coordinates(self, 0, 0) or (0, 0)
        tab = self.active
        high = (widget is self.prompt.card and self.store.settings["field_window"]
                and tab is not None and tab.url not in ("", "about:blank"))
        rect.x, rect.y, width = field_spot((area.width, area.height),
                                           (self.get_allocated_width(), self.get_allocated_height()),
                                           offset, high, False)
        rect.width = width
        rect.height = widget.get_preferred_height_for_width(width)[1]
        return True

    def _build_menu(self):
        menu = Gtk.Menu()
        settings_item = Gtk.MenuItem(label="Settings\u2026")
        settings_item.connect("activate", lambda *_: self.open_settings())
        self.pause_item = Gtk.CheckMenuItem(label="Pause shield on this site")
        self.pause_item.connect("toggled", self._on_pause_toggled)
        self.popup_item = Gtk.MenuItem(label="Blocked popups: 0")
        self.popup_item.set_sensitive(False)
        self.popup_allow_item = Gtk.CheckMenuItem(label="Allow pop-ups from this site")
        self.popup_allow_item.connect("toggled", self._on_popup_allow_toggled)
        reader = Gtk.MenuItem(label="Reading mode")
        reader.connect("activate", lambda *_: self.toggle_reader())
        hide = Gtk.MenuItem(label="Hide element")
        hide.connect("activate", lambda *_: self.start_hide())
        unhide = Gtk.MenuItem(label="Hidden elements on this site\u2026")
        unhide.connect("activate", lambda *_: self.open_hidden_list())
        origin = Gtk.MenuItem(label="Reload from origin (Ctrl+Alt+R)")
        origin.connect("activate", lambda *_: self._reload_origin())
        self.awake_item = Gtk.CheckMenuItem(label="Keep This Site Awake")
        self.awake_item.set_no_show_all(True)
        self.awake_item.connect("toggled", self._on_awake_toggled)
        self.split_item = Gtk.MenuItem(label="Split current page (Ctrl+Alt+N)")
        self.split_item.set_no_show_all(True)
        self.split_item.connect("activate", lambda *_: self.split_current())
        self.unsplit_item = Gtk.MenuItem(label="Separate split tabs")
        self.unsplit_item.set_no_show_all(True)
        self.unsplit_item.connect("activate", lambda *_: self.unsplit_active())
        space_item = Gtk.MenuItem(label="New space\u2026")
        space_item.connect("activate", lambda *_: self.open_space_card(None))
        for item in (settings_item, Gtk.SeparatorMenuItem(), self.pause_item, reader,
                     hide, unhide, origin, self.awake_item, self.split_item,
                     self.unsplit_item, space_item, self.popup_item, self.popup_allow_item):
            menu.append(item)
        menu.show_all()
        menu.connect("show", self._on_menu_show)
        self.menu_button.set_popup(menu)
        self._menu_updating = False

    def _on_menu_show(self, *_args):
        tab = self.active
        self._menu_updating = True
        paused = bool(tab and (
            self.store.shield_paused(tab.host)
            or (tab.private and store.registrable_host(tab.host) in self.private_paused)))
        self.pause_item.set_active(paused)
        enabled = self.store.settings["keep_awake_enabled"]
        self.awake_item.set_visible(enabled)
        self.awake_item.set_sensitive(bool(tab and tab.host))
        self.awake_item.set_active(bool(tab and self.is_kept_awake(tab)))
        split_on = self.split_on()
        self.split_item.set_visible(split_on)
        self.unsplit_item.set_visible(split_on)
        self.unsplit_item.set_sensitive(bool(tab and self.split_of(tab)))
        self._menu_updating = False
        self.popup_item.set_label("Blocked popups: %d" % (tab.blocked_popups if tab else 0))
        self._menu_updating = True
        self.popup_allow_item.set_sensitive(bool(tab and tab.host and not tab.private))
        self.popup_allow_item.set_active(bool(tab and tab._site_may_popup()))
        self._menu_updating = False

    def _on_popup_allow_toggled(self, item):
        tab = self.active
        host = popups.clean_host(tab.host) if tab else None
        if self._menu_updating or host is None or tab.private:
            return
        current = [h for h in self.store.settings["popups_allowed"] if h != host]
        self.set_option("popups_allowed", current + [host] if item.get_active() else current)

    def _on_pause_toggled(self, item):
        tab = self.active
        if self._menu_updating or tab is None or not tab.host:
            return
        self.set_site_shield(tab, item.get_active())

    def site_paused(self, tab):
        """Return True if the shield is paused for the site of TAB."""
        return bool(tab and tab.host and (
            self.store.shield_paused(tab.host)
            or (tab.private and store.registrable_host(tab.host) in self.private_paused)))

    def set_site_shield(self, tab, paused, reload=True):
        if tab is None or not tab.host:
            return
        if tab.private:
            # A private tab must not write to settings.json.
            site = store.registrable_host(tab.host)
            if paused:
                self.private_paused.add(site)
            else:
                self.private_paused.discard(site)
        else:
            try:
                self.store.set_shield_paused(tab.host, paused)
            except OSError as exc:
                log.warning("shield pause save failed: %s", exc)
        tab.tune_shield(tab.host)
        if reload and tab.view is not None:
            tab.view.reload()

    # settings that the settings window changes. They apply at once.
    def set_option(self, key, value):
        """Save one setting and apply it. Return False if it was not saved."""
        try:
            self.store.set_option(key, value)
        except (ValueError, OSError) as exc:
            log.warning("setting not saved: %s", exc)
            return False
        if key == "panel_sites" and not value:
            self.site_panel.close()
        if key in CLICK_KEYS:
            for tab in self.all_tabs():
                tab.push_click()
        if key == "shield_enabled":
            for tab in self.all_tabs():
                if tab.view is not None:
                    tab.tune_shield(tab.host)
            if self.active is not None and self.active.view is not None:
                self.active.view.reload()
        elif key == "split_enabled":
            if not value:
                for space in self.spaces:
                    for split in list(space.splits):
                        self._drop_split(split)
                if self.active is not None:
                    self._show(self.active)
                self.refresh()
                self.schedule_save()
        elif key == "keep_awake_enabled":
            self.refresh()
        elif key == "pins_everywhere":
            if not value and self.active is not None and self.active not in self.tabs:
                # A pin of the first space was active here. It goes from this space.
                self.select_tab(self.tabs[0] if self.tabs else self.open_tab())
            self.refresh()
        elif key == "wall":
            self.apply_wall()
        elif key == "reduce_motion":
            self.apply_motion()
        elif key == "space_buttons":
            self.strip.spacebar._shown = None
            self.refresh()
        elif key == "look":
            self.retheme()
        elif key == "pages_dusk":
            for tab in self.all_tabs():
                tab.apply_dusk()
        elif key == "motion_light":
            self.apply_motion()
        elif key in ("sidebar_roomy", "tabs_high_contrast", "tabs_give", "scrollbars_fade"):
            self.apply_looks()
            if key == "sidebar_roomy":
                self.strip.rebuild()
                self.refresh()
        elif key == "tabs_compact":
            self.strip.set_compact(value)
        elif key == "sidebar_hides":
            # On: the page takes the whole window. Off: the column is back beside it.
            self.strip_visible = not value
            self.strip_folded = False
            self._layout()
            self._sync_loadline()
        elif key in ("sidebar_fold_icons", "sidebar_narrow_icons", "sidebar_width"):
            if key == "sidebar_fold_icons":
                self.strip_folded = False
                if value and not self.strip_visible and not self.store.settings["sidebar_hides"]:
                    self.strip_visible = True
            if key != "sidebar_width":
                self._layout()
        elif key in ("sidebar_fold_button", "sidebar_doors_up", "helm_back_hidden", "helm_forward_hidden",
                     "helm_reload_hidden"):
            self.sync_helm()
        elif key == "toolbar_left":
            self.strip.place_top_helm(value)
        elif key == "foot_profile_hidden":
            self.refresh()
        elif key in ("layout_cards", "layout_cards_full"):
            self.apply_cards()
        elif key in ("address_shown", "address_width"):
            self.sync_helm()
        elif key == "sites_keep":
            # Private tabs keep the protection: their context is not in all_contexts().
            for ctx in self.all_contexts():
                security.set_tracking_prevention(ctx, value)
        elif key == "autoscroll":
            for tab in self.all_tabs():
                tab.push_autoscroll()
        elif key == "tabs_reading":
            for tab in self.all_tabs():
                tab.push_reading()
            self.strip.update_all(self.active)
        elif key == "float_minimize":
            self._sync_float_buttons()
        elif key in ("pins_list", "pins_folders"):
            self.strip.rebuild()
            self.refresh()
        elif key == "sites_styles":
            if not value and self.style_editor is not None:
                self.style_editor.close()
            self.restyle()
        elif key == "sidebar_player":
            self.sync_player()
        elif key == "downloads_button":
            self.dl_button.sync()
        elif key in ("bookmarks_bar", "bookmarks_side", "bookmarks_icons_only"):
            self.refresh_bookmarks()
        elif key in ("glyph", "tabs_pin_counts"):
            self.strip.update_all(self.active)
        elif key == "fold_loading_line":
            self._sync_loadline()
        elif key in ("tabs_sleep_dim", "tabs_address", "tabs_click_address_only"):
            self.strip.update_all(self.active)
        elif key in ("sleep_after_min", "sleep_pinned", "keep_awake_enabled"):
            self._sleep_rearm()
        elif key == "tabs_shortcuts":
            self.show_key_numbers(False)
        elif key == "autocorrect":
            self.apply_spelling()
        elif key == "media_click":
            for tab in self.all_tabs():
                if tab.view is not None:
                    security.set_media_click(tab.view.get_settings(), value)
        elif key == "page_zoom":
            for tab in self.all_tabs():
                self.apply_zoom(tab)
        elif key == "spaces":
            if not value and self.space_index != 0:
                self.switch_space(0)
            self.strip.spacebar._shown = None
            self.refresh()
        elif key in ("privacy_proxy", "privacy_proxy_host", "privacy_proxy_port"):
            self.apply_proxy()
        elif key == "privacy_gpc":
            for tab in self.all_tabs():
                tab.update_hidden_script()
        elif key == "wheel_smooth":
            for tab in self.all_tabs():
                if tab.view is not None:
                    security.set_smooth(tab.view.get_settings(), value)
        elif key == "links_peek_stays" and not value and self.peek is not None:
            self.close_peek(refocus=False)
        elif key == "reader_follows" and self.active is not None and self.active.reader:
            self.active.reader = False
            self.toggle_reader()
        return True

    def _set_proxy(self, ctx):
        """Give one web context the proxy of the settings (or the system proxy).

        Return False if the mode is a custom proxy but its fields are not valid.
        The context then gets the system proxy. The caller tells the user.
        """
        s = self.store.settings
        manager = ctx.get_website_data_manager()
        uri = privacy.proxy_uri(s["privacy_proxy"], s["privacy_proxy_host"],
                                s["privacy_proxy_port"])
        if uri is None:
            manager.set_network_proxy_settings(WebKit2.NetworkProxyMode.DEFAULT, None)
            if s["privacy_proxy"] != "system":
                log.warning("custom proxy fields are not valid: using the system proxy")
                return False
            return True
        # A proxy that fails must not let the page go out direct. Only the local names go direct.
        manager.set_network_proxy_settings(
            WebKit2.NetworkProxyMode.CUSTOM,
            WebKit2.NetworkProxySettings.new(uri, list(privacy.PROXY_DIRECT)))
        return True

    def apply_proxy(self):
        """Set the proxy on every context: the main one, each space, and private tabs."""
        results = [self._set_proxy(ctx) for ctx in self.all_contexts() + [self.ephemeral_ctx]]
        if not all(results) and hasattr(self, "toast_label"):
            self.toast("Proxy fields are not valid. Using the system proxy.")

    @property
    def spaces_on(self):
        return self.store.settings["spaces"]

    def apply_spelling(self):
        """Turn the spell checker of every web context on or off."""
        for ctx in self.all_contexts() + [self.ephemeral_ctx]:
            self._set_spelling(ctx)

    def _set_spelling(self, ctx):
        """Set the spell checker of CTX from the setting and the locale (B5).

        The languages come from LANG and its relatives. A missing dictionary
        only turns the underlines off: WebKit does not crash. See spelllang.py.
        """
        on = self.store.settings["autocorrect"]
        if on:
            ctx.set_spell_checking_languages(
                spelllang.languages(GLib.get_language_names()))
        ctx.set_spell_checking_enabled(on)

    def apply_motion(self):
        """Read the reduce-motion switches. Mark the windows with the CSS class."""
        motion.set_reduce(self.store.settings["reduce_motion"])
        motion.set_light(self.store.settings["motion_light"] and self._power.light)
        on = motion.reduced()
        windows = [self]
        if self._settings_win is not None:
            windows.append(self._settings_win)
        for window in windows:
            context = window.get_style_context()
            (context.add_class if on else context.remove_class)("reduced")
        # Low power changes the sleep wait.
        self._sleep_rearm()

    def set_side(self, side):
        if side in ("left", "top") and side != self.side:
            self.side = side
            self._layout()
            self.schedule_save()

    # settings window, site card, hidden list
    def open_settings(self, section=None):
        from .settingswin import SettingsWindow
        if getattr(self, "_settings_win", None) is None:
            self._settings_win = SettingsWindow(self)
            self.apply_motion()
            self._settings_win.connect(
                "destroy", lambda *_: setattr(self, "_settings_win", None))
        self._settings_win.show_section(section)

    def open_passwords(self):
        self.passwords.open_panel()

    def _popover_anchor(self, tab):
        widget = self.strip.items.get(tab)
        if widget is None or not widget.get_mapped():
            widget = self.overlay
        return widget

    def open_site_card(self, tab=None):
        from .sitecard import SiteCard
        tab = tab or self.active
        if tab is None or not tab.url:
            return
        SiteCard(self, tab, self._popover_anchor(tab)).popup()

    # your own style for a site (sitestyles.py). Upstream: Browser.swift:841-866.
    def style_css(self, host):
        """Return the CSS that a page of HOST wears, or None."""
        return sitestyles.css_on(self.store.styles, store.registrable_host(host),
                                 self.store.settings["sites_styles"])

    def edit_site_style(self, tab=None):
        """Open the editor for the site in front. Not for a private tab."""
        from .styleeditor import StyleEditor
        if self.style_editor is not None:
            self.style_editor.close()
            return
        tab = tab or self.active
        if (tab is None or not tab.host or tab.private or tab.peek
                or not self.store.settings["sites_styles"]):
            return
        self.style_editor = StyleEditor(self, store.registrable_host(tab.host))

    def set_site_style(self, host, css):
        """Keep CSS for HOST and pass it to every open page of the site."""
        try:
            if not self.store.set_style(host, css):
                return False
        except OSError as exc:
            log.warning("style not saved: %s", exc)
            return False
        self.restyle(host)
        return True

    def restyle(self, host=None):
        """Put the styles on the open pages of HOST, or of every site if HOST is None."""
        for tab in self.all_tabs():
            if host is None or store.registrable_host(tab.host) == host:
                tab.push_style()

    def open_hidden_list(self, tab=None):
        from .sitecard import HiddenList
        tab = tab or self.active
        if tab is None or not tab.host:
            return
        HiddenList(self, tab, self._popover_anchor(tab)).popup()

    def reapply_hidden(self, tab):
        """Rebuild the hidden-element scripts. Reload the tab to show the change."""
        for other in self.all_tabs():
            other.update_hidden_script()
        if tab.view is not None:
            tab.view.reload()

    # website data (cookies, storage, caches)
    def _all_types(self):
        types = 0
        for name in dir(WebKit2.WebsiteDataTypes):
            if name.isupper() and isinstance(getattr(WebKit2.WebsiteDataTypes, name), int):
                types |= int(getattr(WebKit2.WebsiteDataTypes, name))
        return WebKit2.WebsiteDataTypes(types)

    def _each_context(self, run, done, contexts=None):
        """Call RUN(ctx, finished) for every context. Then call DONE(ok) once."""
        contexts = contexts or self.all_contexts()
        state = {"left": len(contexts), "ok": True}

        def one(good):
            state["ok"] = state["ok"] and good
            state["left"] -= 1
            if state["left"] == 0 and done:
                done(state["ok"])

        for ctx in contexts:
            run(ctx, one)

    def clear_website_cache(self, done=None):
        """Remove only the caches (what was fetched to draw pages), in every context."""
        types = 0
        for name in ("MEMORY_CACHE", "DISK_CACHE", "OFFLINE_APPLICATION_CACHE"):
            types |= int(getattr(WebKit2.WebsiteDataTypes, name))
        self.clear_website_data(done, WebKit2.WebsiteDataTypes(types),
                                self.all_contexts() + [self.ephemeral_ctx])

    def clear_website_data(self, done=None, types=None, contexts=None):
        """Remove all website data of the normal profile, in every space."""
        types = types if types is not None else self._all_types()

        def run(ctx, finished):
            manager = ctx.get_website_data_manager()

            def cleared(_m, result):
                try:
                    manager.clear_finish(result)
                    ok = True
                except GLib.Error as exc:
                    log.warning("clear data failed: %s", exc.message)
                    ok = False
                finished(ok)

            manager.clear(types, 0, None, cleared)

        self._each_context(run, done, contexts)

    def clear_site_data(self, host, done=None):
        """Remove the website data records of HOST only, in every space."""
        self._each_context(lambda ctx, finished: self._clear_site_in(ctx, host, finished),
                           done)

    def _clear_site_in(self, ctx, host, done):
        manager = ctx.get_website_data_manager()
        types = self._all_types()

        def removed(_m, result):
            try:
                manager.remove_finish(result)
                ok = True
            except GLib.Error as exc:
                log.warning("remove data failed: %s", exc.message)
                ok = False
            done(ok)

        def fetched(_m, result):
            try:
                records = manager.fetch_finish(result)
            except GLib.Error as exc:
                log.warning("fetch data failed: %s", exc.message)
                done(False)
                return
            mine = [r for r in records if store.data_matches(r.get_name(), host)]
            # WebKit can name a record by the registrable domain. Delete the
            # cookies of this exact host in a separate step.
            self._clear_host_cookies(host, ctx)
            if not mine:
                done(True)
                return
            manager.remove(types, mine, None, removed)

        manager.fetch(types, None, fetched)

    def _clear_host_cookies(self, host, ctx=None):
        """Delete the cookies of HOST only. Keep parent domain cookies."""
        manager = (ctx or self.persistent_ctx).get_website_data_manager()
        cookies = manager.get_cookie_manager()

        def got(_m, result, uri):
            try:
                found = cookies.get_cookies_finish(result)
            except GLib.Error as exc:
                log.warning("read cookies failed: %s", exc.message)
                return
            for cookie in found:
                if store.data_matches(cookie.get_domain(), host):
                    cookies.delete_cookie(cookie, None, lambda *_a: None)

        for scheme in ("https", "http"):
            uri = "%s://%s/" % (scheme, host)
            cookies.get_cookies(uri, None, got, uri)

    # zoom. The level is saved for each host.
    def apply_zoom(self, tab):
        if tab.view is None or not tab.host:
            return
        tab.view.set_zoom_level(self.zoom_level_for(tab))

    def zoom_level_for(self, tab):
        site = store.registrable_host(tab.host)
        saved = self.store.settings["zoom_by_host"].get(site)
        base = saved if saved is not None else self.store.settings["page_zoom"]
        if tab.private:
            return self.private_zoom.get(site, base)
        return base

    def set_zoom_level(self, tab, level):
        level = store.clean_zoom(level)
        if tab.view is None or level is None:
            return
        tab.view.set_zoom_level(level)
        if not tab.host:
            return
        if tab.private:
            self.private_zoom[store.registrable_host(tab.host)] = level
            return
        try:
            self.store.set_zoom(tab.host, level)
        except OSError as exc:
            log.warning("zoom save failed: %s", exc)

    def _build_find_bar(self):
        bar = Gtk.Box(spacing=6)
        bar.get_style_context().add_class("cruxx-find")
        bar.set_halign(Gtk.Align.END)
        bar.set_valign(Gtk.Align.START)
        bar.set_margin_top(12)
        bar.set_margin_end(14)
        self.find_entry = Gtk.Entry()
        self.find_entry.set_has_frame(False)
        self.find_entry.set_placeholder_text("Find on page")
        self.find_entry.set_size_request(150, -1)
        self.find_entry.set_valign(Gtk.Align.CENTER)
        self.find_entry.connect("changed", self._on_find_changed)
        self.find_entry.connect("activate", lambda *_: self._find_step(False))
        self.find_entry.connect("key-press-event", self._on_find_key)
        self.find_count = Gtk.Label()
        self.find_count.get_style_context().add_class("cruxx-count")
        bar.pack_start(self.find_entry, False, False, 0)
        bar.pack_start(self.find_count, False, False, 0)
        for kind, action in (("up", lambda *_: self._find_step(True)),
                             ("down", lambda *_: self._find_step(False)),
                             ("close", lambda *_: self.close_find())):
            button = Gtk.Button()
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.add(Glyph(kind, 24, 9, "semibold"))
            button.connect("clicked", action)
            bar.pack_start(button, False, False, 0)
        bar.show_all()
        return bar

    # theme
    def _apply_theme(self):
        screen = Gdk.Screen.get_default()
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(theme.css(self.colors).encode("utf-8"))
        except GLib.Error as exc:
            log.warning("theme CSS rejected: %s", exc.message)
            return
        if self._provider is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, self._provider)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._provider = provider
        Gtk.Settings.get_default().set_property(
            "gtk-application-prefer-dark-theme", self.colors["mode"] == "dark")

    def dusk_on(self):
        """Return True if pages that stay light get darkened now: setting on, frame dark."""
        return bool(self.store.settings["pages_dusk"] and self.colors["mode"] == "dark")

    def retheme(self):
        """Read the look again. Paint the window and the pages."""
        self.colors = theme.apply_look(self.omarchy_colors, self.store.settings["look"])
        self._apply_theme()
        self.apply_looks()
        self.strip.set_wash(self.space)
        for tab in self.all_tabs():
            if tab.view is not None:
                tab.view.set_background_color(rgba(self.colors["background"]))
                tab.apply_dusk()
        if self._settings_win is not None:
            self.apply_motion()
        self.apply_wall()

    def apply_looks(self):
        """Mark the window with the classes of the Appearance switches."""
        settings = self.store.settings
        context = self.get_style_context()
        for name, on in (("roomy", settings["sidebar_roomy"]),
                         ("contrast", settings["tabs_high_contrast"]),
                         ("give", settings["tabs_give"])):
            (context.add_class if on else context.remove_class)(name)
        Gtk.Settings.get_default().set_property(
            "gtk-overlay-scrolling", bool(settings["scrollbars_fade"]))

    def _on_theme_changed(self):
        self.omarchy_colors = theme.load()
        self.colors = theme.apply_look(self.omarchy_colors, self.store.settings["look"])
        self._apply_theme()
        for tab in self.all_tabs():
            if tab.view is not None:
                tab.apply_dusk()
        for tab in self.all_tabs():
            if tab.view is not None:
                tab.view.set_background_color(rgba(self.colors["background"]))
        # The Omarchy wallpaper can change with the theme.
        self.apply_wall()

    # contexts and views
    def space_of(self, tab):
        """Return the space that holds TAB, or None (a peek tab has none)."""
        for space in self.spaces:
            if tab in space.tabs:
                return space
        return None

    def space_context(self, space):
        """Return the web context of SPACE. Make it if it has its own and none exists."""
        if space.shares_sign_ins:
            return self.persistent_ctx
        ctx = self.space_ctxs.get(space.id)
        if ctx is None:
            data, cache = store.space_store_dirs(space.id)
            try:
                ctx = create_persistent_context(data, cache)
            except OSError as exc:
                log.warning("space folder not writable: %s", exc)
                ctx = create_ephemeral_context()
                self.toast("Data folder not writable. Sign-ins of this space will not stay.")
            ctx.connect("download-started", self._on_download_started)
            self._set_spelling(ctx)
            security.set_tracking_prevention(ctx, self.store.settings["sites_keep"])
            self._set_proxy(ctx)
            self.space_ctxs[space.id] = ctx
        return ctx

    def context_for(self, tab):
        """Return the web context for the views of TAB.

        A private tab has the one in memory. Any other tab uses the context of
        its space. A pin that shows in every space belongs to the first space.
        A peek tab belongs to no space yet: it uses the current one.
        """
        if tab.private:
            return self.ephemeral_ctx
        return self.space_context(self.space_of(tab) or tab.space_hint or self.space)

    def all_contexts(self):
        """Return every context that keeps data: the main one and those of the spaces."""
        return [self.persistent_ctx] + list(self.space_ctxs.values())

    def add_view(self, tab):
        tab.view.show()
        tab.view.connect("focus-in-event", self._on_view_focus, tab)
        self._place(tab)
        if (tab is self.active and self.stack.get_visible_child() is self.blank_hint
                and not tab.floating and self.split_of(tab) is None):
            # The first load of a blank tab made this view. Show it now.
            self.stack.set_visible_child(tab.view)
        self._sleep_rearm()

    def _place(self, tab):
        """Put the view of TAB where it belongs: a pane of its pair, or the stack."""
        view = tab.view
        if tab.floating:
            return
        split = self.split_of(tab)
        if split is not None and split.panes is not None:
            holder = split.panes[0 if tab is split.a else 1]
        else:
            holder = self.stack
        parent = view.get_parent()
        if parent is holder:
            return
        if parent is not None:
            parent.remove(view)
        if holder is self.stack:
            holder.add_named(view, str(id(tab)))
        else:
            holder.pack_start(view, True, True, 0)

    def _destroy_view(self, tab):
        self.passwords.tab_gone(tab)
        self._release_float(tab)
        view = tab.view
        if view is not None:
            # Close the https try first. A dying view must not start a fallback load.
            tab._https_try = None
            # Agent A: stop the timers of the tab, leave page full screen.
            tab.view_gone()
            tab.view = None
            tab.stilled = False
            self.sounding.forget(tab)
            parent = view.get_parent()
            if parent is not None:
                parent.remove(view)
            # Upstream: Stuck.swift (end a page process that does not answer when
            # its view goes). WebKitGTK knows the process of the view, so ask it
            # here, before the view is gone. No pid is guessed.
            if not view.get_is_web_process_responsive():
                view.terminate_web_process()
            view.destroy()

    def _show(self, tab):
        """Show TAB. If it is in a pair, show the pair. TAB is the focused pane."""
        if (tab.view is None and not tab.stored_url and tab.holder is None and not tab.peek
                and not tab.floating and self.split_of(tab) is None):
            # A blank tab makes no WebView (no web process) until the first load.
            self.stack.set_visible_child(self.blank_hint)
            return
        tab.ensure_view()
        # Agent A: a load or a retry that waited for this tab goes now.
        tab.shown()
        if tab.floating:
            self.stack.set_visible_child(self.float_hint)
            return
        split = self.split_of(tab)
        if split is None:
            self._place(tab)
            self.stack.set_visible_child(tab.view)
            return
        split.other(tab).ensure_view()
        self._build_pair(split)
        self.stack.set_visible_child(split.widget)
        self._mark_focus(split)

    def _build_pair(self, split):
        if split.widget is None:
            split.panes = []
            paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
            paned.set_wide_handle(True)
            paned.get_style_context().add_class("cruxx-split")
            for index in range(2):
                pane = Gtk.Box()
                pane.get_style_context().add_class("cruxx-pane")
                pane.show()
                split.panes.append(pane)
                (paned.pack1 if index == 0 else paned.pack2)(pane, True, False)
            split.widget = paned
            split.sized = False
            paned.connect("size-allocate", self._on_pair_allocate, split)
            paned.connect("notify::position", self._on_pair_moved, split)
            paned.show()
            self.stack.add_named(paned, "split-%d" % id(split))
        self._place(split.a)
        self._place(split.b)

    def _mark_focus(self, split):
        """Draw the outline on the pane of the active tab only."""
        for pane, tab in zip(split.panes, (split.a, split.b)):
            context = pane.get_style_context()
            (context.add_class if tab is self.active else context.remove_class)("focus")

    def _on_pair_allocate(self, paned, alloc, split):
        """Set the divider from the saved ratio, once, when the width is known."""
        if split.sized or alloc.width < 40 or getattr(split, "pending", False):
            return
        split.pending = True

        def apply():
            split.pending = False
            if split.widget is paned:
                paned.set_position(int(paned.get_allocated_width() * split.ratio))
                split.sized = True
            return False

        GLib.idle_add(apply)

    def _on_pair_moved(self, paned, _pspec, split):
        width = paned.get_allocated_width()
        if split.sized and width > 40:
            split.ratio = spaces.clamp_ratio(paned.get_position() / width)
            self.schedule_save()

    def _on_view_focus(self, _view, _event, tab):
        """A click in a pane gives it the focus."""
        split = self.split_of(tab)
        if split is not None and tab is not self.active and self.active in (split.a, split.b):
            self.select_tab(tab)
        return False

    # split view
    def split_on(self):
        return bool(self.store.settings["split_enabled"])

    def split_of(self, tab):
        for space in self.spaces:
            split = spaces.find_split(space.splits, tab)
            if split is not None:
                return split
        return None

    def pair_state(self, tab):
        return "pair" if self.split_of(tab) is not None else ""

    def _drop_split(self, split):
        """Remove the pair. The views go back to the stack. The tabs stay."""
        for space in self.spaces:
            if split in space.splits:
                space.splits.remove(split)
        for tab in (split.a, split.b):
            if tab.view is not None:
                self._place(tab)
        if split.widget is not None:
            self.stack.remove(split.widget)
            split.widget.destroy()
            split.widget = None
            split.panes = None

    def split_current(self):
        """Pair the current tab with the next free tab, or with a new blank tab."""
        tab = self.active
        if (not self.split_on() or tab is None or tab.pinned or self.split_of(tab)
                or tab.floating):
            return
        partner = spaces.choose_partner(self.tabs, tab, self.space.splits)
        fresh = partner is None
        if fresh:
            partner = self.open_tab(private=tab.private, background=True)
        self._pair(tab, partner)
        if fresh:
            self.focus_omnibox()

    def open_beside(self, source, uri):
        """Open URI in a new tab and pair it with SOURCE (Alt+click on a link)."""
        if source not in self.tabs or source.pinned or self.split_of(source) or source.floating:
            self.open_tab(uri, private=source.private, clean=True)
            return False
        if source is not self.active:
            self.select_tab(source)
        other = self.open_tab(uri, private=source.private, background=True, clean=True,
                              opener=source, link="front")
        self._pair(source, other)
        return False

    def split_with(self, other):
        """Pair the current tab with OTHER (a tab that the user dropped)."""
        tab = self.active
        if (not self.split_on() or tab is None or other is None or other is tab
                or other not in self.tabs or tab.pinned or other.pinned
                or self.split_of(tab) or tab.floating or other.floating):
            return
        old = self.split_of(other)
        if old is not None:
            self._drop_split(old)
        self._pair(tab, other)

    def _pair(self, first, second):
        self.space.splits.append(spaces.Split(first, second))
        spaces.regroup(self.tabs, self.space.splits)
        self.select_tab(second)

    def unsplit_active(self):
        split = self.split_of(self.active) if self.active else None
        if split is None:
            return
        self._drop_split(split)
        self._show(self.active)
        if self.active.view is not None:
            self.active.view.grab_focus()
        self.refresh()
        self.schedule_save()
        self.show_field_if_blank()

    def focus_pane(self, delta):
        split = self.split_of(self.active) if self.active else None
        if split is not None:
            target = split.a if delta < 0 else split.b
            if target is not self.active:
                self.select_tab(target)

    def _on_zone_motion(self, _zone, ctx, _x, _y, stamp):
        if self.dragging is None:
            return False
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, stamp)
        return True

    def _on_zone_drop(self, _zone, ctx, _x, _y, stamp):
        tab = self.dragging
        if tab is None:
            return False
        self.drag_end()
        Gtk.drag_finish(ctx, True, False, stamp)
        self.drop_on_page(tab)
        return True

    def can_drop_on_page(self, tab):
        """Return True if a drop of TAB on the page can make a split.

        The setting "split_enabled" does not count here: a drop turns it on.
        """
        if tab not in self.tabs or tab.pinned or tab.floating or self.active is None:
            return False
        if tab is self.active:
            return self.split_partner(tab) is not None
        cur = self.active
        return (cur in self.tabs and not cur.pinned and not cur.floating
                and self.split_of(cur) is None)

    def drop_on_page(self, tab):
        """Split the page with the dropped TAB. This turns Split View on if needed."""
        if not self.can_drop_on_page(tab):
            return False
        if not self.split_on():
            self.set_option("split_enabled", True)
            if not self.split_on():
                return False
        if tab is self.active:
            return self.open_in_split(tab)
        self.split_with(tab)
        return self.split_of(tab) is not None

    def split_partner(self, tab):
        """Return the tab that "Open in Split View" pairs with TAB, or None.

        This is the active tab. If TAB is the active tab, it is the next loose tab.
        A pin, a floating tab and a tab in a pair cannot join.
        """
        if (tab not in self.tabs or tab.pinned or tab.floating
                or self.split_of(tab) is not None):
            return None
        cur = self.active
        if cur is not tab:
            if (cur is None or cur not in self.tabs or cur.pinned or cur.floating
                    or self.split_of(cur) is not None):
                return None
            return cur
        return spaces.choose_partner(self.tabs, tab, self.space.splits)

    def open_in_split(self, tab):
        """Pair TAB with the active tab, or with the next loose tab. Return True if done."""
        partner = self.split_partner(tab)
        if partner is None:
            return False
        if not self.split_on():
            self.set_option("split_enabled", True)
            if not self.split_on():
                return False
        if partner is self.active:
            self._pair(partner, tab)
        else:
            self._pair(tab, partner)
            self.select_tab(tab)
        return True

    def swap_split(self, tab):
        """Swap the two panes of the pair of TAB. The tab order follows the panes."""
        split = self.split_of(tab)
        if split is None:
            return False
        if tab is not self.active:
            self.select_tab(tab)
        space = self.space_of(tab)
        space.splits.remove(split)
        # The views go back to the stack before the pane widgets go.
        for member in (split.a, split.b):
            if member.view is not None:
                self._place(member)
        if split.widget is not None:
            self.stack.remove(split.widget)
            split.widget.destroy()
            split.widget = None
            split.panes = None
        split.a, split.b = split.b, split.a
        split.ratio = spaces.clamp_ratio(1 - split.ratio)
        split.sized = False
        space.splits.append(split)
        spaces.regroup(space.tabs, space.splits)
        self._show(self.active)
        self.refresh()
        self.schedule_save()
        return True

    def separate_split(self, tab):
        """Make the two tabs of the pair of TAB normal tabs again."""
        if self.split_of(tab) is None:
            return False
        if tab is not self.active:
            self.select_tab(tab)
        self.unsplit_active()
        return True

    def close_split(self, tab):
        """Close both pages of the pair of TAB."""
        split = self.split_of(tab)
        if split is None:
            return False
        partner = split.other(tab)
        self.close_tab(tab)
        self.close_tab(partner)
        return True

    # spaces
    def switch_space(self, index):
        if index == self.space_index or not 0 <= index < len(self.spaces):
            return
        self.close_find()
        self.hide_prompts(refocus=False)
        now = time.monotonic()
        for tab in self.visible_tabs():
            tab.last_active = now
        self.space_index = index
        space = self.space
        # A space switch changes the whole list at once. No row slides.
        self._no_anim = True
        try:
            if not space.tabs:
                self.open_tab()
            else:
                self.select_tab(space.active if space.active in self.shown_tabs()
                                else space.tabs[0])
        finally:
            self._no_anim = False
        self._animate = False
        self.refresh()
        self.schedule_save()
        self.site_panel.follow_space()

    def go_to_space(self, index):
        """Go to space INDEX. The pages of the column slide (see spaceswipe.py)."""
        if self.spaces_on:
            self.swipe.slide_to(index)

    def cycle_space(self, delta):
        self.go_to_space(spaces.step(self.space_index, len(self.spaces), delta))

    def _make_space(self, name=None, icon="", colour=0, shares_sign_ins=True,
                    gradient=None, strength="subtle"):
        """Add a space at the end, but do not go to it. Return it, or None at the limit."""
        if len(self.spaces) >= spaces.MAX_SPACES:
            return None
        space = spaces.Space(name if name else spaces.next_name(self.spaces), icon,
                             colour, shares_sign_ins=shares_sign_ins,
                             gradient=gradient, strength=strength)
        self.spaces.append(space)
        return space

    def new_space(self, name=None, icon="", colour=0, shares_sign_ins=True, glide=False,
                  gradient=None, strength="subtle"):
        """Add a space and go to it. Return it, or None at the limit.

        With GLIDE the pages slide. Without it the new space is just there.
        """
        space = self._make_space(name, icon, colour, shares_sign_ins, gradient, strength)
        if space is None:
            return None
        if glide:
            self.swipe.slide_to(len(self.spaces) - 1)
        else:
            self.switch_space(len(self.spaces) - 1)
        return space

    def sync_now(self):
        """Match the strip to the tabs now, not in an idle call."""
        if self._refresh_src:
            GLib.source_remove(self._refresh_src)
            self._refresh_src = 0
        self._sync_strip()

    def open_space_card(self, index=None, take=None):
        """Ask for the name, icon, colour (and sign-ins of a new space) in a popover.

        INDEX is the space to change. None makes a new space. If TAKE is a tab,
        the new space gets this tab, and the window goes to the space.
        """
        anchor = self.strip.spacebar.anchor()
        if not anchor.get_mapped():
            anchor = self.overlay
        if index is None:
            if len(self.spaces) >= spaces.MAX_SPACES:
                return None
            def make(name, icon, colour, shares, gradient=None, strength="subtle"):
                if take is None:
                    return self.new_space(name, icon, colour, shares, glide=True,
                                          gradient=gradient, strength=strength)
                space = self._make_space(name, icon, colour, shares, gradient, strength)
                if space is not None:
                    self.move_to_space(take, len(self.spaces) - 1)
                    self.go_to_space(len(self.spaces) - 1)
                return space

            card = SpacePopover(anchor, None, spaces.next_name(self.spaces), make)
        else:
            if not 0 <= index < len(self.spaces):
                return None
            space = self.spaces[index]

            def save(name, icon, colour, _shares, gradient=None, strength="subtle"):
                space.name = spaces.clean_name(name, space.name)
                space.icon = spaces.clean_icon(icon, space.name)
                space.colour = spaces.clean_colour(colour)
                space.gradient = spacegrad.clean_gradient(gradient)
                space.strength = spacegrad.clean_strength(strength)
                self.refresh()
                self.schedule_save()

            card = SpacePopover(anchor, space, space.name, save)
        card.popup()
        return card

    def delete_space(self, index, confirm=True):
        if len(self.spaces) <= 1 or not 0 <= index < len(self.spaces):
            return
        space = self.spaces[index]
        own = not space.shares_sign_ins
        if confirm and (space.tabs or own):
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.YES_NO, text="Delete this space?")
            text = "The space \"%s\" and its %d tab%s will close." % (
                space.name, len(space.tabs), "" if len(space.tabs) == 1 else "s")
            if own:
                text += " Its own sign-ins and site data will be deleted."
            dialog.set_property("secondary-text", text)
            response = dialog.run()
            dialog.destroy()
            if response != Gtk.ResponseType.YES:
                return
        for split in list(space.splits):
            self._drop_split(split)
        for tab in list(space.tabs):
            self.clear_permission_bars(tab)
            self._destroy_view(tab)
        was_current = index == self.space_index
        self.space_index = spaces.remove_space(self.spaces, index, self.space_index)
        self.prune_link_rules()
        self._fix_active()
        if was_current:
            now = self.space
            if now.tabs:
                self.select_tab(now.active if now.active in now.tabs else now.tabs[0])
            else:
                self.open_tab()
        self.refresh()
        self.schedule_save()
        if own:
            self._forget_space_store(space)

    def _forget_space_store(self, space):
        """Drop the context of SPACE and delete its data and cache directories."""
        import gc
        self.space_ctxs.pop(space.id, None)
        # Free the context first, so that WebKit lets go of its files.
        gc.collect()
        store.remove_space_store(space.id)
        # A web process can still write a file as it ends. Look again a little later.
        GLib.timeout_add_seconds(3, self._remove_store_again, space.id)

    @staticmethod
    def _remove_store_again(space_id):
        store.remove_space_store(space_id)
        return False

    def _fix_active(self):
        """Drop an active pin that no space shows any more (its space went)."""
        everywhere = self.store.settings["pins_everywhere"]
        for index, space in enumerate(self.spaces):
            tab = space.active
            if tab is None or tab in space.tabs:
                continue
            if index > 0 and everywhere and tab.pinned and tab in self.spaces[0].tabs:
                continue
            space.active = space.tabs[0] if space.tabs else None

    def space_menu(self, event, widget):
        """Open the menu of the spaces: each space, then what to do to this one."""
        menu = Gtk.Menu()
        for index, space in enumerate(self.spaces):
            item = Gtk.CheckMenuItem()
            item.set_draw_as_radio(False)
            item.set_active(index == self.space_index)
            row = Gtk.Box(spacing=18)
            name = Gtk.Label(label=space.name, xalign=0)
            row.pack_start(name, True, True, 0)
            if index < 9:
                key = Gtk.Label(label="Alt+%d" % (index + 1), xalign=1)
                key.get_style_context().add_class("muted")
                row.pack_end(key, False, False, 0)
            item.add(row)
            item.connect("activate", self._on_space_item, index)
            menu.append(item)
        menu.append(Gtk.SeparatorMenuItem())
        new = Gtk.MenuItem(label="New space\u2026")
        new.set_sensitive(len(self.spaces) < spaces.MAX_SPACES)
        new.connect("activate", lambda *_: self.open_space_card(None))
        rename = Gtk.MenuItem(label="Rename / Icon and colour\u2026")
        here = self.space_index
        rename.connect("activate", lambda *_: self.open_space_card(here))
        delete = Gtk.MenuItem(label="Delete space")
        delete.set_sensitive(len(self.spaces) > 1)
        delete.connect("activate", lambda *_: self.delete_space(here))
        for item in (new, rename, delete):
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(widget, None)
        menu.connect("selection-done", lambda m: GLib.idle_add(m.destroy))
        if self.side == "left":
            # The dot is at the foot. The menu opens upward.
            menu.popup_at_widget(widget, Gdk.Gravity.NORTH_WEST,
                                 Gdk.Gravity.SOUTH_WEST, event)
        else:
            menu.popup_at_widget(widget, Gdk.Gravity.SOUTH_EAST,
                                 Gdk.Gravity.NORTH_EAST, event)
        return menu

    def _on_space_item(self, item, index):
        # A check item toggles when it is picked. The state follows the space.
        if index != self.space_index:
            self.go_to_space(index)

    # wall behind a blank tab
    def apply_wall(self):
        """Read the wall setting. Load its picture once. Show or hide it."""
        spec = self.store.settings["wall"]
        kind = self.wall.configure(
            spec, os.path.join(theme.state_dir(), "background"),
            self.colors["background"])
        if kind != spec["kind"]:
            log.warning("wall falls back to off")
        self._sync_wall()

    def _sync_wall(self):
        """Show the wall only over a blank tab that is not in a pair."""
        tab = self.active
        blank = (tab is not None and not tab.floating
                 and tab.url in ("", "about:blank") and self.split_of(tab) is None)
        want = bool(blank and self.wall.kind != "off")
        if want != self.wall.get_visible():
            self.wall.set_visible(want)

    # toast
    def toast(self, text):
        """Show a short note over the page for a moment."""
        self.toast_label.set_text(text)
        motion.fade(self.toast_label, True)
        if self._toast_src:
            GLib.source_remove(self._toast_src)
        self._toast_src = GLib.timeout_add(TOAST_MS, self._hide_toast)

    def _on_write_error(self, name):
        """The store could not write NAME. Show one toast in five seconds.

        This can run in the writer thread. The toast runs in the main loop.
        Upstream: none (R-6). The data in memory stays as the disk is, or the
        next save tries again.
        """
        def show():
            if time.monotonic() - self._write_toast_at > 5:
                self._write_toast_at = time.monotonic()
                self.toast("Could not save %s. Is the disk full?" % name)
            return False
        GLib.idle_add(show)

    def _hide_toast(self):
        self._toast_src = 0
        motion.fade(self.toast_label, False)
        return False

    # peek: a link in a floating card
    def _build_peek(self):
        self.peek_layer = Gtk.EventBox()
        self.peek_layer.set_visible_window(True)
        self.peek_layer.get_style_context().add_class("cruxx-scrim")
        self.peek_layer.connect("button-press-event", self._on_peek_press)
        self.peek_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.peek_card.set_halign(Gtk.Align.CENTER)
        self.peek_card.set_valign(Gtk.Align.CENTER)
        context = self.peek_card.get_style_context()
        context.add_class("cruxx-card")
        context.add_class("cruxx-peek")
        head = Gtk.Box(spacing=8)
        head.get_style_context().add_class("cruxx-peek-head")
        self.peek_host = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.peek_host.get_style_context().add_class("cruxx-title")
        open_button = Gtk.Button(label="Open as tab")
        open_button.set_relief(Gtk.ReliefStyle.NONE)
        open_button.get_style_context().add_class("cruxx-action")
        open_button.connect("clicked", lambda *_: self.adopt_peek())
        close_button = Gtk.Button()
        close_button.set_relief(Gtk.ReliefStyle.NONE)
        close_button.add(Glyph("close", 24, 8, "semibold"))
        close_button.set_tooltip_text("Close (Esc)")
        close_button.connect("clicked", lambda *_: self.close_peek())
        head.pack_start(self.peek_host, True, True, 0)
        head.pack_end(close_button, False, False, 0)
        head.pack_end(open_button, False, False, 0)
        # GTK CSS cannot clip a child to round corners. A margin keeps the page
        # away from the corners of the card.
        self.peek_body = Gtk.Box()
        self.peek_body.set_margin_start(8)
        self.peek_body.set_margin_end(8)
        self.peek_body.set_margin_bottom(8)
        self.peek_card.pack_start(head, False, False, 0)
        self.peek_card.pack_start(self.peek_body, True, True, 0)
        self.peek_layer.add(self.peek_card)
        self.peek_card.show_all()

    def _size_peek(self, overlay, alloc):
        self.peek_card.set_size_request(int(alloc.width * PEEK_SHARE),
                                        int(alloc.height * PEEK_SHARE))

    def _on_peek_press(self, _layer, event):
        """A click on the dim area, outside the card, closes the peek."""
        if event.window is self.peek_layer.get_window():
            box = self.peek_card.get_allocation()
            inside = (box.x <= event.x < box.x + box.width
                      and box.y <= event.y < box.y + box.height)
            if not inside:
                self.close_peek()
        return True

    def _set_peek_head(self, tab):
        self.peek_host.set_text(tab.host or tab.url or "")
        self.peek_host.set_tooltip_text(security.display_uri(tab.url, 200))

    def open_peek(self, source, uri):
        """Show URI in a card over the page of SOURCE. One card at a time."""
        if source is not self.active or source.view is None:
            return False
        self.close_peek(refocus=False)
        self.close_find()
        self.hide_prompts(refocus=False)
        # Same private rule as the source tab: the context and rules come from Tab.
        peek = Tab(self, "", private=source.private, peek=True)
        peek.load(uri, clean=True)
        if peek.view is None:
            return False
        self.peek = peek
        self.peek_source = source
        self._set_peek_head(peek)
        self.peek_layer.show()
        peek.view.grab_focus()
        return False

    def _peek_for_tab(self, tab):
        """Tab TAB comes forward. The peek card follows its setting.

        With "Peek stays with its tab" the card hides while another tab shows
        and comes back with its tab. Without it, a tab change closes the card.
        """
        if self.peek is None:
            return
        keeps = self.store.settings["links_peek_stays"]
        if keeps and tab is self.peek_source:
            self.peek_layer.show()
        elif keeps and self.peek_source in self.all_tabs():
            self.peek_layer.hide()
        else:
            self.close_peek(refocus=False)

    def peek_shown(self):
        return self.peek is not None and self.peek_layer.get_visible()

    def add_peek_view(self, tab):
        tab.view.show()
        # Keep the handler id: adopt_peek disconnects it.
        tab.peek_close_id = tab.view.connect(
            "close", lambda *_: self.peek is tab and self.close_peek())
        self.peek_body.pack_start(tab.view, True, True, 0)

    def close_peek(self, refocus=True):
        """Close the card. Destroy its WebView."""
        tab = self.peek
        if tab is None:
            return
        self.peek = None
        self.peek_source = None
        self.peek_layer.hide()
        self._destroy_view(tab)
        if refocus and self.active is not None and self.active.view is not None:
            self.active.view.grab_focus()

    def adopt_peek(self):
        """Move the page of the card into a new tab. The page does not reload."""
        tab = self.peek
        if tab is None or tab.view is None:
            return
        self.peek = None
        self.peek_source = None
        self.peek_layer.hide()
        tab.peek = False
        handler = getattr(tab, "peek_close_id", 0)
        if handler:
            tab.view.disconnect(handler)
            tab.peek_close_id = 0
        tab.stored_url = tab.view.get_uri() or tab.stored_url
        tab.view.connect("focus-in-event", self._on_view_focus, tab)
        self.tabs.append(tab)
        self._sort_tabs()
        self.select_tab(tab)

    # video float: the WebView of a tab moves into a small window
    def toggle_float(self):
        tab = self.active
        if tab is None:
            return
        if tab.floating:
            self.unfloat(tab)
            return
        self._float_try(tab, quietly=False)

    def _float_try(self, tab, quietly):
        """Float the video of TAB. Say so if there is none, unless QUIETLY.

        QUIETLY is the way of the settings "Float the video on its own".
        Upstream: Browser.swift:7603 (lift): on its own, only a site that
        streams video, and only with sound playing there.
        """
        view = tab.view
        if view is None or not tab.url or self.split_of(tab) is not None or tab.floating:
            if not quietly:
                self.toast("No video on this page")
            return False
        # Upstream fb50400: on its own, from any site's player. The script
        # float-find-real.js (Isolate.real) keeps out previews and short clips.
        if quietly and (self.floats or tab.private or not tab.playing):
            return False

        def found(_view, result, _data=None):
            try:
                value = view.run_javascript_in_world_finish(result).get_js_value()
                ok = value.to_boolean()
            except GLib.Error as exc:
                log.debug("video search failed: %s", exc.message)
                ok = False
            if tab.view is not view or tab.floating or (quietly and self.floats):
                return
            if ok:
                self._start_float(tab)
                if quietly and self._away_pending:
                    self._lifted_away = tab
            elif not quietly:
                self.toast("No video on this page")
            self._away_pending = False

        script = "float-find-real.js" if quietly else "float-find.js"
        view.run_javascript_in_world(read_resource(script), "cruxx", None, found, None)
        return True

    def float_leaving(self, tab):
        """Stepping away from TAB: its video comes out. Upstream: Browser.swift:7417 (leaving)."""
        if (tab is not None and self.store.settings["float_leave"]
                and tab in self.all_tabs() and tab.view is not None):
            self._float_try(tab, quietly=True)

    def _on_active_changed(self, _win, _pspec):
        """Another app in front: the video comes along. Upstream: Browser.swift:7466 (appLeft)."""
        if self.is_active():
            self.app_back()
            return
        if not self.store.settings["float_away"]:
            return

        def check():
            # A float window, a little window or Settings in front is not another app.
            if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
                self._away_pending = True
                if self.active is not None and not self._float_try(self.active, quietly=True):
                    self._away_pending = False
            return False

        GLib.idle_add(check)

    def app_back(self):
        """Back, and still on the tab it came from: into the tab again.

        Upstream: Browser.swift:7506 (appBack).
        """
        tab, self._lifted_away = self._lifted_away, None
        if tab is not None and tab.floating and tab is self.active:
            self.unfloat(tab)

    def _start_float(self, tab):
        view = tab.view
        token = floatvideo.new_token()
        win = Gtk.Window(title=floatvideo.title_for(token))
        win.token = token
        win.set_default_size(floatvideo.FLOAT_W, floatvideo.FLOAT_H)
        win.set_keep_above(True)
        win.connect("delete-event", lambda *_: self.unfloat(tab) or True)
        win.connect("key-press-event", self._on_float_key, tab)
        parent = view.get_parent()
        if parent is not None:
            parent.remove(view)
        # The button that tucks the window sits over the corner of the video.
        # New code: upstream draws it in AppKit (Float.swift:395-410).
        overlay = Gtk.Overlay()
        overlay.add(view)
        tuck = Gtk.Button()
        tuck.set_relief(Gtk.ReliefStyle.NONE)
        tuck.add(Glyph("minus", 22, 11, "medium"))
        tuck.get_style_context().add_class("cruxx-door")
        tuck.set_halign(Gtk.Align.END)
        tuck.set_valign(Gtk.Align.START)
        tuck.set_margin_top(6)
        tuck.set_margin_end(6)
        tuck.set_no_show_all(True)
        tuck.connect("clicked", lambda *_: self.tuck_float(tab))
        overlay.add_overlay(tuck)
        win.overlay = overlay
        win.tuck = tuck
        win.tucked = False
        win.add(overlay)
        overlay.show()
        tuck.set_visible(bool(self.store.settings["float_minimize"]))
        tab.floating = True
        self.floats[tab] = win
        view.show()
        win.show()
        tab.run_in_world(read_resource("float-on.js"))
        if tab is self.active:
            self._show(tab)
        self.refresh()
        self._float_on_desktop(token)

    def tuck_float(self, tab):
        """Tuck the floating video small, or bring it back. Upstream: Float.swift:943-952."""
        win = self.floats.get(tab)
        if win is None:
            return False
        if win.tucked:
            size = (floatvideo.FLOAT_W, floatvideo.FLOAT_H)
            win.tuck.get_child().set_kind("minus")
        else:
            size = floatvideo.tuck_size(*win.get_size())
            if size is None:
                return False
            win.tuck.get_child().set_kind("plus")
        win.tucked = not win.tucked
        win.resize(*size)
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and GLib.find_program_in_path("hyprctl"):
            self._spawn(["hyprctl", "monitors", "-j"], lambda ok, out: self._hypr_chain(
                floatvideo.steps(win.token, *((floatvideo.corner_position(out, *size) or (None, None))
                                              if ok else (None, None)), *size)))
        return True

    def _sync_float_buttons(self):
        """Show or hide the minimize button of the floating video now. Upstream: Float.swift:69."""
        on = bool(self.store.settings["float_minimize"])
        for tab, win in list(self.floats.items()):
            win.tuck.set_visible(on)
            if not on and win.tucked:
                self.tuck_float(tab)

    def _on_float_key(self, _win, event, tab):
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        both = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
        name = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or ""
        if state == both and name == "p":
            GLib.idle_add(self.unfloat, tab)
            return True
        return False

    def _release_float(self, tab):
        """Take the WebView out of its float window. Close that window."""
        win = self.floats.pop(tab, None)
        if win is None:
            return False
        tab.floating = False
        view = tab.view
        if view is not None:
            tab.run_in_world(read_resource("float-off.js"))
            if view.get_parent() is win.overlay:
                win.overlay.remove(view)
        win.destroy()
        return True

    def unfloat(self, tab):
        """Put the WebView back in its tab. Remove the float style."""
        if not self._release_float(tab):
            return False
        if tab.view is not None:
            self._place(tab)
            if tab is self.active:
                self._show(tab)
                tab.view.grab_focus()
        self.refresh()
        return False

    # Hyprland: float, size, move and pin the window. Only when Hyprland runs.
    def _float_on_desktop(self, token):
        if not (os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
                and GLib.find_program_in_path("hyprctl")):
            return

        def start():
            self._spawn(["hyprctl", "monitors", "-j"], lambda ok, out: self._place_float(
                token, floatvideo.corner_position(out) if ok else None))
            return False

        GLib.timeout_add(HYPR_DELAY_MS, start)

    def _place_float(self, token, corner):
        x, y = corner if corner else (None, None)
        self._hypr_chain(floatvideo.steps(token, x, y))

    def _hypr_chain(self, items):
        """Run each step. If the Lua call fails, run the older name."""
        if not items:
            return
        lua, legacy = items[0]

        def after_lua(ok, _out):
            if ok:
                self._hypr_chain(items[1:])
                return

            def after_legacy(ok2, _out2):
                if not ok2:
                    log.debug("hyprctl step failed")
                self._hypr_chain(items[1:])

            self._spawn(floatvideo.argv(*legacy), after_legacy)

        self._spawn(floatvideo.argv(lua), after_lua)

    def _spawn(self, argv, done):
        """Run ARGV (a list, never a shell). Call DONE(ok, stdout) at the end."""
        try:
            proc = Gio.Subprocess.new(
                argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as exc:
            log.debug("spawn failed: %s", exc.message)
            done(False, "")
            return

        def finished(_proc, result):
            try:
                _ok, out, _err = proc.communicate_utf8_finish(result)
            except GLib.Error as exc:
                log.debug("spawn read failed: %s", exc.message)
                done(False, "")
                return
            out = out or ""
            good = proc.get_successful() and (argv[1:2] != ["dispatch"] or out.strip() == "ok")
            done(good, out)

        proc.communicate_utf8_async(None, None, finished)

    # layout
    def _layout(self):
        self.strip.set_mode(self.side)
        self.strip.set_folded(self.strip_folded and self._folds_to_icons())
        self._place_column()
        self.strip.place_top_helm(self.store.settings["toolbar_left"])
        self.sync_helm()
        self.apply_cards()
        self.refresh()

    def _folds_to_icons(self):
        """True if Ctrl+S narrows the column to icons: a column at the side, not one that hides."""
        settings = self.store.settings
        return (self.side == "left" and settings["sidebar_fold_icons"]
                and not settings["sidebar_hides"])

    def hides_column(self):
        """True while the column lies over the page and waits for the pointer."""
        return (self.side == "left" and self.store.settings["sidebar_hides"]
                and not self.strip_visible)

    def _place_column(self):
        """Put the column beside the page, or over it (a column that hides)."""
        over = self.hides_column()
        left = self.strip.left
        want = self.edge_overlay if over else self.root
        if left.get_parent() is not want:
            parent = left.get_parent()
            if parent is not None:
                parent.remove(left)
            if over:
                left.set_halign(Gtk.Align.START)
                left.set_valign(Gtk.Align.FILL)
                self.edge_overlay.add_overlay(left)
            else:
                left.set_halign(Gtk.Align.FILL)
                self.root.pack_start(left, False, False, 0)
                self.root.reorder_child(left, 0)
        if not over:
            self._stop_hover_timer()
            self.hover.reset()
        self.strip.set_visible(self.strip_visible or (over and self.hover.shown))

    def _on_edge(self, _widget, event, where):
        """The pointer came to the window edge, onto the column or away from them.

        Upstream: Fold.swift:793-831 (arrive: out after the dwell; peek: in after the grace).
        """
        if not self.hides_column():
            return False
        if event.detail == Gdk.NotifyType.INFERIOR or event.mode != Gdk.CrossingMode.NORMAL:
            return False
        if where == "away" and event.type == Gdk.EventType.ENTER_NOTIFY:
            return False
        self._hover_action(self.hover.moved(where))
        return False

    def edge_watching(self):
        """True while the pointer at the window edge can bring the hidden column out."""
        return self.hides_column() and not self.hover.shown

    def _on_edge_motion(self, _controller, x, _y):
        """The pointer moved over the window. Only a change of "at the edge" acts."""
        if self.edge_watching():
            self._edge_at(x < sidefold.EDGE_PX)
        elif self.at_edge:
            self.at_edge = False

    def _edge_at(self, at):
        if at == self.at_edge:
            return
        self.at_edge = at
        if self.edge_watching():
            self._hover_action(self.hover.moved("edge" if at else "away"))

    def _hover_action(self, action):
        if action == "cancel":
            self._stop_hover_timer()
        elif action in ("arm_show", "arm_hide"):
            self._stop_hover_timer()
            delay = sidefold.SHOW_MS if action == "arm_show" else sidefold.HIDE_MS
            self._hover_src = GLib.timeout_add(delay, self._on_hover_timer)

    def _on_hover_timer(self):
        """The one-shot timer ended: slide the column in or out."""
        self._hover_src = 0
        if self.hover.fire() is not None:
            self._place_column()
        return False

    def _stop_hover_timer(self):
        if self._hover_src:
            GLib.source_remove(self._hover_src)
            self._hover_src = 0

    def toggle_side(self):
        self.side = "top" if self.side == "left" else "left"
        self._layout()
        self.schedule_save()

    def toggle_strip(self):
        """Ctrl+S: fold the column to icons, or hide it, or bring it back. Keep it out or in."""
        if self._folds_to_icons():
            self.strip_folded = not self.strip_folded
            self._layout()
            return
        self.strip_visible = not self.strip_visible
        if self.hides_column():
            # The column was open for good and is let go: it goes out of sight.
            self.hover.reset()
        self._layout()
        self._sync_loadline()

    def reload_or_stop(self):
        """The reload button: stop a page that loads, reload one that does not."""
        view = self.active.view if self.active else None
        if view is None:
            return
        if view.is_loading():
            view.stop_loading()
        else:
            view.reload()

    def sync_helm(self):
        """Match the back, forward and reload buttons to the page in front."""
        view = self.active.view if self.active else None
        self.strip.sync_helm(bool(view and view.can_go_back()),
                             bool(view and view.can_go_forward()),
                             bool(view and view.is_loading()))
        settings = self.store.settings
        self.strip.sync_address(settings["address_shown"], settings["address_width"],
                                sidefold.address_text(self.active.url if self.active else ""))

    def address_entry_used(self):
        """The always-visible address entry got a click or focus: show the field and its list."""
        if self.active is not None and not self.prompt.is_open():
            self.focus_omnibox()

    def load_progress(self, tab):
        """A page made progress. Move the loading line if this tab is in front."""
        if tab is self.active:
            self._sync_loadline()

    def _sync_loadline(self):
        """Show the loading line while the page loads, with the tabs in sight too.

        Upstream: 98550e0 (shows with the tabs in sight), 221e0ba (off by default).
        """
        tab = self.active
        view = tab.view if tab is not None else None
        loading = view is not None and view.is_loading()
        want = bool(self.store.settings["fold_loading_line"] and loading)
        if want:
            self.loadline.set_fraction(view.get_estimated_progress())
        if want != self.loadline.get_visible():
            self.loadline.set_visible(want)

    # quitting
    def confirm_quit(self, ask=confirm):
        """Return True if the browser may quit now.

        With the setting "Confirm before quitting", ASK shows a question.
        """
        running = sum(1 for d in self.downloads if not d["done"] and not d["failed"])
        if running:
            # R-14. Upstream asks before it quits with a download in flight.
            return ask(self, "Quit while a download runs?",
                       "%d download%s not finished. %s stop if you quit."
                       % (running, " is" if running == 1 else "s are",
                          "It will" if running == 1 else "They will"), "Quit")
        if not self.store.settings["quit_confirm"]:
            return True
        return ask(self, "Quit cruxx browser?", "Your windows and tabs will close.", "Quit")

    def quit_app(self, ask=confirm):
        """Quit the browser after the question, if the setting asks for it."""
        if self.confirm_quit(ask):
            self.get_application().quit()

    def _on_delete(self, _win, _event):
        # Return True to keep the window.
        return not self.confirm_quit()

    # email links
    def open_mailto(self, uri):
        """Open the mailto: link URI in the webmail of the setting. Return True if it did."""
        provider = self.store.settings["mail_webmail"]
        url = webmail.compose_url(provider, uri)
        if url is None:
            if provider == "none":
                self.toast("To open email links here, choose a webmail in Settings, General.")
            else:
                self.toast("This email link is too long or not valid for your webmail.")
            return False
        self.open_tab(url)
        return True

    def set_page_fullscreen(self, on):
        if on:
            self.fullscreen()
        else:
            self.unfullscreen()

    def _on_state(self, _w, event):
        self._fullscreen = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        self.apply_cards()

    def as_cards(self):
        """True if the page is a card: tabs down the side, the switch on, not full screen.

        Upstream: Browser.swift:3106 (asCards). With the column hidden the card goes
        edge to edge (App.swift:843, edgeToEdge).
        """
        settings = self.store.settings
        return (self.side == "left" and settings["layout_cards"]
                and (not getattr(self, "_fullscreen", False) or settings["layout_cards_full"])
                and self.strip_visible)

    def apply_cards(self):
        """Give the page area the card gap and corners, or take them away.

        Upstream: Design.swift:172-173 (cardGap 8, cardRadius 10), App.swift:846-855:
        the gap is on the side away from the column and along the bottom.
        """
        on = self.as_cards()
        self.overlay.set_margin_end(8 if on else 0)
        self.overlay.set_margin_bottom(8 if on else 0)
        # Upstream: Design.swift:173 (cardRadius 10).
        self.overlay.radius = 10 if on else 0
        self.overlay.queue_draw()

    # strip
    def refresh(self):
        """Match the strip to the tab list. Do it once in an idle call."""
        if not self._refresh_src:
            self._refresh_src = GLib.idle_add(self._do_refresh)

    def _do_refresh(self):
        self._refresh_src = 0
        self._sync_strip()
        return False

    def _sync_strip(self):
        animate, self._animate = self._animate, False
        self._prune_groups()
        self.strip.sync(self.shown_tabs(), self.active, animate)
        settings = self.store.settings
        self.strip.spacebar.sync(self.spaces, self.space_index, self.side == "top",
                                 settings["space_buttons"] and not self.strip.icons)
        self.strip.spacebar.set_visible(self.spaces_on and not settings["foot_profile_hidden"])
        self.sync_helm()
        self.sync_player()
        if not self.swipe.busy:
            self.strip.set_wash(self.space)
        self._set_title()

    def _set_title(self):
        self.set_title(((self.active.title + " - ") if self.active else "") + "cruxx browser")

    def icon_for(self, url):
        """Return a favicon of an open tab on the same host, or None."""
        host = store.host_of(url)
        for tab in self.tabs:
            if tab.favicon is not None and host and tab.host == host:
                return tab.favicon
        return None

    # tab operations
    def _sort_tabs(self):
        self.tabs.sort(key=lambda t: not t.pinned)
        self.tabs[:] = tabgroups.arrange(self.tabs)
        spaces.regroup(self.tabs, self.space.splits)

    def open_tab(self, url="", private=False, background=False, title="", pinned=False,
                 clean=False, opener=None, link=None):
        """Open a tab. If CLEAN is true, the user chose URL: drop tracking parameters.

        OPENER is the tab that a link came from. LINK is "front" or "behind" for
        a tab that a link opens. The setting "New tab position" decides the place.
        """
        if link and url and not private and not pinned:
            # "Send links to a space": a link to a site with a rule opens in that space.
            index = self.rule_space(url)
            if index is not None and index != self.space_index:
                return self.open_in_space(url, index)
        if clean and url:
            url = self.clean_url(url, private)
        settings = self.store.settings
        tab = Tab(self, url, title, pinned, private)
        if clean and security.is_file_url(url):
            # Agent A: the user chose a local file (address field, command line, xdg-open).
            # Page links never come here with a file: address. See Tab._file_allowed.
            tab._user_files.add(url)
        # A tab that a link opened keeps its opener (setting "Swipe back closes ...").
        tab.opener = opener if link else None
        self._animate = not self._no_anim
        self._undo_ok = False
        index = tabplace.insert_index(
            self.tabs, opener or self.active, settings["tabs_new_place"],
            from_link=link == "front",
            beside=link == "behind" or settings["tabs_front_beside"])
        if pinned:
            index = len(self.tabs)
        self.tabs.insert(index, tab)
        self._sort_tabs()
        if background:
            # A tab that waits keeps no page until the user goes to it.
            if url and not settings["tabs_lazy"] and (
                    security.loadable(url) or url in tab._user_files):
                tab.ensure_view()
            self.refresh()
            self.schedule_save()
        else:
            # select_tab shows the address field for a blank tab.
            self.select_tab(tab)
        return tab

    # links: send to a space, ask which space, little window
    def rule_space(self, url):
        """Return the index of the space that a rule sends URL to, or None."""
        settings = self.store.settings
        if not settings["spaces_links"] or not self.spaces_on or not security.loadable(url):
            return None
        return self._space_index_of(
            linkroutes.match(store.host_of(url), settings["spaces_link_rules"]))

    def _space_index_of(self, space_id):
        for index, space in enumerate(self.spaces):
            if space.id == space_id:
                return index
        return None

    def prune_link_rules(self):
        """Drop the rules (and the "other links" choice) of spaces that are gone."""
        ids = {space.id for space in self.spaces}
        settings = self.store.settings
        rules = linkroutes.drop_missing(settings["spaces_link_rules"], ids)
        try:
            if rules != settings["spaces_link_rules"]:
                self.store.set_option("spaces_link_rules", rules)
            if settings["spaces_link_other"] and settings["spaces_link_other"] not in ids:
                self.store.set_option("spaces_link_other", "")
        except OSError as exc:
            log.warning("link rules not saved: %s", exc)

    def open_in_space(self, url, index, reuse=False):
        """Go to space INDEX and open URL in a new tab there. Return the tab.

        A space with no tabs has a blank tab after the switch: the page uses it.
        With REUSE a single blank tab of the space is used too.
        """
        if not 0 <= index < len(self.spaces):
            return self.open_tab(url, clean=True)
        was_empty = not self.spaces[index].tabs
        self.switch_space(index)
        blank = [t for t in self.tabs if not t.pinned and self._is_blank(t)]
        if len(self.tabs) == 1 and blank and (was_empty or reuse):
            self.select_tab(blank[0])
            blank[0].load(url, clean=True)
            return blank[0]
        return self.open_tab(url, clean=True)

    def open_external(self, url, first=False):
        """Open URL that another app sent. Rules, the chooser and the little window apply."""
        settings = self.store.settings
        index = self.rule_space(url)
        if index is not None:
            # Upstream: Links.swift:477. A site that a rule sends to a space opens
            # there, as a tab: no small window, no question.
            self._finish_external(url, index, first, little=False)
        elif settings["links_little_tabs"] and self.go_to_page(url):
            return
        elif settings["links_ask"] and self.spaces_on and len(self.spaces) > 1:
            self.ask_space(lambda i: self._finish_external(url, i, first))
        else:
            other = (self._space_index_of(settings["spaces_link_other"])
                     if settings["spaces_links"] and self.spaces_on else None)
            self._finish_external(url, self.space_index if other is None else other, first)

    def _finish_external(self, url, index, first=False, little=True):
        if little and self.store.settings["links_little"]:
            self.open_little(url, index)
        elif index == self.space_index and not first:
            self.open_tab(url)
        else:
            self.open_in_space(url, index, reuse=first)

    def ask_space(self, done):
        """Show a small chooser over the page: one button for each space.

        DONE gets the index of the chosen space. Esc or a click outside chooses
        the current space.
        """
        if self._ask_pop is not None:
            self._ask_pop.popdown()
        pop = Gtk.Popover()
        pop.set_relative_to(self.stack)
        pop.set_modal(True)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.get_style_context().add_class("cruxx-pop")
        alloc = self.stack.get_allocation()
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = alloc.width // 2, alloc.height // 3, 1, 1
        pop.set_pointing_to(rect)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_border_width(12)
        title = Gtk.Label(label="Open the link in", xalign=0)
        title.get_style_context().add_class("cruxx-subtitle")
        box.pack_start(title, False, False, 0)
        state = {"done": False}

        def pick(index):
            if state["done"]:
                return
            state["done"] = True
            pop.popdown()
            self._ask_pop = None
            GLib.idle_add(lambda: done(index) and False)

        for index, space in enumerate(self.spaces):
            red, green, blue = spaces.COLOURS[space.colour][1:]
            dot = Gtk.DrawingArea()
            dot.set_size_request(10, 10)
            dot.set_valign(Gtk.Align.CENTER)

            def draw(_w, cr, rgb=(red / 255, green / 255, blue / 255)):
                cr.set_source_rgb(*rgb)
                cr.arc(5, 5, 5, 0, 6.2832)
                cr.fill()
                return False

            dot.connect("draw", draw)
            line = Gtk.Box(spacing=8)
            line.pack_start(dot, False, False, 0)
            line.pack_start(Gtk.Label(label=space.name, xalign=0), True, True, 0)
            item = Gtk.Button()
            item.set_relief(Gtk.ReliefStyle.NONE)
            item.add(line)
            item.connect("clicked", lambda _b, i=index: pick(i))
            box.pack_start(item, False, False, 0)
        pop.add(box)
        pop.connect("closed", lambda *_: pick(self.space_index))
        box.show_all()
        self._ask_pop = pop
        pop.popup()

    def open_little(self, url, index=None):
        """Open URL in a little window. Its page uses the web context of space INDEX."""
        if not (security.loadable(url) or security.is_file_url(url)):
            return None
        tab = Tab(self, "")
        tab.space_hint = (self.spaces[index] if index is not None
                          and 0 <= index < len(self.spaces) else self.space)
        window = little.LittleWindow(self, tab)
        self.littles.append(window)
        tab.load(url, clean=True)
        window.show_all()
        window.present()
        return window

    def close_little(self, window):
        """Close a little window and drop its page."""
        if window in self.littles:
            self.littles.remove(window)
        tab = window.tab
        window.release(tab)
        self._destroy_view(tab)
        tab.holder = None
        window.destroy()

    def keep_little(self, window):
        """Move the page of a little window into the main window as a new tab. No reload."""
        tab = window.tab
        if tab.view is None:
            self.close_little(window)
            return None
        index = self._space_index_of(tab.space_hint.id) if tab.space_hint else None
        if index is not None and index != self.space_index:
            was_empty = not self.spaces[index].tabs
            self.switch_space(index)
            if was_empty and len(self.tabs) == 1 and self._is_blank(self.tabs[0]):
                blank = self.tabs[0]
                self.tabs.remove(blank)
                self._destroy_view(blank)
        window.release(tab)
        if window in self.littles:
            self.littles.remove(window)
        tab.holder = None
        tab.space_hint = None
        window.destroy()
        self.adopt_view(tab)
        self.present()
        return tab

    def adopt_view(self, tab, opener=None):
        """Make TAB (it has a WebView with no place yet) a tab of this space."""
        tab.stored_url = tab.view.get_uri() or tab.stored_url
        settings = self.store.settings
        self._animate = not self._no_anim
        self._undo_ok = False
        index = tabplace.insert_index(
            self.tabs, opener or self.active, settings["tabs_new_place"],
            from_link=opener is not None, beside=settings["tabs_front_beside"])
        self.tabs.insert(index, tab)
        self._sort_tabs()
        self.add_view(tab)
        self.select_tab(tab)

    def start_popup(self, opener, uri):
        """A page asked for a new window. Return the new view (WebKit needs it now).

        Once the page says how big it wants to be (ready-to-show), a window with
        a size becomes a little window. Another one becomes a tab.
        """
        tab = Tab(self, "", private=opener.private)
        tab.related = opener.view
        tab.space_hint = self.space_of(opener) or self.space
        tab.holder = little.Pending()
        tab.ensure_view()
        tab.related = None
        view = tab.view
        tab.tune_shield(store.host_of(uri))
        state = {"done": False}
        self._popups.add(tab)

        def decide(*_args):
            if state["done"]:
                return False
            state["done"] = True
            self._popups.discard(tab)
            if tab.view is not view:
                return False
            # Upstream: Browser.swift:9222. A pop-up with a size (or with no
            # tool bar) is a window of its own; Windows.swift:350 gives its size.
            geometry = view.get_window_properties().get_geometry()
            main_width, main_height = self.get_size()
            screen_width, screen_height = self._screen_size()
            size = linkroutes.asked_size(geometry.width, geometry.height,
                                         main_width, main_height,
                                         screen_width, screen_height)
            if size:
                window = little.LittleWindow(self, tab, size)
                self.littles.append(window)
                window.show_all()
                window.present()
            else:
                tab.holder = None
                tab.space_hint = None
                self.adopt_view(tab, opener if opener in self.all_tabs() else None)
            return False

        def gone(*_args):
            if not state["done"]:
                state["done"] = True
                self._popups.discard(tab)
                self._destroy_view(tab)
                tab.holder = None

        view.connect("ready-to-show", decide)
        view.connect("close", gone)
        GLib.timeout_add_seconds(10, decide)
        return view

    def _screen_size(self):
        """Return the size of the free area of the screen that shows this window."""
        display = self.get_display()
        gdk_window = self.get_window()
        monitor = (display.get_monitor_at_window(gdk_window) if gdk_window is not None
                   else display.get_primary_monitor() or display.get_monitor(0))
        area = monitor.get_workarea()
        return area.width, area.height

    def go_to_page(self, url):
        """Select an open tab that shows URL (ignoring the fragment). Return True if found."""
        want = pins.bare(url)
        for index, space in enumerate(self.spaces):
            for tab in space.tabs:
                if not tab.private and tab.url and pins.bare(tab.url) == want:
                    if index != self.space_index:
                        self.switch_space(index)
                    self.select_tab(tab)
                    return True
        return False

    def clean_url(self, url, private=False):
        """Return URL without click trackers if the setting is on. Private tabs always."""
        if private or self.store.settings["privacy_click_ids"]:
            return cleanlink.clean_link(url)
        return url

    def open_in_current(self, url, clean=False):
        """Load URL in the active tab. CLEAN means that the user typed or pasted it:
        then the rules of "Send links to a space" and the launcher window apply."""
        old = self.active
        if (clean and old is not None and old is self.launcher_blank and self._is_blank(old)
                and self.store.settings["launcher_little"] and security.loadable(url)):
            # The address field that a launcher raised counts as another app:
            # a rule of a site comes first, then the small window.
            # Upstream: SpaceRoutes.swift:13-14 and Links.swift:477.
            self.launcher_blank = None
            index = self.rule_space(url)
            if index is None:
                self.open_little(url, self.space_index)
            else:
                if self._is_blank(old) and len(self.tabs) > 1:
                    self.close_tab(old)
                self.open_in_space(url, index)
            return
        # Upstream: SpaceRoutes.swift:19-22. An address typed in the window stays
        # where it is: the rules do not apply to it.
        if self.active is None:
            self.open_tab(url, clean=clean)
        else:
            self.active.load(url, clean=clean)

    def select_tab(self, tab):
        if tab not in self.shown_tabs():
            return
        # Paused from the player and gone to: the pause is the page's now.
        # Upstream: Browser.swift:5208.
        if tab.stilled:
            tab.hand_pause()
        self.close_find()
        self._peek_for_tab(tab)
        self.hide_prompts(refocus=False)
        self._hide_status()
        self._undo_ok = False
        now = time.monotonic()
        if self.active is not None:
            self.active.last_active = now
            if self.active is not tab:
                self.space.previous = self.active
        tab.last_active = now
        gone_from = self.active if self.active is not tab else None
        self.active = tab
        self.float_leaving(gone_from)
        # A pin of the first space can be active in another space. It has no
        # place in the list of this space.
        if not tab.private and tab in self.tabs:
            self.space.last_normal = self.tabs.index(tab)
        self._show(tab)
        self._sync_bars()
        self._sync_strip()
        self._sync_wall()
        self._sync_loadline()
        self.schedule_save()
        # The tab that was left can sleep now.
        self._sleep_rearm()
        if tab.url:
            tab.view.grab_focus()
        self.show_field_if_blank()

    def show_field_if_blank(self):
        """Show the address field if the active tab is blank. One rule for all paths.

        Every path that makes a tab active ends in select_tab. It calls this.
        The field stays hidden over a floating tab, a pair, a peek card, a
        panel, or when a prompt is open already.
        """
        tab = self.active
        if (tab is None or tab.floating or tab.peek or not self._is_blank(tab)
                or self.split_of(tab) is not None or self.peek_shown()
                or self.prompt.is_open() or self.switcher.is_open()
                or self.panel.is_open()):
            return
        self.focus_omnibox()

    def run_command(self, offer):
        """Do a command row of the address field: open a settings section or call a method."""
        self.hide_prompts(refocus=False)
        if offer.get("section"):
            self.open_settings(offer["section"])
        else:
            getattr(self, offer["method"])()
        self.show_field_if_blank()

    def close_tab(self, tab, going_back=False):
        """Close TAB. GOING_BACK: land on the tab seen before, as a swipe back does
        (Upstream: Browser.swift:5412, close(_:goingBack:))."""
        if tab not in self.shown_tabs():
            return
        if tab.pinned:
            # Close does not remove a pin. It puts the pin down.
            self.put_down(tab)
            return
        if self.peek is not None and self.peek_source is tab:
            self.close_peek(refocus=False)
        index = self.tabs.index(tab)
        closed_url = not tab.private and bool(tab.url)
        if not tab.private and tab.url:
            self.closed.append({"url": tab.url, "title": tab.title, "pinned": tab.pinned})
            del self.closed[:-CLOSED_CAP]
        self.clear_permission_bars(tab)
        # The other pane of a pair takes the whole area.
        split = self.split_of(tab)
        partner = split.other(tab) if split is not None else None
        if split is not None:
            self._drop_split(split)
        self.tabs.remove(tab)
        self._destroy_view(tab)
        self._animate = not self._no_anim
        settings = self.store.settings
        if tab is self.active or not self.tabs:
            chosen = tabplace.after_close(
                self.tabs, index, self.space.previous,
                settings["tabs_close_goes_back"] or going_back, settings["tabs_new_after_last"],
                partner, blank=not tab.url or tab.url == "about:blank", empty_closes=True)
            if chosen == tabplace.CLOSE_WINDOW:
                # An empty tab beside pins that are all put down: the window closes,
                # so that pin, new tab, pin, new tab does not loop. Upstream: 0a5a44c.
                GLib.idle_add(self.close)
                chosen = None
                self.open_tab()
            elif chosen is None:
                self.open_tab()
            else:
                self.select_tab(chosen)
        elif partner is not None and partner is self.active:
            self._show(partner)
        self.refresh()
        self.schedule_save()
        self.show_field_if_blank()
        # Ctrl+Z reopens this tab while closing it is the last thing done.
        self._undo_ok = bool(closed_url)
        self._undo_at = time.monotonic()

    def reopen_closed(self):
        if self.closed:
            item = self.closed.pop()
            self.open_tab(item["url"], title=item["title"], pinned=item["pinned"])

    def duplicate(self, tab=None):
        tab = tab or self.active
        if tab and tab.url:
            self.open_tab(tab.url, private=tab.private)

    def toggle_pin(self):
        if self.active:
            if self.active.pinned:
                self.unpin_tab(self.active)
            else:
                self.pin_tab(self.active)

    def pin_tab(self, tab):
        """Pin TAB at its page. A private tab cannot be a pin."""
        if tab.pinned or tab.private or tab not in self.tabs:
            return
        split = self.split_of(tab)
        if split is not None:
            # Pinned tabs cannot be in a pair.
            self._drop_split(split)
            self._show(self.active)
        tab.pinned = True
        tab.group = ""
        self._sort_tabs()
        self.refresh()
        self.schedule_save()

    def set_pin_listed(self, tab, on):
        """Show the pin TAB as a row (ON) or a square. Upstream: Tab.listed."""
        if not tab.pinned or tab not in self.tabs or tab.listed == bool(on):
            return
        tab.listed = bool(on)
        if not tab.listed:
            tab.folder = ""
        self.refresh()
        self.schedule_save()

    def clear_loose_tabs(self):
        """Close the loose tabs under the line. Pins stay. Upstream: Browser.swift:5668 (clear).

        If the tab in front goes, an empty tab takes its place first.
        """
        going = [t for t in self.tabs if not t.pinned and not t.floating
                 and self.split_of(t) is None]
        if not going:
            return
        if self.active in going and not (len(going) == 1 and self._is_blank(going[0])):
            self.open_tab()
        for tab in going:
            if tab is not self.active:
                self.close_tab(tab)

    def unpin_tab(self, tab):
        """Make the pin TAB a loose tab. This clears its home and its name."""
        if not tab.pinned or tab not in self.tabs:
            return
        tab.pinned = False
        tab.listed = False
        tab.folder = ""
        self._sort_tabs()
        self.refresh()
        self.schedule_save()

    def put_down(self, tab):
        """Close a pin: let go of its page. The pin stays in its place.

        The pin goes back to its home page if the setting says so. If the pin
        was active, the window selects the tab that was active before it.
        """
        shown = self.shown_tabs()
        if not tab.pinned or tab not in shown:
            return
        if tab is self.active:
            chosen = pins.put_down_next(shown, tab, self.space.previous)
            if chosen is None:
                self.open_tab()
            else:
                self.select_tab(chosen)
        view = tab.view
        if self.store.settings["pins_go_home"] and tab.home:
            tab.stored_url = tab.home
            tab.stored_title = ""
        elif view is not None:
            tab.stored_url = view.get_uri() or tab.stored_url
            if view.get_title():
                tab.stored_title = view.get_title()
        if view is not None:
            self.clear_permission_bars(tab)
            self._destroy_view(tab)
            tab.manager = None
            tab.reader = False
        log.debug("pin put down")
        self.tab_changed(tab)
        self.refresh()
        self.schedule_save()

    def pin_go_home(self, tab):
        """Send the pin TAB back to its home page. Return True if it moved."""
        if not tab.pinned or not tab.wandered:
            return False
        if tab.view is None:
            tab.stored_url = tab.home
            tab.stored_title = ""
            tab.ensure_view()
        else:
            tab.load(tab.home)
        self.tab_changed(tab)
        return True

    def pin_ctrl_click(self, tab):
        """Ctrl+click on a pin.

        A wandered pin gives its page to a new loose tab, with its history.
        The pin goes back to its home, asleep. A pin at home opens its home
        in a new loose tab.
        """
        if not tab.pinned or tab not in self.tabs:
            return None
        if not self.store.settings["pins_command_new_tab"]:
            self.select_tab(tab)
            return None
        if not tab.wandered:
            return self.open_tab(tab.home or tab.url, clean=False)
        pin = Tab(self, tab.home, "", True)
        pin.pin_title = tab.pin_title
        index = self.tabs.index(tab)
        # The old tab keeps its WebView. It becomes loose and stays where it is.
        tab.pinned = False
        self.tabs.insert(index, pin)
        self._animate = not self._no_anim
        self._sort_tabs()
        self.refresh()
        self.schedule_save()
        return tab

    def cycle(self, delta):
        shown = self.shown_tabs()
        if self.active in shown:
            self.select_tab(shown[(shown.index(self.active) + delta) % len(shown)])

    def jump(self, number):
        shown = self.shown_tabs()
        if not shown:
            return
        target = shown[-1] if number == 9 else shown[min(number - 1, len(shown) - 1)]
        # The number of the pin you are on takes you back to the tab you were on.
        # Upstream: Browser.swift:6639-6648 (select(index:), tabBefore).
        if target.pinned and target is self.active:
            before = [t for t in shown if t is not target]
            if before:
                target = max(before, key=lambda t: t.last_active)
        self.select_tab(target)

    # tab callbacks
    def heard(self, tab, noisy):
        """A tab's sound started or stopped. Upstream: Player.swift:101."""
        self.sounding.heard(tab, noisy, tab.stilled)

    def player_tab(self):
        """Return the tab that the player row is for, or None. Upstream: Player.swift:84."""
        if self.side != "left" or self.strip.icons:
            return None
        return self.sounding.pick(self.shown_tabs(), self.visible_tabs(),
                                  self.store.settings["sidebar_player"])

    def sync_player(self):
        self.strip.sync_player(self.player_tab())

    def tab_changed(self, tab):
        """A title, address or icon changed. Update its row in place."""
        if tab.peek:
            self._set_peek_head(tab)
            return
        if tab.holder is not None:
            tab.holder.changed(tab)
            return
        self.strip.update(tab, self.active)
        if tab is self.active:
            self.sync_helm()
        self.sync_player()
        self.schedule_save()
        if tab.favicon is not None and self.store.settings["bookmarks_bar"]:
            self._queue_bookmarks()
        if tab is self.active:
            self._set_title()
            self._sync_wall()

    def load_changed(self, tab, event):
        if tab is self.active:
            self._sync_loadline()
            self.sync_helm()
        if event == WebKit2.LoadEvent.FINISHED:
            # A private peek is not recorded, like a private tab.
            if not tab.private:
                self.store.add_visit(tab.url, tab.title if tab.view.get_title() else "")
            if self.finished_cb and not tab.peek and tab.holder is None:
                self.finished_cb(tab)
        if event in (WebKit2.LoadEvent.COMMITTED, WebKit2.LoadEvent.FINISHED):
            self.tab_changed(tab)

    def load_failed(self, tab):
        if self.failed_cb and not tab.peek and tab.holder is None:
            self.failed_cb(tab)

    # address field and tab switcher
    def focus_omnibox(self):
        """Show the address field with the current address selected."""
        tab = self.active
        if tab is None:
            return
        self.switcher.close()
        text = omnibox.editable(tab.url) if tab.url != "about:blank" else ""
        # Over a page the page is dimmed. An empty tab has no cover.
        motion.fade(self.scrim, bool(text))
        self.prompt.open(text)

    def open_switcher(self):
        self.prompt.close()
        motion.fade(self.scrim, True)
        self.switcher.open("")

    def hide_prompts(self, refocus=True):
        was_open = self.prompt.is_open() or self.switcher.is_open()
        self.prompt.close()
        self.switcher.close()
        motion.fade(self.scrim, False)
        if was_open and refocus and self.active and self.active.view:
            self.active.view.grab_focus()

    # status line
    def link_hover(self, tab, uri):
        """Show the link under the pointer. Hide it a moment after it goes."""
        if tab not in self.visible_tabs():
            return
        if self._status_src:
            GLib.source_remove(self._status_src)
            self._status_src = 0
        if not uri:
            self._status_src = GLib.timeout_add(STATUS_HIDE_MS, self._hide_status)
            return
        area = self.overlay.get_allocation()
        self.status.set_max_width_chars(max(10, int(min(area.width * 0.6, 640) / 7)))
        self.status.set_text(uri[:600])
        # A bubble under the pointer moves to the other corner.
        self.status.set_halign(Gtk.Align.END if self._pointer_in_corner(area)
                               else Gtk.Align.START)
        motion.fade(self.status, True, STATUS_FADE_S)

    def _hide_status(self):
        if self._status_src:
            GLib.source_remove(self._status_src)
        self._status_src = 0
        motion.fade(self.status, False, STATUS_FADE_S)
        return False

    def _pointer_in_corner(self, area):
        window = self.get_window()
        if window is None:
            return False
        device = Gdk.Display.get_default().get_default_seat().get_pointer()
        _w, x, y, _mask = window.get_device_position(device)
        origin = self.overlay.translate_coordinates(self, 0, 0)
        if origin is None:
            return False
        x, y = x - origin[0], y - origin[1]
        return area.height - y < 50 and x < min(area.width * 0.6, 640) + 22

    # find
    def open_find(self):
        if self.active is None:
            return
        self.hide_prompts(refocus=False)
        self._wire_find(self.active)
        self._find_open = True
        motion.fade(self.find_bar, True)
        self.find_entry.grab_focus()
        self.find_entry.select_region(0, -1)
        self._on_find_changed(self.find_entry)

    def close_find(self):
        if self._find_open:
            self._find_open = False
            motion.fade(self.find_bar, False)
            if self.active and self.active.view:
                self.active.view.get_find_controller().search_finish()
                self.active.view.grab_focus()

    def _wire_find(self, tab):
        """Connect the find results of TAB once."""
        if tab.view is None or getattr(tab, "find_wired", False):
            return
        tab.find_wired = True
        controller = tab.view.get_find_controller()
        controller.connect("found-text", self._on_found, tab)
        controller.connect("failed-to-find-text", self._on_not_found, tab)

    def _on_found(self, _controller, count, tab):
        if tab is self.active:
            self._show_found("%d match%s" % (count, "" if count == 1 else "es"), False)

    def _on_not_found(self, _controller, tab):
        if tab is self.active:
            self._show_found("No matches", True)

    def _show_found(self, text, missed):
        self.find_count.set_text(text)
        context = self.find_bar.get_style_context()
        (context.add_class if missed else context.remove_class)("missed")

    def _on_find_changed(self, entry):
        if not (self.active and self.active.view):
            return
        controller = self.active.view.get_find_controller()
        text = entry.get_text()
        if not text:
            self._show_found("", False)
        if text:
            options = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
            controller.search(text, int(options), 1000)
        else:
            controller.search_finish()

    def _find_step(self, backwards):
        if self.active and self.active.view:
            controller = self.active.view.get_find_controller()
            (controller.search_previous if backwards else controller.search_next)()

    def _on_find_key(self, _entry, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._find_step(bool(event.state & Gdk.ModifierType.SHIFT_MASK))
            return True
        return False

    # reader, hide, zoom
    def toggle_reader(self):
        tab = self.active
        if tab is None or tab.view is None or not tab.url:
            return
        if tab.reader:
            tab.view.reload()
            return
        if self.store.settings["reader_twins"]:
            # Upstream: Tab.swift:519-524. A second press meanwhile is the same request.
            tab.seek_twin()
            return
        self.guess_reader(tab)

    def _reader_theme(self):
        keys = ("accent", "muted", "background", "lighter_background",
                "foreground", "light_foreground")
        palette = self.colors if self.store.settings["reader_follows"] else theme.LIGHT
        return {k: palette[k] for k in keys}

    def guess_reader(self, tab):
        """The page's own article, worked out from the page. Upstream: Tab.swift:566."""
        if tab.view is None:
            return
        tab.run_in_world(js_call(read_resource("reader.js"), self._reader_theme()))
        tab.reader = True

    def show_twin(self, tab, html, title, source):
        """Draw the site's markdown in the page. Upstream: Reader.swift:550 (show)."""
        if tab.view is None:
            return
        tab.run_in_world(js_call(read_resource("reader-twin-show.js"), {
            "html": html, "title": title, "from": source, "theme": self._reader_theme()}))
        tab.reader = True

    def start_hide(self):
        if self.active and self.active.view and self.active.url:
            # The picker box wears the red of the theme (a validated "#rrggbb").
            self.active.run_in_world(
                read_resource("hide.js").replace("__CRUXX_RED__", self.colors["red"]))
            self.active.view.grab_focus()

    def hide_selector(self, tab, selector):
        if tab.private:
            return
        try:
            stored = self.store.add_hidden(tab.host, selector)
        except OSError as exc:
            log.warning("hidden rule save failed: %s", exc)
            return
        if stored:
            for other in self.all_tabs():
                other.update_hidden_script()
            tab.run_in_world(js_call(read_resource("hidden.js"), self.store.hidden))
        else:
            log.debug("hide selector rejected")

    def unhide_site(self):
        tab = self.active
        if tab and tab.host:
            try:
                self.store.clear_hidden(tab.host)
            except OSError as exc:
                log.warning("hidden rules clear failed: %s", exc)
            for other in self.all_tabs():
                other.update_hidden_script()
            tab.view.reload()

    def zoom(self, step):
        if self.active and self.active.view:
            view = self.active.view
            level = (self.store.settings["page_zoom"] if step == 0
                     else view.get_zoom_level() + step)
            self.set_zoom_level(self.active, level)

    # clipboard
    def copy_url(self):
        if self.active and self.active.url:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.active.url, -1)

    def paste_and_go(self):
        def got(_clipboard, text):
            url = omnibox.classify(text or "", *omnibox.engine_of(self.store.settings))
            if url:
                self.open_in_current(url, clean=True)
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_text(got)

    def _queue_bookmarks(self):
        """Draw the bookmarks bars once, soon, after favicons arrive."""
        if not self._bm_queued:
            self._bm_queued = GLib.timeout_add(400, self._bm_later)

    def _bm_later(self):
        self._bm_queued = 0
        self.refresh_bookmarks()
        return False

    def refresh_bookmarks(self):
        """Draw both bookmarks bars again. Only one of them shows."""
        self.bm_bar.refresh()
        self.bm_side.refresh()
        if self.panel.is_open() and self.panel.mode == "bookmarks":
            self.panel.populate()

    def bookmark(self):
        tab = self.active
        if tab and not tab.private and tab.url:
            try:
                self.store.add_bookmark(tab.url, tab.title)
            except OSError as exc:
                log.warning("bookmark save failed: %s", exc)
            self.refresh_bookmarks()

    # permissions, TLS, external
    def _saved_permission(self, tab, origin, kind):
        """Return True, False or None for a saved answer."""
        if tab.private and kind in self.private_grants.get(origin, {}):
            return self.private_grants[origin][kind]
        return self.store.permission(origin, kind)

    def _remember(self, tab, origin, kind, allowed):
        if kind in NEVER_REMEMBER or not security.remember_allowed(origin):
            return
        if tab.private:
            self.private_grants.setdefault(origin, {})[kind] = bool(allowed)
            return
        try:
            self.store.remember_permission(origin, kind, allowed)
        except OSError as exc:
            log.warning("permission save failed: %s", exc)

    def ask_permission(self, tab, request):
        if isinstance(request, WebKit2.PointerLockPermissionRequest):
            request.allow()
            return True
        if (isinstance(request, WebKit2.NotificationPermissionRequest)
                and not self.store.settings["notifications_ask"]):
            # Upstream: Prefs.swift:464. Off: no prompt, no saved answer.
            request.deny()
            return True
        kinds = None
        if isinstance(request, WebKit2.UserMediaPermissionRequest):
            kinds = media_kinds(request)
        else:
            for cls, name in PERMISSION_KINDS:
                if isinstance(request, cls):
                    kinds = [name]
                    break
        if kinds is None:
            kinds = ["this permission"]
        host = tab.host
        origin = security.permission_origin(tab.url)
        if not host or not origin:
            request.deny()
            return True
        saved = [self._saved_permission(tab, origin, k) for k in kinds]
        if all(v is True for v in saved):
            request.allow()
            return True
        if any(v is False for v in saved):
            request.deny()
            return True
        key = "+".join(kinds)
        for old in self.bars.get_children():
            if old.tab is tab and old.key == key:
                # One question for each tab and kind. Deny the extra request.
                request.deny()
                return True
        bar = Gtk.InfoBar()
        bar.tab = tab
        bar.key = key
        bar.request = request
        bar.answered = False
        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        label.set_text("%s wants %s" % (host, " and ".join(kinds)))
        content = bar.get_content_area()
        content.pack_start(label, True, True, 0)
        # A private tab keeps answers in memory. It has no Remember choice.
        remember = Gtk.CheckButton(label="Remember")
        can_ask = (not tab.private and security.remember_allowed(origin)
                   and not any(k in NEVER_REMEMBER for k in kinds))
        if can_ask:
            content.pack_start(remember, False, False, 0)
        bar.add_button("Allow", Gtk.ResponseType.YES)
        bar.add_button("Deny", Gtk.ResponseType.NO)

        def answered(_bar, response):
            if bar.answered:
                return
            bar.answered = True
            allowed = response == Gtk.ResponseType.YES
            bar.destroy()
            (request.allow if allowed else request.deny)()
            if tab.private or (can_ask and remember.get_active()):
                for kind in kinds:
                    self._remember(tab, origin, kind, allowed)

        bar.connect("response", answered)
        self.bars.pack_start(bar, False, False, 0)
        bar.show_all()
        self._sync_bars()
        return True

    def clear_permission_bars(self, tab):
        """Destroy the permission bars of TAB. Deny their requests."""
        for bar in list(self.bars.get_children()):
            if bar.tab is tab:
                if not bar.answered:
                    bar.answered = True
                    bar.request.deny()
                bar.destroy()

    def _sync_bars(self):
        for bar in self.bars.get_children():
            bar.set_visible(bar.tab is self.active)

    def confirm_external(self, uri, source_host=""):
        if self._external_open:
            # One dialog at a time. Drop the extra request.
            return False
        self._external_open = True
        try:
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.YES_NO, text="Open in external app?")
            dialog.set_property("secondary-text", "Scheme: %s\nFrom site: %s\n\n%s" % (
                security.display_uri(security.uri_scheme(uri), 40),
                security.display_uri(source_host or "(none)", 100),
                security.display_uri(uri, 200)))
            response = dialog.run()
            dialog.destroy()
        finally:
            self._external_open = False
        if response == Gtk.ResponseType.YES:
            try:
                Gio.AppInfo.launch_default_for_uri(uri, None)
            except GLib.Error as exc:
                log.warning("external launch failed: %s", exc.message)
        return False

    # downloads
    def _on_download_started(self, _ctx, download):
        try:
            uri = download.get_request().get_uri()
        except (AttributeError, GLib.Error):
            uri = ""
        # "path" is the file that we made for it. "uri" is for Retry.
        item = {"name": "download", "progress": 0.0, "done": False,
                "failed": False, "dir": "", "download": download,
                "view": download.get_web_view(), "path": "",
                "uri": uri if security.loadable(uri) else ""}
        self.downloads.append(item)
        del self.downloads[:-50]
        self.dl_button.sync()
        download.connect("decide-destination", self._on_decide_destination, item)
        download.connect("notify::estimated-progress", self._on_download_progress, item)
        download.connect("finished", self._on_download_end, item, False)
        download.connect("failed", self._on_download_end, item, True)

    def download_folder(self):
        """Return the folder for downloads: the setting, or the Downloads folder."""
        chosen = self.store.settings["downloads_dir"]
        if chosen and os.path.isdir(chosen):
            return chosen
        return (GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
                or os.path.expanduser("~/Downloads"))

    def capture_page(self, kind="png"):
        """Save the page in front as a picture (PNG) or a PDF. Ask where first.

        The dialog confirms before it overwrites a file. Nothing is kept
        without that answer. Setting "pages_capture" gates it.
        Upstream: Snap.swift:538 (snap), shortened to the whole page.
        """
        tab = self.active
        if (not self.store.settings["pages_capture"] or tab is None or tab.view is None
                or self._is_blank(tab)):
            return False
        chooser = Gtk.FileChooserNative.new(
            "Save the page", self, Gtk.FileChooserAction.SAVE, "Save", "Cancel")
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(capture.file_name(kind))
        try:
            folder = self.download_folder()
            os.makedirs(folder, exist_ok=True)
            chooser.set_current_folder(folder)
        except OSError as exc:
            log.warning("capture folder failed: %s", exc)

        def answered(dialog, response):
            path = dialog.get_filename()
            dialog.destroy()
            self.capture_chooser = None
            if response == Gtk.ResponseType.ACCEPT and path:
                self.capture_to(tab, kind, capture.with_extension(path, kind))

        chooser.connect("response", answered)
        self.capture_chooser = chooser
        chooser.show()
        return True

    def capture_png(self):
        return self.capture_page("png")

    def capture_pdf(self):
        return self.capture_page("pdf")

    def capture_to(self, tab, kind, path):
        """Write the page of TAB to PATH as KIND. The path is already confirmed."""
        view = tab.view
        if view is None:
            return
        if kind == "pdf":
            op = WebKit2.PrintOperation.new(view)
            settings = Gtk.PrintSettings()
            settings.set_printer("Print to File")
            settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, GLib.filename_to_uri(path, None))
            settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
            op.set_print_settings(settings)
            op.connect("failed", lambda _o, err: self.toast("Could not save the PDF"))
            op.connect("finished", lambda _o: self.toast("Saved " + os.path.basename(path)))
            op.print_()
            return

        def got(_view, result):
            try:
                surface = view.get_snapshot_finish(result)
                width, height = capture.fit(surface.get_width(), surface.get_height())
                if not width:
                    raise ValueError("empty picture")
                if (width, height) != (surface.get_width(), surface.get_height()):
                    cut = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
                    cr = cairo.Context(cut)
                    cr.set_source_surface(surface, 0, 0)
                    cr.paint()
                    surface = cut
                surface.write_to_png(path)
                self.toast("Saved " + os.path.basename(path))
            except (GLib.Error, ValueError, OSError, cairo.Error) as exc:
                log.warning("capture failed: %s", exc)
                self.toast("Could not save the picture")

        view.get_snapshot(WebKit2.SnapshotRegion.FULL_DOCUMENT,
                          WebKit2.SnapshotOptions.NONE, None, got)

    def _ask_destination(self, download, directory, suggested, item):
        """Ask where to save. Cancel the download if the user cancels."""
        name = security.safe_download_name(suggested)
        chooser = Gtk.FileChooserNative.new(
            "Save file", self, Gtk.FileChooserAction.SAVE, "Save", "Cancel")
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(name)
        try:
            os.makedirs(directory, exist_ok=True)
            chooser.set_current_folder(directory)
        except OSError as exc:
            log.warning("download folder failed: %s", exc)

        def answered(dialog, response):
            path = dialog.get_filename()
            dialog.destroy()
            if response != Gtk.ResponseType.ACCEPT or not path:
                item["failed"] = True
                download.cancel()
            else:
                folder = os.path.dirname(path)
                safe = security.safe_download_name(os.path.basename(path))
                final = os.path.join(folder, safe)
                if final != path:
                    # The name changed. The user did not confirm this file.
                    # Take a free name, so that nothing gets overwritten.
                    try:
                        safe, final = security.reserve_name(folder, safe)
                    except OSError as exc:
                        log.warning("download destination failed: %s", exc)
                        item["failed"] = True
                        download.cancel()
                        self.panel.schedule()
                        return
                item["name"] = safe
                item["dir"] = folder
                item["path"] = final
                if item.pop("keep_folder", False) and self.set_option("downloads_dir", folder):
                    self.toast("New download folder: " + folder)
                # The chooser asked about an old file, or the empty file is ours.
                download.set_allow_overwrite(True)
                download.set_destination(GLib.filename_to_uri(final, None))
            self.panel.schedule()

        chooser.connect("response", answered)
        item["chooser"] = chooser
        chooser.show()

    def _on_decide_destination(self, download, suggested, item):
        directory = self.download_folder()
        if self.store.settings["downloads_ask"]:
            self._ask_destination(download, directory, suggested, item)
            return True
        try:
            os.makedirs(directory, exist_ok=True)
            name, path = security.reserve_name(
                directory, security.safe_download_name(suggested))
        except OSError as exc:
            # The folder refuses us. Ask where to save, once, and keep that
            # folder. Upstream: Browser.swift:10498 (commit 67ce0e8).
            log.warning("download destination failed: %s", exc)
            item["keep_folder"] = True
            self._ask_destination(download, directory, suggested, item)
            return True
        item["name"] = name
        item["dir"] = directory
        item["path"] = path
        # The empty file is ours. WebKit may write into it.
        download.set_allow_overwrite(True)
        download.set_destination(GLib.filename_to_uri(path, None))
        self.panel.schedule()
        return True

    def _on_download_progress(self, download, _pspec, item):
        item["progress"] = download.get_estimated_progress()
        self.dl_button.sync()
        self.panel.schedule()

    def _on_download_end(self, _download, *args):
        item, failed = args[-2], args[-1]
        if failed:
            item["failed"] = True
            self._drop_empty(item)
        else:
            item["done"] = True
        self.dl_button.sync()
        self.panel.schedule()

    @staticmethod
    def _drop_empty(item):
        """Delete the empty file that we made for a download that did not work (R-5)."""
        path = item.get("path")
        item["path"] = ""
        if not path:
            return
        try:
            if (os.path.isfile(path) and not os.path.islink(path)
                    and os.path.getsize(path) == 0):
                os.unlink(path)
        except OSError as exc:
            log.warning("empty download file not removed: %s", exc)

    def forget_download(self, item):
        """Take ITEM off the list.

        A running download goes on. WebKit 2.54 here crashes in
        webkit_download_cancel for a download that is under way (found in pass M),
        so no cancel call is made after the start.
        """
        if item in self.downloads:
            self.downloads.remove(item)
        self.dl_button.sync()

    def open_download(self, item):
        """Open the finished file with the program of the system."""
        path = item.get("path")
        if not path or not os.path.isfile(path):
            self.toast("The file is not there any more")
            return
        if not may_open(path):
            # A program or script must not start from one click. Show it instead.
            self.toast("This kind of file does not open from here. Show it in the folder.")
            return
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path, None), None)
        except GLib.Error as exc:
            log.warning("open file failed: %s", exc.message)
            self.toast("No program opens this file")

    def show_download(self, item):
        """Show the file in the file manager. Fall back to the folder.

        Method ShowItems of org.freedesktop.FileManager1 selects the file.
        """
        path = item.get("path")
        if not path or not os.path.exists(path):
            self.open_folder(item)
            return
        uri = GLib.filename_to_uri(path, None)

        def done(conn, result):
            try:
                conn.call_finish(result)
            except GLib.Error as exc:
                log.debug("ShowItems failed: %s", exc.message)
                self.open_folder(item)

        try:
            conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            conn.call("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                      "org.freedesktop.FileManager1", "ShowItems",
                      GLib.Variant("(ass)", ([uri], "")), None,
                      Gio.DBusCallFlags.NONE, 3000, None, done)
        except GLib.Error as exc:
            log.debug("no session bus: %s", exc.message)
            self.open_folder(item)

    def retry_download(self, item):
        """Start a failed download again from its address."""
        uri = item.get("uri")
        tab = self.active
        view = tab.view if tab is not None and tab.view is not None else item.get("view")
        if not uri or view is None:
            self.toast("This download can not start again")
            return
        self.forget_download(item)
        view.download_uri(uri)

    def open_folder(self, item):
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(item["dir"], None), None)
        except GLib.Error as exc:
            log.warning("open folder failed: %s", exc.message)

    # session
    def schedule_save(self):
        # Upstream: Browser.swift:4529-4538 (session write debounce 1.2 s).
        # The store drops a write if the bytes did not change.
        if not self._save_src:
            self._save_src = GLib.timeout_add(1200, self._save_timer)

    def _save_timer(self):
        self._save_src = 0
        self.save_session()
        return False

    def save_session(self):
        rows = []
        for space in self.spaces:
            normal = [t for t in space.tabs if not t.private]
            if space.active is not None and space.active in normal:
                active = normal.index(space.active)
            else:
                active = max(0, min(space.last_normal, len(normal) - 1))
            rows.append({
                "name": space.name, "icon": space.icon, "active": active,
                "id": space.id, "colour": space.colour,
                "gradient": space.gradient, "strength": space.strength,
                "shares_sign_ins": space.shares_sign_ins,
                "tabs": [{"url": t.url, "title": t.page_title, "pinned": t.pinned,
                          "custom_title": t.custom_title, "home": t.home,
                          "pin_title": t.pin_title,
                          "listed": bool(t.pinned and t.listed),
                          "folder": t.folder if t.pinned and t.listed else "",
                          "group": t.group if not t.pinned else ""} for t in normal],
                "folders": space.folders, "groups": space.groups,
                # A pair with a private tab is not saved.
                "splits": spaces.split_rows(normal, space.splits)})
        now = rows[self.space_index]
        try:
            self.store.save_session(now["tabs"], now["active"], self.side,
                                    space_rows=rows, current=self.space_index)
        except OSError as exc:
            log.warning("session save failed: %s", exc)

    def restore_session(self, urls, private_urls=0):
        # The restored rows appear at once. No row slides.
        self._no_anim = True
        try:
            self._restore_session(urls, private_urls)
        finally:
            self._no_anim = False
            self._animate = False

    def _restore_session(self, urls, private_urls):
        session = self.store.load_session()
        if self.store.recovered:
            # R-13: tell the user. The bad file stays as a copy.
            GLib.idle_add(self.toast, "Could not read your last session. Saved copy: "
                          + os.path.basename(self.store.recovered))
        self.side = session["side"]
        self._layout()
        restored = []
        for entry in session["spaces"]:
            space = spaces.Space(entry["name"], entry["icon"], entry["colour"],
                                 entry["id"], entry["shares_sign_ins"],
                                 entry.get("gradient"), entry.get("strength"))
            rows = entry["tabs"] if self.store.settings["restore_session"] else []
            for row in rows:
                tab = Tab(self, row["url"], row["title"], row["pinned"])
                tab.custom_title = row["custom_title"]
                tab.home = row["home"]
                tab.pin_title = row["pin_title"]
                tab.listed = bool(row.get("listed") is True and row["pinned"])
                tab.folder = row.get("folder", "") if tab.listed else ""
                tab.group = row.get("group", "") if not row["pinned"] else ""
                space.tabs.append(tab)
            space.folders = entry.get("folders", [])
            space.groups = entry.get("groups", [])
            space.tabs.sort(key=lambda t: not t.pinned)
            if space.tabs:
                space.last_normal = min(entry["active"], len(space.tabs) - 1)
                space.active = space.tabs[space.last_normal]
            if self.split_on() and rows:
                for item in entry["splits"]:
                    space.splits.append(spaces.Split(
                        space.tabs[item["a"]], space.tabs[item["b"]], item["ratio"]))
            spaces.regroup(space.tabs, space.splits)
            restored.append(space)
        self.spaces = restored
        self.space_index = session["current"]
        self.prune_link_rules()
        if self.tabs:
            self.select_tab(self.space.active)
        for url in urls:
            self.open_tab(url)
        for _ in range(private_urls):
            self.open_tab(private=True)
        if not self.tabs:
            self.open_tab()

    @staticmethod
    def _is_blank(tab):
        return not tab.url or tab.url == "about:blank"

    # keyboard
    def _undo_over(self, *_args):
        """A focus change ends the chance of Ctrl+Z to reopen a tab.

        The close itself moves the focus. Ignore that for a short time.
        """
        if time.monotonic() - self._undo_at > UNDO_FOCUS_GRACE_S:
            self._undo_ok = False
        return False

    def _on_key(self, _widget, event):
        # Super counts as Ctrl, like Cmd on the Mac. Hyprland takes the Super
        # keys that it binds. Only the others come here.
        ctrl, shift, alt = shortcuts.modifiers(event.state)
        name = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or ""
        if name != "z" and not name.endswith(("_L", "_R")):
            # Any other key ends the chance of Ctrl+Z to reopen a tab. In a page,
            # the key can be text, and Ctrl+Z must undo that text.
            self._undo_ok = False
        if name in ("Control_L", "Control_R") and not shift and not alt:
            self.show_key_numbers(True)
        if name in ("escape", "Escape") and self.tab_switcher.is_active():
            self.tab_switcher.finish(go=False)
            return True
        if self.tab_switcher.is_active() and not alt:
            if ctrl and not shift and self.tab_switcher.act(name):
                return True
            if not ctrl and name in ("Left", "Right", "Up", "Down"):
                self.tab_switcher.move(-1 if name in ("Left", "Up") else 1)
                return True
        if name == "escape" or name == "Escape":
            if (self._fullscreen and self.store.settings["fullscreen_escape_twice"]
                    and time.monotonic() - self._esc_armed > ESC_TWICE_S):
                self._esc_armed = time.monotonic()
                self.toast("Press Esc again to leave full screen")
                return True
            return self._escape()
        if name == "F5":
            return self._do(lambda: self.active and self.active.view and self.active.view.reload())
        if name == "F11":
            return self._do(lambda: self.set_page_fullscreen(not self._fullscreen))
        if name == "F12":
            return self._do(self.open_inspector)
        if alt and not ctrl:
            if name == "Left":
                return self._do(self._back)
            if name == "Right":
                return self._do(self._forward)
            if len(name) == 1 and name in "123456789" and not shift:
                what = shortcuts.number_action(
                    False, True, self.store.settings["spaces_command_numbers"] and self.spaces_on)
                if what == "tab":
                    return self._do(lambda: self.jump(int(name)))
                if self.spaces_on:
                    return self._do(lambda: self.go_to_space(int(name) - 1))
            return False
        if not ctrl:
            return False
        if alt and not shift and name == "r":
            return self._do(self._reload_origin)
        if alt and not shift and name == "l":
            return self._do(self.open_passwords)
        if alt and not shift and name == "n":
            return self._do(self.split_current)
        if alt and not shift and name in ("Left", "Right"):
            return self._do(lambda: self.focus_pane(-1 if name == "Left" else 1))
        if alt and not shift and name in ("Prior", "Next", "Page_Up", "Page_Down"):
            return self._do(lambda: self.cycle_space(-1 if name in ("Prior", "Page_Up") else 1))
        if shift and name in ("bracketleft", "braceleft", "bracketright", "braceright"):
            return self._do(lambda: self.cycle(-1 if "left" in name else 1))
        if name in ("plus", "equal", "KP_Add"):
            return self._do(lambda: self.zoom(ZOOM_STEP))
        if name in ("minus", "KP_Subtract"):
            return self._do(lambda: self.zoom(-ZOOM_STEP))
        if name in ("0", "KP_0") and not shift:
            return self._do(lambda: self.zoom(0))
        if name in ("Tab", "ISO_Left_Tab"):
            return self._do(lambda: self.tab_switcher.step(shift or name == "ISO_Left_Tab"))
        if len(name) == 1 and name in "123456789" and not shift:
            what = shortcuts.number_action(
                True, False, self.store.settings["spaces_command_numbers"] and self.spaces_on)
            if what == "space":
                return self._do(lambda: self.go_to_space(int(name) - 1))
            return self._do(lambda: self.jump(int(name)))
        if (name == "z" and not shift and not alt and self._undo_ok
                and self.store.settings["tabs_undo_reopens"]):
            self._undo_ok = False
            return self._do(self.reopen_closed)
        action = keymap.match(self.store.settings["shortcut_keys"], name, shift, ctrl,
                              shortcuts.super_held(event.state))
        if action is None and not alt:
            # Old keys that stay (Agent B, pass M).
            action = shortcuts.alias_action(name, shift, event.state)
        return self._do(getattr(self, action)) if action else False

    def show_key_numbers(self, on):
        """Show or hide the numbers of Ctrl+1 to Ctrl+9 on the rows."""
        on = bool(on) and self.store.settings["tabs_shortcuts"]
        if on == self._ctrl_held:
            return
        self._ctrl_held = on
        numbers = {}
        if on:
            shown = self.shown_tabs()
            for position, tab in enumerate(shown[:8]):
                numbers[tab] = position + 1
            if len(shown) > 8:
                numbers[shown[-1]] = 9
        self.strip.show_numbers(numbers)

    def _on_key_release(self, _widget, event):
        if Gdk.keyval_name(event.keyval) in ("Control_L", "Control_R", "Super_L", "Super_R"):
            self.show_key_numbers(False)
            self.tab_switcher.finish()
        return False

    @staticmethod
    def _do(func):
        func()
        return True

    def _escape(self):
        if self.peek_shown():
            self.close_peek()
        elif self.prompt.is_open() or self.switcher.is_open():
            self.hide_prompts()
            # A blank tab has nothing behind the field. The field is the tab.
            # Esc only clears it. See Browser.dismiss in the upstream source.
            self.show_field_if_blank()
        elif self.panel.is_open():
            self.panel.close()
        elif self._find_open:
            self.close_find()
        elif self.active and self.active.view and self.active.view.is_loading():
            # Esc stops a load, like in other browsers (B1).
            self.active.view.stop_loading()
        elif self.active and self.active.view and self.active.url:
            self.active.run_in_world("if (window.__cruxxPick) { window.__cruxxPick.stop(); }")
            return False
        else:
            return False
        return True

    def open_inspector(self):
        """F12: show the web inspector of the page in front. No --dev needed (B1)."""
        tab = self.active
        if tab is not None and tab.view is not None:
            tab.view.get_settings().set_enable_developer_extras(True)
            tab.view.get_inspector().show()

    def print_page(self):
        """Ctrl+P: the GTK print dialog. It can print to a PDF file too (B2)."""
        tab = self.active
        if tab is None or tab.view is None or self._is_blank(tab):
            return False
        op = WebKit2.PrintOperation.new(tab.view)
        op.connect("failed", lambda _o, err: self.toast("Could not print the page"))
        self._print_op = op
        op.run_dialog(self)
        return True

    def _close_active(self):
        if self.active:
            self.close_tab(self.active)

    def _reload(self):
        if self.active and self.active.view:
            self.active.view.reload()

    def _reload_origin(self):
        if self.active and self.active.view:
            self.active.view.reload_bypass_cache()

    # sleep, keep awake, rename, drag
    def is_kept_awake(self, tab):
        site = store.registrable_host(tab.host)
        if not site:
            return False
        if tab.private:
            return site in self.private_awake
        return self.store.keep_awake(tab.host)

    def set_kept_awake(self, tab, on):
        site = store.registrable_host(tab.host)
        if not site:
            return
        if tab.private:
            # A private tab must not write to settings.json.
            (self.private_awake.add if on else self.private_awake.discard)(site)
            return
        try:
            self.store.set_keep_awake(tab.host, on)
        except OSError as exc:
            log.warning("keep awake save failed: %s", exc)

    def _on_awake_toggled(self, item):
        if not self._menu_updating and self.active is not None:
            self.set_kept_awake(self.active, item.get_active())

    def _download_pending(self, tab):
        for item in self.downloads:
            if item["done"] or item["failed"]:
                continue
            # A download with no known view blocks sleep for all tabs.
            if item.get("view") is None or item["view"] is tab.view:
                return True
        return False

    def _sleep_settings(self):
        """Return the sleep settings for sleep.candidates. Low power is read now."""
        settings = self.store.settings
        return {"sleep_after_min": (settings["sleep_after_min"]
                                    if self.sleep_override_min is None
                                    else self.sleep_override_min),
                "sleep_pinned": settings["sleep_pinned"],
                "light": self._power.light}

    def _tab_busy(self, tab):
        """Return True if the page of TAB is in the middle of something.

        Camera or microphone in use, the inspector open, or the page on screen
        came from this tab (a sign-in pop-up).
        Upstream: Sleep.swift:221-246 (busy).
        """
        view = tab.view
        if view is None:
            return False
        for name in ("get_camera_capture_state", "get_microphone_capture_state",
                     "get_display_capture_state"):
            getter = getattr(view, name, None)
            if getter is not None and getter() != WebKit2.MediaCaptureState.NONE:
                return True
        inspector = view.get_inspector()
        if inspector is not None and inspector.get_web_view() is not None:
            return True
        front = self.active
        return bool(front is not None and front is not tab and front.related is not None
                    and front.related is view)

    def _sleep_infos(self, visible, everything):
        enabled = self.store.settings["keep_awake_enabled"]
        infos = []
        for index, tab in enumerate(everything):
            view = tab.view
            infos.append({
                "id": index, "selected": tab in visible or tab.floating,
                "last_active": tab.last_active, "has_view": view is not None,
                "playing": bool(view is not None and view.is_playing_audio()),
                "loading": bool(view is not None and view.is_loading()),
                "busy": self._tab_busy(tab), "blank": self._is_blank(tab),
                "downloading": self._download_pending(tab), "pinned": tab.pinned,
                "keep_awake": enabled and self.is_kept_awake(tab)})
        return infos

    def _sleep_rearm(self):
        """Start, stop or change the sweep timer. Call it when the facts change.

        The timer runs only when a tab could sleep: sleep is not set to never
        and a tab other than the shown ones has a view. The interval follows
        the wait, also when the setting or the power state changes.
        Upstream: Sleep.swift:93-103. Upstream sets the interval once; here it
        follows the setting and the power state.
        """
        if not getattr(self, "_sleep_ready", False):
            return
        wanted = 0
        settings = self._sleep_settings()
        wait = sleep.wait_seconds(settings["sleep_after_min"], settings["light"])
        if wait is not None:
            infos = self._sleep_infos_light(self.visible_tabs(), self.all_tabs())
            if sleep.sleepers_possible(infos, settings):
                wanted = sleep.sweep_seconds(wait)
        if wanted == self._sleep_every:
            return
        if self._sleep_src:
            GLib.source_remove(self._sleep_src)
            self._sleep_src = 0
        self._sleep_every = wanted
        if wanted:
            self._sleep_src = GLib.timeout_add_seconds(wanted, self._sleep_timer)

    def _sleep_infos_light(self, visible, everything):
        """Return the facts that sleepers_possible needs. No page is asked."""
        return [{"selected": tab in visible or tab.floating,
                 "has_view": tab.view is not None, "pinned": tab.pinned}
                for tab in everything]

    def _sleep_timer(self):
        self.sleep_tick()
        # The tick can end the need for the timer, or the wait can have changed.
        self._sleep_src = 0
        self._sleep_every = 0
        self._sleep_rearm()
        return False

    def _watch_memory(self):
        """Follow the memory pressure of the system. It sends a signal, no polling.

        Upstream: Sleep.swift:105-112. No monitor: skip quietly.
        """
        self._memory_monitor = None
        try:
            monitor = Gio.MemoryMonitor.dup_default()
            monitor.connect("low-memory-warning", self._on_memory_warning)
        except Exception as exc:  # GLib.Error or a missing signal
            log.debug("memory monitor not available: %s", exc)
            return
        self._memory_monitor = monitor

    def _on_memory_warning(self, _monitor, level):
        self.sleep_tick(wait=sleep.pressure_wait(level))

    def sleep_tick(self, wait=None):
        """Put the tabs that were not used for a long time to sleep.

        WAIT (seconds) is set by memory pressure. Then the tabs of the
        auto-close rule are not looked at.
        """
        now = time.monotonic()
        if self.active is not None:
            self.active.last_active = now
        # Both panes of a visible pair stay awake.
        visible = self.visible_tabs()
        everything = self.all_tabs()
        infos = self._sleep_infos(visible, everything)
        for index in sleep.candidates(infos, now, self._sleep_settings(), wait):
            self.sleep_tab(everything[index])
        if wait is None:
            self.close_left_alone(now, visible)
        else:
            self._sleep_rearm()

    def close_left_alone(self, now, visible):
        """Close the tabs of this space that nobody went to for the set time.

        Upstream: Closing.swift:55-70 (closeLeftAlone). Each one goes to the list that
        Ctrl+Shift+T reads (close_tab). The tabs of other spaces are not closed.
        """
        hours = self.store.settings["tabs_close_after"]
        if not hours:
            return
        mine = list(self.tabs)
        infos = [{"id": index, "selected": tab in visible or tab.floating,
                  "last_active": tab.last_active, "pinned": tab.pinned,
                  "playing": bool(tab.view is not None and tab.view.is_playing_audio()),
                  "downloading": self._download_pending(tab), "blank": self._is_blank(tab),
                  "named": bool(tab.custom_title), "private": tab.private}
                 for index, tab in enumerate(mine)]
        for index in sleep.close_candidates(infos, now, hours):
            self.close_tab(mine[index])

    def sleep_tab(self, tab):
        """Save the state of TAB and destroy its WebView. The row stays."""
        view = tab.view
        if view is None or tab.floating or tab in self.visible_tabs():
            return
        tab.stored_url = view.get_uri() or tab.stored_url
        if view.get_title():
            tab.stored_title = view.get_title()
        self.clear_permission_bars(tab)
        self._destroy_view(tab)
        tab.manager = None
        tab.reader = False
        log.debug("tab put to sleep")
        self.refresh()

    def set_custom_title(self, tab, text):
        """Set the title the user typed. An empty text resets it."""
        if tab.pinned:
            # A pin has its own name. A page title does not change it.
            tab.pin_title = pins.clean_pin_title(text)
        else:
            tab.custom_title = " ".join(text.split())[:200]
        self.tab_changed(tab)
        if tab is self.active and tab.view is not None:
            tab.view.grab_focus()

    def rename_tab(self, tab):
        widget = self.strip.items.get(tab)
        if widget is not None:
            widget.start_rename()

    def menu_state(self, tab):
        """Return the facts that decide which items the menu of TAB shows."""
        shown = tab in self.tabs
        split = self.split_of(tab)
        partner = split.other(tab) if split is not None else None
        below = tabmenu.tabs_below(self.tabs, tab, partner)
        return {
            "pinned": tab.pinned,
            "pin_rows": bool(self.store.settings["pins_list"]),
            "listed": tab.listed,
            "panel_ok": bool(self.store.settings["panel_sites"] and not tab.private
                             and tab.url and tab.url.startswith(("http://", "https://"))),
            "group_ok": bool(not tab.pinned and not tab.private and tab in self.tabs
                             and not tab.floating),
            "group_list": bool(self.space.groups),
            "in_group": bool(tab.group),
            "folder_ok": self.takes_folder(tab),
            "can_make_folder": pinfolders.can_make(tab.folder, self.space.folders),
            "folder_list": bool(self.space.folders),
            "in_folder": bool(tab.folder),
            "wandered": tab.wandered,
            "private": tab.private,
            "pinnable": shown,
            "can_rehome": bool(pins.clean_home(tab.url)) and not pins.same_page(
                tab.home, tab.url),
            "can_move": shown and not tab.floating and not tab.peek,
            "in_split": split is not None,
            "can_split": self.split_partner(tab) is not None,
            "has_url": bool(tab.url) and tab.url != "about:blank",
            "muted": tab.muted,
            "can_sleep": (tab.view is not None and tab is not self.active
                          and tab not in self.visible_tabs() and not tab.floating),
            "awake_item": bool(self.store.settings["keep_awake_enabled"] and tab.host),
            "side": self.side,
            "can_close_others": bool(tabmenu.others_to_close(self.tabs, tab, partner)),
            "can_close_below": bool(below),
        }

    def _tab_actions(self, tab):
        """Return the action of each menu key for TAB."""
        def select_first(run):
            def go(*_):
                if tab is not self.active:
                    self.select_tab(tab)
                run()
            return go

        return {
            "back": lambda *_: self.pin_go_home(tab),
            "rehome": lambda *_: self.pin_rehome(tab),
            "unpin": lambda *_: self.unpin_tab(tab),
            "listed": lambda *_: self.set_pin_listed(tab, not tab.listed),
            "panel": lambda *_: self.open_in_side_panel(tab),
            "group_new": lambda *_: self.new_tab_group(tab),
            "group_out": lambda *_: self.add_to_tab_group(tab, ""),
            "folder_new": lambda *_: self.new_pin_folder(holding=tab),
            "folder_out": lambda *_: self.move_pin_to_folder(tab, ""),
            "pin": lambda *_: self.pin_tab(tab),
            "swap": lambda *_: self.swap_split(tab),
            "separate": lambda *_: self.separate_split(tab),
            "close_both": lambda *_: self.close_split(tab),
            "split": lambda *_: self.open_in_split(tab),
            "rename": lambda *_: self.rename_tab(tab),
            "duplicate": lambda *_: self.duplicate(tab),
            "site": select_first(lambda: self.open_site_card(tab)),
            "copy": lambda *_: self.copy_tab_text(tab, tab.url),
            "markdown": lambda *_: self.copy_tab_text(
                tab, tabmenu.markdown_link(tab.title, tab.url)),
            "clean": lambda *_: self.copy_tab_text(tab, cleanlink.clean_link(tab.url)),
            "mute": lambda *_: self.toggle_mute(tab),
            "sleep": lambda *_: self.sleep_tab(tab),
            "close": lambda *_: self.close_tab(tab),
            "close_others": lambda *_: self.close_others(tab),
            "close_below": lambda *_: self.close_below(tab),
        }

    def build_tab_menu(self, tab):
        """Return the Gtk.Menu for TAB. Do not show it."""
        menu = Gtk.Menu()
        actions = self._tab_actions(tab)
        for key, label, enabled in tabmenu.items(self.menu_state(tab)):
            if key is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            if key == "awake":
                item = Gtk.CheckMenuItem(label=label)
                item.set_active(self.is_kept_awake(tab))
                item.connect("toggled", lambda i: self.set_kept_awake(tab, i.get_active()))
            elif key == "move":
                item = Gtk.MenuItem(label=label)
                item.set_submenu(self._move_menu(tab))
            elif key == "group_move":
                item = Gtk.MenuItem(label=label)
                sub = Gtk.Menu()
                for group in self.space.groups:
                    entry = Gtk.MenuItem(label=group["name"])
                    entry.set_sensitive(group["id"] != tab.group)
                    entry.connect("activate", lambda _i, g=group["id"]: self.add_to_tab_group(tab, g))
                    sub.append(entry)
                item.set_submenu(sub)
            elif key == "folder_move":
                item = Gtk.MenuItem(label=label)
                item.set_submenu(self._folder_menu(tab))
            else:
                item = Gtk.MenuItem(label=label)
                item.connect("activate", actions[key])
            item.set_sensitive(enabled)
            menu.append(item)
        return menu

    def _folder_menu(self, tab):
        """Return the submenu with the folders that TAB can go into."""
        sub = Gtk.Menu()
        folders = pinfolders.sanitized(self.space.folders)
        for kind, folder, depth in pinfolders.lines([], folders):
            if kind != "folder":
                continue
            item = Gtk.MenuItem(label="\u2003" * depth + folder["name"])
            item.set_sensitive(folder["id"] != tab.folder)
            item.connect("activate", lambda _i, f=folder["id"]: self.move_pin_to_folder(tab, f))
            sub.append(item)
        return sub

    # tab groups (tabgroups.py). Upstream: TabGroups.swift
    def _prune_groups(self):
        """Drop the groups that hold no tab. A group needs a member."""
        for space in self.spaces:
            used = {t.group for t in space.tabs if t.group and not t.pinned}
            if any(g["id"] not in used for g in space.groups):
                space.groups = [g for g in space.groups if g["id"] in used]
                self.schedule_save()

    def new_tab_group(self, tab, name=tabgroups.DEFAULT_NAME):
        """Add TAB to a new group. Return the group id, or None."""
        if tab.pinned or tab not in self.tabs or len(self.space.groups) >= tabgroups.MAX_GROUPS:
            return None
        made = tabgroups.make(name)
        self.space.groups.append(made)
        self.add_to_tab_group(tab, made["id"])
        return made["id"]

    def add_to_tab_group(self, tab, group_id):
        """Put the loose tab TAB in a group ("" takes it out)."""
        if tab.pinned or tab not in self.tabs:
            return False
        if group_id and not any(g["id"] == group_id for g in self.space.groups):
            return False
        tab.group = group_id
        self._sort_tabs()
        self.refresh()
        self.schedule_save()
        return True

    def new_tab_in_group(self, group_id):
        if not any(g["id"] == group_id for g in self.space.groups):
            return None
        tab = self.open_tab()
        self.add_to_tab_group(tab, group_id)
        return tab

    def rename_tab_group(self, group_id, name):
        name = " ".join(name.split()) if isinstance(name, str) else ""
        for group in self.space.groups:
            if group["id"] == group_id and name:
                group["name"] = tabgroups.clean_name(name)
                self.refresh()
                self.schedule_save()
                return True
        return False

    def toggle_tab_group(self, group_id):
        for group in self.space.groups:
            if group["id"] == group_id:
                group["collapsed"] = not group["collapsed"]
                self.refresh()
                self.schedule_save()
                return True
        return False

    def set_tab_group_colour(self, group_id, colour):
        for group in self.space.groups:
            if group["id"] == group_id:
                group["colour"] = tabgroups.clean_colour(colour)
                self.refresh()
                self.schedule_save()
                return True
        return False

    def remove_tab_group(self, group_id):
        """Ungroup Tabs: the tabs stay, the group goes."""
        for tab in self.tabs:
            if tab.group == group_id:
                tab.group = ""
        self.space.groups = [g for g in self.space.groups if g["id"] != group_id]
        self.refresh()
        self.schedule_save()

    def close_tab_group(self, group_id):
        """Close Group: close each tab in it, then the group goes."""
        for tab in [t for t in self.tabs if t.group == group_id]:
            self.close_tab(tab)
        self.space.groups = [g for g in self.space.groups if g["id"] != group_id]
        self.refresh()
        self.schedule_save()

    # pin folders (pinfolders.py). Upstream: BrowserPinFolders.swift
    def takes_folder(self, tab):
        """Can TAB go in a folder: a row of this space, with the settings on?

        Upstream: BrowserPinFolders.swift:96 (takesFolder). A pin of another
        space (shown in every space) and a pin in a split stay at the top.
        """
        settings = self.store.settings
        return bool(settings["pins_list"] and settings["pins_folders"]
                    and tab.pinned and tab.listed and tab in self.space.tabs
                    and self.split_of(tab) is None)

    def new_pin_folder(self, name=pinfolders.DEFAULT_NAME, parent="", holding=None):
        """Make a folder inside PARENT, or beside HOLDING, holding it. Return its id or None.

        Upstream: BrowserPinFolders.swift:104 (newPinFolder). Beside a pin in
        the deepest folder: one level up.
        """
        folders = self.space.folders
        if holding is not None and not self.takes_folder(holding):
            return None
        asked = bool(parent)
        parent = parent or (holding.folder if holding is not None else "")
        if parent and not any(f["id"] == parent for f in folders):
            parent = ""
        if parent and not pinfolders.can_make(parent, folders):
            if asked:
                return None
            parent = next((f["parent"] for f in folders if f["id"] == parent), "")
        if not pinfolders.can_make(parent, folders):
            return None
        made = pinfolders.make(name, parent)
        folders.append(made)
        if holding is not None:
            holding.folder = made["id"]
        self.refresh()
        self.schedule_save()
        return made["id"]

    def rename_pin_folder(self, folder_id, name):
        name = " ".join(name.split()) if isinstance(name, str) else ""
        for folder in self.space.folders:
            if folder["id"] == folder_id and name:
                folder["name"] = pinfolders.clean_name(name)
                self.refresh()
                self.schedule_save()
                return True
        return False

    def toggle_pin_folder(self, folder_id):
        for folder in self.space.folders:
            if folder["id"] == folder_id:
                folder["collapsed"] = not folder["collapsed"]
                self.refresh()
                self.schedule_save()
                return True
        return False

    def delete_pin_folder(self, folder_id):
        """Delete a folder. What it held goes up one level. No pin closes."""
        space = self.space
        if not any(f["id"] == folder_id for f in space.folders):
            return
        space.folders = pinfolders.removing(folder_id, space.folders, space.tabs)
        self.refresh()
        self.schedule_save()

    def move_pin_to_folder(self, tab, folder_id):
        """Put the pin row TAB in a folder ("" is the top)."""
        if folder_id and (not self.takes_folder(tab)
                          or not any(f["id"] == folder_id for f in self.space.folders)):
            return False
        tab.folder = folder_id
        self.refresh()
        self.schedule_save()
        return True

    def _move_menu(self, tab):
        """Return the submenu with the spaces that TAB can go to."""
        sub = Gtk.Menu()
        here = self.space_of(tab)
        for index, space in enumerate(self.spaces):
            if space is here:
                continue
            item = Gtk.MenuItem(label=space.name)
            item.connect("activate", lambda _i, n=index: self.move_to_space(tab, n))
            sub.append(item)
        if len(self.spaces) > 1:
            sub.append(Gtk.SeparatorMenuItem())
        new = Gtk.MenuItem(label="New Space\u2026")
        new.set_sensitive(len(self.spaces) < spaces.MAX_SPACES)
        new.connect("activate", lambda *_: self.open_space_card(None, take=tab))
        sub.append(new)
        return sub

    def tab_menu(self, tab, event):
        menu = self.build_tab_menu(tab)
        menu.show_all()
        menu.attach_to_widget(self.strip.items.get(tab) or self, None)
        menu.connect("selection-done", lambda m: GLib.idle_add(m.destroy))
        menu.popup_at_pointer(event)

    def copy_tab_text(self, tab, text):
        """Put TEXT on the clipboard. Say so in a toast."""
        if not text:
            return
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.toast("Link copied")

    def toggle_mute(self, tab):
        tab.set_muted(not tab.muted)

    def pin_rehome(self, tab):
        """Make the page that the pin shows now its home page."""
        home = pins.clean_home(tab.url)
        if not tab.pinned or not home:
            return False
        tab.home = home
        self.tab_changed(tab)
        self.refresh()
        self.schedule_save()
        return True

    def close_others(self, tab):
        """Close every loose tab but TAB (and the other page of its pair)."""
        if tab not in self.tabs:
            return
        split = self.split_of(tab)
        partner = split.other(tab) if split is not None else None
        going = tabmenu.others_to_close(self.tabs, tab, partner)
        if tab is not self.active:
            self.select_tab(tab)
        for other in going:
            self.close_tab(other)

    def close_below(self, tab):
        """Close the loose tabs after TAB."""
        split = self.split_of(tab)
        partner = split.other(tab) if split is not None else None
        going = tabmenu.tabs_below(self.tabs, tab, partner)
        if self.active in going:
            self.select_tab(tab)
        for other in going:
            self.close_tab(other)

    def move_to_space(self, tab, index):
        """Move TAB to the space INDEX. Return True if it moved.

        A pin stays a pin. A tab in a pair leaves the pair first. The WebView
        belongs to the web context of its space. If the new space has other
        sign-ins, the view goes and a new one opens in the right context when
        the tab wakes. A private tab keeps its context in memory.
        """
        if not 0 <= index < len(self.spaces):
            return False
        dst = self.spaces[index]
        src = self.space_of(tab)
        if src is None or src is dst or tab.floating or tab.peek:
            return False
        split = self.split_of(tab)
        partner = split.other(tab) if split is not None else None
        if split is not None:
            self._drop_split(split)
        position = src.tabs.index(tab)
        src.tabs.remove(tab)
        if src.previous is tab:
            src.previous = None
        current = src is self.space
        replace = src.active is tab
        if replace:
            if partner is not None and partner in src.tabs:
                chosen = partner
            elif src.tabs:
                chosen = src.tabs[min(position, len(src.tabs) - 1)]
            else:
                chosen = None
            src.active = chosen
            if current:
                if chosen is None:
                    self.open_tab()
                else:
                    self.select_tab(chosen)
        elif current and partner is not None and self.active is partner:
            self._show(self.active)
        wanted = self.ephemeral_ctx if tab.private else self.space_context(dst)
        if tab.view is not None and tab.view.get_context() is not wanted:
            tab.stored_url = tab.view.get_uri() or tab.stored_url
            if tab.view.get_title():
                tab.stored_title = tab.view.get_title()
            self.clear_permission_bars(tab)
            self._destroy_view(tab)
            tab.manager = None
            tab.reader = False
        dst.tabs.append(tab)
        dst.tabs.sort(key=lambda t: not t.pinned)
        spaces.regroup(dst.tabs, dst.splits)
        if dst.active is None:
            dst.active = tab
        self._animate = not self._no_anim
        self.refresh()
        self.schedule_save()
        return True

    def drag_begin(self, tab):
        self.dragging = tab
        self.strip.drag_zone(True)
        # The zone shows when Split View is off too. A drop on it turns Split View on.
        if self.can_drop_on_page(tab):
            self.dropzone.show()

    def drag_end(self):
        self.dragging = None
        self.strip.drag_zone(False)
        self.dropzone.hide()

    def drop_tab(self, target, after, pin):
        tab = self.dragging
        if tab is None or tab not in self.tabs:
            return
        if target is tab or (pin and tab.private):
            # A private tab cannot be a pin.
            return
        split = self.split_of(tab)
        if pin and split is not None:
            self._drop_split(split)
            self._show(self.active)
        if reorder.move_tab(self.tabs, tab, target, after, pin):
            spaces.regroup(self.tabs, self.space.splits)
            self.refresh()
            self.schedule_save()

    def _back(self):
        tab = self.active
        if not (tab and tab.view):
            return
        if tabplace.back_closes(self.store.settings["tabs_swipe_back_closes"],
                                tab.opener is not None and not tab.pinned and not tab.peek,
                                tab.view.can_go_back()):
            self.close_tab(tab, going_back=True)
        elif tab.view.can_go_back():
            tab.view.go_back()

    def history_pages(self, tab, back):
        """Return (pages, picked) for the history list of TAB, or None.

        Upstream: Tab.swift:3658-3671 (openList).
        """
        if not (tab and tab.view):
            return None
        flist = tab.view.get_back_forward_list()
        # WebKit lists the pages next to the current one first. Upstream
        # wants the back pages from the oldest.
        near = (flist.get_back_list_with_limit(histhold.LIST_MAX) if back
                else flist.get_forward_list_with_limit(histhold.LIST_MAX))
        pages = [(i.get_title() or "", i.get_uri() or "", i) for i in near]
        found = histhold.stops(list(reversed(pages)), pages, back)
        return found

    def show_history_list(self, back):
        """Pick a page from the history of this tab. Upstream: Tab.swift:3658."""
        tab = self.active
        if not self.store.settings["swipe_history"]:
            return False
        found = self.history_pages(tab, back)
        if found is None:
            return False
        pages, picked = found
        anchor = self.overlay
        for helm in (self.strip.side_helm, self.strip.top_helm):
            button = helm.back if back else helm.forward
            if button.get_mapped():
                anchor = button
                break
        self.history_popover = histhold.HistoryList(
            anchor, pages, picked, lambda index: self._go_history(tab, pages[index][2]))
        self.history_popover.popup()
        return True

    @staticmethod
    def _go_history(tab, item):
        if tab.view:
            tab.view.go_to_back_forward_list_item(item)

    def _forward(self):
        if self.active and self.active.view and self.active.view.can_go_forward():
            self.active.view.go_forward()

    def _open_private(self):
        self.open_tab(private=True)

    def toggle_site_panel(self):
        """Show or close the website in the side panel. Upstream: toggleSitePanel."""
        return self.site_panel.toggle()

    def open_in_side_panel(self, tab):
        """Show the page of TAB in the side panel. Upstream: openInSidePanel."""
        if tab.private or not tab.url or tab.url == "about:blank":
            return False
        return self.site_panel.show_site(tab.url)

    def _toggle_bookmarks(self):
        self.panel.toggle("bookmarks")

    def _toggle_history(self):
        self.panel.toggle("history")

    def _toggle_downloads(self):
        self.panel.toggle("downloads")
