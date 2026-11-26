"""Hidden test driver for settings pass I (--test-action settings-pass-i).

It drives Window methods and checks the state. It sends no input events and no
network request (pages come from 127.0.0.1). It exits 0 if all is right and 4
if a check fails.
"""

import logging
import os
import tempfile

from gi.repository import Gdk

from .passhtest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("settings-pass-i",)


class Driver(BaseDriver):
    fail_code = 4

    def run_settings_pass_i(self):
        win = self.win
        win.set_option("reduce_motion", True)
        first = win.active
        yield self.loaded(first, self.page("start"))
        yield self.settled
        # 1. The field on the window: higher than the page centre, and centred on the window.
        spot = Gdk.Rectangle()
        win._place_child(win.overlay, win.prompt.card, spot)
        flat = spot.y
        win.set_option("field_window", True)
        spot2 = Gdk.Rectangle()
        win._place_child(win.overlay, win.prompt.card, spot2)
        offset = win.overlay.translate_coordinates(win, 0, 0)
        check(spot2.y + offset[1] == int(win.get_allocated_height() * 0.24), "field not at 24 percent")
        check(abs(spot2.x + offset[0] + spot2.width // 2 - win.get_allocated_width() // 2) <= 1,
              "field not centred on the window")
        check(spot2.y != flat, "setting changed nothing")
        win.set_option("field_window", False)
        # 2. History list: three pages in one tab.
        for name in ("a", "b"):
            first.load(self.page(name))
            yield self.loaded(first, self.page(name))
        found = win.history_pages(first, True)
        check(found is not None and len(found[0]) == 2 and found[1] == 1, "no back list: %r" % (found,))
        check(found[0][1][1] == self.page("a"), "nearest back page is not last")
        check(win.history_pages(first, False) is None, "forward list of one page")
        check(win.show_history_list(True), "list did not show")
        win.history_popover.popdown()
        win.set_option("swipe_history", False)
        check(not win.show_history_list(True), "list shows with the setting off")
        win.set_option("swipe_history", True)
        # 3. The new tab finds open tabs.
        win.set_option("newtab_arc", True)
        blank = win.open_tab()
        yield self.settled
        prompt = win.prompt
        prompt.open("pass")
        probe = prompt.entry.get_text()
        prompt.entry.set_text("127")
        check(prompt.rows and prompt.rows[0].offer["kind"] == "tab" and prompt.picked == 0,
              "no open tab row: %r" % [r.offer["kind"] for r in prompt.rows])
        prompt.take(prompt.rows[0].offer)
        check(win.active is first, "Enter did not go to the open tab (%s)" % probe)
        win.select_tab(blank)
        win.set_option("newtab_arc", False)
        prompt.open("")
        prompt.entry.set_text("127")
        check(not any(r.offer["kind"] == "tab" for r in prompt.rows), "tab rows with setting off")
        # 4. Commands gated by the setting.
        prompt.entry.set_text("themes")
        check(any(r.offer["kind"] == "command" for r in prompt.rows), "no command row")
        win.set_option("commandbar", False)
        prompt.entry.set_text("themes ")
        prompt.entry.set_text("themes")
        check(not any(r.offer["kind"] == "command" for r in prompt.rows), "command row with setting off")
        win.set_option("commandbar", True)
        prompt.close()
        win.close_tab(blank)
        # 5. Tracking prevention follows the setting, not for private tabs.
        mgr = win.persistent_ctx.get_website_data_manager()
        check(mgr.get_itp_enabled(), "ITP off by default")
        win.set_option("sites_keep", False)
        check(not mgr.get_itp_enabled(), "ITP stayed on")
        check(win.ephemeral_ctx.get_website_data_manager().get_itp_enabled(), "private ITP off")
        win.set_option("sites_keep", True)
        check(mgr.get_itp_enabled(), "ITP did not come back")
        # 6. Buttons at the top.
        helm = win.strip.side_helm
        check(not helm.books.get_visible(), "doors up by default")
        win.set_option("sidebar_doors_up", True)
        check(helm.books.get_visible() and helm.loads.get_visible(), "doors not up")
        win.set_option("sidebar_doors_up", False)
        check(not helm.books.get_visible(), "doors stayed up")
        # 7. Capture to a file: PNG and PDF.
        folder = tempfile.mkdtemp(dir=os.environ.get("XDG_CACHE_HOME") or None)
        png = os.path.join(folder, "page.png")
        win.capture_to(first, "png", png)
        yield lambda: os.path.exists(png) and os.path.getsize(png) > 0
        check(open(png, "rb").read(8) == b"\x89PNG\r\n\x1a\n", "not a PNG")
        pdf = os.path.join(folder, "page.pdf")
        win.capture_to(first, "pdf", pdf)
        yield lambda: os.path.exists(pdf) and os.path.getsize(pdf) > 0
        check(open(pdf, "rb").read(4) == b"%PDF", "not a PDF")
        win.set_option("pages_capture", False)
        check(not win.capture_page("png"), "capture with the setting off")
        win.set_option("pages_capture", True)
        # 8. A pin number again goes back.
        pin = win.open_tab(self.page("c"), pinned=True, background=True)
        win.select_tab(first)
        win.select_tab(pin)
        win.jump(win.shown_tabs().index(pin) + 1)
        check(win.active is first, "pin number did not go back")
        yield self.settled
