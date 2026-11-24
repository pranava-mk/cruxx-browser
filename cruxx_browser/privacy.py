"""Privacy helpers. PURE: this module does not import Gtk or WebKit.

It holds the logic for "Try HTTPS first", the proxy fields, and the Global
Privacy Control script. The sources are Privacy.swift and Proxy.swift of
Search by Office Commun (MIT).
"""

import ipaddress
import urllib.parse

# Send the GPC signal as a script value too. A site reads it in the page.
GPC_SCRIPT = (
    "try{Object.defineProperty(Navigator.prototype,'globalPrivacyControl',"
    "{get:function(){return true},configurable:true,enumerable:true});}catch(e){}"
)
GPC_HEADER = ("Sec-GPC", "1")

PROXY_MODES = ("system", "http", "socks")
# Hosts that the proxy never gets. A proxy that took them would hide a local server.
PROXY_DIRECT = ("localhost", "127.0.0.1", "::1")
PROXY_HOST_MAX = 253


def local_host(host):
    """Return True if HOST is a local name that has no HTTPS: leave it as typed."""
    host = (host or "").lower().strip(".")
    if not host:
        return True
    if host == "localhost" or host.endswith((".localhost", ".test", ".local")):
        return True
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        pass
    return "." not in host


def upgrade(url):
    """Return the https address for an http URL, or None if it stays as it is."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() != "http" or local_host(host):
        return None
    # An explicit port of an http address is not a port of https.
    if parts.port not in (None, 80):
        return None
    netloc = parts.netloc
    if netloc.endswith(":80"):
        netloc = netloc[:-3]
    return urllib.parse.urlunsplit(parts._replace(scheme="https", netloc=netloc))


def clean_proxy_host(value):
    """Return VALUE as a bare host name or IP address, or None if it is not one."""
    if not isinstance(value, str) or len(value) > PROXY_HOST_MAX:
        return None
    text = value.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if (not text or any(c.isspace() or ord(c) < 32 for c in text)
            or any(bad in text for bad in ("://", "/", "@", "?", "#", "%"))):
        return None
    if ":" in text:
        try:
            ipaddress.IPv6Address(text)
        except ValueError:
            return None
    return text


def clean_proxy_port(value):
    """Return VALUE as a port from 1 to 65535 (or 0 for none), or None if bad."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= 65535 else None


def proxy_uri(mode, host, port):
    """Return the proxy address for the settings, or None for no custom proxy."""
    if mode not in ("http", "socks"):
        return None
    clean = clean_proxy_host(host)
    if clean is None or not clean_proxy_port(port):
        return None
    if ":" in clean:
        clean = "[" + clean + "]"
    return "%s://%s:%d" % ("socks5" if mode == "socks" else "http", clean, port)


def proxy_problem(mode, host, port):
    """Return the text to show under the fields, or None if they are ready."""
    if mode == "system":
        return None
    if clean_proxy_host(host) is None:
        return "Enter a host name or IP address on its own. Leave out the scheme, the port and the path."
    if not clean_proxy_port(port):
        return "Enter a port from 1 to 65535."
    return None
