"""Pure security helpers: URL schemes, download names, WebKit settings."""

import os
import re
import unicodedata
import urllib.parse

# Base WebKit settings. Applied to every WebView.
# "enable-developer-extras" is set from the --dev flag.
# "hardware-acceleration-policy" stays at the WebKit default.
WEBKIT_SETTINGS = {
    "enable-developer-extras": False,
    "allow-file-access-from-file-urls": False,
    "allow-universal-access-from-file-urls": False,
    "javascript-can-open-windows-automatically": False,
    "javascript-can-access-clipboard": False,
    "enable-write-console-messages-to-stdout": False,
    "enable-dns-prefetching": False,
    "enable-hyperlink-auditing": False,
    "enable-mediasource": True,
    "enable-smooth-scrolling": True,
}
# WebRTC: WebKitGTK 2.54.1 of this system has no WebRTC. Tested with "enable-webrtc"
# True: RTCPeerConnection stays undefined (the build leaves WebRTC out). So the
# setting is not set. Video calls in a page need a WebKit build with WebRTC.

# WebKit 2.54 ignores these and prints a warning when they are set.
DEPRECATED_NOOP = ("enable-hyperlink-auditing",)

MAX_NAME_BYTES = 200


def set_media_click(settings, on):
    """Make videos wait for a click (ON true) or start by themselves."""
    try:
        settings.set_property("media-playback-requires-user-gesture", bool(on))
    except TypeError:
        pass


def set_smooth(settings, on):
    """Turn smooth scrolling on or off."""
    try:
        settings.set_property("enable-smooth-scrolling", bool(on))
    except TypeError:
        pass


def set_tracking_prevention(ctx, on):
    """Turn WebKit tracking prevention (ITP) and the third-party cookie block on or off.

    OFF is only for a context that keeps data, and only when the user asks.
    Upstream: Store.swift:84 (ITP) and :122 (cookie policy: always, or only
    from the main document domain). The in-memory context of a private tab
    never gets OFF: call this only for the contexts of all_contexts().
    """
    manager = ctx.get_website_data_manager()
    manager.set_itp_enabled(bool(on))
    from gi.repository import WebKit2
    manager.get_cookie_manager().set_accept_policy(
        WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY if on else WebKit2.CookieAcceptPolicy.ALWAYS)


def settings_for(dev):
    """Return the settings table for the DEV flag."""
    table = dict(WEBKIT_SETTINGS)
    table["enable-developer-extras"] = bool(dev)
    return table


def apply_settings(settings, dev, log):
    """Apply the table to a WebKit2.Settings object.

    Skip unknown and deprecated names. Log unknown names at debug level.
    """
    for name, value in settings_for(dev).items():
        if name in DEPRECATED_NOOP:
            continue
        if settings.find_property(name) is None:
            log.debug("unknown WebKit setting skipped: %s", name)
            continue
        settings.set_property(name, value)


def scheme_decision(uri, is_main_frame):
    """Return "allow", "block" or "external" for a navigation to URI."""
    if not uri:
        return "block"
    try:
        scheme = urllib.parse.urlsplit(uri.strip()).scheme.lower()
    except ValueError:
        return "block"
    if scheme in ("http", "https", "blob"):
        return "allow"
    if scheme == "about":
        # about:srcdoc is only possible in a subframe (<iframe srcdoc>).
        return "allow" if uri.strip().lower() in ("about:blank", "about:srcdoc") else "block"
    if scheme == "data":
        return "block" if is_main_frame else "allow"
    if scheme in ("file", ""):
        return "block"
    if scheme == "javascript":
        return "block"
    return "external"


def is_file_url(uri):
    """True for a file: address of this computer: no host, or "localhost".

    The address field and the command line may open it. A page link may not.
    See Tab.load and Tab._file_allowed.
    """
    try:
        parts = urllib.parse.urlsplit((uri or "").strip())
    except ValueError:
        return False
    return parts.scheme.lower() == "file" and parts.netloc.lower() in ("", "localhost")


def _truncate(text, limit):
    return text.encode("utf-8")[:limit].decode("utf-8", "ignore")


def safe_download_name(name):
    """Return a safe file name for a download. Never return a path."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = text.replace("\\", "/").split("/")[-1]
    text = re.sub(r"\s+", " ", text)
    # Remove control characters (Cc) and format characters (Cf). Cf includes
    # bidi overrides and zero-width characters.
    text = "".join(ch for ch in text
                   if unicodedata.category(ch) not in ("Cc", "Cf")).strip()
    text = text.lstrip(".- ").rstrip(". ")
    if not text:
        return "download"
    if len(text.encode("utf-8")) > MAX_NAME_BYTES:
        stem, ext = os.path.splitext(text)
        if len(ext.encode("utf-8")) > 20:
            stem, ext = text, ""
        stem = _truncate(stem, MAX_NAME_BYTES - len(ext.encode("utf-8")))
        text = (stem.rstrip() + ext) or "download"
    return text


def unique_name(directory, name, exists=os.path.exists):
    """Return NAME, or NAME with a suffix like " (1)", that is free."""
    if not exists(os.path.join(directory, name)):
        return name
    stem, ext = os.path.splitext(name)
    counter = 1
    while True:
        candidate = "%s (%d)%s" % (stem, counter, ext)
        if not exists(os.path.join(directory, candidate)):
            return candidate
        counter += 1


def reserve_name(directory, name, max_tries=1000):
    """Create an empty file for NAME in DIRECTORY. Return (name, path).

    Try NAME, then "stem (1).ext" and so on. O_EXCL makes the reservation
    safe against races. It also fails on a dangling symlink. O_NOFOLLOW
    stops a symlink at the last path part. Raise OSError if no name is free.
    """
    stem, ext = os.path.splitext(name)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
    for counter in range(max_tries):
        candidate = name if counter == 0 else "%s (%d)%s" % (stem, counter, ext)
        path = os.path.join(directory, candidate)
        try:
            fd = os.open(path, flags, 0o600)
        except FileExistsError:
            continue
        os.close(fd)
        return candidate, path
    raise OSError("no free file name for %r" % name)


def loadable(url):
    """Return True if URL may be loaded in a tab or kept in saved data."""
    return isinstance(url, str) and scheme_decision(url, True) == "allow"


_DEFAULT_PORTS = {"http": 80, "https": 443}
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def permission_origin(uri):
    """Return "scheme://host:port" for URI, or "" if URI has no origin.

    Default ports are made explicit. The host is lower case.
    """
    try:
        parts = urllib.parse.urlsplit((uri or "").strip())
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return ""
    if scheme not in _DEFAULT_PORTS or not host:
        return ""
    if port is None:
        port = _DEFAULT_PORTS[scheme]
    if ":" in host:
        host = "[%s]" % host
    return "%s://%s:%d" % (scheme, host, port)


def remember_allowed(origin):
    """Return True if a permission for ORIGIN may be saved.

    Allow https origins. Allow http only for the local machine.
    """
    if origin.startswith("https://"):
        return True
    if not origin.startswith("http://"):
        return False
    try:
        host = urllib.parse.urlsplit(origin).hostname or ""
    except ValueError:
        return False
    return host in _LOCAL_HOSTS


def display_uri(uri, limit=200):
    """Return URI for a dialog: no control or format characters, cut to LIMIT."""
    text = "".join(ch for ch in str(uri or "")
                   if unicodedata.category(ch) not in ("Cc", "Cf"))
    if len(text) > limit:
        text = text[:limit] + "..."
    return text


def uri_scheme(uri):
    """Return the lower case scheme of URI, or an empty string."""
    try:
        return urllib.parse.urlsplit((uri or "").strip()).scheme.lower()
    except ValueError:
        return ""
