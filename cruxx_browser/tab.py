"""One browser tab. A tab owns a WebView, or none until first use."""

import functools
import json
import logging
import os
import time
import urllib.parse

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, WebKit2  # noqa: E402

from . import (cleanlink, crashpage, dnsretry, errorpage, loadturns, pins, popups,  # noqa: E402
               privacy, security, sidefold, sitestyles, store, trust)

log = logging.getLogger(__name__)
WORLD = "cruxx"
POPUP_GAP_S = 1.0
# A click that the top-frame script reported counts for this long. See _on_click_message.
CLICK_TTL_S = 3.0
MAX_CLICK_URI = 8192
RES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")


@functools.lru_cache(maxsize=None)
def read_resource(name):
    """Return the text of the file NAME in resources/. Read it once per process."""
    with open(os.path.join(RES_DIR, name), "r", encoding="utf-8") as handle:
        return handle.read()


def js_call(function_source, argument):
    """Return JS that calls FUNCTION_SOURCE with ARGUMENT as a JSON literal."""
    return "(" + function_source.strip() + ")(" + json.dumps(argument) + ");"


def _later(seconds, call):
    """Start a one-shot timer. Return a handle for _cancel."""
    return GLib.timeout_add(int(seconds * 1000), call)


def _cancel(handle):
    """Stop a timer of _later. A timer that already ran is ignored."""
    if handle is not None and GLib.MainContext.default().find_source_by_id(handle) is not None:
        GLib.source_remove(handle)


# Background pages load a few at a time. One queue for the process.
# Upstream: LoadTurns.swift:41 (at), commit 0c0bcb0.
TURNS = loadturns.LoadTurns(loadturns.default_limit(), _later, _cancel)
# A notice page that we made shows for this long before a real page counts (seconds).
NOTICE_SETTLE_S = 3.0
# The pause before a crashed front page loads again. The notice shows in the meantime.
RECOVER_DELAY_MS = 400
# A certificate that we trusted by rule is tried again at most once in this time.
TLS_AUTO_GAP_S = 5.0
MAX_FILE_URI = 8192


def rgba(hex_color):
    color = Gdk.RGBA()
    color.parse(hex_color)
    return color


class Tab:
    def __init__(self, win, url="", title="", pinned=False, private=False, peek=False):
        self.win = win
        # A peek tab lives in the floating card. It is not in a tab list until
        # the user opens it as a tab.
        self.peek = peek
        # True while the WebView is in the float window (see Window.toggle_float).
        self.floating = False
        self.stored_url = url
        self.stored_title = title
        self.private = private
        # A pin keeps the address it was pinned at, and a name of its own.
        # Set them before the flag: the setter of "pinned" fills them.
        self.home = url if pinned and not private else ""
        self.pin_title = ""
        self._pinned = bool(pinned) and not private
        self.view = None
        self.favicon = None
        self.blocked_popups = 0
        self.reader = False
        self.custom_title = ""
        # The mute state lives on the tab. A new WebView gets it (see ensure_view).
        self.muted = False
        self.last_active = time.monotonic()
        # The tab that a link opened this one from, or None.
        self.opener = None
        self.manager = None
        # Pending sign-in of this tab. Memory only. See passwords.py.
        self.pw_pending = None
        self._actions = []
        self._last_popup = None
        # (https address, http address) while the https try runs. See load.
        self._https_try = None
        # (address, time) of the last link click that the top-frame script saw.
        self._top_click = None
        # How far the page is scrolled, 0 to 1 (setting "Show how far you have read").
        self.read_fraction = 0.0
        # True while the player (player.py) holds this tab paused. Upstream: Tab.swift:674.
        self.stilled = False
        # A pin shown as a row, not a square (setting "pins_list"). Upstream: Pins.swift:23.
        self.listed = False
        # The id of the pin folder that holds this row, or "" (pinfolders.py).
        self.folder = ""
        # The id of the tab group of a loose tab, or "" (tabgroups.py).
        self.group = ""
        # The page address while the site's own markdown is asked for, else None.
        # Upstream: Tab.swift:503 (seekingTwin).
        self.seeking_twin = None
        # The host whose style the document-start script holds. None: this tab's host.
        self._style_host = None
        # The little window (or the pending pop-up) that holds the WebView. See little.py.
        self.holder = None
        # The space whose web context a tab with a holder uses (a Space, or None).
        self.space_hint = None
        # The view that opened this tab as a pop-up. The new view must be related to it.
        self.related = None
        # The notice that this tab shows in place of a page, or None. A dict with "kind"
        # ("failure", "crash" or "tls"), "uri" and, for "tls", "cert", "host" and "key".
        self._notice = None
        # Time (monotonic) when we asked for a notice page. See _on_load_changed.
        self._notice_at = 0.0
        # How often the page process of this tab ended lately. Upstream: Tab.swift:1987.
        self._crashes = crashpage.CrashCount()
        self._recover_timer = None
        # The tries after a name lookup failure. Upstream: DNSRetry.swift:63.
        self._retry = dnsretry.Retry(
            _later, _cancel, self.in_sight, self._dns_load,
            lambda uri: bool(self._notice and self._notice["kind"] == "failure"
                             and self._notice["uri"] == uri))
        # (address, time) of the last certificate that was trusted by rule.
        self._tls_auto = None
        # file: addresses that the user opened in this tab, and the one that waits for
        # its navigation decision as (address, time). See _file_allowed.
        self._user_files = set()
        self._file_armed = None
        # True while a page of this tab is full screen. See view_gone.
        self._page_fs = False

    # state
    @property
    def pinned(self):
        return self._pinned

    @pinned.setter
    def pinned(self, value):
        """Pin or unpin. A private tab cannot be a pin. Unpin clears home and name."""
        value = bool(value) and not self.private
        if value == self._pinned:
            return
        self._pinned = value
        self.push_click()
        if value:
            self.home = self.url
            blank = self.url in ("", "about:blank")
            self.pin_title = "" if blank else (self.custom_title or self.page_title)
        else:
            self.home = ""
            self.pin_title = ""

    @property
    def asleep(self):
        """True while the tab has no WebView."""
        return self.view is None

    @property
    def playing(self):
        """True while the page plays sound."""
        return self.view is not None and bool(self.view.is_playing_audio())

    def set_muted(self, on):
        """Mute or unmute the tab. The state stays while the tab sleeps."""
        on = bool(on)
        if on == self.muted:
            return
        self.muted = on
        if self.view is not None:
            self.view.set_is_muted(on)
        self.win.tab_changed(self)

    @property
    def wandered(self):
        """True if this pin shows another page than its home."""
        return self._pinned and pins.wandered(self.home, self.url)

    @property
    def url(self):
        if self.view is not None:
            return self.view.get_uri() or self.stored_url
        return self.stored_url

    @property
    def page_title(self):
        if self.view is not None and self.view.get_title():
            return self.view.get_title()
        if self.stored_title:
            return self.stored_title
        # A blank page has no name. Use the name of a new tab.
        return "New tab" if self.url in ("", "about:blank") else self.url

    @property
    def title(self):
        if self._pinned and self.pin_title:
            return self.pin_title
        return self.custom_title or self.page_title

    @property
    def host(self):
        return store.host_of(self.url)

    # view creation
    def ensure_view(self):
        """Create the WebView if needed. Load the stored URL."""
        if self.view is not None:
            return self.view
        win = self.win
        manager = WebKit2.UserContentManager()
        manager.register_script_message_handler_in_world("cruxxHide", WORLD)
        manager.connect("script-message-received::cruxxHide", self._on_hide_message)
        # The forms handler exists in the isolated world only. A page can not call it.
        manager.register_script_message_handler_in_world("cruxxForms", WORLD)
        manager.connect("script-message-received::cruxxForms", self._on_forms_message)
        # The click handler exists in the isolated world only, like the forms handler.
        manager.register_script_message_handler_in_world("cruxxClick", WORLD)
        manager.connect("script-message-received::cruxxClick", self._on_click_message)
        manager.register_script_message_handler_in_world("cruxxRead", WORLD)
        manager.connect("script-message-received::cruxxRead", self._on_read_message)
        # The twin handler: the isolated world only, like the others. See toggle_reader.
        manager.register_script_message_handler_in_world("cruxxTwin", WORLD)
        manager.connect("script-message-received::cruxxTwin", self._on_twin_message)
        settings = WebKit2.Settings()
        security.apply_settings(settings, win.opts.dev, log)
        security.set_media_click(settings, win.store.settings["media_click"])
        security.set_smooth(settings, win.store.settings["wheel_smooth"])
        # A pop-up view is related to its opener: it shares the context of the opener.
        if self.related is not None:
            options = {"related_view": self.related}
        else:
            options = {"web_context": win.context_for(self)}
        view = WebKit2.WebView(user_content_manager=manager, settings=settings, **options)
        view.set_background_color(rgba(win.colors["background"]))
        self.view = view
        self.manager = manager
        if self.muted:
            view.set_is_muted(True)
        self.update_hidden_script()
        for name, handler in (
                ("notify::title", self._on_meta),
                ("notify::uri", self._on_meta),
                ("notify::favicon", self._on_favicon),
                ("notify::is-playing-audio", self._on_audio),
                ("notify::estimated-progress", lambda *_: self.win.load_progress(self)),
                ("load-changed", self._on_load_changed),
                ("load-failed", self._on_load_failed),
                ("button-press-event", self._on_button),
                ("decide-policy", self._on_policy),
                ("create", self._on_create),
                ("permission-request", self._on_permission),
                ("context-menu", self._on_context_menu),
                ("mouse-target-changed", self._on_target),
                ("leave-notify-event", self._on_leave),
                ("load-failed-with-tls-errors", self._on_tls_error),
                ("web-process-terminated", self._on_process_terminated),
                ("enter-fullscreen", self._on_enter_fullscreen),
                ("leave-fullscreen", self._on_leave_fullscreen)):
            view.connect(name, handler)
        if self.holder is not None:
            self.holder.attach(self)
        elif self.peek:
            win.add_peek_view(self)
        else:
            win.add_view(self)
        url = self.stored_url
        if url:
            self._start_load(url, view)
        return view

    def in_sight(self):
        """True if the user can see this tab: in front, the pair partner, a card, a window.

        Upstream: LoadTurns.swift:60 (inSight).
        """
        win = self.win
        if self.peek or self.holder is not None or self.floating:
            return True
        if win.active is self:
            return True
        split = win.split_of(self)
        return split is not None and split.other(self) is win.active

    def _start_load(self, url, view):
        """Load the stored address: now if the tab is in sight, else when a turn is free.

        Upstream: Tab.swift:3254 (inTurn), LoadTurns.swift:76 (start).
        """
        def turn():
            # The tab can sleep or load another page while the load waits.
            if self.view is not view or self.stored_url != url:
                return False
            self.load(url, _turn=True)
            return True

        TURNS.start(self, turn, self.in_sight(), lambda: self.view is view)

    def shown(self):
        """The window shows this tab now: a waiting load and a waiting retry go at once."""
        TURNS.shown(self)
        self._retry.shown()

    def view_gone(self):
        """The WebView of this tab goes (close or sleep): stop every timer of the tab.

        A page in full screen takes the window out of full screen. Upstream: commit e5ea74d.
        """
        TURNS.drop(self)
        self._retry.stop()
        _cancel(self._recover_timer)
        self._recover_timer = None
        self._notice = None
        self._notice_at = 0.0
        self._file_armed = None
        if self._page_fs:
            self._page_fs = False
            self.win.set_page_fullscreen(False)

    def load(self, url, clean=False, skip_https=False, _turn=False):
        """Load URL. Set the shield state for its host just before the load.

        If CLEAN is true, the user started the load: remove tracking parameters.
        A file: address loads only when CLEAN is true (the address field, the command
        line, xdg-open) or when the user opened it in this tab before (a tab that woke
        up). The callers for page links, pop-ups and the context menu never pass a file:
        address. See _file_allowed for the navigation check.
        """
        if clean:
            url = self.win.clean_url(url, self.private)
        file_ok = security.is_file_url(url) and (clean or url in self._user_files)
        if not security.loadable(url) and not file_ok:
            log.debug("load refused: scheme not allowed")
            return
        if file_ok:
            self._user_files.add(url)
            self._file_armed = (url, time.monotonic())
        if not _turn:
            TURNS.drop(self)
        self.ensure_view()
        view = self.view
        # "Try HTTPS first": load the https address. If it fails, load the http one.
        self._https_try = None
        self._top_click = None
        if not skip_https and self.win.store.settings["privacy_https_first"]:
            upgraded = privacy.upgrade(url)
            if upgraded and security.loadable(upgraded):
                self._https_try = (upgraded, url)
                url = upgraded
        self.stored_url = url
        host = store.host_of(url)

        def start():
            # The tab can close while the load waits for the shield.
            if view is None or self.view is not view:
                return
            self.tune_shield(host)
            if self.private or self.win.store.settings["privacy_gpc"]:
                # Global Privacy Control: the header goes with each load that we start.
                request = WebKit2.URIRequest.new(url)
                headers = request.get_http_headers()
                if headers is not None:
                    headers.append(*privacy.GPC_HEADER)
                view.load_request(request)
            else:
                view.load_uri(url)

        self.win.shield.when_ready(start)

    def style_css(self):
        """Return the CSS to wear at the next page, or None. Upstream: Tab.swift:1381."""
        host = self._style_host if self._style_host is not None else self.host
        return self.win.style_css(host)

    def arm_style(self, host):
        """A navigation to HOST starts: put its style in the document-start script.

        Upstream: Browser.swift:863 (arm). Only if the style differs, so that
        most navigations change nothing.
        """
        before = self.style_css()
        self._style_host = host
        if self.view is not None and self.style_css() != before:
            self.update_hidden_script()

    def push_style(self):
        """Match this tab to the written styles now: next pages and the page up now.

        Upstream: Browser.swift:858-866 (restyle).
        """
        if self.view is None:
            return
        self.update_hidden_script()
        self.run_in_world(sitestyles.live(self.win.style_css(self.host)))

    def tune_shield(self, host):
        self.arm_style(host)
        win = self.win
        paused = win.store.shield_paused(host) or (
            self.private and store.registrable_host(host) in win.private_paused)
        on = win.store.settings["shield_enabled"] and not paused
        win.shield.set_active(self.manager, on)

    def update_hidden_script(self):
        """Replace the document-start script with the current rules."""
        if self.view is None:
            return
        self.manager.remove_all_scripts()
        source = js_call(read_resource("hidden.js"), self.win.store.hidden)
        self.manager.add_script(WebKit2.UserScript.new_for_world(
            source, WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, WORLD, None, None))
        self.manager.add_script(self.win.passwords.user_script())
        # The top frame only: a click in an iframe must never reach this script.
        self.manager.add_script(WebKit2.UserScript.new_for_world(
            js_call(read_resource("click.js"), self.click_config()),
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, WORLD, None, None))
        if self.win.store.settings["tabs_reading"]:
            self.manager.add_script(WebKit2.UserScript.new_for_world(
                js_call(read_resource("reading.js"), {"on": True}),
                WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START, WORLD, None, None))
        if self.win.store.settings["autoscroll"]:
            # Upstream: AutoScroll.swift. Top frame only, in the isolated world.
            self.manager.add_script(WebKit2.UserScript.new_for_world(
                js_call(read_resource("autoscroll.js"), None),
                WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.END, WORLD, None, None))
        css = self.style_css()
        if css:
            # Upstream: Tab.swift:1380-1382. Top frame only, in the isolated world.
            self.manager.add_script(WebKit2.UserScript.new_for_world(
                sitestyles.script(css), WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START, WORLD, None, None))
        if self.private or self.win.store.settings["privacy_gpc"]:
            # The page world: a site reads navigator.globalPrivacyControl there.
            self.manager.add_script(WebKit2.UserScript.new(
                privacy.GPC_SCRIPT, WebKit2.UserContentInjectedFrames.ALL_FRAMES,
                WebKit2.UserScriptInjectionTime.START, None, None))
        if self.win.dusk_on():
            self.manager.add_script(WebKit2.UserScript.new_for_world(
                js_call(read_resource("dusk.js"), {"on": True}),
                WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START, WORLD, None, None))

    def click_config(self):
        """Return the settings that resources/click.js needs."""
        settings = self.win.store.settings
        card = not self.peek
        return {
            "clean": bool(self.private or settings["privacy_click_ids"]),
            "https": bool(settings["privacy_https_first"]),
            "split": bool(card and settings["links_option_split"]
                          and self.win.split_on() and not self._pinned),
            "pin": bool(card and self._pinned and settings["pins_links_new_tab"]),
            "peek": settings["peek_modifier"] if card else "off",
            "track": cleanlink.script_config(),
        }

    def push_click(self):
        """Give the click script the current settings: for new pages and this page."""
        if self.view is None or self.manager is None:
            return
        self.update_hidden_script()
        self.run_in_world(js_call(read_resource("click.js"), self.click_config()))

    def push_autoscroll(self):
        """Match this tab to the setting "Scroll with the middle button" now."""
        if self.view is None:
            return
        self.update_hidden_script()
        if self.win.store.settings["autoscroll"]:
            self.run_in_world(js_call(read_resource("autoscroll.js"), None))
        else:
            # Upstream: AutoScroll.swift:15 (off).
            self.run_in_world("window.__searchAutoScrollOff = true;")

    def push_reading(self):
        """Match this tab to the setting "Show how far you have read" now."""
        if self.view is None:
            return
        on = bool(self.win.store.settings["tabs_reading"])
        self.update_hidden_script()
        if not on:
            self.read_fraction = 0.0
        self.run_in_world(js_call(read_resource("reading.js"), {"on": on}))

    def _on_read_message(self, _manager, result):
        """The scroll fraction that the top-frame script reports. Check it. Then show it."""
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        if value is None or not value.is_object():
            return
        numbers = []
        for name in ("y", "max"):
            item = value.object_get_property(name)
            if item is None or not item.is_number():
                return
            numbers.append(item.to_double())
        fraction = sidefold.reading_fraction(*numbers)
        if fraction is None or not self.win.store.settings["tabs_reading"]:
            return
        self.set_read_fraction(fraction)

    def seek_twin(self):
        """Ask the page for the site's own markdown. Upstream: Tab.swift:524-531."""
        if self.view is None or self.seeking_twin is not None:
            return
        self.seeking_twin = self.url
        self.run_in_world(js_call(read_resource("reader-twin.js"), None))

    def _on_twin_message(self, _manager, result):
        """The answer of the page script. Check it, draw the twin or fall back to the guess.

        Upstream: Tab.swift:529-560. Gone elsewhere while the twin was on its way:
        it belongs to a page that is not there any more.
        """
        page, self.seeking_twin = self.seeking_twin, None
        if page is None or page != self.url:
            return
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        found = None
        if value is not None and value.is_object():
            found = {}
            for name in ("url", "text", "title", "from"):
                item = value.object_get_property(name)
                if item is not None and item.is_string():
                    found[name] = item.to_string()
        # Loaded here: only a page with a Markdown twin needs this module.
        from . import markdown
        twin = markdown.clean_twin(found, page)
        if twin is not None:
            title, html = markdown.page(twin[1], twin[0])
            if html:
                self.win.show_twin(self, html, title or twin[2], markdown.source_label(twin[3]))
                return
        self.win.guess_reader(self)

    def set_read_fraction(self, fraction):
        """Keep FRACTION (0 to 1) and show it on the row if this tab is in front."""
        if fraction != self.read_fraction:
            self.read_fraction = fraction
            self.win.strip.update(self, self.win.active)

    def apply_dusk(self):
        """Match this tab to the dusk setting now. New pages get the script at start."""
        if self.view is None:
            return
        self.update_hidden_script()
        self.run_in_world(js_call(read_resource("dusk.js"), {"on": self.win.dusk_on()}))

    def run_in_world(self, source):
        if self.view is not None:
            self.view.run_javascript_in_world(source, WORLD, None, None, None)

    # signal handlers
    def _on_audio(self, *_args):
        """The sound started or stopped. Upstream: Tab.swift:2266 (heard)."""
        noisy = self.playing
        if noisy:
            # Playing again, from the player or from the page: nothing is held.
            self.stilled = False
        self.win.heard(self, noisy)
        self.win.tab_changed(self)

    def still(self):
        """The player's pause. Upstream: Tab.swift:2300. Top frame only; WebKitGTK
        has no call to suspend the media that a script cannot reach."""
        if not self.playing or self.view is None:
            return
        self.stilled = True
        self.run_in_world(js_call(read_resource("player-still.js"), None))
        self.win.tab_changed(self)

    def play_again(self):
        """The player's play. Upstream: Tab.swift:2318."""
        if not self.stilled or self.view is None:
            return
        self.run_in_world(js_call(read_resource("player-again.js"), None))
        self.stilled = False
        self.win.tab_changed(self)

    def hand_pause(self):
        """Give the pause to the page. Upstream: Tab.swift:2335. Nothing was
        suspended here, so only the flag goes."""
        self.stilled = False

    def _on_meta(self, *_args):
        self.win.tab_changed(self)

    def _on_favicon(self, view, _pspec):
        self.favicon = view.get_favicon()
        self.win.tab_changed(self)

    def _on_load_changed(self, view, event):
        if event == WebKit2.LoadEvent.STARTED:
            TURNS.started(self)
            # Another address than the https try: the try is over.
            if self._https_try and view.get_uri() != self._https_try[0]:
                self._https_try = None
            self.reader = False
            self.read_fraction = 0.0
            self.blocked_popups = 0
            self.win.clear_permission_bars(self)
            self.win.passwords.page_started(self)
        if event == WebKit2.LoadEvent.COMMITTED:
            if time.monotonic() - self._notice_at < NOTICE_SETTLE_S:
                # This is the notice that we loaded: keep its state.
                self._notice_at = 0.0
            else:
                # A page came. The notice and the tries are over.
                self._notice = None
                self._retry.stop()
            self._https_try = None
            self.win.apply_zoom(self)
            # The page may have come by a redirect: wear the style of the host that
            # loaded. It is a no-op when the armed style was the right one.
            self._style_host = None
            if self.win.style_css(self.host) != self.win.style_css(
                    store.host_of(self.stored_url)):
                self.push_style()
        self.win.load_changed(self, event)
        if event == WebKit2.LoadEvent.FINISHED:
            TURNS.finish(self)
            self.win.passwords.page_finished(self)

    def _https_fallback(self, uri, error=None):
        """The https try failed. Load the http address. Return True if it began.

        ERROR is a GLib.Error of a load failure, or None for a TLS error. Only an
        error that means "no https here" falls back. A cancel, a policy change
        or a download does not.
        """
        tried = self._https_try
        if not tried or uri != tried[0] or self.view is None:
            return False
        if error is not None and not privacy.fallback_ok(error.domain, error.code):
            return False
        self._https_try = None
        view = self.view

        def fall_back():
            # The tab can close before the idle call runs. Do not wake it then.
            if self.view is view:
                self.load(tried[1], False, True)
            return False

        GLib.idle_add(fall_back)
        return True

    def _on_load_failed(self, _view, _event, uri, error):
        if self._https_fallback(uri, error):
            return True
        self.win.load_failed(self)
        TURNS.finish(self)
        domain, code = error.domain, error.code
        if errorpage.is_cancel(domain, code):
            return False
        if errorpage.is_lookup_failure(domain, code):
            # Upstream: Browser.swift:10417-10424. The name may work a moment later.
            text = self._retry.failed(uri)
        else:
            self._retry.stop()
            text = errorpage.failure_message(domain, code)
        self._show_notice("failure", uri, errorpage.failure_page(self.win.colors, text, uri))
        return True

    # notices: load failure, page process end, certificate warning
    def _show_notice(self, kind, uri, page, **extra):
        """Show PAGE in place of the page. The address stays URI."""
        if self.view is None:
            return
        self._notice = dict(extra, kind=kind, uri=uri)
        self._notice_at = time.monotonic()
        self.view.load_alternate_html(page, uri or "about:blank", None)

    def _dns_load(self, uri):
        """One more try of a page that failed on its name lookup."""
        self.load(uri, skip_https=True)

    def _page_command(self, command):
        """The user clicked a button of a notice. Act only if that notice shows now."""
        notice, view = self._notice, self.view
        if notice is None or view is None:
            return False
        if command == "cruxx-retry":
            self.load(notice["uri"], skip_https=True)
        elif command == "cruxx-back":
            if view.can_go_back():
                view.go_back()
        elif command == "cruxx-trust" and notice["kind"] == "tls":
            self._trust_certificate(notice["cert"], notice["host"], notice["key"])
            self.load(notice["uri"], skip_https=True)
        return False

    def _trust_certificate(self, certificate, host, key):
        """Trust CERTIFICATE for HOST in the web context of this tab until the browser quits.

        Only this certificate for only this host. Nothing is saved to disk.
        """
        self.view.get_context().allow_tls_certificate_for_host(certificate, host)
        trust.EXCUSED.add(key)
        log.info("certificate accepted for this run")

    def _on_process_terminated(self, view, reason):
        """The page process ended. Upstream: Dialogs.swift:384-420 (pageProcessEnded).

        Our own calls (sleep, closing a view) do not come here: the tab has
        no view then, or the reason is TERMINATED_BY_API.
        """
        if self.view is not view:
            return
        kind = crashpage.end_kind(getattr(reason, "value_nick", reason))
        if kind is None:
            return
        self._retry.stop()
        TURNS.finish(self)
        uri = view.get_uri() or self.stored_url
        shown = self.in_sight() and uri not in ("", "about:blank")
        log.warning("page process ended (%s): %s", kind, "reload" if shown else "sleep")
        if shown:
            self._recover(kind, uri)
        else:
            # Upstream: Dialogs.swift:410. A tab out of sight loads again when shown.
            GLib.idle_add(self._sleep_after_end, view)

    def _sleep_after_end(self, view):
        if self.view is view and self.view is not None:
            self.win.sleep_tab(self)
        return False

    def _recover(self, kind, uri):
        """Load the front page again, unless it keeps dying. Upstream: Tab.swift:2010."""
        _cancel(self._recover_timer)
        self._recover_timer = None
        if self._crashes.another(time.monotonic()):
            self._show_notice("crash", uri, errorpage.crash_page(
                self.win.colors, "This page stopped. It loads again.", uri, button=False))

            def again():
                self._recover_timer = None
                if self.view is not None and self._notice and self._notice["kind"] == "crash":
                    self.load(uri, skip_https=True)
                return False

            self._recover_timer = GLib.timeout_add(RECOVER_DELAY_MS, again)
        else:
            self._show_notice("crash", uri, errorpage.crash_page(
                self.win.colors, crashpage.message(kind), uri))

    def _file_allowed(self, action, uri):
        """True if a navigation to the file: address URI is the user's own.

        A web page must never reach a local file. The WebView does not say which
        frame or script starts a navigation. So a file: address passes only when:
        (1) Tab.load armed it a moment ago (address field, command line, xdg-open),
        (2) the user goes back, forward or reloads in the history of this tab to an
            address that the user opened, or
        (3) the user clicks a link in a page that is itself a local file.
        Every other file: navigation is blocked. This includes a link or script in an
        http(s) page. The notice page of a failed file load is allowed once.
        """
        if len(uri) > MAX_FILE_URI or not security.is_file_url(uri):
            return False
        now = time.monotonic()
        armed, self._file_armed = self._file_armed, None
        if armed is not None and armed[0] == uri and now - armed[1] < CLICK_TTL_S:
            return True
        if self._notice is not None and self._notice["uri"] == uri and (
                now - self._notice_at < NOTICE_SETTLE_S):
            return True
        names = WebKit2.NavigationType
        nav = action.get_navigation_type()
        if nav in (names.BACK_FORWARD, names.RELOAD) and uri in self._user_files:
            return True
        if (nav == names.LINK_CLICKED and action.is_user_gesture()
                and security.is_file_url(self.url)):
            self._user_files.add(uri)
            return True
        return False

    def _on_policy(self, view, decision, kind):
        types = WebKit2.PolicyDecisionType
        if kind not in (types.NAVIGATION_ACTION, types.NEW_WINDOW_ACTION):
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        if kind == types.NAVIGATION_ACTION and security.uri_scheme(uri) in errorpage.COMMANDS:
            # A button of a notice that we made. Never a navigation. Only a click counts.
            decision.ignore()
            if action.is_user_gesture():
                GLib.idle_add(self._page_command, security.uri_scheme(uri))
            return True
        # WebKit 4.1 does not say which frame navigates. Subframe loads also
        # come here (iframe srcdoc and data: frames). WebKit itself blocks a
        # top-level data: navigation that a script starts. Thus treat a
        # navigation as main frame when it opens a window or the user starts it.
        main = kind == types.NEW_WINDOW_ACTION or action.is_user_gesture()
        verdict = security.scheme_decision(uri, main)
        if verdict == "block" and self._file_allowed(action, uri):
            verdict = "allow"
        # Never rewrite or redirect a navigation here. WebKit does not say which
        # frame navigates, and an iframe must not be able to replace the page.
        # The top-frame script (resources/click.js) does link cleaning, peek,
        # split and pin links. See _on_click_message.
        if (verdict == "external" and security.uri_scheme(uri) == "mailto"
                and action.is_user_gesture() and not self.peek
                and self.win.store.settings["mail_webmail"] != "none"):
            # The user chose a webmail. A mailto link opens its compose page.
            decision.ignore()
            GLib.idle_add(self.win.open_mailto, uri)
            return True
        if verdict == "allow":
            if kind == types.NAVIGATION_ACTION:
                self._navigation_started(action, uri)
                self._retry.going(uri, action.get_request().get_http_method() or "GET",
                                  action.get_navigation_type() in (
                                      WebKit2.NavigationType.FORM_SUBMITTED,
                                      WebKit2.NavigationType.FORM_RESUBMITTED))
            decision.use()
        else:
            decision.ignore()
            if verdict == "external" and action.is_user_gesture():
                GLib.idle_add(self.win.confirm_external, uri, self.host)
        return True

    def _navigation_started(self, action, uri):
        """Retune the shield and drop a stale https try for a navigation of the top page.

        WebKit does not say which frame navigates. A link click counts as
        top-frame only if the top-frame script saw that click. Back, forward and
        reload may come from a frame: they only clear the https try, which is safe.
        """
        names = WebKit2.NavigationType
        nav = action.get_navigation_type()
        if nav in (names.BACK_FORWARD, names.RELOAD):
            self._https_try = None
            self.tune_shield(store.host_of(uri))
            return
        if nav == names.LINK_CLICKED and self._top_click_is(uri):
            if self._https_try and uri != self._https_try[0]:
                self._https_try = None
            self.tune_shield(store.host_of(uri))

    def _top_click_is(self, uri):
        """Return True if the top-frame script reported a click on URI just now."""
        seen = self._top_click
        return (seen is not None and seen[0] == uri
                and time.monotonic() - seen[1] < CLICK_TTL_S)

    def _on_click_message(self, _manager, result):
        """A link click that the top-frame script reports. Check it. Then act."""
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        if value is None or not value.is_string():
            return
        try:
            data = json.loads(value.to_string())
        except ValueError:
            return
        kind = data.get("k") if isinstance(data, dict) else None
        uri = data.get("u") if isinstance(data, dict) else None
        if (not isinstance(uri, str) or len(uri) > MAX_CLICK_URI
                or not security.loadable(uri)
                or security.scheme_decision(uri, True) != "allow"):
            return
        if kind == "click":
            self._top_click = (uri, time.monotonic())
            return
        if self.view is None:
            return
        settings = self.win.store.settings
        if kind == "peek" and not self.peek and settings["peek_modifier"] != "off":
            GLib.idle_add(self.win.open_peek, self, uri)
        elif (kind == "split" and not self.peek and not self._pinned
                and settings["links_option_split"] and self.win.split_on()):
            # Alt+click: the page opens beside this one in Split View.
            GLib.idle_add(self.win.open_beside, self, uri)
        elif (kind == "pin" and not self.peek and self._pinned
                and settings["pins_links_new_tab"]):
            if pins.same_page(self.url, uri):
                GLib.idle_add(self.load, uri, True)
            else:
                # A link in a pin opens in a loose tab. The pin stays on its page.
                GLib.idle_add(self.win.open_tab, uri, self.private, False, "", False, True)
        elif kind == "nav" and settings["privacy_https_first"]:
            # An http link: load it through Tab.load, which tries https first.
            GLib.idle_add(self.load, uri, True)

    def _site_may_popup(self):
        """Return True if the user let this site open pop-ups. Never in a private tab."""
        return (not self.private
                and popups.allowed(self.host, self.win.store.settings["popups_allowed"]))

    def _on_create(self, view, action):
        if not action.is_user_gesture() and not self._site_may_popup():
            self.blocked_popups += 1
            self.win.tab_changed(self)
            return None
        # Allow one popup tab for each gesture. Count the others as blocked.
        now = time.monotonic()
        if self._last_popup is not None and now - self._last_popup < POPUP_GAP_S:
            self.blocked_popups += 1
            self.win.tab_changed(self)
            return None
        uri = action.get_request().get_uri()
        if security.scheme_decision(uri, True) == "allow":
            self._last_popup = now
            if (self.win.store.settings["tabs_popup_windows"] and not self.peek
                    and self.holder is None and self.view is view):
                # The page may ask for a window of a size. Only the new view knows.
                return self.win.start_popup(self, uri)
            self.win.open_tab(uri, private=self.private, clean=True,
                              opener=self, link="front")
        return None

    def _on_target(self, _view, hit, _modifiers):
        """Tell the window which link is under the pointer."""
        uri = hit.get_link_uri() if hit.context_is_link() else None
        self.win.link_hover(self, uri)

    def _on_button(self, _view, _event):
        """A click in the page ends the chance of Ctrl+Z to reopen a tab."""
        self.win._undo_ok = False
        return False

    def _on_leave(self, _view, _event):
        self.win.link_hover(self, None)
        return False

    def _on_permission(self, view, request):
        if self.peek or self.holder is not None:
            # A card or a little window has no permission bar. Deny the request.
            request.deny()
            return True
        return self.win.ask_permission(self, request)

    def _on_tls_error(self, view, failing_uri, certificate, errors):
        """The system does not trust the certificate of the page.

        Upstream: Dialogs.swift:262-320 (trust). This computer itself (localhost and
        loopback numbers) is trusted: nothing on the network can stand in for it.
        Any other host: a warning page. "Continue to site" trusts this one certificate
        for this host until the browser quits. This signal is for the page itself,
        never for a picture or script that a page pulls in.
        """
        if self._https_fallback(failing_uri):
            return True
        try:
            host = (urllib.parse.urlsplit(failing_uri).hostname or "").lower()
        except ValueError:
            host = ""
        key = trust.excuse(host, certificate.get_property("certificate-pem"))
        now = time.monotonic()
        again = self._tls_auto is not None and self._tls_auto[0] == failing_uri and (
            now - self._tls_auto[1] < TLS_AUTO_GAP_S)
        if host and not again and (trust.is_loopback(host) or key in trust.EXCUSED):
            self._tls_auto = (failing_uri, now)
            self._trust_certificate(certificate, host, key)
            GLib.idle_add(self._dns_load, failing_uri)
            return True
        reasons = errorpage.tls_reasons(
            lambda name: bool(errors & getattr(Gio.TlsCertificateFlags, name)))
        self._show_notice(
            "tls", failing_uri,
            errorpage.tls_page(self.win.colors, failing_uri, host, reasons,
                               view.can_go_back()),
            cert=certificate, host=host, key=key)
        return True

    def _on_enter_fullscreen(self, _view):
        if self.peek or self.holder is not None:
            return True
        self._page_fs = True
        self.win.set_page_fullscreen(True)
        return False

    def _on_leave_fullscreen(self, _view):
        self._page_fs = False
        self.win.set_page_fullscreen(False)
        return False

    def _on_hide_message(self, _manager, result):
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        if value is not None and value.is_string():
            self.win.hide_selector(self, value.to_string())

    def _on_forms_message(self, _manager, result):
        value = result.get_js_value() if hasattr(result, "get_js_value") else result
        if value is not None and value.is_string():
            self.win.passwords.on_message(self, value.to_string())

    def _on_context_menu(self, view, menu, _event, hit):
        # "Inspect Element" shows after F12 has opened the inspector once in this view.
        if not (self.win.opts.dev or view.get_settings().get_enable_developer_extras()):
            for item in list(menu.get_items()):
                if item.get_stock_action() == WebKit2.ContextMenuAction.INSPECT_ELEMENT:
                    menu.remove(item)
        if hit.context_is_link():
            link = hit.get_link_uri()
            if security.scheme_decision(link, True) == "allow":
                action = Gio.SimpleAction.new("open-in-new-tab", None)
                action.connect("activate", lambda *_a: self.win.open_tab(
                    link, private=self.private, background=True, clean=True,
                    opener=self, link="behind"))
                self._actions = [action]
                menu.append(WebKit2.ContextMenuItem.new_from_gaction(
                    action, "Open link in new tab", None))
        return False
