"""The right-click menu of one tab. PURE logic.

This module does not import Gtk or WebKit.
The order, the words and the rules follow TabMenu in upstream TabBar.swift.
The window turns the list from items() into a Gtk.Menu.
"""

# An entry is (key, label, enabled). A separator has the key None.
SEPARATOR = (None, "", False)


def below_label(side):
    """Return the label of the "close the tabs after this one" item."""
    return "Close Tabs Below" if side == "left" else "Close Tabs to the Right"


def items(state):
    """Return the entries of the menu for a tab in STATE (a dict).

    Keys of STATE: pinned, wandered, private, pinnable, can_rehome, can_move,
    in_split, can_split, has_url, muted, can_sleep, awake_item, side,
    can_close_others, can_close_below.
    """
    out = []
    if state["pinned"]:
        if state["wandered"]:
            out.append(("back", "Back to Pinned Page", True))
        out.append(("rehome", "Replace Pinned Page with Current URL",
                    state["can_rehome"]))
        out.append(("unpin", "Unpin", True))
        if state.get("pin_rows"):
            out.append(("listed", "Show as Square" if state["listed"] else "Show as Row", True))
        if state.get("folder_ok"):
            out.append(("folder_new", "Add to New Folder", state.get("can_make_folder", True)))
            if state.get("folder_list"):
                out.append(("folder_move", "Move to Folder", True))
            if state.get("in_folder"):
                out.append(("folder_out", "Remove from Folder", True))
    else:
        out.append(("pin", "Pin", state["pinnable"] and not state["private"]))
        if state.get("group_ok"):
            out.append(("group_new", "Add to New Group", True))
            if state.get("group_list"):
                out.append(("group_move", "Move to Group", True))
            if state.get("in_group"):
                out.append(("group_out", "Remove from Group", True))
    if state["can_move"]:
        out.append(("move", "Move to Space", True))
    if state["in_split"]:
        out.append(("swap", "Swap Pages", True))
        out.append(("separate", "Separate Split Tabs", True))
        out.append(("close_both", "Close Both Pages", True))
    else:
        out.append(("split", "Open in Split View", state["can_split"]))
    out.append(SEPARATOR)
    out.append(("rename", "Rename", True))
    out.append(("duplicate", "Duplicate", state["has_url"]))
    if state.get("panel_ok"):
        out.append(("panel", "Open in Side Panel", True))
    out.append(("site", "Site Information…", state["has_url"]))
    out.append(("copy", "Copy Address", state["has_url"]))
    out.append(("markdown", "Copy as Markdown Link", state["has_url"]))
    out.append(("clean", "Copy Clean Link", state["has_url"]))
    out.append(("mute", "Unmute Tab" if state["muted"] else "Mute Tab", True))
    out.append(("sleep", "Put to Sleep", state["can_sleep"]))
    if state["awake_item"]:
        out.append(("awake", "Keep This Site Awake", True))
    out.append(SEPARATOR)
    out.append(("close", "Close Tab", True))
    out.append(("close_others", "Close Other Tabs", state["can_close_others"]))
    out.append(("close_below", below_label(state["side"]), state["can_close_below"]))
    return out


def markdown_link(title, url):
    """Return the page as a Markdown link. TITLE is the text.

    A backslash goes first, so that the ones added next are not doubled.
    Then both brackets and the closing parenthesis get a backslash.
    A parenthesis in URL would end the link: write it as a percent code.
    """
    text = (title or url or "").replace("\\", "\\\\")
    for mark in "[])":
        text = text.replace(mark, "\\" + mark)
    address = (url or "").replace("(", "%28").replace(")", "%29")
    return "[%s](%s)" % (text, address)


def others_to_close(tabs, keep, partner=None):
    """Return the tabs that "Close Other Tabs" closes. A pin stays.

    KEEP stays, and so does PARTNER (the other page of its split).
    """
    return [t for t in tabs if not t.pinned and t is not keep and t is not partner]


def tabs_below(tabs, tab, partner=None):
    """Return the loose tabs after TAB. Both pages of its split stay."""
    if tab not in tabs:
        return []
    end = tabs.index(tab)
    if partner is not None and partner in tabs:
        end = max(end, tabs.index(partner))
    return [t for t in tabs[end + 1:] if not t.pinned]
