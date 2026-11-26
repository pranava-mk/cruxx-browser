"""Websites in the side panel. PURE: no Gtk.

Upstream: SidePanel.swift (PanelSites, Preferences.sidePanelWidths,
sidePanelStart). A website, such as Claude or ChatGPT, kept beside the page
without an extension.
"""

import urllib.parse

# Upstream: SidePanel.swift:66.
OFFERED = (
    ("Claude", "https://claude.ai/new"),
    ("ChatGPT", "https://chatgpt.com/"),
    ("Gemini", "https://gemini.google.com/app"),
    ("Perplexity", "https://www.perplexity.ai/"),
)
# Upstream: SidePanel.swift:76-77.
WIDTH_LEAST, WIDTH_MOST, WIDTH_START = 300, 640, 380
URL_MAX = 2048


def allowed(url):
    """Upstream: PanelSites.allowed. Only http and https (and a host)."""
    if not isinstance(url, str) or len(url) > URL_MAX or any(ord(c) < 33 for c in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def clean_site(value):
    """Return VALUE if it is an allowed address, else "" (the first site is used)."""
    return value if allowed(value) else ""


def clean_width(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return WIDTH_START
    return min(WIDTH_MOST, max(WIDTH_LEAST, value))


def last_or_first(last):
    """Upstream: Browser.toggleSitePanel, SidePanel.swift:152. The site last
    used, or the first offered."""
    return clean_site(last) or OFFERED[0][1]
