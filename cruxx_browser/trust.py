"""Certificate exceptions of this run. PURE: no Gtk, no WebKit.

Upstream: Dialogs.swift:262-320 (trust, excuse), Dialogs.swift:480 (isLoopback).
Upstream is MIT, Copyright (c) 2026 Office Commun.
The set is in memory only. It is never written to disk.
"""

import hashlib
import ipaddress

# Certificates that the user accepted in this run: "host|sha256 of the certificate".
EXCUSED = set()


def is_loopback(host):
    """True for localhost and for loopback addresses written as numbers.

    Nothing on the network can stand in for this computer. "127.0.0.1.example.com"
    is a website like any other. Upstream: Dialogs.swift:480.
    """
    host = (host or "").lower().strip("[]")
    if host == "localhost" or host == "::1":
        return True
    parts = host.split(".")
    if len(parts) != 4 or not all(p.isdigit() and len(p) <= 3 and int(p) <= 255 for p in parts):
        return False
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def excuse(host, pem):
    """Return the key for HOST and its certificate (PEM text). Upstream: Dialogs.swift:429."""
    digest = hashlib.sha256((pem or "").encode("utf-8", "replace")).hexdigest()
    return "%s|%s" % ((host or "").lower(), digest)
