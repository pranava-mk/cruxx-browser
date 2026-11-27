"""In-page notices: load failure, process end and certificate warning.

PURE: this module does not import Gtk or WebKit. A page is opaque, uses the
theme colours and the system font.
Upstream: Browser.swift:10393-10453 (fail, message(for:)), Stage.swift:856 (Trouble),
DNSRetry.swift:24-25 (texts), Dialogs.swift:262-320 (trust text).
Upstream is MIT, Copyright (c) 2026 Office Commun.
"""

import html

# Address of the button links. Tab._on_policy answers them. They never leave the browser.
RETRY = "cruxx-retry:"
TRUST = "cruxx-trust:"
BACK = "cruxx-back:"
COMMANDS = ("cruxx-retry", "cruxx-trust", "cruxx-back")

# Upstream: DNSRetry.swift:24-25.
DNS_TRYING = "Couldn't find this site. Trying again…"
DNS_GAVE_UP = "Couldn't find this site.\nCheck the address or your connection."

RESOLVER_DOMAIN = "g-resolver-error-quark"
IO_DOMAIN = "g-io-error-quark"
TLS_DOMAIN = "g-tls-error-quark"
NETWORK_DOMAIN = "WebKitNetworkError"
POLICY_DOMAIN = "WebKitPolicyError"
PLUGIN_DOMAIN = "WebKitPluginError"

# Gio.ResolverError: NOT_FOUND 0, TEMPORARY_FAILURE 1.
DNS_CODES = (0, 1)

TLS_REASONS = (
    ("UNKNOWN_CA", "The certificate authority is not trusted."),
    ("BAD_IDENTITY", "The certificate is for a different site."),
    ("NOT_ACTIVATED", "The certificate is not valid yet."),
    ("EXPIRED", "The certificate has expired."),
    ("REVOKED", "The certificate was revoked."),
    ("INSECURE", "The certificate uses weak cryptography."),
    ("GENERIC_ERROR", "The certificate has an unspecified error."),
)

# Upstream: Dialogs.swift:306-307.
TRUST_BODY = ("Its certificate isn't trusted by this computer. Someone could be reading "
              "what you send. Continue only if you know why it looks like this.")


def is_cancel(domain, code):
    """True for a load that ends without a failure.

    A cancel (stop, redirect, second Enter), a load that turned into a download,
    and a load that a plug-in or the media player took over.
    Upstream: Browser.swift:10398-10411.
    """
    if domain == NETWORK_DOMAIN and code == 302:
        return True
    # WebKitPolicyError: CANNOT_SHOW_MIME_TYPE 100, FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE 102.
    if domain == POLICY_DOMAIN and code in (100, 102):
        return True
    return domain == PLUGIN_DOMAIN


def is_lookup_failure(domain, code):
    """True if the site name could not be found. Upstream: DNSRetry.swift:29."""
    return domain == RESOLVER_DOMAIN and code in DNS_CODES


def failure_message(domain, code):
    """Return the text for a failed load. Upstream: Browser.swift:10440-10453."""
    if is_lookup_failure(domain, code):
        return DNS_GAVE_UP
    if domain == IO_DOMAIN:
        # Gio.IOErrorEnum: TIMED_OUT 24, HOST_UNREACHABLE 37, NETWORK_UNREACHABLE 38,
        # CONNECTION_REFUSED 39, CONNECTION_CLOSED 44, NOT_CONNECTED 42.
        if code == 24:
            return "The site took too long to answer."
        if code == 39:
            return "The site refused the connection."
        if code in (37, 38, 42, 44):
            return "No connection."
    if domain == TLS_DOMAIN:
        return "The connection isn't secure."
    if domain == NETWORK_DOMAIN and code == 303:
        return "This file was not found."
    return "The page didn't load."


def tls_reasons(has):
    """Return the texts of the certificate faults. HAS(name) tells if a fault is set."""
    return [text for name, text in TLS_REASONS if has(name)]


def _page(colors, title, lines, buttons, extra=""):
    """Return the HTML of a centred notice. BUTTONS is a list of (label, address, primary)."""
    first = html.escape(lines[0]) if lines else ""
    second = "".join("<p class=hint>%s</p>" % html.escape(line) for line in lines[1:])
    links = "".join(
        "<a class=%s href=\"%s\">%s</a>" % ("main" if primary else "plain", address,
                                            html.escape(label))
        for label, address, primary in buttons)
    return (
        "<!doctype html><meta charset=utf-8>"
        "<meta http-equiv=\"Content-Security-Policy\" "
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        "<title>%(title)s</title><style>"
        "html,body{height:100%%;margin:0}"
        "body{display:flex;align-items:center;justify-content:center;text-align:center;"
        "font:14px system-ui,\"Adwaita Sans\",sans-serif;background:%(bg)s;color:%(fg)s}"
        ".box{max-width:34em;padding:0 1.5em}"
        "p{margin:0 0 6px}.hint{font-size:12px;color:%(muted)s;overflow-wrap:anywhere}"
        "ul{text-align:left;font-size:12px;color:%(muted)s;margin:10px auto}"
        "h1{font-size:16px;font-weight:600;margin:0 0 10px;color:%(head)s}"
        ".row{margin-top:14px;display:flex;gap:10px;justify-content:center}"
        "a{font-size:12px;text-decoration:none;padding:5px 12px;border-radius:8px;"
        "color:%(muted)s;border:1px solid %(muted)s}"
        "a.main{color:%(bg)s;background:%(accent)s;border-color:%(accent)s}"
        "</style><div class=box>%(extra)s<p>%(first)s</p>%(second)s"
        "<div class=row>%(links)s</div></div>"
    ) % {"title": html.escape(title), "bg": colors["background"], "fg": colors["foreground"],
         "muted": colors["muted"], "accent": colors["accent"],
         "head": colors.get("red", colors["foreground"]), "extra": extra,
         "first": first, "second": second, "links": links}


def failure_page(colors, text, uri, retry_text="Try again"):
    """Return the notice for a load that failed. TEXT may have a hint after a newline."""
    lines = text.split("\n", 1) + [uri]
    return _page(colors, "Page not loaded", lines, [(retry_text, RETRY, False)])


def crash_page(colors, text, uri, button=True):
    """Return the notice for a page whose process ended. Without BUTTON it loads again alone."""
    lines = text.split("\n", 1) + [uri]
    return _page(colors, "Page stopped", lines, [("Reload", RETRY, True)] if button else [])


def tls_page(colors, uri, host, reasons, can_go_back):
    """Return the warning for a certificate that the system does not trust.

    The text is from Dialogs.swift:303-307. "Continue to site" trusts this one
    certificate for this one host until the browser quits.
    """
    items = "".join("<li>%s</li>" % html.escape(r) for r in reasons)
    buttons = []
    if can_go_back:
        buttons.append(("Go back", BACK, True))
    buttons.append(("Continue to site", TRUST, False))
    head = "<h1>%s can't prove who it is</h1>" % html.escape(host or uri or "This site")
    page = _page(colors, "Connection not private", [TRUST_BODY, uri or ""], buttons, head)
    return page.replace("<div class=row>", "<ul>%s</ul><div class=row>" % items, 1)
