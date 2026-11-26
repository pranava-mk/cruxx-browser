"""Suggestions from the search engine. Rules and the reply parser: no Gtk here.

This is off unless the user turns it on: the words go to the engine as the
user types. The text of an address, a path, an e-mail or a key never goes.
A private tab never asks. The reply is JSON in the OpenSearch form:
["words", ["one", "two"]]. Upstream: EngineSuggest.swift (a port; the numbers and the checks are the same).
"""

import json
import urllib.parse

from . import omnibox

# Upstream: EngineSuggest.swift:13-20 (pause 120 ms, patience 0.8 s, most 6, longest 80).
# The reply limit (64 KB) is new: upstream has none.
PAUSE_MS = 120
TIMEOUT_MS = 800
MAX_REPLY = 64 * 1024
MAX_ROWS = 6
MAX_TEXT = 200
LONGEST_ASKED = 80

# Where each engine answers. %s is where the quoted words go.
# Upstream: EngineSuggest.swift:22-33.
ENDPOINTS = {
    "duckduckgo": "https://duckduckgo.com/ac/?q=%s&type=list",
    "google": "https://suggestqueries.google.com/complete/search?client=firefox&q=%s",
    "bing": "https://www.bing.com/osjson.aspx?query=%s",
    "ecosia": "https://ac.ecosia.org/autocomplete?q=%s&type=list",
    "startpage": "https://www.startpage.com/osuggestions?q=%s",
    "kagi": "https://kagi.com/api/autosuggest?q=%s",
    "brave": "https://search.brave.com/api/suggest?q=%s",
    "qwant": "https://api.qwant.com/api/suggest/?q=%s&client=opensearch",
}


def url_for(engine, words):
    """Return the https address to ask for WORDS, or None if the engine has none."""
    template = ENDPOINTS.get(engine)
    if template is None:
        return None
    return template.replace("%s", urllib.parse.quote(words, safe=""))


def secret_like(token):
    """Return True for a token that looks like a password, a key or a number."""
    letters = any(c.isalpha() for c in token)
    digits = any(c.isdigit() for c in token)
    if len(token) >= 12 and letters and digits:
        return True
    if len(token) >= 9 and digits and all(c.isdigit() or c == "-" for c in token):
        return True
    return len(token) >= 24 and all(
        c.isascii() and (c.isalnum() or c in "+/=_-") for c in token)


# Upstream: EngineSuggest.swift:81-110 (sendable) and 112-121 (secretLike).
def sendable(text):
    """Return True if TEXT may leave the computer: plain words only."""
    text = (text or "").strip()
    if not text or len(text) > LONGEST_ASKED or any(c in text for c in "\r\n\0"):
        return False
    if omnibox.address_url(text) is not None:
        return False
    tokens = text.split()
    first = tokens[0]
    colon = first.find(":")
    if (first[0].isalpha() and 0 < colon < len(first) - 1
            and all(c.isalnum() or c in "+.-" for c in first[:colon])):
        return False
    if first[0] in "/~" or first.startswith(("./", "../")) or "\\" in text:
        return False
    for token in tokens:
        if len(tokens) == 1 and ("." in token or "/" in token):
            return False
        if "@" in token and "." in token:
            return False
        if secret_like(token):
            return False
    return True


def should_ask(settings, text, private):
    """Return the address to ask for TEXT, or None if nothing may be asked."""
    if not settings.get("search_suggest") or private:
        return None
    # A proxy that the user chose does not carry this request: do not leak it.
    if settings.get("privacy_proxy", "system") != "system":
        return None
    if not sendable(text):
        return None
    return url_for(settings.get("engine"), text.strip())


# Upstream: EngineSuggest.swift:123-141 (parse). The size limit and the strict
# JSON (no NaN) are new.
def parse(body, asked):
    """Return up to MAX_ROWS suggestions from the reply BODY (bytes). Bad input gives [].

    A reply over MAX_REPLY bytes, text that is not JSON, and wrong types give [].
    The reply is ["asked", ["one", "two"]]. A suggestion is trimmed, has at most
    MAX_TEXT characters and one line, and is not ASKED nor a repeat.
    """
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_REPLY:
        return []
    try:
        data = json.loads(bytes(body).decode("utf-8"), parse_constant=_refuse)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return []
    if not (isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list)):
        return []
    seen = {(asked or "").strip().lower()}
    out = []
    for item in data[1]:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if (not text or len(text) > MAX_TEXT or "\n" in text or "\r" in text
                or text.lower() in seen):
            continue
        seen.add(text.lower())
        out.append(text)
        if len(out) == MAX_ROWS:
            break
    return out


def _refuse(name):
    raise ValueError("bad JSON constant: %s" % name)
