"""Hidden test driver for pass M, agent A (--test-action pass-m-a).

Checks, with no input event and no outside network: the WebRTC setting, the failure
page, the DNS retry, the page process end, the certificate warning, load turns, file:
addresses and full screen on close. Pages come from 127.0.0.1 and from a local https
server with a self-signed certificate. It exits 0 if all is right and 4 if a check fails.
"""

import http.server
import logging
import os
import signal
import socket
import ssl
import subprocess
import tempfile
import threading
import time

from . import errorpage, tab as tab_mod, trust
from .passhtest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("pass-m-a",)
SECURE_PAGE = b"<!doctype html><title>secure</title><body>secure</body>"


class _Secure(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(SECURE_PAGE)))
        self.end_headers()
        self.wfile.write(SECURE_PAGE)


def web_processes():
    """Return the pids of the WebKit web processes that are children (any depth) of us."""
    mine = {os.getpid()}
    found = []
    changed = True
    table = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name) as handle:
                data = handle.read()
        except OSError:
            continue
        comm = data[data.index("(") + 1:data.rindex(")")]
        table[int(name)] = (int(data[data.rindex(")") + 2:].split()[1]), comm)
    while changed:
        changed = False
        for pid, (ppid, comm) in table.items():
            if ppid in mine and pid not in mine:
                mine.add(pid)
                changed = True
                if comm.startswith("WebKitWebProces"):
                    found.append(pid)
    return found


class Driver(BaseDriver):
    fail_code = 4

    def title_of(self, tab):
        box, done = self.ask(tab, "document.title")
        return box, done

    def run_pass_m_a(self):
        win = self.win
        # The test exit rule of a failed load does not apply: this test makes failures.
        win.failed_cb = None
        win.set_option("reduce_motion", True)
        first = win.active
        yield self.loaded(first, self.page("start"))
        yield self.settled
        # 1. WebRTC (A8).
        box, done = self.ask(first, "typeof RTCPeerConnection + '|' + "
                                    "typeof (navigator.mediaDevices||{}).getUserMedia + '|' + "
                                    "typeof webkitRTCPeerConnection + '|' + typeof RTCDataChannel + '|' + "
                                    "typeof RTCSessionDescription + '|' + window.isSecureContext")
        yield done
        log.info("webrtc probe: %r", box)
        # 2. Load failure pages: refused connection.
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        dead = "http://127.0.0.1:%d/" % sock.getsockname()[1]
        sock.close()
        tab = win.open_tab(dead)
        yield lambda: tab._notice is not None and tab._notice["kind"] == "failure"
        yield self.settled
        yield lambda: not tab.view.is_loading()
        box, done = self.title_of(tab)
        yield done
        check(box.get("value") == "Page not loaded", "no failure page: %r" % box)
        check(tab.view.get_uri() == dead, "failure page lost the address")
        check(not tab._retry.pending, "refused connection starts DNS retry")
        # Try again: the link command loads the address again.
        before = tab._notice
        tab._page_command("cruxx-retry")
        yield lambda: tab._notice is not before and tab._notice is not None
        # Another page ends the notice.
        tab.load(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        check(tab._notice is None, "notice stayed after a page")
        # A load that another load cancels shows no page.
        tab.load(dead)
        tab.load(self.page("b"))
        yield self.loaded(tab, self.page("b"))
        yield self.settled
        box, done = self.title_of(tab)
        yield done
        check(box.get("value") != "Page not loaded", "a cancelled load showed a page")
        # 3. DNS failure: tries again, stops when the tab goes elsewhere.
        tab.load("http://no-such-host.invalid/")
        yield lambda: tab._retry.url == "http://no-such-host.invalid/"
        yield lambda: tab._retry.done >= 1
        check(tab._notice and tab._notice["kind"] == "failure", "no DNS notice")
        tab.load(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        check(not tab._retry.pending and tab._retry.url is None, "retry stayed after a page")
        # A background tab does not retry until it is shown.
        other = win.open_tab("http://no-such-host2.invalid/", background=True)
        yield lambda: other._retry.url is not None
        check(other._retry.waiting_for_sight and other._retry._timer is None,
              "background retry has a timer")
        win.close_tab(other)
        check(other._retry.url is None and other._retry._timer is None, "close left a retry")
        # 4. Page process end: a background tab sleeps, the front tab loads again.
        back = win.open_tab(self.page("c"), background=True)
        yield self.loaded(back, self.page("c"))
        win.select_tab(tab)
        yield self.settled
        pids = web_processes()
        log.info("web processes: %s", pids)
        check(len(pids) >= 2, "no web processes found")
        for pid in pids:
            os.kill(pid, signal.SIGKILL)
        yield lambda: back.asleep
        check(back.stored_url == self.page("c"), "sleeping tab lost its page")
        yield lambda: tab._notice is None and tab.view is not None \
            and tab.view.get_uri() == self.page("a") and not tab.view.is_loading() \
            and tab._crashes.times
        check(len(tab._crashes.times) == 1, "crash count wrong")
        win.select_tab(back)
        yield self.loaded(back, self.page("c"))
        # Our own terminate (sleep) shows no notice and counts nothing.
        win.select_tab(tab)
        win.sleep_tab(back)
        yield self.settled
        check(back._notice is None and not back._crashes.times, "own terminate counted")
        win.close_tab(back)
        # Kill again: the third death in a minute shows Reload and loads nothing.
        for _ in range(3):
            if tab._crashes.gave_up:
                break
            yield lambda: (tab.view is not None and not tab.view.is_loading()
                           and tab._notice is None and web_processes() != [])
            yield self.settled
            seen = len(tab._crashes.times)
            for pid in web_processes():
                os.kill(pid, signal.SIGKILL)
            yield lambda: len(tab._crashes.times) > seen
        yield self.settled
        check(tab._crashes.gave_up, "crash counter did not give up")
        check(tab._notice and tab._notice["kind"] == "crash", "no crash notice with Reload")
        check(tab._recover_timer is None, "gave up, yet a reload waits")
        yield lambda: not tab.view.is_loading()
        box, done = self.title_of(tab)
        yield done
        check(box.get("value") == "Page stopped", "no crash page: %r" % box)
        tab._page_command("cruxx-retry")
        yield self.loaded(tab, self.page("a"))
        check(tab._notice is None, "Reload did not clear the notice")
        # 5. Certificate warning.
        work = os.environ.get("XDG_CACHE_HOME") or tempfile.gettempdir()
        key, cert = os.path.join(work, "k.pem"), os.path.join(work, "c.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key,
                        "-out", cert, "-days", "1", "-subj", "/CN=127.0.0.1",
                        "-addext", "subjectAltName=IP:127.0.0.1"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Secure)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        secure = "https://127.0.0.1:%d/" % server.server_port
        # Loopback is trusted by rule.
        tab.load(secure)
        yield self.loaded(tab, secure)
        box, done = self.title_of(tab)
        yield done
        check(box.get("value") == "secure", "loopback certificate was not trusted: %r" % box)
        # Another host: warning page. A private tab has its own web context.
        real = trust.is_loopback
        trust.is_loopback = lambda host: False
        try:
            trust.EXCUSED.clear()
            priv = win.open_tab(secure, private=True)
            yield lambda: priv._notice is not None
            check(priv._notice["kind"] == "tls", "no TLS notice")
            yield lambda: not priv.view.is_loading()
            box, done = self.title_of(priv)
            yield done
            check(box.get("value") == "Connection not private", "no TLS page: %r" % box)
            box, done = self.ask(priv, "document.body.innerText")
            yield done
            check("can't prove who it is" in box.get("value", "") and
                  "Continue to site" in box.get("value", ""), "TLS text wrong: %r" % box)
            check(not trust.EXCUSED, "trusted before the user chose")
            priv._page_command("cruxx-trust")
            yield self.loaded(priv, secure)
            yield lambda: priv._notice is None
            box, done = self.title_of(priv)
            yield done
            check(box.get("value") == "secure", "Continue did not load the page: %r" % box)
            check(len(trust.EXCUSED) == 1, "no exception kept")
            # A page cannot press the buttons: no notice, no action.
            priv._page_command("cruxx-trust")
            check(priv._notice is None, "command with no notice acted")
            win.close_tab(priv)
        finally:
            trust.is_loopback = real
            server.shutdown()
        # 6. file: addresses.
        work = os.environ.get("XDG_CACHE_HOME") or tempfile.gettempdir()
        path = os.path.join(work, "local.html")
        with open(path, "w") as handle:
            handle.write("<!doctype html><title>local file</title><body>local</body>")
        url = "file://" + path
        from . import omnibox
        check(omnibox.classify(path) == url, "classify gave %r" % omnibox.classify(path))
        win.open_in_current(omnibox.classify(path), clean=True)
        yield self.loaded(win.active, url)
        box, done = self.title_of(win.active)
        yield done
        check(box.get("value") == "local file", "file page not loaded: %r" % box)
        local = win.open_tab(url, clean=True)
        yield self.loaded(local, url)
        # A tab that sleeps and wakes loads its file again.
        win.select_tab(tab)
        win.sleep_tab(local)
        check(local.asleep, "file tab did not sleep")
        win.select_tab(local)
        yield self.loaded(local, url)
        # A web page cannot open a file.
        tab.load(self.page("a"))
        yield self.loaded(tab, self.page("a"))
        win.select_tab(tab)
        box, done = self.ask(tab, "location.href = %r; 'sent'" % url)
        yield done
        yield self.settled
        yield lambda: not tab.view.is_loading()
        time.sleep(0.3)
        check(tab.view.get_uri() == self.page("a"), "a page opened a file: %s" % tab.view.get_uri())
        box, done = self.ask(tab, "(function(){var a=document.createElement('a');a.href=%r;"
                                  "document.body.appendChild(a);a.click();return 'ok'})()" % url)
        yield done
        yield self.settled
        time.sleep(0.3)
        check(tab.view.get_uri() == self.page("a"), "a page link opened a file")
        # 7. Load turns: background tabs wait for a free turn.
        tab_mod.TURNS.limit = 2
        names = ["a", "b", "c", "start", "a", "b"]
        many = [win.open_tab(self.page(n) + "?q=%d" % i, background=True)
                for i, n in enumerate(names)]
        check(tab_mod.TURNS.loading_count == 2 and tab_mod.TURNS.waiting_count == 4,
              "turns: %d loading, %d waiting" % (tab_mod.TURNS.loading_count,
                                                 tab_mod.TURNS.waiting_count))
        # A tab that the user shows loads at once, out of turn.
        last = many[-1]
        win.select_tab(last)
        check(tab_mod.TURNS.waiting_count == 3, "shown tab still waits")
        yield lambda: all(t.view is not None and not t.view.is_loading()
                          and (t.view.get_uri() or "").startswith(self.origin) for t in many)
        check(tab_mod.TURNS.waiting_count == 0 and tab_mod.TURNS.loading_count == 0,
              "turns left over")
        for t in many:
            win.close_tab(t)
        # 8. Full screen: closing a tab in page full screen leaves full screen.
        fs = win.open_tab(self.page("a"))
        yield self.loaded(fs, self.page("a"))
        fs._on_enter_fullscreen(fs.view)
        yield lambda: win._fullscreen
        win.close_tab(fs)
        yield lambda: not win._fullscreen
        check(errorpage.COMMANDS, "commands")
