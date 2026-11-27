"""Hidden test driver for pass M, agent B (--test-action pass-m-b).

It drives Window methods and checks the state. It sends no input events and no
network request (pages come from 127.0.0.1). It exits 0 if all is right and 4
if a check fails.
"""

import logging
import os
import tempfile

from gi.repository import GLib

from . import spelllang
from .passftest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("pass-m-b",)


class Driver(BaseDriver):
    fail_code = 4

    def run_pass_m_b(self):
        win = self.win
        win.set_option("reduce_motion", True)
        yield self.loaded(win.active, self.page("start"))
        yield self.settled
        # 1. F12: the inspector needs no --dev flag.
        check(not win.opts.dev, "test run has --dev")
        win.open_inspector()
        check(win.active.view.get_settings().get_enable_developer_extras(),
              "F12 did not enable the inspector")
        # 2. Print: the operation is made for the page (the dialog is not shown here).
        from gi.repository import WebKit2
        check(WebKit2.PrintOperation.new(win.active.view) is not None, "no print operation")
        check(callable(win.print_page), "no print_page")
        # 3. Spelling languages from the locale.
        win.set_option("autocorrect", True)
        want = spelllang.languages(GLib.get_language_names())
        got = list(win.persistent_ctx.get_spell_checking_languages() or [])
        check(win.persistent_ctx.get_spell_checking_enabled(), "spelling off")
        check(got[:1] == want[:1] or not got, "spell language wrong: %r vs %r" % (got, want))
        win.set_option("autocorrect", False)
        # 4. Downloads: no empty file after a failure, a file after success, retry.
        # A failed download is a failed load too. The run must not stop for it.
        win.failed_cb = None
        with tempfile.TemporaryDirectory() as folder:
            win.set_option("downloads_dir", folder)
            win.set_option("downloads_ask", False)
            tab = win.active
            tab.load(self.origin + "/dl-ok")
            yield lambda: any(d["done"] for d in win.downloads)
            done = [d for d in win.downloads if d["done"]][0]
            check(os.path.getsize(done["path"]) == 10, "file wrong")
            check(os.path.dirname(done["path"]) == folder, "wrong folder")
            check(done["uri"].endswith("/dl-ok"), "no retry address")
            check(win.downloads == [done], "extra rows")
            # A failed download takes away the empty file that we made for it (R-5).
            from . import security
            name, path = security.reserve_name(folder, "c.dat")
            fake = {"name": name, "done": False, "failed": False, "path": path,
                    "progress": 0.0, "uri": done["uri"], "download": None, "view": None}
            win.downloads.append(fake)
            win._on_download_end(None, None, fake, True)
            check(fake["failed"] and not os.path.exists(path), "empty file stayed")
            # A file with bytes stays. A finished empty file stays.
            name, path = security.reserve_name(folder, "d.dat")
            with open(path, "wb") as handle:
                handle.write(b"abc")
            keep = {"name": name, "done": False, "failed": False, "path": path,
                    "progress": 0.0, "uri": "", "download": None, "view": None}
            win.downloads.append(keep)
            win._on_download_end(None, None, keep, True)
            check(os.path.exists(path), "file with bytes was deleted")
            # Retry takes the failed row off and starts the address again.
            win.retry_download(fake)
            check(fake not in win.downloads, "retry kept the failed row")
            yield lambda: len(win.downloads) >= 1 and any(
                d["done"] and d["name"] != "b.dat" for d in win.downloads)
            check(sorted(os.listdir(folder)) == ["b (1).dat", "b.dat", "d.dat"],
                  "files: %r" % os.listdir(folder))
            check(win.open_download({"path": os.path.join(folder, "none.pdf")}) is None,
                  "open of a missing file")
            # Quit with a download running asks first.
            running = {"name": "x", "progress": 0.1, "done": False, "failed": False}
            win.downloads.append(running)
            asked = []
            check(not win.confirm_quit(lambda *a: asked.append(a) or False) and asked,
                  "no question with a download")
            win.downloads.remove(running)
        yield self.settled
