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


# Names that only mean something on a home or office network. No certificate authority
# names them, so https there is a failure, not a page. Upstream: Address.swift:82 (lanName),
# commit 16fd7dc. ".test" and ".localhost" are reserved names that we keep as before.
LAN_SUFFIXES = (".localhost", ".test", ".local", ".lan", ".home", ".home.arpa",
                ".localdomain", ".internal")


def lan_name(host):
    """True if HOST is a name of a home or office network (.local, .lan, ...)."""
    host = (host or "").lower().strip(".")
    return host in ("home.arpa",) or host.endswith(LAN_SUFFIXES)


def local_host(host):
    """Return True if HOST is a local name that has no HTTPS: leave it as typed."""
    host = (host or "").lower().strip(".")
    if not host:
        return True
    if host == "localhost" or lan_name(host):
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


# Errors that mean "this server does not serve https". Only these start the
# http fallback. A cancel, a policy change or a download must never do it.
# WebKit reports a refused connection with a GIO error, not a WebKit one.
NETWORK_DOMAIN = "WebKitNetworkError"
FALLBACK_CODES = (300, 399)  # TRANSPORT, FAILED
IO_DOMAIN = "g-io-error-quark"
# TIMED_OUT, HOST_NOT_FOUND, PROXY_FAILED, HOST_UNREACHABLE, NETWORK_UNREACHABLE,
# CONNECTION_REFUSED, CONNECTION_CLOSED
IO_CODES = (24, 28, 40, 37, 38, 39, 44)
SOCKET_DOMAINS = ("g-resolver-error-quark", "g-tls-error-quark")


def fallback_ok(domain, code):
    """Return True if a failed https try may fall back to http."""
    if domain == NETWORK_DOMAIN:
        return code in FALLBACK_CODES
    if domain == IO_DOMAIN:
        return code in IO_CODES
    return domain in SOCKET_DOMAINS
