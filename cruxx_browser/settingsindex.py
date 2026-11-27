"""Every row of the Settings window, written down once. PURE: no Gtk.

The window draws its pages from this list. The "Find a setting" field
filters the same list. A setting can not be on a page and miss from the
search, or the other way round. The upstream source is SettingsIndex.swift.

A row with todo=True has no control yet. The window and the find field
leave it out. The next step is to add its control and its behaviour, then to
clear the flag. The file settings-map.md in the work notes lists each row.
"""

import re
from dataclasses import dataclass

from . import spelllang

# Page id, title, icon names (the first one that the icon theme has is used),
# and the block of the navigation list (a line shows between blocks).
PAGES = (
    ("general", "General", ("preferences-system-symbolic",), 0),
    ("appearance", "Appearance", ("applications-graphics-symbolic",), 0),
    ("themes", "Themes", ("image-x-generic-symbolic",), 0),
    ("tabs", "Tabs", ("tab-new-symbolic",), 0),
    ("browsing", "Browsing", ("web-browser-symbolic",), 0),
    ("spaces", "Spaces & Pins", ("view-grid-symbolic",), 0),
    ("passwords", "Passwords", ("dialog-password-symbolic",), 1),
    ("privacy", "Privacy", ("security-high-symbolic",), 1),
    ("extensions", "Extensions", ("application-x-addon-symbolic",), 1),
    ("keyboard", "Keyboard & Mouse", ("input-keyboard-symbolic",), 1),
    ("about", "About", ("help-about-symbolic",), 2),
)
PAGE_IDS = tuple(p[0] for p in PAGES)
PAGE_TITLES = tuple(p[1] for p in PAGES)

# Old and short names of a page. They keep open_settings("Shortcuts") and the
# address-field commands working.
ALIASES = {
    "downloads": "general", "shortcuts": "keyboard", "mouse": "keyboard",
    "keyboard & mouse": "keyboard", "spaces & pins": "spaces", "pins": "spaces",
    "spaces and pins": "spaces",
}


def page_named(name):
    """Return the page id for NAME (an id, a title, or an old name), or None."""
    key = (name or "").strip().lower()
    if key in PAGE_IDS:
        return key
    if key in ALIASES:
        return ALIASES[key]
    for page_id, title, _icons, _block in PAGES:
        if title.lower() == key:
            return page_id
    return None


def page_title(page_id):
    for ident, title, _icons, _block in PAGES:
        if ident == page_id:
            return title
    return ""


@dataclass(frozen=True)
class Group:
    id: str
    page: str
    title: str
    icons: tuple = ()


GROUPS = (
    Group("browser", "general", "Your browser", ("go-home-symbolic",)),
    Group("downloads", "general", "Downloads", ("folder-download-symbolic",)),

    Group("theme", "appearance", "Light and dark", ("weather-clear-night-symbolic",)),
    Group("window", "appearance", "Window", ("window-new-symbolic",)),
    Group("tablook", "appearance", "Tabs", ("tab-new-symbolic",)),
    Group("motion", "appearance", "Motion", ("media-playback-start-symbolic",)),

    Group("themes", "themes", "Home background", ("image-x-generic-symbolic",)),

    Group("newtabs", "tabs", "New tabs", ("tab-new-symbolic",)),
    Group("memory", "tabs", "Memory", ("weather-clear-night-symbolic",)),
    Group("tabbar", "tabs", "In the tab bar", ("view-list-symbolic",)),
    Group("tabwindows", "tabs", "Windows", ("window-new-symbolic",)),

    Group("search", "browsing", "Searching", ("edit-find-symbolic",)),
    Group("links", "browsing", "Links", ("insert-link-symbolic",)),
    Group("reading", "browsing", "Reading mode", ("document-edit-symbolic",)),
    Group("video", "browsing", "Video", ("media-playback-start-symbolic",)),
    Group("pages", "browsing", "Pages", ("text-x-generic-symbolic",)),

    Group("arc", "spaces", "Quick set-up", ("emblem-system-symbolic",)),
    Group("spaces", "spaces", "Spaces", ("view-grid-symbolic",)),
    Group("pins", "spaces", "Pins", ("view-pin-symbolic",)),
    Group("opening", "spaces", "Opening and starting", ("system-run-symbolic",)),

    Group("passwords", "passwords", "Your passwords", ("dialog-password-symbolic",)),

    Group("blocking", "privacy", "Blocking", ("security-high-symbolic",)),
    Group("permissions", "privacy", "Site permissions", ("security-medium-symbolic",)),
    Group("clear", "privacy", "Clear", ("edit-delete-symbolic",)),
    Group("network", "privacy", "Network", ("network-workgroup-symbolic",)),

    Group("extensions", "extensions", "Installed", ("application-x-addon-symbolic",)),

    Group("mouse", "keyboard", "Mouse and trackpad", ("input-mouse-symbolic",)),
    Group("anywhere", "keyboard", "From any app", ("window-new-symbolic",)),
    Group("shortcuts", "keyboard", "Shortcuts", ("input-keyboard-symbolic",)),

    Group("info", "about", "This browser", ("help-about-symbolic",)),
    Group("updates", "about", "Help", ("mail-send-symbolic",)),
    Group("developer", "about", "Developer", ("utilities-terminal-symbolic",)),
)


def group(group_id):
    for item in GROUPS:
        if item.id == group_id:
            return item
    return None


def groups_of(page_id):
    return [g for g in GROUPS if g.page == page_id]


CONTROL, WIDE, NOTE = "control", "wide", "note"
KINDS = (CONTROL, WIDE, NOTE)


def _snake(name):
    """Return a store key for an item id: "tabs.newPlace" gives "tabs_new_place"."""
    name = name.replace(".", "_")
    return re.sub(r"(?<=[a-z0-9])([A-Z])", lambda m: "_" + m.group(1).lower(), name).lower()


@dataclass(frozen=True)
class Item:
    id: str
    group: str
    title: str
    detail: str
    words: tuple = ()
    keys: tuple = ()
    kind: str = CONTROL
    parent: str = None
    find_only: bool = False
    todo: bool = False
    # Text of the pill on a note row (a row with no control).
    pill: str = "Always on"

    @property
    def page(self):
        found = group(self.group)
        return found.page if found else "general"


def _item(ident, grp, title, detail, words="", keys=None, kind=CONTROL,
          parent=None, find_only=False, todo=False, pill="Always on"):
    word_list = tuple(w.strip() for w in words.split(",") if w.strip())
    if keys is None:
        keys = (_snake(ident),) if todo and kind != NOTE else ()
    return Item(ident, grp, title, detail, word_list, tuple(keys), kind, parent,
                find_only, todo, pill)


def _todo(ident, grp, title, detail, words="", **kw):
    return _item(ident, grp, title, detail, words, todo=True, **kw)


def _have(ident, grp, title, detail, words="", **kw):
    return _item(ident, grp, title, detail, words, **kw)


# The order of the rows is the order on the page. Rows that the browser has
# are made with _have. Rows that still need a control and a behaviour are
# made with _todo.
ITEMS = (
    # General
    _have("general.default", "browser", "Open links from other apps",
          "Make this browser the one that Mail, Slack and the rest send links to",
          "default browser, xdg", keys=()),
    _have("mail.webmail", "browser", "Email links open in",
          "Write in Gmail or another webmail, in a tab, in place of a mail app",
          "email, mailto, gmail, outlook, fastmail, proton, webmail, compose", keys=("mail_webmail",)),
    _have("mail.default", "browser", "Make this browser open email links",
          "So that links from other apps open your webmail too",
          "email, mailto, default email, handler", parent="mail.webmail", keys=()),
    _have("general.import", "browser", "Bring things over",
          "Bookmarks and history from another browser, read from a file it exported",
          "import, chrome, firefox, migrate", keys=()),
    _todo("sync", "browser", "Sync through a folder",
          "Spaces, pins, bookmarks and settings, through a folder that you choose",
          "sync, dropbox, syncthing, other computer, devices"),
    _have("quit.confirm", "browser", "Confirm before quitting",
          "Ask before Ctrl+Q or Quit closes the browser", "quit, close window", keys=("quit_confirm",)),
    _have("downloads.folder", "downloads", "Save to", "The folder for downloaded files",
          "download folder", keys=("downloads_dir",)),
    _have("downloads.ask", "downloads", "Ask where to save each file",
          "A save dialog for every download", keys=("downloads_ask",)),
    _have("downloads.button", "downloads", "Always show the downloads button",
          "Off, it shows only while a file comes in", keys=("downloads_button",)),
    _have("downloads.open", "downloads", "Open Downloads",
          "From its button, Ctrl+Shift+J and the History menu",
          "downloads window, popover, side panel"),

    # Themes
    _have("home.theme", "themes", "Home background",
          "Paint the blank tab: a wall, stickers, a colour, a gradient or your own picture",
          "themes, wallpaper, background, mural, painting, shuffle, stickers, gradient, "
          "colour, color, new tab, image, omarchy",
          keys=("wall",), kind=WIDE),

    # Appearance: light and dark
    _have("look", "theme", "Appearance",
          "Light, dark, or the Omarchy theme. Pages follow it too",
          "dark mode, light mode, theme, system", kind=WIDE, keys=("look",)),
    _have("pages.dusk", "theme", "Darken pages that stay light",
          "Pages with no dark look of their own are darkened too",
          "dark, dusk, night", parent="look", keys=("pages_dusk",)),
    # Appearance: window
    _have("tabs.layout", "window", "Tabs",
          "Down the left side as a column, or across the top of the window",
          "sidebar, vertical tabs, column, left, right, top, tab bar, position, icons only",
          keys=()),
    _have("sidebar.hides", "window", "Hide the column until the pointer reaches the edge",
          "The page takes the whole window; Ctrl+S keeps the tabs out",
          "auto hide, sidebar", parent="tabs.layout", keys=("sidebar_hides",)),
    _have("sidebar.slides", "window", "Slide the column in and out",
          "A gentler slide when Ctrl+S or the window edge brings the column out",
          "animation, animate, smooth, slide, sidebar", parent="tabs.layout", keys=("sidebar_slides",)),
    _have("sidebar.foldIcons", "window", "Ctrl+S makes the column icons only",
          "The tabs stay in sight as a narrow column of icons",
          "collapse, collapsed, compact, narrow, hide sidebar, icons only, favicons",
          parent="tabs.layout", keys=("sidebar_fold_icons",)),
    _have("fold.loadingLine", "window", "Loading line along the page's top",
          "A thin line shows how far a page has loaded",
          "loading, progress, line, bar, spinner, indicator, load, hidden sidebar, folded", keys=("fold_loading_line",)),
    _have("layout.cards", "window", "The page as a card",
          "A little room around the page, with rounded corners. For tabs down the side",
          "edge to edge, rounded, margin", parent="tabs.layout", keys=("layout_cards",)),
    _have("layout.cardsFullScreen", "window", "Keep the card in full screen",
          "Off, the page goes edge to edge when the window fills the screen",
          "full screen, fullscreen, card, margin, rounded", parent="layout.cards",
          keys=("layout_cards_full",)),
    _have("toolbar.left", "window", "Back, forward and reload on the left",
          "Before the tabs, at the left end of the top strip",
          "toolbar, buttons, navigation", parent="tabs.layout", keys=("toolbar_left",)),
    _have("tabs.compact", "window", "Shorter tab bar",
          "Only a few pixels above and below the tabs, for more of the page. For tabs across the top",
          "compact, slim, thin, height, padding, tab bar, toolbar", parent="tabs.layout", keys=("tabs_compact",)),
    _have("address.shown", "window", "Always show the address bar",
          "The address of the page, to type in. Under the buttons in the column, before the tabs across the top",
          "address bar, url, location, url bar, omnibox, full address", keys=("address_shown",)),
    _have("address.width", "window", "Address width", "Before the tabs across the top",
          "address bar, url, width, wide", parent="address.shown", keys=("address_width",)),
    _have("scrollbars.fade", "window", "Fade scroll bars when scrolling stops",
          "Thin bars over the page that come up only as it scrolls",
          "scroll bar, scrollbar, overlay, fade, hide, auto hide", keys=("scrollbars_fade",)),
    # Upstream: Prefs.swift:345 has Glass. It is not offered here: the window is always opaque.
    _have("note.glass", "window", "Glass", "Glass is not offered: the window is always opaque.",
          "glass, translucent, transparent, blur, frosted, see through, opaque",
          kind=NOTE, find_only=True),
    _have("note.split", "window", "Split View",
          "Show two pages side by side. Press Ctrl+Alt+N, or drag a tab onto a page",
          "split, side by side", keys=("split_enabled",)),
    # Appearance: tabs
    _have("sidebar.roomy", "tablook", "Roomier tabs", "Taller rows and larger titles in the column. For tabs down the side",
          "bigger, larger, text size, accessibility", parent="tabs.layout", keys=("sidebar_roomy",)),
    _have("sidebar.doorsUp", "tablook", "Buttons at the top",
          "Bookmarks and downloads beside back, forward and reload, when they fit",
          "minimal, toolbar, footer, bottom, icons, clean", keys=("sidebar_doors_up",),
          parent="tabs.layout"),
    _have("helm.shown", "tablook", "Back, forward and reload",
          "Untick any that you reach with the keys: the tabs get the room",
          "toolbar, buttons, navigation, hide, back, forward, reload, minimal, clean",
          keys=("helm_back_hidden", "helm_forward_hidden", "helm_reload_hidden"), kind=WIDE),
    _have("foot.shown", "tablook", "Buttons under the column",
          "Untick the space button to hide it",
          "toolbar, buttons, footer, bottom, hide, bookmarks, profile, customise, minimal",
          keys=("foot_profile_hidden",), kind=WIDE),
    _have("sidebar.foldButton", "tablook", "Sidebar button",
          "A button to hide the sidebar, as Ctrl+S does",
          "hide sidebar, collapse, toggle, fold", parent="tabs.layout", keys=("sidebar_fold_button",)),
    _have("sidebar.narrowIcons", "tablook", "Narrow to icons",
          "Pulled narrower than 100 pixels, the sidebar becomes a strip of site icons",
          "collapse, collapsed, compact, narrow, thin, strip, icons only, auto",
          parent="tabs.layout", keys=("sidebar_narrow_icons",)),
    _have("sidebar.player", "tablook", "What is playing in other tabs",
          "At the foot of the sidebar, to pause it, play it again or go to it",
          "media, music, now playing, pause, player, sound, audio", parent="tabs.layout",
          keys=("sidebar_player",)),
    _have("glyph", "tablook", "Tabs show", "A letter or the icon of the site",
          "favicon, icons, letters", keys=("glyph",)),
    _have("tabs.highContrast", "tablook", "High contrast text",
          "Tab titles in black or white, in place of soft grey",
          "contrast, accessibility, bold, readable, black, white", keys=("tabs_high_contrast",)),
    _have("tabs.reading", "tablook", "Show how far you have read",
          "The tab you are on fills with grey as you scroll down", "progress, scroll", keys=("tabs_reading",)),
    _have("tabs.pinCounts", "tablook", "Show counts on pins",
          "The unread count of a pinned page, from its title, as a badge on its icon",
          "badge, unread, count, messages, notifications, pinned", keys=("tabs_pin_counts",)),
    _have("tabs.give", "tablook", "Tabs give when pressed",
          "A tab sinks a little under the pointer", "press, animation, bounce", keys=("tabs_give",)),
    _have("bookmarks.bar", "tablook", "Show the bookmarks bar",
          "Your bookmarks in a row above the page", "favorites bar", keys=("bookmarks_bar",)),
    _have("bookmarks.side", "tablook", "Show the bookmarks bar in the sidebar",
          "At the top of the sidebar in every space, in place of above the page",
          "favorites bar, bookmarks toolbar, sidebar, column, folders", parent="bookmarks.bar",
          keys=("bookmarks_side",)),
    _have("bookmarks.iconsOnly", "tablook", "Show icons only on the bookmarks bar",
          "Each bookmark as the icon of its site, its name on hover",
          "favorites bar, bookmarks toolbar, favicons, compact, names, titles",
          parent="bookmarks.bar", keys=("bookmarks_icons_only",)),
    # Appearance: motion
    _have("motion.light", "motion", "Save power on battery",
          "Simpler motion while the computer runs on battery or in a power saver profile",
          "battery, animations, motion, power saver", keys=("motion_light",)),
    _have("motion.instant", "motion", "Reduce animations",
          "Switching tabs, spaces and panels happens at once, with no sliding or fading",
          "animations, motion, instant, faster, reduce motion, transitions",
          keys=("reduce_motion",)),

    # Tabs
    _have("tabs.newPlace", "newtabs", "New tab position",
          "Where a link or the new tab goes in the row", "new tab, order", keys=("tabs_new_place",)),
    _have("tabs.frontBeside", "newtabs", "Links opened in front go beside their page",
          "A link that opens a new tab lands right after the tab it came from",
          "target blank, new tab, order, next to, opener, link", parent="tabs.newPlace", keys=("tabs_front_beside",)),
    _have("tabs.newAfterLast", "newtabs", "Leave a new tab when the last tab closes",
          "Otherwise you land on a pinned tab", "last tab", keys=("tabs_new_after_last",)),
    _have("tabs.closeGoesBack", "newtabs", "Closing a tab goes back to the one before",
          "Otherwise you land on the tab beside it", "close, previous tab, recent", keys=("tabs_close_goes_back",)),
    _have("tabs.swipeBackCloses", "newtabs", "Swipe back closes a tab that a link opened",
          "Back to the tab you were on",
          "swipe, back, close, target blank, new tab, opener, gesture, link",
          keys=("tabs_swipe_back_closes",)),
    _have("home.grid", "newtabs", "Show the Home bookmarks on a new tab",
          "Your first sixteen bookmarks (the browser has no bookmark folders), under the address field",
          "home, home page, start page, new tab, speed dial, favorites", keys=("home_grid",)),
    _have("tabs.undoReopens", "newtabs", "Ctrl+Z reopens a closed tab",
          "Right after closing it, as Ctrl+Shift+T would bring it back",
          "undo, reopen, closed tab, restore", keys=("tabs_undo_reopens",)),
    _have("tabs.switcherBehindFirst", "newtabs", "Ctrl+Tab goes to a link opened behind",
          "Otherwise a quick Ctrl+Tab goes back to the tab you were on before",
          "ctrl tab, switcher, background, recent, new tab",
          keys=("tabs_switcher_behind_first",)),
    _have("tabs.switcherLeavesOutPins", "newtabs", "The Ctrl+Tab switcher leaves out pinned tabs",
          "Otherwise pinned tabs show beside the other tabs",
          "ctrl tab, switcher, pins, pinned, exclude",
          keys=("tabs_switcher_leaves_out_pins",)),
    _have("tabs.lazy", "newtabs", "Load background tabs when you go to them",
          "A link opened behind the page waits until you go to its tab", "lazy, background", keys=("tabs_lazy",)),
    _have("tabs.popupWindows", "newtabs", "Open sized pop-ups in small windows",
          "A site that asks for a window of its own size gets one, not a tab",
          "popup, pop-up, window", keys=("tabs_popup_windows",)),
    _have("tabs.sleep", "memory", "Sleep tabs you are not using",
          "A resting tab lets its page go and comes back where you left it",
          "memory, discard, suspend, ram", keys=("sleep_after_min",)),
    _have("tabs.sleep.pinned", "memory", "Let pinned tabs sleep",
          "Off, a pinned tab keeps its page, however long you leave it",
          "sleep, pins, pinned", keys=("sleep_pinned",), parent="tabs.sleep"),
    _have("tabs.sleep.dim", "memory", "Dim sleeping tabs",
          "The title and icon of a resting tab fade until you go to it",
          "sleep, dim, fade, inactive, suspend", keys=("tabs_sleep_dim",)),
    _have("tabs.close.after", "memory", "Close tabs you leave alone",
          "Pinned and named tabs stay. Ctrl+Shift+T brings one back",
          "auto close, archive, clean up", keys=("tabs_close_after",)),
    _have("note.awake", "memory", "Offer keep-awake for sites",
          "Shows Keep This Site Awake in the menu and on the site card",
          "awake, sleep", keys=("keep_awake_enabled",)),
    _have("tabs.shortcuts", "tabbar", "Show tab numbers while Ctrl is held",
          "Which tab each Ctrl+1 to Ctrl+9 selects", "numbers, shortcut", keys=("tabs_shortcuts",)),
    _have("tabs.address", "tabbar", "Show the address on the tab you are on",
          "Its site in place of its title; the title comes back under the pointer",
          "url, domain, security, address bar", keys=("tabs_address",)),
    _have("tabs.clickAddressOnly", "tabbar", "Clicking the tab you are on edits its address only",
          "Without the site card under it",
          "site card, site information, card, popover, click, url, edit address", keys=("tabs_click_address_only",)),
    _have("tabs.mirror", "tabwindows", "Same tabs in every window",
          "Not needed here: this browser has one window, so every tab is already in it",
          "mirror, sync tabs, shared tabs, every window, all windows, same tabs",
          kind=NOTE, find_only=True),
    _have("note.groups", "newtabs", "Tab groups", "Always there: right-click a tab, Add to New Group",
          "groups, folders", kind=NOTE, find_only=True),

    # Browsing
    _have("search.engine", "search", "Search with", "Where words that are not an address go",
          "google, duckduckgo, engine, kagi, bing, brave, startpage, ecosia, qwant",
          keys=("engine",)),
    _have("search.custom", "search", "Address of your own engine",
          "Use {q} where the words go, for example https://example.com/search?q={q}",
          "custom engine, searx, template", keys=("search_custom",), kind=WIDE,
          parent="search.engine"),
    _have("search.shift", "search", "Shift-Enter searches with",
          "Off: Shift-Enter does what Enter does",
          "shift enter, second engine, alternate, google", keys=("search_shift",)),
    _have("search.suggest", "search", "Suggestions from your search engine",
          "Off: suggestions come from your bookmarks and history only. On: what you type is sent to your engine as you type, never in a private tab",
          "autocomplete, suggest", keys=("search_suggest",)),
    _have("search.keywords", "search", "Site shortcuts",
          "A word before your search sends it to that site: \"yt cats\"", "keyword, bang",
          keys=("search_keywords",)),
    _have("search.keywordeditor", "search", "Your site shortcuts",
          "Add a word and the address it goes to. Put %s where the words go",
          "keyword, bang, shortcut, editor, site search", parent="search.keywords", keys=("keywords",)),
    _have("note.sitesearch", "search", "Search a site from the address field",
          "Always there: type red, then Tab, and search Reddit",
          "tab to search, site search", kind=NOTE, find_only=True),
    _have("links.little", "links", "Open links from other apps in a small window",
          "To read and close, or to keep as a tab", "mini window, open in small window",
          keys=("links_little",)),
    _have("links.little.tabs", "links", "Go to a tab that has the page",
          "A link from another app switches to that tab in place of opening the page again",
          "switch to tab, already open, duplicate, existing tab", keys=("links_little_tabs",)),
    _have("note.links", "links", "Show where links go",
          "A link address shows at the bottom of the page when the pointer is on it",
          "status bar, hover", kind=NOTE, find_only=True),
    _have("note.panel", "links", "Websites in the side panel",
          "A website, such as Claude or ChatGPT, beside the page. Type Show Side Panel in the address field, or right-click a tab: Open in Side Panel",
          "side panel, claude, chatgpt, gemini, perplexity", keys=("panel_sites", "panel_site")),
    _have("reader.twins", "reading", "Read the site's own Markdown",
          "When a page has a Markdown copy, reading mode shows that", "markdown, reader",
          keys=("reader_twins",)),
    _have("reader.follows", "reading", "Reading mode follows light and dark",
          "In a dark window the article is light on dark", "reader, dark", keys=("reader_follows",)),
    _have("float.own", "video", "Float the video on its own",
          "A playing video comes out when you leave its tab",
          "pip, picture in picture, switch apps", kind=WIDE,
          keys=("float_leave", "float_away")),
    _have("float.minimize", "video", "Minimize the floating video",
          "A button tucks the floating video small. The same button brings it back",
          "minimize, pip, collapse, small", keys=("float_minimize",)),
    _have("media.click", "video", "Videos wait for a click",
          "Videos do not start by themselves, even with no sound", "autoplay, auto-play", keys=("media_click",)),
    _have("fullscreen.escapeTwice", "video", "Press Esc twice to leave full screen",
          "The first press shows a reminder", "escape, full screen", keys=("fullscreen_escape_twice",)),
    _todo("note.flick", "video", "Flick the floating video to a corner",
          "Always there: two fingers send it to the corner they point at",
          "flick, corner", kind=NOTE, find_only=True),
    _have("pageZoom", "pages", "Page zoom",
          "Where every site starts. Ctrl+plus and Ctrl+minus are kept for each site",
          "zoom, size, scale", keys=("page_zoom",)),
    _have("pages.capture", "pages", "Capture pages",
          "Save the whole page as a PNG or a PDF: type \"capture\" in the address field",
          "screenshot, capture, snapshot, picture, png, pdf", keys=("pages_capture",)),
    _have("sites.styles", "pages", "Your own style for a site",
          "Put CSS of yours on the site you are on, as Arc Boosts do. Edit Site Style in the "
          "address field, or the site card",
          "boost, boosts, css, style, stylesheet, customize, custom css, theme",
          keys=("sites_styles", "style_editor_width", "style_editor_height")),
    _have("autocorrect", "pages", "Check spelling as you type",
          spelllang.row_text(spelllang.locale_names()),
          "autocorrect, spelling, spell, dictionary, hunspell", keys=("autocorrect",)),

    # Spaces and pins
    _todo("arc.setup", "arc", "Set up like Arc",
          "Tabs on the left, spaces, pinned rows, and the habits of Arc",
          "arc, the browser company, auto archive, archive, peek, picture in picture", keys=()),
    _have("spaces", "spaces", "Spaces",
          "Separate sets of tabs, switched with Alt+1 to Alt+9 or a swipe",
          "workspaces, profiles", keys=("spaces",)),
    _have("spaces.commandNumbers", "spaces", "Ctrl+1 to Ctrl+9 switch spaces",
          "Tabs move to Alt+1 to Alt+9",
          "arc, command, control, ctrl, numbers, digits, shortcut, keys, switch spaces, swap",
          parent="spaces", keys=("spaces_command_numbers",)),
    _have("spaces.buttons", "spaces", "One button per space",
          "Show a button for each space at the foot, in place of the one dot",
          "arc, spaces, buttons, icons, switcher, dot, footer, bottom",
          keys=("space_buttons",), parent="spaces"),
    _todo("profiles", "spaces", "Profiles",
          "Spaces with their own sign-ins, history and bookmarks",
          "profile, accounts, work, personal"),
    _todo("profiles.oneWindow", "spaces", "Profiles in one window",
          "The spaces of every profile in one window, switched in place",
          "arc, profiles, single window, merge", parent="profiles"),
    _have("spaces.links", "spaces", "Send links to a space",
          "Links to sites that you choose open in their space, with its sign-ins",
          "arc, air traffic control, route, routing, rules, domain, site, open in space",
          keys=("spaces_links", "spaces_link_rules", "spaces_link_other"), parent="spaces",
          kind=WIDE),
    _have("links.ask", "spaces", "Ask which space for links from other apps",
          "Choose the space that a link from another app opens in, before it loads",
          "choose space, which space, links from other apps, panel, ask",
          keys=("links_ask",), parent="spaces"),
    _have("note.spaceGradient", "spaces", "The colour or gradient of a space",
          "Always there with spaces: the menu of the space, Colour, one colour or a gradient",
          "gradient, theme, colour, color, tint, grain, arc", kind=NOTE, find_only=True),
    _have("pins.keep", "pins", "Pins keep their page",
          "Closing a pin puts it down, and it wakes on the page it was pinned at",
          "pinned tabs, go home, reset pin", keys=("pins_go_home",)),
    _have("note.sharedpins", "pins", "Show pins in every space",
          "The pins of the first space show at the top of all spaces",
          "favorites, shared pins", keys=("pins_everywhere",)),
    _have("pins.list", "pins", "Pinned rows",
          "Pins as rows under the squares, and Clear over the rest. Right-click a pin: Show as Row",
          "arc, pinned", parent="tabs.layout", keys=("pins_list",)),
    _have("pins.folders", "pins", "Folders in pinned rows",
          "Pinned rows in folders, folders in folders, as in Arc",
          "arc, folder, folders, nested, subfolder, pinned folder, organise, organize, "
          "live folder, feed, rss, atom", parent="pins.list", keys=("pins_folders",)),
    _have("pins.commandNewTab", "pins", "Ctrl-click on a pin opens a new tab",
          "Opens a tab at the site of the pin, or moves a wandered page to loose tabs",
          "command click, ctrl click, pinned, arc, selection, multi select", keys=("pins_command_new_tab",)),
    _have("pins.linksNewTab", "pins", "Links from pinned tabs open in a new tab",
          "A link clicked in a pin opens beside the loose tabs, and the pin stays on its page",
          "pinned, pinned folder, links, new tab, arc, pin stays, open links", keys=("pins_links_new_tab",)),
    _have("note.pinback", "pins", "A pin number again goes back",
          "Always there: press the Ctrl number of a pin again to go back",
          "ctrl 1, toggle", kind=NOTE, find_only=True),
    _have("newtab.floating", "opening", "New tab in a floating field",
          "Super+T raises the address field over the page",
          "command bar, new tab, spotlight", kind=NOTE, find_only=True),
    _have("field.window", "opening", "The field in the middle of the window",
          "The field of a new tab and Ctrl+L is centred on the window and higher up",
          "command bar, spotlight, centre, center, position, arc, zen", keys=("field_window",)),
    _have("newtab.recent", "opening", "Recent places in the new tab",
          "Before you type, the field lists the last three places you went",
          "recent, history, suggestions, last visited", keys=("newtab_recent",)),
    _have("newtab.arc", "opening", "The new tab finds your open tabs",
          "As you type, an open tab or a pin that matches is picked, and Enter goes to it",
          "arc, open tabs, switch tab, pins, tab search", keys=("newtab_arc",)),
    _have("commandbar", "opening", "Address bar commands",
          "\"settings\" or \"new tab\" alone in the address field goes there",
          "commands, command palette", keys=("commandbar",)),
    _have("start.fresh", "opening", "Restore the last session",
          "Open the tabs of the last session at start",
          "restore, session, startup", keys=("restore_session",)),

    # Passwords
    _have("passwords.open", "passwords", "Your passwords",
          "Stored in the system keyring. Shortcut: Ctrl+Alt+L", "keyring, saved passwords"),
    _have("passwords.save", "passwords", "Offer to save passwords",
          "Asks after a sign-in worked. The browser never fills a field by itself",
          "save password", keys=("passwords_enabled",)),
    _have("passwords.fill", "passwords", "Fill in sign-ins",
          "Click a sign-in box and your accounts for the site hang from it",
          "autofill, login", keys=("passwords_fill",)),
    _have("passwords.never", "passwords", "Sites where the browser does not offer to save",
          "Remove a site to let the browser ask about it again",
          "never save, refuse", keys=("password_never",), kind=WIDE),

    # Privacy
    _have("shield", "blocking", "Block ads and trackers",
          "Third parties whose only job is to watch", "adblock, ad blocker, ads, shield",
          keys=("shield_enabled",)),
    _have("shield.paused", "blocking", "Sites where the shield is paused",
          "Remove a site to turn the shield on there again",
          "paused, shield, ad blocker", keys=("shield_paused_hosts",), kind=WIDE),
    _have("sites.keep", "blocking", "Prevent cross-site tracking",
          "Intelligent tracking prevention of WebKit. Private tabs keep it on",
          "itp, cookies, tracking", keys=("sites_keep",)),
    _have("privacy.clickIDs", "blocking", "Remove click trackers from links",
          "gclid, fbclid and the like go before the page loads. Private tabs always",
          "gclid, fbclid, click id, link tracking, tracking parameters", keys=("privacy_click_ids",)),
    _have("privacy.popups", "blocking", "Sites that may open pop-ups",
          "Other sites need a click on the page first. Also in the menu of the settings button",
          "popup, pop-up, blocked, allow, exceptions", keys=("popups_allowed",)),
    _have("privacy.gpc", "blocking", "Tell sites not to sell or share your data",
          "Global Privacy Control: a value in every page (navigator.globalPrivacyControl), and a header on the pages that the browser opens itself, not on links or reloads. Private tabs always",
          "gpc, do not sell, do not track, dnt, global privacy control", keys=("privacy_gpc",)),
    _have("privacy.httpsFirst", "blocking", "Try HTTPS first",
          "An http:// page loads over HTTPS where the site has it",
          "https, https only, https first, secure, upgrade, http", keys=("privacy_https_first",)),
    _have("notifications.ask", "permissions", "Let sites ask to send notifications",
          "Only a site that you allow reaches your notifications",
          "notifications, alerts, push", keys=("notifications_ask",)),
    _have("privacy.forget", "permissions", "Camera, microphone, location and notifications",
          "What each site was allowed or refused",
          "permissions, camera, microphone, location, reset", keys=("permissions",),
          kind=WIDE),
    _have("clear.history", "clear", "History", "Every address you have been to",
          "clear history"),
    _have("clear.cookies", "clear", "Cookies and site data",
          "Signs you out of every site. Removes storage and caches too",
          "cookies, sign out, clear data"),
    _have("clear.cache", "clear", "Cache", "Only what was fetched to draw pages",
          "clear cache, empty caches, cache storage", keys=()),
    _have("clear.hidden", "clear", "Hidden elements", "Remove all your hide-element rules",
          "hide element, rules"),
    _have("privacy.proxy", "network", "Proxy",
          "Send web traffic through a proxy server. Local names go direct. A proxy with a sign-in is not supported", "proxy, socks, http proxy, vpn",
          kind=WIDE, keys=("privacy_proxy", "privacy_proxy_host", "privacy_proxy_port")),

    # Extensions
    _have("extensions.none", "extensions", "Extensions",
          "WebKitGTK has no support for browser extensions, so none can be installed",
          "extension, add-on, addon, plugin, chrome, firefox", kind=NOTE,
          pill="Not available"),

    # Keyboard and mouse
    _have("links.peek", "mouse", "Peek at a link",
          "Hold this key and click a link to preview it in a card",
          "preview, shift click, alt click, peek, alt shift, alt ctrl", keys=("peek_modifier",)),
    _have("links.peek.stays", "mouse", "Peek stays with its tab",
          "Another tab hides it, and coming back shows it",
          "peek, keep peek, switch tabs", parent="links.peek", keys=("links_peek_stays",)),
    _have("links.optionSplit", "mouse", "Alt-click a link opens it in Split View",
          "Its page beside the one you are reading. Turn on Split View first. Alt then does not peek",
          "option click, alt click, split, side by side, link, open beside", keys=("links_option_split",)),
    _have("autoscroll", "mouse", "Scroll with the middle button",
          "Click the wheel, then move the mouse to scroll, as on Windows",
          "middle click, autoscroll, wheel", keys=("autoscroll",)),
    _have("wheel.smooth", "mouse", "Smooth scrolling with a mouse wheel",
          "Each notch of the wheel glides over a few frames, in place of jumping",
          "smooth scrolling, mouse wheel, notch, jumpy, choppy", keys=("wheel_smooth",)),
    _have("swipe.history", "mouse", "Hold a swipe to pick from history",
          "Right-click Back or Forward to pick a page from the history of the tab",
          "gesture, trackpad, back", keys=("swipe_history",)),
    _have("note.switcher", "mouse", "Keys in the tab switcher",
          "Always there: Ctrl+W closes a tab while the switcher is up",
          "ctrl tab, switcher", kind=NOTE, find_only=True),
    _have("launcher.on", "anywhere", "Open the address field from any app",
          "A command that you bind to a key in Hyprland or your compositor. It raises the browser with the address field. The browser does not change your compositor files",
          "spotlight, launcher, global, hotkey, shortcut, quick search, anywhere, hyprland", keys=()),
    _have("launcher.little", "anywhere", "Open in a small window",
          "Enter opens the page in a small window over the app you are in",
          "little window, small window, quick look", parent="launcher.on",
          keys=("launcher_little",)),
    _have("shortcuts.table", "shortcuts", "Keys",
          "Every key of the browser. Click a key to change it",
          "keyboard, keys, hotkeys, shortcuts", keys=("shortcut_keys",), kind=WIDE),

    # About
    _have("about.version", "info", "cruxx browser", "Version, credit and privacy",
          "version, update, credit, telemetry", kind=WIDE),
    _have("about.folders", "info", "Data folders", "Where the browser keeps its files",
          "data, config, cache, folder, path", kind=WIDE),
    _have("about.feedback", "updates", "Found something wrong?",
          "Opens the page where you can report a problem", "bug, feedback, report", keys=()),
    _have("about.notes", "updates", "What is new",
          "The notes of each version, newest first", "release notes, changelog", keys=()),
    _todo("bench", "developer", "Let a script drive the browser",
          "A local socket for testing. Optional, for developers",
          "automation, script, developer"),
)

_BY_ID = {item.id: item for item in ITEMS}


def item(ident):
    return _BY_ID.get(ident)


def items_in(group_id, include_todo=False, include_find_only=False):
    """Return the rows of a group in page order."""
    return [i for i in ITEMS if i.group == group_id
            and (include_todo or not i.todo)
            and (include_find_only or not i.find_only)]


def visible_groups(page_id):
    """Return the groups of a page that have at least one row to show."""
    return [g for g in groups_of(page_id) if items_in(g.id)]


# ---- finding ----

def _haystack(it):
    grp = group(it.group)
    parts = [it.title, it.detail, grp.title if grp else "", page_title(it.page)]
    parts.extend(it.words)
    parts.extend(it.keys)
    return " ".join(parts).lower()


_HAYS = {}


def _sought(it):
    """Return (haystack, first letters of its words) of IT. Kept for the next key."""
    cached = _HAYS.get(id(it))
    if cached is None:
        hay = _haystack(it)
        cached = (hay, frozenset(w[0] for w in hay.replace(",", " ").split()))
        _HAYS[id(it)] = cached
    return cached


def find(typed, include_todo=False):
    """Return the rows that match TYPED, in the order of the pages and groups.

    Every word that was typed must be in the title, the detail, the group, the
    page, the other words or the keys of the row. A word of one letter must
    start a word of the row (a lone "d" was in nearly every row). Rows that
    are not ready (todo) do not show unless INCLUDE_TODO is true.
    Upstream: SettingsIndex.swift, commit fdc3d95.
    """
    words = (typed or "").lower().split()
    if not words:
        return []
    page_order = {p: n for n, p in enumerate(PAGE_IDS)}
    group_order = {g.id: n for n, g in enumerate(GROUPS)}
    found = []
    for position, it in enumerate(ITEMS):
        if it.todo and not include_todo:
            continue
        hay, starts = _sought(it)
        if all((word in starts) if len(word) == 1 else (word in hay) for word in words):
            found.append((page_order.get(it.page, 0), group_order.get(it.group, 0),
                          position, it))
    found.sort(key=lambda entry: entry[:3])
    return [entry[3] for entry in found]


def result_counts(found):
    """Return a dict page id -> number of rows in FOUND (rows that are not notes)."""
    counts = {}
    for it in found:
        counts[it.page] = counts.get(it.page, 0) + 1
    return counts


# ---- parents ----

# Rows whose parent counts by another rule than "the parent switch is on".
# Each rule takes the settings dict.
def _rule_dusk(settings):
    return settings.get("look", "system") != "light"


def _rule_front(settings):
    return settings.get("tabs_new_place", "next") == "next"


def _rule_custom(settings):
    return settings.get("engine", "duckduckgo") == "custom"


def _rule_mail(settings):
    return settings.get("mail_webmail", "none") != "none"


def _rule_peek(settings):
    return settings.get("peek_modifier", "alt") != "off"


def _rule_split(settings):
    return bool(settings.get("split_enabled", False))


RULES = {
    "links.peek.stays": _rule_peek,
    "links.optionSplit": _rule_split,
    "pages.dusk": _rule_dusk,
    "tabs.frontBeside": _rule_front,
    "mail.default": _rule_mail,
    "search.custom": _rule_custom,
}

NEEDS = {
    "links.peek.stays": "Only with a peek key chosen",
    "links.optionSplit": "Only with Split View turned on",
    "pages.dusk": "Only while the look is not Light",
    "tabs.frontBeside": "Only with New tab position on After current",
    "mail.default": "Only with a webmail chosen for email links",
    "search.custom": "Only with Search with set to your own address",
    "tabs.sleep.pinned": "Only while tabs sleep",
}


def applies(it, settings):
    """Return True if row IT means something with the SETTINGS (a dict).

    A row with a parent counts while its parent counts and the parent is on.
    A parent that has no setting yet (a todo row) does not hide its children.
    """
    rule = RULES.get(it.id)
    if rule is not None and not rule(settings):
        return False
    if it.parent is None:
        return True
    parent = item(it.parent)
    if parent is None:
        return True
    if not applies(parent, settings):
        return False
    if rule is not None:
        return True
    for key in parent.keys[:1]:
        if key in settings:
            return bool(settings[key])
    return True


def needs(it):
    """Return the short text for a row that does not apply now."""
    if it.id in NEEDS:
        return NEEDS[it.id]
    parent = item(it.parent) if it.parent else None
    if parent is not None:
        return "Only with %s on" % parent.title
    return ""
