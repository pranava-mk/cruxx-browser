"""Custom keys for the menu commands. PURE: this module does not import Gtk.

A combo is a text like "ctrl+shift+t". The modifier "ctrl" means Ctrl or Super.
The modifier "super" means Super only. The key is a Gdk key name in lower case.
The store keeps only the keys that differ from the default, as
{action: combo}. A combo of "" means that the user cleared the key.
Upstream: Shortcuts.swift and ShortcutsPage.swift of Search by Office Commun (MIT).
"""

import re

from . import shortcuts

ACTIONS = tuple(shortcuts.LABELS)
PUNCTUATION = ("comma", "bracketleft", "bracketright", "period", "slash", "semicolon", "apostrophe", "backslash", "grave")
# Keys that the window handles in its own code. A command can not take them.
RESERVED_PLAIN = frozenset(tuple("0123456789") + (
    "tab", "iso_left_tab", "plus", "equal", "minus", "kp_add", "kp_subtract", "z",
    "kp_0"))
RESERVED_SHIFT = frozenset(("bracketleft", "bracketright", "braceleft", "braceright",
                            "tab", "iso_left_tab"))
_COMBO = re.compile(r"^(ctrl|super)(\+shift)?\+([a-z]|%s)$" % "|".join(PUNCTUATION))


def default_combo(action):
    """Return the default combo of ACTION, or None if it has none."""
    for key, name in shortcuts.PLAIN.items():
        if name == action:
            return ("super+" if key in shortcuts.SUPER_ONLY_PLAIN else "ctrl+") + key
    for key, name in shortcuts.SHIFT.items():
        if name == action:
            return "ctrl+shift+" + key
    return None


def split(combo):
    """Return (modifier, shift, key) for COMBO, or None if COMBO is not valid."""
    if not isinstance(combo, str) or not _COMBO.match(combo):
        return None
    parts = combo.split("+")
    shift = "shift" in parts[1:-1]
    key = parts[-1]
    if shift and key in PUNCTUATION:
        return None
    if key in (RESERVED_SHIFT if shift else RESERVED_PLAIN):
        return None
    return parts[0], shift, key


def make(mod, shift, key):
    """Return the combo text for the parts, or None if it is not valid."""
    combo = mod + ("+shift+" if shift else "+") + key
    return combo if split(combo) else None


def effective(custom):
    """Return {action: combo} with the defaults and the custom keys. "" is a cleared key."""
    table = {}
    for action in ACTIONS:
        table[action] = custom[action] if action in custom else default_combo(action)
    return table


def clash(first, second):
    """Return True if the two combos would fire on the same key press."""
    one, two = split(first), split(second)
    if one is None or two is None:
        return False
    if one[1:] != two[1:]:
        return False
    return one[0] == "ctrl" or two[0] == "ctrl" or one[0] == two[0]


def owner(custom, combo, skip=None):
    """Return the action that already has COMBO (or one that clashes), or None."""
    for action, other in effective(custom).items():
        if action != skip and other and clash(combo, other):
            return action
    return None


def clean_custom(value):
    """Return the valid part of VALUE. Drop unknown actions, bad combos and clashes."""
    out = {}
    if not isinstance(value, dict):
        return out
    for action in ACTIONS:
        combo = value.get(action)
        if not isinstance(combo, str) or combo == default_combo(action):
            continue
        if combo == "":
            out[action] = ""
            continue
        if split(combo) is None:
            continue
        out[action] = combo
    # A clash can only come from a hand-edited file. Check it on the whole
    # effective map (defaults included). Then the result does not depend on the
    # order of the actions: a default key is free if its action is cleared or moved.
    # The first action keeps its key.
    # Drop one custom key at a time and look again. A dropped action goes back to
    # its default key, and that key can clash too. Each pass drops at most one key.
    final = dict(out)
    while True:
        eff = effective(final)
        drop = None
        for action in ACTIONS:
            combo = final.get(action)
            if not combo:
                continue
            for name, other in eff.items():
                if name == action or not other or not clash(combo, other):
                    continue
                # Two custom keys: the earlier action keeps its key.
                if name not in final or ACTIONS.index(name) < ACTIONS.index(action):
                    drop = action
                    break
            if drop:
                break
        if drop is None:
            return final
        del final[drop]


def bind(custom, action, combo):
    """Return (new custom dict, problem text). The problem is None on success."""
    if action not in ACTIONS:
        return custom, "Unknown command."
    if combo != "" and split(combo) is None:
        return custom, "This key is not allowed. Use Ctrl or Super with a letter."
    other = owner(custom, combo, action) if combo else None
    if other:
        return custom, "This key is already used for: %s." % shortcuts.LABELS[other]
    new = dict(custom)
    if combo == default_combo(action):
        new.pop(action, None)
    else:
        new[action] = combo
    return new, None


def reset(custom, action=None):
    """Return CUSTOM with ACTION back at its default. Without ACTION, reset all."""
    if action is None:
        return {}
    new = dict(custom)
    new.pop(action, None)
    # A default key that another command took in the mean time stays cleared.
    default = default_combo(action)
    if default and owner(new, default, action):
        new[action] = ""
    return new


def match(custom, name, shift, cmd, super_held):
    """Return the action for a key press, or None.

    NAME is the key name in lower case. CMD is true for Ctrl or Super.
    """
    if not cmd:
        return None
    found = None
    for action, combo in effective(custom).items():
        parts = split(combo) if combo else None
        if parts is None or parts[2] != name or parts[1] != bool(shift):
            continue
        if parts[0] == "super" and not super_held:
            continue
        # A "super" entry is more exact than a "ctrl" entry. Prefer it.
        if found is None or parts[0] == "super":
            found = action
    return found


def label(combo):
    """Return a combo as text for the user. "" gives "None"."""
    if not combo:
        return "None"
    mod, shift, key = split(combo)
    words = ["Ctrl or Super" if mod == "ctrl" else "Super"]
    if shift:
        words.append("Shift")
    words.append(shortcuts.KEY_NAMES.get(key, key.upper() if len(key) == 1 else key))
    return "+".join(words)


def from_event(name, shift, cmd, super_held):
    """Return the combo for a key press in the editor, or None if it is not valid."""
    if not cmd:
        return None
    return make("super" if super_held else "ctrl", shift, name)
