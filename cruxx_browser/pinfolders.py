"""Folders among the pinned rows. PURE: no Gtk.

Upstream: PinFolders.swift (PinTree), BrowserPinFolders.swift (Copyright (c)
2026 Office Commun, MIT). A folder holds pinned rows and other folders. It
folds and opens. It is the space's own. Only rows go in one (no square, no
pin that every space shows). A folder is a dict:
{"id": 32 hex digits, "name": str, "parent": id or "", "collapsed": bool}.
A pin row has "folder": id or "".

Not ported: live folders (a web feed fills them), the drop places for drag
and drop (PinTree.place, folderPlace), the Arc import (fromArc).
"""

import re
import uuid

# A folder, in a folder, in a folder: no deeper. Upstream: PinFolders.swift:84.
MAX_DEPTH = 3
# Upstream: BrowserPinFolders.swift:113 (renamePinFolder keeps 200 characters).
NAME_MAX = 200
# New. Upstream has no limit. A session file must not grow without bound.
MAX_FOLDERS = 60
DEFAULT_NAME = "New Folder"
_ID = re.compile(r"[0-9a-f]{32}")


def new_id():
    return uuid.uuid4().hex


def valid_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def clean_name(text, fallback=DEFAULT_NAME):
    text = " ".join(text.split())[:NAME_MAX] if isinstance(text, str) else ""
    return text or fallback


def clean_folder_id(value, known=None):
    """Return VALUE if it is a folder id (in KNOWN, if given), else ""."""
    if valid_id(value) and (known is None or value in known):
        return value
    return ""


def make(name=DEFAULT_NAME, parent=""):
    return {"id": new_id(), "name": clean_name(name), "parent": parent, "collapsed": False}


def sanitized(folders):
    """Upstream: PinTree.sanitized, PinFolders.swift:96.

    Drops what does not read and repeated ids. A parent that is gone, or a
    folder that holds itself, puts the folder at the top. A cycle is cut. A
    folder deeper than MAX_DEPTH goes into the deepest folder that may hold it.
    At most MAX_FOLDERS stay.
    """
    out = []
    seen = set()
    if not isinstance(folders, list):
        return out
    for raw in folders:
        if not isinstance(raw, dict) or not valid_id(raw.get("id")) or raw["id"] in seen:
            continue
        seen.add(raw["id"])
        parent = raw.get("parent")
        collapsed = raw.get("collapsed")
        out.append({"id": raw["id"], "name": clean_name(raw.get("name")),
                    "parent": parent if valid_id(parent) else "",
                    "collapsed": collapsed if isinstance(collapsed, bool) else False})
        if len(out) >= MAX_FOLDERS:
            break
    ids = {f["id"] for f in out}
    for folder in out:
        if folder["parent"] not in ids or folder["parent"] == folder["id"]:
            folder["parent"] = ""
    by_id = {f["id"]: f for f in out}
    for folder in out:
        visited = {folder["id"]}
        current = folder["parent"]
        while current and current in by_id:
            if current in visited:
                folder["parent"] = ""
                break
            visited.add(current)
            current = by_id[current]["parent"]
    for folder in out:
        chain = ancestors(folder["id"], out)
        while len(chain) >= MAX_DEPTH:
            chain.pop(0)
            folder["parent"] = chain[0] if chain else ""
    return out


def ancestors(folder_id, folders):
    """The folders above one, nearest first. Upstream: PinFolders.swift:123."""
    by_id = {f["id"]: f for f in folders}
    chain = []
    current = by_id.get(folder_id, {}).get("parent", "")
    while current and current not in chain and current in by_id:
        chain.append(current)
        current = by_id[current]["parent"]
    return chain


def depth_of(folder_id, folders):
    """1 for a folder at the top, 2 for one inside it. Upstream: :134."""
    return len(ancestors(folder_id, folders)) + 1


def height_of(folder_id, folders):
    """How many levels a folder and what it holds take. Upstream: :140."""
    best = 1
    stack = [(folder_id, 1)]
    seen = set()
    while stack:
        current, level = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        best = max(best, level)
        for child in folders:
            if child["parent"] == current:
                stack.append((child["id"], level + 1))
    return best


def can_move(folder_id, parent, folders):
    """May a folder go into PARENT ("" is the top)? Upstream: :153."""
    if not parent:
        return True
    if parent == folder_id or folder_id in ancestors(parent, folders):
        return False
    return depth_of(parent, folders) + height_of(folder_id, folders) <= MAX_DEPTH


def can_make(parent, folders):
    """May a new folder be made inside PARENT? Upstream: :162."""
    if len(folders) >= MAX_FOLDERS:
        return False
    if not parent:
        return True
    return any(f["id"] == parent for f in folders) and depth_of(parent, folders) < MAX_DEPTH


def removing(folder_id, folders, pins):
    """Upstream: PinTree.removing, :177. What the folder held goes up one level.

    PINS are objects with a "folder" attribute. They change in place.
    Returns the folders that stay.
    """
    gone = next((f for f in folders if f["id"] == folder_id), None)
    if gone is None:
        return folders
    kept = [dict(f) for f in folders if f["id"] != folder_id]
    for folder in kept:
        if folder["parent"] == folder_id:
            folder["parent"] = gone["parent"]
    for pin in pins:
        if pin.folder == folder_id:
            pin.folder = gone["parent"]
    return kept


def lines(pins, folders, showing=None):
    """Upstream: PinTree.lines, :190. The pinned rows as drawn.

    PINS is a list of (key, folder id) in order. SHOWING is a key that is
    drawn even in a folded folder. Returns tuples ("folder", folder, depth)
    and ("pin", key, depth). A level draws its folders first, then its pins.
    """
    folders = sanitized(folders)
    ids = {f["id"] for f in folders}
    out = []

    def home(folder):
        return folder if folder in ids else ""

    def walk(parent, depth, folded):
        for folder in folders:
            if folder["parent"] != parent:
                continue
            if not folded:
                out.append(("folder", folder, depth))
            walk(folder["id"], depth + 1, folded or folder["collapsed"])
        for key, folder in pins:
            if home(folder) == parent and (not folded or key == showing):
                out.append(("pin", key, depth))

    walk("", 0, False)
    return out


def ordered_ids(pins, folders):
    """Upstream: :215. Every pin once, in the order the lines draw them."""
    opened = [dict(f, collapsed=False) for f in folders]
    return [key for kind, key, _depth in lines(pins, opened) if kind == "pin"]
