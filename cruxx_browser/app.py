"""Gtk.Application: single instance, command-line handling, start-up."""

import logging
import signal

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import (browsetest, featuretest, looktest, omnibox, passftest, passhtest, passitest, passjtest, passmatest, passmbtest, pintest, privacytest, pwtest,  # noqa: E402
               routetest, sidetest, spacetest, store, tabtest)
from .shield import Shield  # noqa: E402
from .window import Window  # noqa: E402

log = logging.getLogger(__name__)
APP_ID = "dev.cruxx.Browser"
# Wayland app_id. It must be the same as the desktop file name and
# StartupWMClass. Omarchy finds the window with this name.
WM_CLASS = "cruxx-browser"
# Test runs use their own app_id. A Hyprland rule can then keep test windows
# away from the user's work (see bin/test-window-rule).
TEST_WM_CLASS = "cruxx-browser-test"
TEST_TIMEOUT_S = 25
HISTORY_DELAY_MS = 1500


class CruxxApp(Gtk.Application):
    def __init__(self, parse_args, unique=True):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if not unique:
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self._parse = parse_args
        self.window = None
        self.store = None
        self.shield = None
        self.opts = None
        self.exit_code = 0
        self._acted = False
        self._shot_done = False
        GLib.set_application_name("cruxx browser")
        # GTK3 sets the Wayland app_id from the program name.
        GLib.set_prgname(WM_CLASS if unique else TEST_WM_CLASS)
        # Quit cleanly on a stop signal (for example at log out), so the
        # session and history are saved.
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_stop_signal)

    def _on_stop_signal(self):
        log.debug("stop signal received")
        # A dialog with its own loop can hold the quit. Save the session first (R-7).
        if self.window is not None and self.store is not None:
            try:
                self.window.save_session()
                self.store.close()
            except Exception:
                log.exception("save at stop signal failed")
        self.quit()
        return GLib.SOURCE_REMOVE

    def do_command_line(self, cmdline):
        try:
            opts = self._parse(cmdline.get_arguments()[1:])
        except ValueError as exc:
            cmdline.printerr("cruxx-browser: %s\n" % exc)
            return 2
        if self.window is None:
            self._first_launch(opts)
        else:
            self._open_in_running(opts)
        return 0

    @staticmethod
    def _is_mail(text):
        return text.strip().lower().startswith("mailto:")

    def _urls(self, opts):
        engine, custom = omnibox.engine_of(self.store.settings)
        urls = (omnibox.classify(text, engine, custom) for text in opts.urls
                if not self._is_mail(text))
        return [u for u in urls if u]

    def _open_mail(self, opts):
        """Open each mailto: link of the command line in the chosen webmail."""
        for text in opts.urls:
            if self._is_mail(text):
                self.window.open_mailto(text.strip())

    def _first_launch(self, opts):
        self.opts = opts
        self.pw_port = 0
        if opts.test_action in pintest.ACTIONS or opts.test_action in spacetest.ACTIONS \
                or opts.test_action in tabtest.ACTIONS \
                or opts.test_action in looktest.ACTIONS \
                or opts.test_action in browsetest.ACTIONS \
                or opts.test_action in featuretest.ACTIONS \
                or opts.test_action in sidetest.ACTIONS \
                or opts.test_action in passftest.ACTIONS \
                or opts.test_action in passhtest.ACTIONS \
                or opts.test_action in passitest.ACTIONS \
                or opts.test_action in passjtest.ACTIONS \
                or opts.test_action in passmbtest.ACTIONS \
                or opts.test_action in passmatest.ACTIONS \
                or opts.test_action in routetest.ACTIONS \
                or opts.test_action in privacytest.ACTIONS:
            # The pin tests use pages of a local server. They never use the network.
            self.pw_server, self.pw_port = pwtest.start_server()
            opts.test_url = "http://127.0.0.1:%d/start.html" % self.pw_port
            opts.test_vault = "memory"
        elif opts.test_action in pwtest.ACTIONS:
            # The password tests use a local page and the memory vault.
            self.pw_server, self.pw_port = pwtest.start_server()
            opts.test_url = "http://127.0.0.1:%d/login.html" % self.pw_port
            opts.test_vault = "memory"
        elif opts.test_action and not opts.test_url:
            # A test action runs after a page load. Use a blank page.
            opts.test_url = "about:blank"
        if opts.test_shot and not opts.test_url and not opts.test_action:
            # A shot alone: load a blank page, draw it, then exit.
            opts.test_url = "about:blank"
            opts.test_exit_after_load = True
        test_run = bool(opts.test_url or opts.test_action)
        self.store = store.Store(read_only=test_run)
        self.shield = Shield(store.cache_dir())
        self.shield.compile()
        self.window = Window(self, opts, self.store)
        self.window.present()
        # No timer runs while the history is clean. The store calls this when
        # it changes (Upstream: History.swift:846-856, write after 1.5 s).
        self._flush_src = 0
        self.store.on_dirty = self._arm_flush
        if opts.test_url:
            self.window.finished_cb = self._test_finished
            if opts.test_sleep:
                self.window.finished_cb = self._sleep_probe_cb
            self.window.failed_cb = lambda _tab: self._exit(2)
            GLib.timeout_add_seconds(TEST_TIMEOUT_S, lambda: self._exit(3))
            GLib.idle_add(self._start_test, opts.test_url)
        else:
            urls = self._urls(opts)
            routed = self._routes_links()
            GLib.idle_add(self._restore, [] if routed else urls, 1 if opts.private else 0)
            if routed:
                GLib.idle_add(self._open_external, urls)
            GLib.idle_add(self._open_mail, opts)
            if opts.launcher:
                GLib.idle_add(self._launcher)

    def _launcher(self):
        """Raise the window with a blank tab. The address field shows over it."""
        self.window.present()
        self.window.launcher_blank = self.window.open_tab()
        return False

    def _routes_links(self):
        """True if links from other apps need the rules, the chooser or the little window."""
        settings = self.store.settings
        return bool(settings["spaces_links"] or settings["links_ask"]
                    or settings["links_little"])

    def _open_external(self, urls):
        for url in urls:
            self.window.open_external(url, first=True)
        return False

    def _restore(self, urls, private):
        self.window.restore_session(urls, private)
        return False

    def _start_test(self, url):
        self.window.open_tab(url)
        return False

    def _sleep_probe(self, tab):
        """Hidden test: sleep a loaded tab, wake it, exit 0 if all is right."""
        win = self.window
        state = {"step": 0}

        def check(done_tab):
            if state["step"] == 0:
                state["step"] = 1
                other = win.open_tab("about:blank")
                tab.last_active -= 10000
                win.sleep_override_min = 0.001
                win.sleep_tick()
                if tab.view is not None or other.view is None:
                    log.error("sleep probe: tab did not sleep")
                    self._exit(4)
                    return
                win.select_tab(tab)
                if tab.view is None:
                    log.error("sleep probe: tab did not wake")
                    self._exit(4)
            elif state["step"] == 1 and done_tab is tab:
                self._exit(0)

        win.finished_cb = check
        return False

    def _sleep_probe_cb(self, tab):
        self.window.finished_cb = None
        self._sleep_probe(tab)
        self.window.finished_cb(tab)

    def _test_finished(self, _tab):
        if self.opts.test_action:
            if not self._acted:
                self._acted = True
                # Wait a moment so that the page and its video can start.
                GLib.timeout_add(1500, self._run_action, self.opts.test_action)
            return
        if self.opts.test_exit_after_load:
            self._exit(0)

    def _run_action(self, action):
        """Hidden test: do one feature action, hold the window, then exit 0."""
        win = self.window
        hold = max(1, min(self.opts.test_hold, 20))
        if action in pwtest.ACTIONS:
            return pwtest.Driver(self, action, self.pw_port).start()
        if action in pintest.ACTIONS:
            return pintest.Driver(self, action, self.pw_port).start()
        if action in spacetest.ACTIONS:
            return spacetest.Driver(self, action, self.pw_port).start()
        if action in tabtest.ACTIONS:
            return tabtest.Driver(self, action, self.pw_port).start()
        if action in looktest.ACTIONS:
            return looktest.Driver(self, action, self.pw_port).start()
        if action in privacytest.ACTIONS:
            return privacytest.Driver(self, action, self.pw_port).start()
        if action in featuretest.ACTIONS:
            return featuretest.Driver(self, action, self.pw_port).start()
        if action in sidetest.ACTIONS:
            return sidetest.Driver(self, action, self.pw_port).start()
        if action in passftest.ACTIONS:
            return passftest.Driver(self, action, self.pw_port).start()
        if action in passhtest.ACTIONS:
            return passhtest.Driver(self, action, self.pw_port).start()
        if action in passitest.ACTIONS:
            return passitest.Driver(self, action, self.pw_port).start()
        if action in passjtest.ACTIONS:
            return passjtest.Driver(self, action, self.pw_port).start()
        if action in passmbtest.ACTIONS:
            return passmbtest.Driver(self, action, self.pw_port).start()
        if action in passmatest.ACTIONS:
            return passmatest.Driver(self, action, self.pw_port).start()
        if action in routetest.ACTIONS:
            return routetest.Driver(self, action, self.pw_port).start()
        if action in browsetest.ACTIONS:
            return browsetest.Driver(self, action, self.pw_port).start()
        if action == "wall":
            if win.store.settings["wall"]["kind"] == "off":
                win.set_option("wall", dict(win.store.settings["wall"], kind="omarchy"))
            win.open_tab()
            win.hide_prompts()
        elif action in ("peek", "peek-adopt"):
            win.open_peek(win.active, win.active.url)
            if action == "peek-adopt":
                GLib.timeout_add_seconds(3, lambda: win.adopt_peek() or False)
        elif action.startswith("settings"):
            # "settings-find" types words in the find field. "settings-NAME" opens a page.
            page = {"settings": "Themes", "settings-find": "General",
                    "settings-appearance": "Appearance", "settings-general": "General", "settings-privacy": "Privacy",
                    "settings-spaces": "Spaces & Pins", "settings-keyboard": "Keyboard & Mouse",
                    "settings-about": "About", "settings-tabs": "Tabs",
                    "settings-browsing": "Browsing"}[action]
            win.open_settings(page)
            if action == "settings-find":
                win._settings_win.find_entry.set_text("sleep")
        else:
            win.toggle_float()
            if action == "float-back":
                GLib.timeout_add_seconds(3, lambda: win.toggle_float() or False)
        GLib.timeout_add_seconds(hold, self._exit, 0)
        return False

    def _open_in_running(self, opts):
        for url in self._urls(opts):
            if self._routes_links():
                self.window.open_external(url)
                continue
            if self.store.settings["links_little_tabs"] and self.window.go_to_page(url):
                continue
            self.window.open_tab(url)
        self._open_mail(opts)
        if opts.launcher:
            self._launcher()
        if opts.private:
            self.window.open_tab(private=True)
        self.window.present()

    def _write_shot(self, path):
        """Test aid: draw the main window into a PNG file with mode 0600."""
        import io
        import os

        import cairo
        win = self.window
        # A settings test action takes the picture of the settings window.
        if (self.opts.test_action or "").startswith("settings") \
                and getattr(win, "_settings_win", None) is not None:
            win = win._settings_win
        try:
            # A window on a hidden workspace gets no frame ticks. The layout
            # may be late. Run it by hand.
            alloc = win.get_allocation()
            if alloc.width < 2 or alloc.height < 2:
                width, height = win.get_size()
                alloc = Gdk.Rectangle()
                alloc.width, alloc.height = width, height
            win.size_allocate(alloc)
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, alloc.width),
                                         max(1, alloc.height))
            win.draw(cairo.Context(surface))
            data = io.BytesIO()
            surface.write_to_png(data)
            path = os.path.abspath(path)
            if not os.path.isdir(os.path.dirname(path)):
                raise OSError("no such directory")
            # O_NOFOLLOW: never write through a link at the file name.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(data.getvalue())
        except (OSError, ValueError, cairo.Error) as exc:
            log.error("shot failed: %s", exc)

    def _exit(self, code):
        if self.opts is not None and self.opts.test_shot and self.window is not None \
                and not self._shot_done:
            self._shot_done = True
            self._write_shot(self.opts.test_shot)
        if not self.exit_code:
            self.exit_code = code
        self.quit()
        return False

    def _arm_flush(self):
        if not self._flush_src:
            self._flush_src = GLib.timeout_add(HISTORY_DELAY_MS, self._flush)

    def _flush(self):
        self._flush_src = 0
        try:
            self.store.flush()
        except OSError as exc:
            log.warning("history flush failed: %s", exc)
        return False

    def do_shutdown(self):
        if self.window is not None:
            self.window.passwords.shutdown()
            # The store refuses these writes in a test run.
            self.window.save_session()
            try:
                # Wait until every queued write is on disk.
                self.store.close()
            except OSError as exc:
                log.warning("history flush failed: %s", exc)
        Gtk.Application.do_shutdown(self)
