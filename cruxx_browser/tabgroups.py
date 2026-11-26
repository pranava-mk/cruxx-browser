"""Tab groups. PURE: no Gtk.

Upstream: TabGroup.swift, TabGroups.swift (Copyright (c) 2026 Office Commun,
MIT). A group is a named section of ordinary tabs in one space. Its tabs stay
ordinary tabs: each tab has the id of its group. A group is a dict:
{"id": 32 hex digits, "name": str, "collapsed": bool, "colour": 0..5}.

Not ported: drag and drop onto a heading (GroupDropFrames), Move Group to
Space, the compact heading, the top strip layout, the extension group numbers.
"""

import re
import uuid

NAME_MAX = 200           # Same cap as a tab name and a pin folder name.
MAX_GROUPS = 60          # New. Upstream has no limit. A session must stay small.
DEFAULT_NAME = "New Group"
COLOURS = 6              # Upstream: Spaces.colours (index 0 is none).
_ID = re.compile(r"[0-9a-f]{32}")


def new_id():
    return uuid.uuid4().hex


def valid_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def clean_name(text, fallback=DEFAULT_NAME):
    text = " ".join(text.split())[:NAME_MAX] if isinstance(text, str) else ""
    return text or fallback


def clean_colour(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 <= value < COLOURS else 0


def make(name=DEFAULT_NAME):
    return {"id": new_id(), "name": clean_name(name), "collapsed": False, "colour": 0}


def sanitized(groups):
    """Keep the groups that read. A group saved without a folded state is open."""
    out, seen = [], set()
    if not isinstance(groups, list):
        return out
    for raw in groups:
        if not isinstance(raw, dict) or not valid_id(raw.get("id")) or raw["id"] in seen:
            continue
        seen.add(raw["id"])
        collapsed = raw.get("collapsed")
        out.append({"id": raw["id"], "name": clean_name(raw.get("name")),
                    "collapsed": collapsed if isinstance(collapsed, bool) else False,
                    "colour": clean_colour(raw.get("colour"))})
        if len(out) >= MAX_GROUPS:
            break
    return out


def clean_group_id(value, known):
    return value if valid_id(value) and value in known else ""


def arrange(tabs):
    """Return TABS with the members of a group next to its first member.

    TABS are objects with "group" and "pinned". Other tabs keep their order.
    """
    out, placed = [], set()
    for tab in tabs:
        if tab.group and not tab.pinned:
            if tab.group in placed:
                continue
            placed.add(tab.group)
            out.extend(t for t in tabs if t.group == tab.group and not t.pinned)
        else:
            out.append(tab)
    return out


def lines(tabs, groups, showing=None):
    """The loose tabs as drawn: ("group", group) before the first member, and
    ("tab", tab) for each tab. A folded group hides its tabs, except SHOWING."""
    by_id = {g["id"]: g for g in groups}
    out, last = [], ""
    for tab in tabs:
        gid = tab.group if tab.group in by_id and not tab.pinned else ""
        if gid and gid != last:
            out.append(("group", by_id[gid]))
        last = gid
        if not gid or not by_id[gid]["collapsed"] or tab is showing:
            out.append(("tab", tab))
    return out
