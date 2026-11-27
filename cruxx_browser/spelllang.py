"""Spell checker languages from the locale. PURE: this module does not import Gtk.

WebKit uses the Enchant library for the dictionaries. Enchant finds the
hunspell files (name.dic and name.aff) in the data folders below.
"""

import os
import re

FALLBACK = "en_US"
_CODE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")
_SUBDIRS = ("hunspell", "myspell", "myspell/dicts")


def languages(names):
    """Return the spell checker languages for the locale NAMES.

    NAMES is the list of GLib.get_language_names(), for example
    ["de_AT.UTF-8", "de_AT", "de.UTF-8", "de", "C"]. A name with a region comes
    first ("de_AT"), then the plain language ("de"). Without a usable name,
    return [FALLBACK].
    """
    out = []
    for name in names or ():
        if not isinstance(name, str):
            continue
        code = re.split(r"[.@]", name, maxsplit=1)[0]
        if _CODE.match(code) and code not in out:
            out.append(code)
    out.sort(key=lambda code: "_" not in code)
    return out or [FALLBACK]


def locale_names(env=None):
    """Return locale names from the environment, like GLib.get_language_names().

    Order: LANGUAGE (a list with colons), LC_ALL, LC_MESSAGES, LANG.
    """
    env = os.environ if env is None else env
    names = []
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        names += [n for n in (env.get(key) or "").split(":") if n]
    return names


def data_dirs(env=None):
    """Return the folders in which Enchant looks for hunspell dictionaries."""
    env = os.environ if env is None else env
    base = [env.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    base += (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [os.path.join(b, sub) for b in base if b for sub in _SUBDIRS]


def has_dictionary(langs, env=None, exists=os.path.isfile):
    """Return True if a hunspell dictionary exists for one of LANGS."""
    for folder in data_dirs(env):
        for lang in langs:
            if exists(os.path.join(folder, lang + ".dic")):
                return True
    return False


def row_text(names, env=None, exists=os.path.isfile):
    """Return the text under the setting "Check spelling as you type"."""
    text = "Underline words that the spell checker does not know"
    if not has_dictionary(languages(names), env, exists):
        text += ". No dictionary found. Install a hunspell dictionary"
    return text
