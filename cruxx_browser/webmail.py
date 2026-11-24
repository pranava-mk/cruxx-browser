"""Email links in a webmail. PURE: this module does not import Gtk.

A mailto: link can open the compose page of a webmail in a tab. The rules
follow the upstream file Webmail.swift. Every value is percent-encoded down to
the unreserved characters, so one field can not start another.
"""

import urllib.parse

PROVIDERS = ("none", "gmail", "outlook", "fastmail", "proton")
TITLES = {
    "none": "Your mail app", "gmail": "Gmail", "outlook": "Outlook.com",
    "fastmail": "Fastmail", "proton": "Proton Mail",
}
MAX_RECIPIENTS = 50
MAX_SUBJECT = 500
MAX_LENGTH = 8000
_UNRESERVED = "-._~"


def encode(text, keeping=""):
    """Percent-encode TEXT. Only letters, digits, "-._~" and KEEPING stay."""
    return urllib.parse.quote(text, safe=_UNRESERVED + keeping)


def _addresses(text):
    out = []
    for part in urllib.parse.unquote(text).split(","):
        part = part.strip()
        if part and "\n" not in part and "\r" not in part:
            out.append(part)
    return out


def parse(uri):
    """Return a draft dict for the mailto: link URI, or None if it is not one.

    The dict has the keys to, cc, bcc (lists), subject and body (text).
    A plus sign stays a plus sign. A fragment means nothing.
    """
    if not isinstance(uri, str) or len(uri) < 7 or uri[:7].lower() != "mailto:":
        return None
    rest = uri[7:].split("#", 1)[0]
    head, _sep, query = rest.partition("?")
    draft = {"to": _addresses(head), "cc": [], "bcc": [], "subject": None, "body": None}
    for field in query.split("&") if query else ():
        name, _eq, value = field.partition("=")
        name = urllib.parse.unquote(name).lower()
        if name in ("to", "cc", "bcc"):
            draft[name] += _addresses(value)
        elif name in ("subject", "body") and draft[name] is None:
            draft[name] = urllib.parse.unquote(value)
    for key in ("to", "cc", "bcc"):
        draft[key] = draft[key][:MAX_RECIPIENTS]
    subject = (draft["subject"] or "").replace("\r\n", "\n")
    draft["subject"] = " ".join(subject.splitlines())[:MAX_SUBJECT]
    draft["body"] = (draft["body"] or "").replace("\r\n", "\n").replace("\r", "\n")
    return draft


def mailto(draft):
    """Return DRAFT as a clean mailto: link again."""
    fields = []
    if draft["cc"]:
        fields.append("cc=" + encode(",".join(draft["cc"]), "@,+"))
    if draft["bcc"]:
        fields.append("bcc=" + encode(",".join(draft["bcc"]), "@,+"))
    if draft["subject"]:
        fields.append("subject=" + encode(draft["subject"]))
    if draft["body"]:
        fields.append("body=" + encode(draft["body"].replace("\n", "\r\n")))
    return ("mailto:" + encode(",".join(draft["to"]), "@,+")
            + ("?" + "&".join(fields) if fields else ""))


def _build(provider, draft):
    to, cc, bcc = (",".join(draft[k]) for k in ("to", "cc", "bcc"))

    def query(pairs):
        return "&".join("%s=%s" % (k, encode(v)) for k, v in pairs if v)

    if provider == "gmail":
        rest = query([("to", to), ("cc", cc), ("bcc", bcc), ("su", draft["subject"]),
                      ("body", draft["body"])])
        return "https://mail.google.com/mail/?view=cm&fs=1" + ("&" + rest if rest else "")
    if provider in ("outlook", "fastmail"):
        rest = query([("to", to), ("cc", cc), ("bcc", bcc), ("subject", draft["subject"]),
                      ("body", draft["body"])])
        base = ("https://outlook.live.com/mail/0/deeplink/compose" if provider == "outlook"
                else "https://app.fastmail.com/mail/compose")
        return base + ("?" + rest if rest else "")
    if provider == "proton":
        return "https://mail.proton.me/inbox#mailto=" + encode(mailto(draft))
    return None


def compose_url(provider, uri):
    """Return the compose page of PROVIDER for the mailto: link URI, or None.

    The body is cut until the address is not longer than MAX_LENGTH.
    """
    draft = parse(uri)
    if draft is None or provider not in PROVIDERS or provider == "none":
        return None
    url = _build(provider, draft)
    while len(url.encode("utf-8")) > MAX_LENGTH and draft["body"]:
        draft["body"] = draft["body"][:len(draft["body"]) // 2]
        url = _build(provider, draft)
    if len(url.encode("utf-8")) > MAX_LENGTH:
        return None
    return url
