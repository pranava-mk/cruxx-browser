"""Keyboard shortcut tables. PURE: this module does not import Gtk.

The window reads PLAIN and SHIFT to find the action for a Ctrl or Super key.
The settings window shows rows(). Thus the list can not drift from the code.
"""

# Modifier bits of a Gdk key event. They have the same values as Gdk.ModifierType.
# Wayland sets SUPER_MASK for the Super key. Some setups set MOD4_MASK. Accept both.
SHIFT_BIT = 1 << 0
CTRL_BIT = 1 << 2
ALT_BIT = 1 << 3
MOD4_BIT = 1 << 6
SUPER_BIT = 1 << 26
CMD_BITS = CTRL_BIT | SUPER_BIT | MOD4_BIT


def modifiers(state):
    """Return (cmd, shift, alt) for the modifier bits STATE of a key event.

    CMD is true for Ctrl or Super. Super works like Cmd on the Mac.
    """
    state = int(state)
    return (bool(state & CMD_BITS), bool(state & SHIFT_BIT), bool(state & ALT_BIT))


def super_held(state):
    """Return True if STATE has the Super bit (SUPER_MASK or MOD4_MASK)."""
    return bool(int(state) & (SUPER_BIT | MOD4_BIT))


# Keys of PLAIN that work only with Super, not with Ctrl. None now: Ctrl+T opens
# a tab like in other browsers. See ALIASES for Super+Y.
SUPER_ONLY_PLAIN = ()


def plain_action(name, state):
    """Return the PLAIN action for key NAME with modifier bits STATE, or None."""
    if name in SUPER_ONLY_PLAIN and not super_held(state):
        return None
    return PLAIN.get(name)


def peek_held(mode, state):
    """Return True if the modifier bits STATE are exactly the peek key MODE.

    MODE is one of "alt", "shift", "alt+shift", "alt+ctrl", "off".
    """
    state = int(state)
    have = (bool(state & ALT_BIT), bool(state & SHIFT_BIT), bool(state & CTRL_BIT))
    return have == {"alt": (True, False, False), "shift": (False, True, False),
                    "alt+shift": (True, True, False),
                    "alt+ctrl": (True, False, True)}.get(mode)


def number_action(cmd, alt, swapped):
    """Return "tab" or "space" for a number key with the modifiers, or None.

    Ctrl or Super+number goes to a tab. Alt+number goes to a space. With SWAPPED
    (the setting "Ctrl+1 to Ctrl+9 switch spaces") the two change places.
    """
    if cmd == alt:
        return None
    if cmd:
        return "space" if swapped else "tab"
    return "tab" if swapped else "space"


# Ctrl or Super + key. The value is the name of a Window method.
PLAIN = {
    "t": "open_tab", "w": "_close_active", "l": "focus_omnibox", "k": "open_switcher",
    "r": "_reload", "f": "open_find", "d": "bookmark", "e": "duplicate",
    "b": "_toggle_bookmarks", "h": "_toggle_history", "j": "_toggle_downloads",
    "p": "print_page", "s": "toggle_strip",
    "bracketleft": "_back", "bracketright": "_forward", "i": "open_site_card",
    "comma": "open_settings", "q": "quit_app",
}
# Ctrl or Super + Shift + key.
SHIFT = {
    "t": "reopen_closed", "s": "toggle_side", "d": "toggle_pin", "c": "copy_url",
    "v": "paste_and_go", "n": "_open_private", "h": "start_hide", "u": "open_hidden_list",
    "r": "toggle_reader", "p": "toggle_float",
}
# Old keys that stay. Each is (key, shift, action, super only). The window tries
# them when no key of the two tables (and no custom key) matches. Ctrl+Y is "redo"
# in a text field, so only Super+Y opens the history panel.
ALIASES = (
    ("b", True, "bookmark", False),
    ("j", True, "_toggle_downloads", False),
    ("y", False, "_toggle_history", True),
)


def alias_action(name, shift, state):
    """Return the action of the old key NAME (with SHIFT, modifier bits STATE), or None."""
    for key, with_shift, action, super_only in ALIASES:
        if key == name and with_shift == bool(shift) and (super_held(state) or not super_only):
            return action
    return None


# Keys that the window handles with its own rules (not in the two tables).
SPECIAL = (
    ("Ctrl or Super+Alt+R", "Reload from the origin"),
    ("Ctrl or Super+Alt+N", "Split the current page"),
    ("Ctrl or Super+Alt+L", "Passwords"),
    ("Ctrl or Super+Alt+Left, Right", "Move focus to the left or right pane"),
    ("Ctrl or Super+Alt+Page Up, Page Down", "Previous, next space"),
    ("Alt+1 to Alt+9", "Go to space 1 to 9 (to tab 1 to 9 with the swap setting)"),
    ("Alt+Left, Alt+Right", "Back, forward"),
    ("Ctrl or Super+Tab, +Shift+Tab", "Tab you used before, older tab"),
    ("Ctrl or Super+Shift+], Shift+[", "Next, previous tab"),
    ("Ctrl or Super+1 to 8", "Go to tab 1 to 8"),
    ("Ctrl or Super+9", "Go to last tab"),
    ("Ctrl or Super+plus, minus, 0", "Zoom in, zoom out, reset zoom"),
    ("F5", "Reload"),
    ("F11", "Fullscreen"),
    ("F12", "Web inspector"),
    ("Ctrl or Super+Shift+B, Shift+J", "Bookmark page, downloads panel (old keys)"),
    ("Super+Y", "History panel (old key)"),
    ("Peek key+click on a link", "Peek: show the link in a card (choose the key in Settings)"),
    ("Alt+click on a link", "Split View, if you turn it on in Settings"),
    ("Esc", "Stop loading, or close peek card, address field, switcher, panel, find bar, or picker"),
)
LABELS = {
    "open_tab": "New tab", "_close_active": "Close tab",
    "focus_omnibox": "Show the address field", "open_switcher": "Tab switcher",
    "_reload": "Reload", "open_find": "Find in page", "duplicate": "Duplicate tab",
    "_toggle_bookmarks": "Bookmarks panel", "_toggle_history": "History panel",
    "toggle_strip": "Hide or show tab strip", "_back": "Back", "_forward": "Forward",
    "open_site_card": "Site card", "open_settings": "Settings", "quit_app": "Quit",
    "reopen_closed": "Reopen closed tab", "toggle_side": "Move tab strip left or top",
    "toggle_pin": "Pin or unpin tab", "copy_url": "Copy URL",
    "paste_and_go": "Paste and go", "bookmark": "Bookmark page",
    "_toggle_downloads": "Downloads panel", "_open_private": "Private tab",
    "start_hide": "Hide element", "open_hidden_list": "Hidden elements on this site",
    "toggle_reader": "Reading mode", "print_page": "Print", "toggle_float": "Float the video of this page",
}
KEY_NAMES = {"bracketleft": "[", "bracketright": "]", "comma": ","}


def key_label(prefix, key):
    return prefix + KEY_NAMES.get(key, key.upper() if len(key) == 1 else key)


def rows():
    """Return a list of (keys, action) text pairs for all shortcuts."""
    out = []
    for prefix, table in (("Ctrl or Super+", PLAIN), ("Ctrl or Super+Shift+", SHIFT)):
        for key, action in table.items():
            label = prefix
            if table is PLAIN and key in SUPER_ONLY_PLAIN:
                label = "Super+"
            out.append((key_label(label, key), LABELS[action]))
    out.extend(SPECIAL)
    return out
