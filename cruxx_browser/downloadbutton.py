"""The downloads button: a small round button over the page, top right.

Upstream: DownloadsFloat.swift. It shows while a file comes in, and for a short
time after. With the setting "Always show the downloads button" it stays.
A click opens the downloads panel.
"""

import os

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .widgets import Glyph

LINGER_MS = 4000

# A file of these kinds can start a program. "Open" refuses them. The user can
# still show the file in the folder and start it by hand.
RISKY_SUFFIXES = (".desktop", ".sh", ".bash", ".run", ".bin", ".appimage", ".exe",
                  ".msi", ".bat", ".cmd", ".com", ".scr", ".jar", ".py", ".pl", ".rb",
                  ".js", ".mjs", ".vbs", ".ps1", ".command", ".service", ".timer",
                  ".so", ".deb", ".rpm", ".pkg")


def may_open(path):
    """Return True if the one-click "Open" may open the file PATH.

    No for a risky kind (see RISKY_SUFFIXES) and for a file with an execute bit.
    """
    name = os.path.basename(path).lower()
    if name.endswith(RISKY_SUFFIXES):
        return False
    try:
        return not os.stat(path).st_mode & 0o111
    except OSError:
        return False


def button_state(downloads, always):
    """Return (visible, text) for the button. TEXT is the progress or "".

    DOWNLOADS is a list of dicts with the keys done, failed and progress.
    """
    running = [d for d in downloads if not d["done"] and not d["failed"]]
    if running:
        fraction = sum(d["progress"] for d in running) / len(running)
        return True, "%d%%" % int(max(0.0, min(1.0, fraction)) * 100)
    return bool(always), ""


class DownloadsButton(Gtk.Button):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self._timer = 0
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("cruxx-dlbutton")
        self.set_halign(Gtk.Align.END)
        self.set_valign(Gtk.Align.START)
        self.set_margin_top(10)
        self.set_margin_end(14)
        self.set_tooltip_text("Downloads")
        box = Gtk.Box(spacing=4)
        box.pack_start(Glyph("download-circle", 18, 12, "medium"), False, False, 0)
        self.label = Gtk.Label()
        box.pack_start(self.label, False, False, 0)
        self.add(box)
        box.show_all()
        self.set_no_show_all(True)
        self.hide()
        self.connect("clicked", lambda *_: win.panel.toggle("downloads"))

    def sync(self):
        """Show or hide the button after a download or a setting changed."""
        always = self.win.store.settings["downloads_button"]
        visible, text = button_state(self.win.downloads, always)
        self.label.set_text(text)
        self.label.set_visible(bool(text))
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if visible:
            self.show()
        elif self.win.downloads and self.get_visible():
            # The last file ended. Keep the button a short time.
            self._timer = GLib.timeout_add(LINGER_MS, self._lapse)
        else:
            self.hide()

    def _lapse(self):
        self._timer = 0
        self.hide()
        return False
