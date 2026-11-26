"""The editor for the style of a site: CSS on the page as you type.

Upstream: SiteStyles.swift:150-290 (StylePanel). Done closes it. There is
nothing to save: what you type is kept a moment after the last key. The size is
kept for next time.
"""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import sitestyles  # noqa: E402
from .forms import button  # noqa: E402

# The pause after the last key. Upstream: SiteStyles.swift:218-221.
TYPING_MS = 250


class StyleEditor(Gtk.Window):
    def __init__(self, win, host):
        super().__init__(title="Style for " + host)
        self.win = win
        self.host = host
        self._pending = 0
        self.set_transient_for(win)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_default_size(win.store.settings["style_editor_width"],
                              win.store.settings["style_editor_height"] + 90)
        self.set_border_width(12)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        caption = Gtk.Label(label="CSS for every page of this site", xalign=0)
        self.view = Gtk.TextView(monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.view.set_accepts_tab(True)
        self.buffer = self.view.get_buffer()
        self.buffer.set_text(win.store.style_written(host))
        self.buffer.connect("changed", self._on_changed)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.view)
        foot = Gtk.Box(spacing=8)
        self.note = Gtk.Label(xalign=0, hexpand=True)
        foot.pack_start(button("Done", lambda *_: self.close()), False, False, 0)
        foot.pack_start(button("Clear", lambda *_: self.buffer.set_text("")), False, False, 0)
        foot.pack_start(self.note, True, True, 0)
        box.pack_start(caption, False, False, 0)
        box.pack_start(scroll, True, True, 0)
        box.pack_start(foot, False, False, 0)
        self.add(box)
        self.connect("delete-event", self._on_delete)
        self.show_all()

    def text(self):
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)

    def _on_changed(self, *_args):
        # A moment after the last key, so a half-typed rule is not sent on each letter.
        if self._pending:
            GLib.source_remove(self._pending)
        self._pending = GLib.timeout_add(TYPING_MS, self._commit)

    def _commit(self):
        self._pending = 0
        self.apply()
        return False

    def apply(self):
        """Keep the text and put it on the open pages of the site."""
        text = self.text()
        if sitestyles.clean_css(text) is None:
            self.note.set_text("Too long, or not text")
            return False
        self.note.set_text("")
        if not self.win.set_site_style(self.host, text):
            self.note.set_text("Not saved")
            return False
        return True

    def _on_delete(self, *_args):
        if self._pending:
            GLib.source_remove(self._pending)
            self._pending = 0
        self.apply()
        width, height = self.get_size()
        height = max(height - 90, sitestyles.EDITOR_LEAST[1])
        for key, value in (("style_editor_width", width), ("style_editor_height", height)):
            low, high = (sitestyles.EDITOR_LEAST[0], sitestyles.EDITOR_MOST[0]) if "width" in key \
                else (sitestyles.EDITOR_LEAST[1], sitestyles.EDITOR_MOST[1])
            self.win.set_option(key, min(max(int(value), low), high))
        self.win.style_editor = None
        return False
