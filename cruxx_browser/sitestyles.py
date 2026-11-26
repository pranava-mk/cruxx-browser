"""Your own CSS for a site. PURE: no Gtk.

Upstream: SiteStyles.swift. CSS you write is put on every page of that site as
a user style sheet. CSS only: no script. The styles are kept by host, as the
hidden elements are (no "www."), in styles.json.
"""

import json
import os

# One site may keep this many characters of CSS, and the file this many sites.
# New limits: upstream has none. They keep the file small and the page script short.
STYLE_MAX = 65536
HOSTS_MAX = 500
# The size of the editor. Upstream: SiteStyles.swift:177-178 (first, least).
EDITOR_FIRST = (420, 220)
EDITOR_LEAST = (340, 120)
EDITOR_MOST = (1600, 1200)

RES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")


def clean_css(text):
    """Return TEXT as a style, or None if it is not one.

    Nothing but white space is no style at all: return "". A style must be text,
    not too long, with no control characters except tab and line breaks.
    Upstream: SiteStyles.swift:67-69 (set).
    """
    if not isinstance(text, str) or len(text) > STYLE_MAX:
        return None
    if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in text):
        return None
    return "" if not text.strip() else text


def clean_styles(raw, clean_host):
    """Return the valid part of RAW, a map of host to CSS. CLEAN_HOST makes the key."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for host, css in raw.items():
        site = clean_host(host) if isinstance(host, str) else ""
        css = clean_css(css)
        if site and css and len(out) < HOSTS_MAX:
            out[site] = css
    return out


def css_on(styles, host, on):
    """Return the CSS a page of HOST is to wear: None while the setting is off."""
    if not on:
        return None
    css = styles.get(host)
    return css or None


def literal(text):
    """Return TEXT as a JavaScript string literal.

    JSON's, with the two line separators and "<" spelled out as well.
    Upstream: SiteStyles.swift:121-128 (literal).
    """
    return (json.dumps(text, ensure_ascii=False)
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
            .replace("<", "\\u003c"))


def _source():
    with open(os.path.join(RES_DIR, "site-style.js"), "r", encoding="utf-8") as handle:
        return handle.read().strip()


def script(css):
    """Return the script for a page about to load. Upstream: SiteStyles.swift:109."""
    return "(" + _source() + ")(" + literal(css) + ");"


def live(css):
    """Return the script for the page that is up now (CSS "" takes the sheet off)."""
    return script(css or "")


def clamp_editor(width, height):
    """Return the editor size, in range. Upstream: SiteStyles.swift:182-186 (kept)."""
    return (min(max(int(width), EDITOR_LEAST[0]), EDITOR_MOST[0]),
            min(max(int(height), EDITOR_LEAST[1]), EDITOR_MOST[1]))
