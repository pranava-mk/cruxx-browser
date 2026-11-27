"""Site shortcuts and site search for the address field. Pure logic.

Upstream: Keyword.swift and SiteSearch.swift. A shortcut is a word before the
search words: "yt cats" goes to the search of YouTube. A short list of well
known sites comes built in. Type the start of a site name, then Tab, and the
field holds the site word. What you type after it goes to that site.
"""

import urllib.parse

MAX_KEYWORDS = 100
WORD_MAX = 30
TEMPLATE_MAX = 500
_MARK = "SEARCHWORDSGOHERE"

# name, word, template. The word is what Tab puts in the field.
# Aliases name the same site: "yt" for YouTube.
BUILTIN = (
    ("Google", "google", "https://www.google.com/search?q=%s", ()),
    ("Reddit", "reddit", "https://www.reddit.com/search/?q=%s", ()),
    ("YouTube", "youtube", "https://www.youtube.com/results?search_query=%s", ("yt",)),
    ("X", "x", "https://x.com/search?q=%s", ("twitter",)),
    ("ChatGPT", "chatgpt", "https://chatgpt.com/?q=%s", ("gpt", "openai")),
    ("Claude", "claude", "https://claude.ai/new?q=%s", ()),
    ("Perplexity", "perplexity", "https://www.perplexity.ai/search?q=%s", ()),
    ("Wikipedia", "wikipedia", "https://en.wikipedia.org/w/index.php?search=%s", ("wiki",)),
    ("GitHub", "github", "https://github.com/search?q=%s", ("gh",)),
    ("Stack Overflow", "stackoverflow", "https://stackoverflow.com/search?q=%s", ("so",)),
    ("MDN", "mdn", "https://developer.mozilla.org/search?q=%s", ()),
    ("Amazon", "amazon", "https://www.amazon.com/s?k=%s", ()),
    ("Google Maps", "maps", "https://www.google.com/maps/search/%s", ()),
    ("IMDb", "imdb", "https://www.imdb.com/find/?q=%s", ()),
    ("Spotify", "spotify", "https://open.spotify.com/search/%s", ()),
)


def accepts(template):
    """Return True if TEMPLATE is a good address for a shortcut.

    It is an http or https address, with one %s. The %s is in the path, the
    query or the fragment. In the host it would let the words choose the site.
    """
    if not isinstance(template, str) or len(template) > TEMPLATE_MAX:
        return False
    text = template.strip()
    if (any(c.isspace() or ord(c) < 32 for c in text) or text.count("%s") != 1):
        return False
    try:
        parts = urllib.parse.urlsplit(text.replace("%s", _MARK))
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if _MARK in (parts.netloc or ""):
        return False
    return _MARK in (parts.path + parts.query + parts.fragment)


def address(typed):
    """Return TYPED as an address. A site without a scheme gets https://.

    Example: www.youtube.com/results?search_query=%s. The text must start
    with a letter or a digit and must not hold "://".
    Upstream: Keyword.swift address(_:), commit ebfd616.
    """
    text = (typed or "").strip()
    if not text or "://" in text or not text[0].isalnum():
        return text
    return "https://" + text


def host_of(template):
    """Return the host of TEMPLATE without "www.", for a row title."""
    try:
        host = urllib.parse.urlsplit(template.replace("%s", "x")).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def clean_keywords(value):
    """Return VALUE as a clean list of {keyword, template}, or None if bad."""
    if not isinstance(value, list) or len(value) > MAX_KEYWORDS:
        return None
    out = []
    seen = set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {"keyword", "template"}:
            return None
        word, template = entry["keyword"], entry["template"]
        if not isinstance(word, str) or not isinstance(template, str):
            return None
        word = word.strip()
        template = template.strip()
        if (not word or len(word) > WORD_MAX or any(c.isspace() or ord(c) < 32 for c in word)
                or word.lower() in seen or not accepts(template)):
            return None
        seen.add(word.lower())
        out.append({"keyword": word, "template": template})
    return out


def problem(word, template, among):
    """Return a line that says why WORD and TEMPLATE cannot be saved, or None."""
    word = (word or "").strip()
    if not word:
        return "Type a word first, like yt."
    if len(word) > WORD_MAX:
        return "Use a shorter word."
    if any(c.isspace() for c in word):
        return "Use one word, with no spaces."
    for entry in among:
        if entry["keyword"].lower() == word.lower():
            return "%s already goes to %s." % (entry["keyword"], host_of(entry["template"]))
    if not accepts(address(template)):
        return "Use an http or https address with %s once, where the words go."
    return None


def url_for(template, words):
    """Return TEMPLATE with WORDS in the place of %s."""
    return template.replace("%s", urllib.parse.quote(words, safe=""))


def match(typed, keywords):
    """Return (template, words) if TYPED starts with a shortcut word, else None.

    KEYWORDS is the clean list of the user. The word, one space and some
    words must follow. Built-in site words work too.
    """
    word, space, rest = (typed or "").lstrip().partition(" ")
    rest = rest.strip()
    if not space or not rest:
        return None
    key = word.lower()
    for entry in keywords:
        if entry["keyword"].lower() == key and accepts(entry["template"]):
            return entry["template"], rest
    for _name, site_word, template, aliases in BUILTIN:
        if key == site_word or key in aliases:
            return template, rest
    return None


def sites_for(typed):
    """Return the built-in sites whose name or alias starts with TYPED.

    TYPED has no space. An empty text gives nothing.
    """
    key = (typed or "").strip().lower()
    if not key or " " in key or len(key) > WORD_MAX:
        return []
    found = []
    for name, word, template, aliases in BUILTIN:
        if (word.startswith(key) or name.lower().startswith(key)
                or any(a.startswith(key) for a in aliases)):
            found.append((name, word, template))
    return found
