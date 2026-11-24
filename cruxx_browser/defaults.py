"""Default browser and default mail handler on Linux. No Gtk.

The commands are xdg-settings and xdg-mime. They name our desktop file. The
window runs them without a shell. This module only builds the argument lists
and reads the answers.
"""

import os

DESKTOP = "cruxx-browser.desktop"
MAIL_TYPE = "x-scheme-handler/mailto"


def browser_get():
    return ["xdg-settings", "get", "default-web-browser"]


def browser_set():
    return ["xdg-settings", "set", "default-web-browser", DESKTOP]


def mail_get():
    return ["xdg-mime", "query", "default", MAIL_TYPE]


def mail_set():
    return ["xdg-mime", "default", DESKTOP, MAIL_TYPE]


def is_ours(output):
    """Return True if the answer OUTPUT of a get command names our desktop file."""
    return isinstance(output, str) and output.strip() == DESKTOP


def data_dirs(environ=None):
    """Return the folders that can hold applications/*.desktop files."""
    env = os.environ if environ is None else environ
    home = env.get("XDG_DATA_HOME") or os.path.join(env.get("HOME", ""), ".local", "share")
    system = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [d for d in [home] + system.split(":") if d]


def desktop_installed(environ=None):
    """Return True if our desktop file is in an applications folder."""
    return any(os.path.isfile(os.path.join(d, "applications", DESKTOP))
               for d in data_dirs(environ))
