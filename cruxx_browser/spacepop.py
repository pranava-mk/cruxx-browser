"""The card for a space: name, icon, colour and (for a new space) sign-ins."""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import spaces  # noqa: E402

ICONS_PER_ROW = 6
SIGN_IN_NOTES = {
    True: "Signed in wherever Home is.",
    False: "Its own cookies and sign-ins, starting from none.",
}


def available_icons():
    """Return the (label, name) pairs of the space icons that the icon theme has."""
    theme = Gtk.IconTheme.get_default()
    if theme is None:
        return []
    return [(label, name) for label, name in spaces.ICONS if theme.has_icon(name)]


class SpacePopover(Gtk.Popover):
    """Ask for the fields of a space. DONE gets (name, icon, colour, shares_sign_ins).

    SPACE is the space to change, or None for a new space. Only a new space
    asks for the sign-ins, because the store of a space cannot change later.
    """

    def __init__(self, anchor, space, name, done):
        super().__init__()
        self.set_relative_to(anchor)
        self.done = done
        self.space = space
        self.state = {
            "icon": space.icon if space is not None else "",
            "colour": space.colour if space is not None else 0,
            "shares": True,
            "save": False,
        }
        self.get_style_context().add_class("cruxx-pop")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(12)
        title = Gtk.Label(label="New space" if space is None else "Space", xalign=0)
        title.get_style_context().add_class("cruxx-subtitle")
        box.pack_start(title, False, False, 0)

        self.name = Gtk.Entry()
        self.name.set_max_length(spaces.NAME_MAX)
        self.name.set_text(name)
        self.name.set_placeholder_text("Name")
        self.name.connect("activate", lambda *_: self._finish(True))
        box.pack_start(self.name, False, False, 0)

        box.pack_start(self._icon_grid(), False, False, 0)
        self.glyph = Gtk.Entry()
        self.glyph.set_max_length(12)
        self.glyph.set_placeholder_text("Or a letter or an emoji")
        if self.state["icon"] and not spaces.is_icon_name(self.state["icon"]):
            self.glyph.set_text(self.state["icon"])
        self.glyph.connect("changed", self._on_glyph)
        self.glyph.connect("activate", lambda *_: self._finish(True))
        box.pack_start(self.glyph, False, False, 0)

        box.pack_start(self._colour_row(), False, False, 0)
        if space is None:
            box.pack_start(self._sign_in_rows(), False, False, 0)

        buttons = Gtk.Box(spacing=6)
        buttons.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label="Cancel")
        cancel.get_style_context().add_class("cruxx-action")
        cancel.connect("clicked", lambda *_: self._finish(False))
        ok = Gtk.Button(label="Create" if space is None else "Save")
        ok.get_style_context().add_class("cruxx-action")
        ok.connect("clicked", lambda *_: self._finish(True))
        buttons.pack_start(cancel, False, False, 0)
        buttons.pack_start(ok, False, False, 0)
        box.pack_start(buttons, False, False, 0)
        self.add(box)
        box.show_all()
        self.connect("closed", self._on_closed)

    # parts
    def _icon_grid(self):
        grid = Gtk.Grid(column_spacing=2, row_spacing=2)
        self.icon_buttons = {}
        for position, (label, icon) in enumerate(available_icons()):
            button = Gtk.EventBox()
            button.set_visible_window(True)
            button.set_size_request(28, 28)
            button.get_style_context().add_class("cruxx-iconpick")
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU)
            image.set_pixel_size(14)
            button.add(image)
            button.set_tooltip_text(label)
            button.connect("button-press-event", self._on_icon, icon)
            grid.attach(button, position % ICONS_PER_ROW, position // ICONS_PER_ROW, 1, 1)
            self.icon_buttons[icon] = button
        self._mark_icon()
        return grid

    def _mark_icon(self):
        for icon, button in self.icon_buttons.items():
            context = button.get_style_context()
            (context.add_class if icon == self.state["icon"]
             else context.remove_class)("picked")

    def _on_icon(self, _w, _event, icon):
        self.state["icon"] = icon
        self.glyph.set_text("")
        self._mark_icon()
        return True

    def _on_glyph(self, entry):
        text = entry.get_text().strip()
        if text:
            self.state["icon"] = text
        elif not spaces.is_icon_name(self.state["icon"]):
            self.state["icon"] = ""
        self._mark_icon()

    def _colour_row(self):
        row = Gtk.Box(spacing=8)
        self.swatches = []
        for index, (name, _r, _g, _b) in enumerate(spaces.COLOURS):
            swatch = Gtk.EventBox()
            swatch.set_visible_window(True)
            swatch.set_size_request(20, 20)
            swatch.set_tooltip_text(name)
            context = swatch.get_style_context()
            context.add_class("cruxx-swatch")
            context.add_class("swatch-%d" % index)
            swatch.connect("button-press-event", self._on_swatch, index)
            row.pack_start(swatch, False, False, 0)
            self.swatches.append(swatch)
        self._mark_swatch()
        return row

    def _mark_swatch(self):
        for index, swatch in enumerate(self.swatches):
            context = swatch.get_style_context()
            (context.add_class if index == self.state["colour"]
             else context.remove_class)("picked")

    def _on_swatch(self, _w, _event, index):
        self.state["colour"] = index
        self._mark_swatch()
        return True

    def _sign_in_rows(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title = Gtk.Label(label="Sign-ins", xalign=0)
        title.get_style_context().add_class("muted")
        box.pack_start(title, False, False, 0)
        same = Gtk.RadioButton.new_with_label(None, "Same as Home")
        own = Gtk.RadioButton.new_with_label_from_widget(same, "Own")
        self.note = Gtk.Label(label=SIGN_IN_NOTES[True], xalign=0)
        self.note.get_style_context().add_class("muted")
        self.note.set_line_wrap(True)
        self.note.set_max_width_chars(34)

        def toggled(_button):
            self.state["shares"] = same.get_active()
            self.note.set_text(SIGN_IN_NOTES[self.state["shares"]])

        same.connect("toggled", toggled)
        box.pack_start(same, False, False, 0)
        box.pack_start(own, False, False, 0)
        box.pack_start(self.note, False, False, 0)
        self.same, self.own = same, own
        return box

    # finishing
    def popup(self):
        super().popup()
        self.name.grab_focus()

    def _finish(self, save):
        self.state["save"] = save
        self.popdown()

    def _on_closed(self, _popover):
        if self.state["save"]:
            self.done(self.name.get_text(), self.state["icon"], self.state["colour"],
                      self.state["shares"])
        GLib.idle_add(self.destroy)

