"""Markdown, turned into the HTML that reading mode shows. PURE: no Gtk.

Upstream: Markdown.swift (ported line by line, same names where Python allows).
A site that publishes a markdown copy of a page has already decided what the
article is. This only draws it: CommonMark and the GitHub additions people
write (tables, strikethrough, task lists, bare links), close enough rather than
to the letter. Four spaces are not a code block (MDX dropped that rule), and a
component's tags are read for what they can give: a title, a link, a callout.

Nothing from the markdown reaches the page as markup of its own. Every piece
of text is escaped, every tag written in the source is rebuilt from a short
list with safe attributes only, and every address must be a web or mail one.
"""

import re
import string
import urllib.parse

PUA_OPEN = ""
PUA_CLOSE = ""
PUNCT = set(string.punctuation)


def escape(text):
    """Upstream: Markdown.swift:116 (escape)."""
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def unescape(text):
    """Upstream: Markdown.swift:131 (unescape)."""
    if "&" not in text:
        return text
    return (text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            .replace("&#39;", "'").replace("&amp;", "&"))


def label(name):
    return " ".join(name.lower().split())


def address(raw, base):
    """Return RAW made whole against BASE, if it is a web, mail or page address.

    Upstream: Markdown.swift:143 (address). "javascript:" and its kind never get through.
    """
    raw = raw.strip(" \t")
    if not raw:
        return None
    if raw.startswith("#"):
        return raw
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return None
    try:
        url = urllib.parse.urljoin(base or "", raw)
        scheme = urllib.parse.urlsplit(url).scheme.lower()
    except ValueError:
        return None
    if scheme not in ("http", "https", "mailto"):
        return None
    return url


def plain(text):
    """Text with the markup taken off, for a title. Upstream: Markdown.swift:108."""
    html = Parser(None, {}).inline(text)
    return unescape(re.sub(r"<[^>]+>", "", html)).strip(" \t")


def slug(text):
    """The id of a heading, GitHub's way. Upstream: Markdown.swift:160 (slug)."""
    kept = "".join(ch for ch in plain(text).lower()
                   if ch.isalnum() or ch in " -_")
    return kept.replace(" ", "-")


def _normalized(text):
    text = (text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
            .replace(PUA_OPEN, "").replace(PUA_CLOSE, ""))
    if text.startswith("﻿"):
        text = text[1:]
    return text.split("\n")


def _front_matter(lines):
    """YAML at the very top: only its title is of any use. Upstream: Markdown.swift:73."""
    if not lines or lines[0].strip(" \t") != "---" or len(lines) < 2 or ":" not in lines[1]:
        return None
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip(" \t") in ("---", "..."):
            end = index
            break
    if end is None:
        return None
    head = lines[1:end]
    del lines[0:end + 1]
    for line in head:
        if line.startswith("title:"):
            value = line[len("title:"):].strip(" \t")
            if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
                value = value[1:-1]
            return value
    return None


def _references(lines):
    """`[name]: address "title"` lines, taken out and kept. Upstream: Markdown.swift:92."""
    found = {}
    kept = []
    fenced = False
    for line in lines:
        trimmed = line.strip(" \t")
        if trimmed.startswith("```") or trimmed.startswith("~~~"):
            fenced = not fenced
        close = trimmed.find("]:")
        if not fenced and trimmed.startswith("[") and close > 0:
            name = trimmed[1:close]
            if name and "]" not in name:
                scanner = Scanner(trimmed[close + 2:])
                dest = scanner.destination(None)
                if dest is not None:
                    key = label(name)
                    if key not in found:
                        found[key] = dest
                    continue
        kept.append(line)
    lines[:] = kept
    return found


def page(text, base=None):
    """Return (title or None, html) for TEXT. Upstream: Markdown.swift:35 (page)."""
    lines = _normalized(text)
    title = _front_matter(lines)
    parser = Parser(base, {})
    parser.references = _references(lines)
    blocks = parser.blocks(lines)
    # The first heading of the top level is the title, if it comes before any section.
    for index, block in enumerate(blocks):
        if block[0] == "heading":
            if block[1] == 1:
                title = plain(block[2])
                del blocks[index]
            break
    html = parser.render_blocks(blocks, False)
    return (title or None, html)


# MARK: blocks. A block is a tuple: ("heading", level, text), ("paragraph", text),
# ("code", language, text), ("quote", blocks), ("list", ordered, start, items, checks,
# tight), ("rule",), ("table", head, aligns, rows), ("html", text).

_TAG_LINE_URL = re.compile(r"^<[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]*>$")
_TAG_LINE_MAIL = re.compile(r"^<[^\s<>@]+@[^\s<>@]+>$")
_DELIM = re.compile(r"^:?-+:?$")
_CLOSING_HASHES = re.compile(r"(^|\s)#+$")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


class Parser:
    def __init__(self, base, references):
        self.base = base
        self.references = references
        self.ids = {}

    # reading lines into blocks
    def blocks(self, lines):
        out = []
        i = 0
        n = len(lines)
        while i < n:
            line = lines[i]
            trimmed = line.strip(" \t")
            if not trimmed:
                i += 1
                continue
            fenced = self.fence(trimmed)
            if fenced:
                mark, info = fenced
                indent = _indent(line)
                body = []
                i += 1
                while i < n:
                    inner = lines[i]
                    bare = inner.strip(" \t")
                    if bare.startswith(mark) and set(bare) == {mark[0]}:
                        i += 1
                        break
                    dropped = 0
                    text = inner
                    while dropped < indent and text.startswith(" "):
                        text = text[1:]
                        dropped += 1
                    body.append(text)
                    i += 1
                language = info.split(" ")[0] if info.split(" ")[0] else None
                out.append(("code", language, "\n".join(body)))
                continue
            if trimmed.startswith("<!--"):
                while i < n and "-->" not in lines[i]:
                    i += 1
                i += 1
                continue
            heading = self.atx(trimmed)
            if heading:
                out.append(heading)
                i += 1
                continue
            if self.is_rule(trimmed):
                out.append(("rule",))
                i += 1
                continue
            if trimmed.startswith(">"):
                inner = []
                while i < n:
                    bare = lines[i].strip(" \t")
                    if bare.startswith(">"):
                        rest = bare[1:]
                        if rest.startswith(" "):
                            rest = rest[1:]
                        inner.append(rest)
                    elif bare and inner and inner[-1].strip(" \t") and not self.starts(bare):
                        inner.append(bare)
                    else:
                        break
                    i += 1
                # A note left at the top for agents says nothing to a person reading.
                if any("llms.txt" in item for item in inner):
                    continue
                out.append(("quote", self.blocks(inner)))
                continue
            if self.marker(line) is not None:
                block, i = self.list(lines, i)
                out.append(block)
                continue
            if i + 1 < n and "|" in trimmed and self.delimiters(lines[i + 1]) is not None:
                block, i = self.table(lines, i)
                out.append(block)
                continue
            if self.is_tag_line(trimmed):
                tag = trimmed
                reach = 0
                while ">" not in tag and i + 1 < n and reach < 20:
                    following = lines[i + 1].strip(" \t")
                    if not following:
                        break
                    tag += " " + following
                    i += 1
                    reach += 1
                out.append(("html", tag))
                i += 1
                continue
            # A paragraph, until something else begins.
            text = [line.lstrip(" ")]
            i += 1
            setext = None
            while i < n:
                following = lines[i]
                bare = following.strip(" \t")
                if not bare:
                    break
                if set(bare) == {"="}:
                    setext = 1
                    i += 1
                    break
                if len(bare) >= 2 and set(bare) == {"-"}:
                    setext = 2
                    i += 1
                    break
                if self.starts(bare) or self.interrupts(following):
                    break
                if "|" in bare and i + 1 < n and self.delimiters(lines[i + 1]) is not None:
                    break
                text.append(following.lstrip(" "))
                i += 1
            joined = "\n".join(text)
            if setext:
                out.append(("heading", setext, joined.strip(" \t")))
            else:
                out.append(("paragraph", joined))
        return out

    def starts(self, bare):
        return (self.fence(bare) is not None or self.atx(bare) is not None
                or self.is_rule(bare) or bare.startswith(">") or bare.startswith("<!--")
                or self.is_tag_line(bare))

    def interrupts(self, line):
        item = self.marker(line)
        return item is not None and (not item["ordered"] or item["start"] == 1)

    @staticmethod
    def fence(bare):
        for mark in ("```", "~~~"):
            if bare.startswith(mark):
                run = len(bare) - len(bare.lstrip(mark[0]))
                info = bare[run:].strip(" \t")
                if mark == "```" and "`" in info:
                    return None
                return (bare[:run], info)
        return None

    @staticmethod
    def atx(bare):
        hashes = len(bare) - len(bare.lstrip("#"))
        if not 1 <= hashes <= 6:
            return None
        rest = bare[hashes:]
        if rest and not rest.startswith(" "):
            return None
        text = rest.strip(" \t")
        found = _CLOSING_HASHES.search(text)
        if found:
            text = text[:found.start()].strip(" \t")
        return ("heading", hashes, text)

    @staticmethod
    def is_rule(bare):
        if not bare or bare[0] not in "-*_":
            return False
        marks = bare.replace(" ", "")
        return len(marks) >= 3 and set(marks) == {bare[0]}

    @staticmethod
    def is_tag_line(bare):
        if not bare.startswith("<") or len(bare) <= 2:
            return False
        second = bare[1]
        if not (second.isalpha() or second == "/"):
            return False
        if _TAG_LINE_URL.match(bare) or _TAG_LINE_MAIL.match(bare):
            return False
        return bare.endswith(">") or ">" not in bare

    @staticmethod
    def marker(line):
        indent = _indent(line)
        rest = line[indent:]
        if not rest:
            return None
        first = rest[0]
        ordered = False
        start = 1
        sign = first
        if first in "-*+":
            width = 1
            rest = rest[1:]
        else:
            digits = ""
            for ch in rest:
                if ch.isascii() and ch.isdigit():
                    digits += ch
                else:
                    break
            if not 1 <= len(digits) <= 9:
                return None
            rest = rest[len(digits):]
            if not rest or rest[0] not in ".)":
                return None
            sign = rest[0]
            rest = rest[1:]
            ordered = True
            start = int(digits)
            width = len(digits) + 1
        spaces = len(rest) - len(rest.lstrip(" "))
        if spaces == 0 and rest:
            return None
        width += 1 if (spaces > 4 or not rest[spaces:]) else spaces
        return {"indent": indent, "ordered": ordered, "start": start, "sign": sign,
                "content": indent + width}

    def list(self, lines, begin):
        first = self.marker(lines[begin])
        if first is None:
            return (("paragraph", lines[begin]), begin + 1)
        items = []
        current = []
        content = first["content"]
        blank = False
        loose = False
        i = begin
        n = len(lines)
        while i < n:
            line = lines[i]
            bare = line.strip(" \t")
            if not bare:
                blank = True
                current.append("")
                i += 1
                continue
            indent = _indent(line)
            item = self.marker(line)
            if (item is not None and item["ordered"] == first["ordered"]
                    and item["sign"] == first["sign"] and indent < content
                    and not self.is_rule(bare)):
                if items or current:
                    if blank:
                        loose = True
                    items.append(current)
                current = [line[min(item["content"], len(line)):]]
                content = item["content"]
                blank = False
                i += 1
                continue
            if indent >= content:
                if blank and any(c for c in current):
                    loose = True
                current.append(line[content:])
                blank = False
                i += 1
                continue
            if not blank and not self.starts(bare) and item is None:
                current.append(bare)
                i += 1
                continue
            break
        items.append(current)
        parsed = []
        checks = []
        for item in items:
            while item and item[-1] == "":
                item.pop()
            check = None
            if item:
                for box, state in (("[ ] ", False), ("[x] ", True), ("[X] ", True)):
                    if item[0].startswith(box):
                        check = state
                        item[0] = item[0][len(box):]
            checks.append(check)
            parsed.append(self.blocks(item))
        return (("list", first["ordered"], first["start"], parsed, checks, not loose), i)

    def delimiters(self, line):
        if "|" not in line:
            return None
        cells = self.row(line)
        if not cells:
            return None
        aligns = []
        for cell in cells:
            bare = cell.strip(" \t")
            if not _DELIM.match(bare):
                return None
            left, right = bare.startswith(":"), bare.endswith(":")
            aligns.append("center" if left and right else "right" if right
                          else "left" if left else None)
        return aligns

    @staticmethod
    def row(line):
        """A table row's cells. A pipe inside code, or escaped, stays in its cell."""
        bare = line.strip(" \t")
        if bare.startswith("|"):
            bare = bare[1:]
        if bare.endswith("|") and not bare.endswith("\\|"):
            bare = bare[:-1]
        cells = []
        cell = ""
        code = False
        escaped = False
        for ch in bare:
            if escaped:
                if ch != "|":
                    cell += "\\"
                cell += ch
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == "`":
                code = not code
                cell += ch
            elif ch == "|" and not code:
                cells.append(cell.strip(" \t"))
                cell = ""
            else:
                cell += ch
        if escaped:
            cell += "\\"
        cells.append(cell.strip(" \t"))
        return cells

    def table(self, lines, begin):
        head = self.row(lines[begin])
        aligns = self.delimiters(lines[begin + 1]) or []
        rows = []
        i = begin + 2
        while i < len(lines):
            bare = lines[i].strip(" \t")
            if not bare or self.starts(bare):
                break
            rows.append(self.row(bare))
            i += 1
        return (("table", head, aligns, rows), i)

    # drawing blocks
    def render_blocks(self, blocks, tight):
        parts = []
        for block in blocks:
            html = self.render(block, tight)
            if html:
                parts.append(html)
        return "\n".join(parts)

    def render(self, block, tight):
        kind = block[0]
        if kind == "heading":
            _k, level, text = block
            ident = slug(text)
            if ident in self.ids:
                seen = self.ids[ident]
                self.ids[ident] = seen + 1
                ident += "-%d" % seen
            else:
                self.ids[ident] = 1
            attribute = ' id="%s"' % escape(ident) if ident else ""
            return "<h%d%s>%s</h%d>" % (level, attribute, self.inline(text), level)
        if kind == "paragraph":
            html = self.inline(block[1])
            if not html.strip():
                return ""
            return html if tight else "<p>%s</p>" % html
        if kind == "code":
            _k, language, text = block
            klass = ' class="language-%s"' % escape(language) if language else ""
            return "<pre><code%s>%s</code></pre>" % (klass, escape(text))
        if kind == "quote":
            return "<blockquote>%s</blockquote>" % self.render_blocks(block[1], False)
        if kind == "list":
            _k, ordered, start, items, checks, is_tight = block
            tag = "ol" if ordered else "ul"
            frm = ' start="%d"' % start if ordered and start != 1 else ""
            html = "<%s%s>" % (tag, frm)
            for item, check in zip(items, checks):
                box = ""
                if check is not None:
                    box = ('<input type="checkbox" checked disabled> ' if check
                           else '<input type="checkbox" disabled> ')
                html += "<li>" + box + self.render_blocks(item, is_tight) + "</li>"
            return html + "</%s>" % tag
        if kind == "rule":
            return "<hr>"
        if kind == "table":
            _k, head, aligns, rows = block

            def cells(values, tag):
                out = ""
                for index, align in enumerate(aligns):
                    style = ' style="text-align:%s"' % align if align else ""
                    value = values[index] if index < len(values) else ""
                    out += "<%s%s>%s</%s>" % (tag, style, self.inline(value), tag)
                return out

            body = "".join("<tr>%s</tr>" % cells(r, "td") for r in rows)
            return ('<div class="office-wide"><table><thead><tr>%s</tr></thead><tbody>%s'
                    "</tbody></table></div>" % (cells(head, "th"), body))
        if kind == "html":
            return tags(block[1], self.base, True)
        return ""

    def inline(self, text):
        return Inline(self.base, self.references).render(text)


# MARK: inline
TAG_PATTERN = (r"</?[A-Za-z][A-Za-z0-9-]*(\s+[^\s=>/\"']+(\s*=\s*(\"[^\"]*\"|'[^']*'|\{[^}]*\}"
               r"|[^\s\"'=<>`]+))?)*\s*/?>")
_TAG = re.compile(TAG_PATTERN)
_ENTITY = re.compile(r"^&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,10});$")
_AUTOLINK = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*)>")
_MAIL = re.compile(r"<[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+>")
_BARE = re.compile(r"(https?://|www\.)[^\s<>]+")
_EMPHASES = (
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.S), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)", re.S), r"<strong>\1</strong>"),
    (re.compile(r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*", re.S), r"<em>\1</em>"),
    (re.compile(r"(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)", re.S), r"<em>\1</em>"),
    (re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.S), r"<del>\1</del>"),
)
KEPT = {
    "a": {"href", "title"}, "img": {"src", "alt", "title"}, "br": set(),
    "em": set(), "i": set(), "strong": set(), "b": set(), "u": set(), "s": set(),
    "del": set(), "ins": set(), "code": set(), "kbd": set(), "mark": set(), "sub": set(),
    "sup": set(), "small": set(), "abbr": {"title"}, "details": set(), "summary": set(),
    "figure": set(), "figcaption": set(), "table": set(), "thead": set(), "tbody": set(),
    "tr": set(), "th": {"align"}, "td": {"align"}, "blockquote": set(), "hr": set(),
    "p": set(), "pre": set(), "ul": set(), "ol": {"start"}, "li": set(),
    "h1": set(), "h2": set(), "h3": set(), "h4": set(), "h5": set(), "h6": set(),
}
CALLOUTS = {"note", "tip", "info", "warning", "caution", "danger", "check", "callout",
            "aside", "admonition"}
_ATTRIBUTE = re.compile(r"""([^\s=>/"']+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s"'=<>`{}]+))""")


def tags(text, base, standing):
    """Tags from the source, rebuilt. Upstream: Markdown.swift:884 (tags)."""
    out = ""
    last = 0
    for match in _TAG.finditer(text):
        out += escape(text[last:match.start()])
        last = match.end()
        out += _tag(match.group(0), base, standing)
    return out + escape(text[last:])


def _attributes(source):
    found = {}
    for match in _ATTRIBUTE.finditer(source):
        value = next((g for g in match.groups()[2:] if g is not None), None)
        found[match.group(1).lower()] = unescape(value) if value is not None else ""
    return found


def _tag(source, base, standing):
    closing = source.startswith("</")
    rest = source[2 if closing else 1:]
    name = ""
    for ch in rest:
        if ch.isalpha() or ch.isdigit() or ch == "-":
            name += ch
        else:
            break
    lower = name.lower()
    if lower in CALLOUTS:
        return "</blockquote>" if closing else "<blockquote>"
    attributes = {} if closing else _attributes(source)
    # Lowercase is HTML. A capital is a component: a <Table> is not a <table>.
    if name != lower or lower not in KEPT:
        title = attributes.get("title")
        if closing or not title:
            return ""
        html = "<strong>%s</strong>" % escape(title)
        href = attributes.get("href")
        target = address(href, base) if href else None
        if target:
            html = '<a href="%s">%s</a>' % (escape(target), html)
        return '<p class="office-part">%s</p>' % html if standing else html
    if closing:
        return "</%s>" % lower
    html = "<" + lower
    for key in sorted(KEPT[lower]):
        if key not in attributes:
            continue
        value = attributes[key]
        if key in ("href", "src"):
            target = address(value, base)
            if target is None:
                if key == "src":
                    return ""
                continue
            value = target
        html += ' %s="%s"' % (key, escape(value))
    if lower == "img":
        if "src" not in attributes:
            return ""
        html += ' loading="lazy"'
    return html + ">"


class Scanner:
    """Upstream: Markdown.swift:1002 (Scanner)."""

    def __init__(self, text):
        self.chars = text
        self.position = 0

    def rest(self):
        return self.chars[self.position:]

    def peek(self, ahead=0):
        index = self.position + ahead
        return self.chars[index] if index < len(self.chars) else None

    def advance(self):
        self.position += 1

    def run(self, ch):
        count = 0
        while self.peek() == ch:
            count += 1
            self.advance()
        return ch * count

    def until(self, mark):
        """The text up to a run of backticks as long as MARK, or None."""
        save = self.position
        text = ""
        while self.peek() is not None:
            ch = self.peek()
            if ch == "`":
                run = self.run("`")
                if len(run) == len(mark):
                    return text
                text += run
            else:
                text += ch
                self.advance()
        self.position = save
        return None

    def skip_spaces(self):
        while self.peek() in (" ", "\n") and self.peek() is not None:
            self.advance()

    def destination(self, closing):
        """`address "title")` after a link's opening parenthesis. Upstream: Markdown.swift:1039."""
        self.skip_spaces()
        addr = ""
        if self.peek() == "<":
            self.advance()
            while self.peek() is not None and self.peek() not in ">\n":
                addr += self.peek()
                self.advance()
            if self.peek() != ">":
                return None
            self.advance()
        else:
            depth = 0
            while self.peek() is not None and not self.peek().isspace():
                ch = self.peek()
                if ch == "(":
                    depth += 1
                if ch == ")":
                    if depth == 0:
                        break
                    depth -= 1
                nxt = self.peek(1)
                if ch == "\\" and nxt is not None and nxt in PUNCT:
                    addr += nxt
                    self.position += 2
                    continue
                addr += ch
                self.advance()
        self.skip_spaces()
        title = None
        opener = self.peek()
        if opener is not None and opener in "\"'(":
            close = ")" if opener == "(" else opener
            self.advance()
            text = ""
            while self.peek() is not None and self.peek() != close:
                text += self.peek()
                self.advance()
            if self.peek() != close:
                return None
            self.advance()
            title = text
            self.skip_spaces()
        if closing is not None:
            if self.peek() != closing:
                return None
            self.advance()
        elif self.position < len(self.chars):
            return None
        return (addr, title)


class Inline:
    def __init__(self, base, references):
        self.base = base
        self.references = references

    def render(self, text):
        """Upstream: Markdown.swift:326 (Inline.render). Code, links and tags stand
        aside as placeholders while emphasis is worked out over what is left."""
        kept = []

        def keep(html):
            kept.append(html)
            return "%s%d%s" % (PUA_OPEN, len(kept) - 1, PUA_CLOSE)

        scanner = Scanner(text)
        state = {"out": "", "pending": ""}

        def flush():
            state["out"] += escape(state["pending"])
            state["pending"] = ""

        while scanner.peek() is not None:
            ch = scanner.peek()
            if ch == "\\":
                scanner.advance()
                nxt = scanner.peek()
                if nxt is not None and nxt in PUNCT:
                    flush()
                    state["out"] += keep(escape(nxt))
                    scanner.advance()
                elif nxt == "\n":
                    flush()
                    state["out"] += keep("<br>")
                else:
                    state["pending"] += "\\"
            elif ch == "`":
                mark = scanner.run("`")
                code = scanner.until(mark)
                if code is not None:
                    code = code.replace("\n", " ")
                    if (len(code) >= 2 and code.startswith(" ") and code.endswith(" ")
                            and code.strip(" ")):
                        code = code[1:-1]
                    flush()
                    state["out"] += keep("<code>%s</code>" % escape(code))
                else:
                    state["pending"] += mark
            elif ch == "!" and scanner.peek(1) == "[":
                scanner.advance()
                found = self.link(scanner)
                if found is not None:
                    flush()
                    alt, addr, title = found
                    source = address(addr, self.base)
                    if source:
                        caption = ' title="%s"' % escape(title) if title is not None else ""
                        state["out"] += keep('<img src="%s" alt="%s"%s loading="lazy">'
                                             % (escape(source), escape(plain(alt)), caption))
                else:
                    state["pending"] += "!"
            elif ch == "[":
                save = scanner.position
                found = self.link(scanner)
                if found is not None:
                    flush()
                    lab, addr, title = found
                    inner = Inline(self.base, self.references).render(lab)
                    target = address(addr, self.base)
                    if target:
                        caption = ' title="%s"' % escape(title) if title is not None else ""
                        state["out"] += keep('<a href="%s"%s>%s</a>' % (escape(target), caption, inner))
                    else:
                        state["out"] += keep(inner)
                else:
                    scanner.position = save + 1
                    state["pending"] += "["
            elif ch == "<":
                found = self.angle(scanner.rest())
                if found is not None:
                    flush()
                    state["out"] += keep(found[0])
                    scanner.position += found[1]
                else:
                    state["pending"] += "<"
                    scanner.advance()
            elif ch in "hw":
                pending = state["pending"]
                apart = (not pending) or not (pending[-1].isalpha() or pending[-1].isdigit())
                rest = scanner.rest()
                looks = rest.startswith("http") or rest.startswith("www.")
                found = self.bare(rest) if apart and looks else None
                if found is not None:
                    flush()
                    state["out"] += keep(found[0])
                    scanner.position += found[1]
                else:
                    state["pending"] += ch
                    scanner.advance()
            elif ch == "\n":
                if state["pending"].endswith("  "):
                    state["pending"] = state["pending"].rstrip(" ")
                    flush()
                    state["out"] += keep("<br>")
                else:
                    state["pending"] = state["pending"].rstrip(" ") + "\n"
                scanner.advance()
            elif ch == "&":
                window = scanner.rest()[:12]
                end = window.find(";")
                entity = window[:end + 1] if end >= 0 else ""
                if entity and _ENTITY.match(entity):
                    flush()
                    state["out"] += keep(entity)
                    scanner.position += len(entity)
                else:
                    state["pending"] += "&"
                    scanner.advance()
            else:
                state["pending"] += ch
                scanner.advance()
        flush()
        out = self.emphasis(state["out"])
        # Placeholders can hold placeholders of their own (a link's text).
        for index in range(len(kept) - 1, -1, -1):
            out = out.replace("%s%d%s" % (PUA_OPEN, index, PUA_CLOSE), kept[index])
        return out

    @staticmethod
    def emphasis(text):
        if not any(ch in text for ch in "*_~"):
            return text
        for pattern, template in _EMPHASES:
            text = pattern.sub(template, text)
        return text

    def link(self, scanner):
        """`[text](address "title")`, `[text][name]`, `[text][]` or `[name]`.

        Upstream: Markdown.swift:466 (link). Return (text, address, title) or None.
        """
        save = scanner.position
        if scanner.peek() != "[":
            return None
        scanner.advance()
        depth = 1
        lab = ""
        while scanner.peek() is not None:
            ch = scanner.peek()
            scanner.advance()
            if ch == "\\" and scanner.peek() is not None:
                lab += ch + scanner.peek()
                scanner.advance()
                continue
            if ch == "`":
                lab += ch
                while scanner.peek() is not None:
                    inner = scanner.peek()
                    scanner.advance()
                    lab += inner
                    if inner == "`":
                        break
                continue
            if ch == "[":
                depth += 1
            if ch == "]":
                depth -= 1
                if depth == 0:
                    break
            lab += ch
        if depth != 0:
            scanner.position = save
            return None
        if scanner.peek() == "(":
            scanner.advance()
            dest = scanner.destination(")")
            if dest is not None:
                return (lab, dest[0], dest[1])
            scanner.position = save
            return None
        name = lab
        if scanner.peek() == "[":
            back = scanner.position
            scanner.advance()
            written = ""
            while scanner.peek() is not None and scanner.peek() not in "[]":
                written += scanner.peek()
                scanner.advance()
            if scanner.peek() == "]":
                scanner.advance()
                if written:
                    name = written
            else:
                scanner.position = back
        known = self.references.get(label(name))
        if known is not None:
            return (lab, known[0], known[1])
        scanner.position = save
        return None

    def angle(self, rest):
        """Something in angle brackets: an autolink, a comment, or a tag."""
        text = rest[:2000]
        found = _AUTOLINK.match(text)
        if found:
            inner = found.group(1)
            target = address(inner, self.base)
            if not target:
                return (escape(inner), len(found.group(0)))
            return ('<a href="%s">%s</a>' % (escape(target), escape(inner)), len(found.group(0)))
        found = _MAIL.match(text)
        if found:
            inner = found.group(0)[1:-1]
            return ('<a href="mailto:%s">%s</a>' % (escape(inner), escape(inner)), len(found.group(0)))
        if text.startswith("<!--"):
            end = text.find("-->")
            if end >= 0:
                return ("", end + 3)
        found = _TAG.match(text)
        if found:
            return (tags(found.group(0), self.base, False), len(found.group(0)))
        return None

    def bare(self, rest):
        """A web address written out bare, as GitHub links it. Upstream: Markdown.swift:595."""
        text = rest[:2000]
        match = _BARE.match(text)
        if not match:
            return None
        found = match.group(0)
        while found and (found[-1] in ".,:;!?\"'*_~" or (
                found[-1] == ")" and found.count("(") < found.count(")"))):
            found = found[:-1]
        if len(found) <= 7:
            return None
        raw = "https://" + found if found.startswith("www.") else found
        target = address(raw, None)
        if not target:
            return None
        return ('<a href="%s">%s</a>' % (escape(target), escape(found)), len(found))


# The twin that the page script finds. Python checks it again: the page is not trusted.
TWIN_TEXT_MAX = 4000000
TWIN_SHORT_MAX = 500


def same_origin(url, page):
    """True if URL and PAGE are web addresses of one origin (scheme, host, port)."""
    try:
        a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(page)
        return (a.scheme in ("http", "https") and (a.scheme, a.hostname, a.port)
                == (b.scheme, b.hostname, b.port) and bool(a.hostname))
    except ValueError:
        return False


def clean_twin(found, page):
    """Return (url, text, title, source) from the script's answer, or None.

    Upstream: Tab.swift:533-546. Only an answer from the page's own origin counts:
    reading mode never uses a twin from another site.
    """
    if not isinstance(found, dict):
        return None
    url, text = found.get("url"), found.get("text")
    if not isinstance(url, str) or not isinstance(text, str) or len(text) > TWIN_TEXT_MAX:
        return None
    if not same_origin(url, page):
        return None
    title, source = found.get("title", ""), found.get("from", "")
    if not isinstance(title, str) or not isinstance(source, str):
        return None
    return (url, text, title[:TWIN_SHORT_MAX], source[:TWIN_SHORT_MAX])


def source_label(source):
    """Upstream: Tab.swift:543."""
    return ("%s · markdown" % source) if source else "markdown"
