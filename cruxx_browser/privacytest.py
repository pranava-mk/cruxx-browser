"""Hidden test driver for Spaces, Privacy and Keyboard switches (--test-action privacy-misc).

It drives Window methods and checks the state. It serves pages from 127.0.0.1
and runs a local proxy. It uses no network. It exits 0 if all is right and 5 if a check fails.
"""

import http.server
import logging
import threading
import time

import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

from .pintest import Driver as BaseDriver  # noqa: E402
from .pintest import check  # noqa: E402

log = logging.getLogger(__name__)
ACTIONS = ("privacy-misc", "click-frames")


class _Proxy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        body = b"<html><body>proxied</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Driver(BaseDriver):
    def text_is(self, tab, wanted):
        """Return a wait function: true when the page text of TAB is WANTED."""
        state = {"asked": False, "text": None}

        def ask():
            view = tab.view
            if view is None or view.is_loading() or state["asked"]:
                return False
            if state["text"] == wanted:
                return True
            state["asked"] = True

            def done(_v, result, _d=None):
                try:
                    state["text"] = view.run_javascript_finish(result).get_js_value().to_string()
                except GLib.Error:
                    state["text"] = None
                state["asked"] = False

            view.run_javascript("document.body ? document.body.innerText : ''", None, done, None)
            return False

        return ask

    def js_value(self, tab, source, box):
        def done(_v, result, _d=None):
            box.append(tab.view.run_javascript_finish(result).get_js_value().to_string())
        tab.view.run_javascript(source, None, done, None)

    def run_privacy_misc(self):
        win = self.win
        settings = win.store.settings
        tab = win.active
        yield self.loaded(tab, self.page("start"))
        win.set_option("reduce_motion", True)
        # Global Privacy Control: the header and the script value
        tab.load(self.page("hdr"))
        yield self.loaded(tab, self.page("hdr"))
        yield self.text_is(tab, "gpc=1")
        box = []
        self.js_value(tab, "String(navigator.globalPrivacyControl)", box)
        yield lambda: bool(box)
        check(box[0] == "true", "GPC value missing in the page")
        win.set_option("privacy_gpc", False)
        tab.load(self.page("hdr") + "?x=1")
        yield self.loaded(tab, self.page("hdr") + "?x=1")
        yield self.text_is(tab, "gpc=")
        box = []
        self.js_value(tab, "String(navigator.globalPrivacyControl)", box)
        yield lambda: bool(box)
        check(box[0] != "true", "GPC value stays after the switch is off: " + box[0])
        win.set_option("privacy_gpc", True)
        # Click trackers
        check(win.clean_url("https://a.example/?gclid=1&k=2") == "https://a.example/?k=2",
              "click ID kept")
        win.set_option("privacy_click_ids", False)
        check("gclid" in win.clean_url("https://a.example/?gclid=1"), "click ID removed when off")
        check("gclid" not in win.clean_url("https://a.example/?gclid=1", True),
              "private tab keeps click ID")
        win.set_option("privacy_click_ids", True)
        # HTTPS first: the fallback loads the http address
        win.set_option("privacy_https_first", True)
        tab._https_try = ("https://127.0.0.1:1/", self.page("a"))
        check(tab._https_fallback("https://127.0.0.1:1/"), "no fallback")
        check(not tab._https_fallback("https://other.example/"), "fallback for another address")
        yield self.loaded(tab, self.page("a"))
        win.set_option("privacy_https_first", False)
        # Proxy: a local proxy answers for a name that does not exist
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        win.set_option("privacy_proxy_host", "127.0.0.1")
        win.set_option("privacy_proxy_port", server.server_port)
        win.set_option("privacy_proxy", "http")
        url = "http://proxy-test.invalid/x.html"
        tab.load(url)
        yield self.text_is(tab, "proxied")
        private = win.open_tab(url, private=True)
        yield self.text_is(private, "proxied")
        win.close_tab(private)
        win.set_option("privacy_proxy", "system")
        server.shutdown()
        # Cache clear and smooth scrolling
        done = []
        win.clear_website_cache(done.append)
        yield lambda: bool(done)
        check(done[0] is True, "cache not cleared")
        win.set_option("wheel_smooth", False)
        check(not tab.view.get_settings().get_property("enable-smooth-scrolling"),
              "smooth scrolling stays on")
        win.set_option("wheel_smooth", True)
        # Spaces on and off
        win.new_space()
        yield self.settled
        check(len(win.spaces) == 2 and win.space_index == 1, "no second space")
        win.set_option("spaces", False)
        yield self.settled
        check(win.space_index == 0, "spaces off did not go to the first space")
        win.go_to_space(1)
        check(win.space_index == 0, "space change with spaces off")
        check(not win.strip.spacebar.get_visible(), "space foot shows with spaces off")
        win.set_option("spaces", True)
        yield self.settled
        win.go_to_space(1)
        check(win.space_index == 1 and win.strip.spacebar.get_visible(), "spaces on again")
        win.go_to_space(0)
        # Pin Ctrl+click off
        pin = self.pin_at("a")
        yield self.loaded(pin, self.page("a"))
        count = len(win.tabs)
        win.set_option("pins_command_new_tab", False)
        check(win.pin_ctrl_click(pin) is None and win.active is pin and len(win.tabs) == count,
              "Ctrl+click on a pin did more than select")
        win.set_option("pins_command_new_tab", True)
        # Peek stays with its tab
        other = win.open_tab(self.page("b"))
        yield self.loaded(other, self.page("b"))
        win.set_option("links_peek_stays", True)
        win.open_peek(other, self.page("a"))
        check(win.peek_shown(), "no peek")
        win.select_tab(pin)
        check(win.peek is not None and not win.peek_shown(), "peek not hidden")
        win.select_tab(other)
        check(win.peek_shown(), "peek not back")
        win.set_option("links_peek_stays", False)
        check(win.peek is None, "peek stays with the setting off")
        # Own key: Ctrl+E duplicates the tab
        win.select_tab(other)
        custom, problem = __import__("cruxx_browser.keymap", fromlist=["x"]).bind(
            {}, "duplicate", "ctrl+e")
        check(problem is None, problem)
        win.set_option("shortcut_keys", custom)
        before = len(win.tabs)
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_e
        event.state = Gdk.ModifierType.CONTROL_MASK
        check(win._on_key(None, event), "key not handled")
        yield self.settled
        check(len(win.tabs) == before + 1, "own key did not duplicate the tab")
        win.set_option("shortcut_keys", {})
        # The launcher command raises a new tab
        before = len(win.tabs)
        self.app._launcher()
        check(len(win.tabs) == before + 1, "launcher opened no tab")
        yield self.settled


    def wait_s(self, seconds):
        end = time.monotonic() + seconds
        return lambda: time.monotonic() >= end

    def run_click_frames(self):
        """A click in an iframe must not navigate the top page. A top link arrives clean."""
        win = self.win
        win.set_option("privacy_click_ids", True)
        win.set_option("privacy_https_first", True)
        tab = win.active
        tab.load(self.page("frames"))
        yield self.loaded(tab, self.page("frames"))
        box = []
        want = ("(function(){var d=document.getElementById('f').contentDocument;"
                "return d && d.getElementById('l') ? 'ready' : 'wait';})()")
        ready = []

        def poll():
            ready.clear()
            self.js_value(tab, want, ready)
            return False
        yield self.wait_s(0.5)
        for _ in range(20):
            poll()
            yield lambda: bool(ready)
            if ready[0] == "ready":
                break
            yield self.wait_s(0.25)
        check(ready and ready[0] == "ready", "iframe did not load")
        # A script click on the link inside the iframe.
        self.js_value(tab, "document.getElementById('f').contentDocument"
                           ".getElementById('l').click(); 'ok'", box)
        yield lambda: bool(box)
        yield self.wait_s(1.5)
        check(tab.url == self.page("frames"), "iframe click moved the top page: " + tab.url)
        # A script click on the top link: it arrives without the click ID.
        tab.view.run_javascript("document.getElementById('top').click();", None, None, None)
        goal = self.origin + "/dest.html?k=1"
        yield self.loaded(tab, goal)
        # A cancelled load or a policy error is no reason to load over http.
        tab._https_try = ("https://127.0.0.1:1/", self.page("a"))

        class Err:
            domain, code = "WebKitNetworkError", 302

        check(not tab._https_fallback("https://127.0.0.1:1/", Err()), "cancel fell back")
        Err.domain, Err.code = "WebKitPolicyError", 102
        check(not tab._https_fallback("https://127.0.0.1:1/", Err()), "policy error fell back")
        check(tab._https_try is not None, "the try was lost")
        # The click report of the top frame is checked by address and time.
        tab._top_click = None
        check(not tab._top_click_is(goal), "unknown click accepted")
        tab._top_click = (goal, time.monotonic())
        check(tab._top_click_is(goal) and not tab._top_click_is(self.page("a")),
              "click memory is wrong")
        tab._https_try = None
        # A real https failure (connection refused) still falls back to http.
        tab._https_try = ("https://127.0.0.1:59999/", self.page("a"))
        tab.view.load_uri("https://127.0.0.1:59999/")
        yield self.loaded(tab, self.page("a"))
        check(tab._https_try is None, "the try stayed")
        # A load of another address ends the try.
        tab._https_try = ("https://127.0.0.1:59999/", self.page("a"))
        tab.view.load_uri(self.page("b"))
        yield self.loaded(tab, self.page("b"))
        check(tab._https_try is None, "a load of another address kept the try")
        win.set_option("privacy_https_first", False)
        yield self.settled
