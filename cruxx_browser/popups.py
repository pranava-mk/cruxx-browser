"""Sites that may open pop-ups. Pure logic.

Upstream: BlockedPopups.swift. A pop-up needs a click on the page. A site on
this list may open one without a click. The other limits stay: one pop-up for
each short time, and only safe address schemes.
"""

MAX_HOSTS = 100
HOST_MAX = 253


def clean_host(value):
    """Return VALUE as a lower case host name, or None if it is not one."""
    if not isinstance(value, str):
        return None
    host = value.strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host or len(host) > HOST_MAX or host.startswith(".") or host.endswith("."):
        return None
    if not all(c.isalnum() or c in "-." for c in host) or ".." in host:
        return None
    return host


def clean_hosts(value):
    """Return VALUE as a clean list of hosts, or None if bad."""
    if not isinstance(value, list) or len(value) > MAX_HOSTS:
        return None
    out = []
    for item in value:
        host = clean_host(item)
        if host is None:
            return None
        if host not in out:
            out.append(host)
    return out


def allowed(host, hosts):
    """Return True if HOST is on the list HOSTS."""
    key = clean_host(host or "")
    return key is not None and key in hosts
