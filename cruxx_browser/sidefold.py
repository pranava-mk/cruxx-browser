"""Pure rules for the column variants. No Gtk here.

The column can hide until the pointer reaches the window edge, narrow to a
strip of icons, and be dragged to a new width. The tab row can show how far
the page is read. Each rule is a small function or class that a test can run
without a display.
"""

# Width of the column, in px, with its divider line.
# Upstream: Design.swift:251-256 (Metrics.side, sideMin, narrowLine, sideMax).
DEFAULT_WIDTH = 232
MIN_WIDTH = 176
MAX_WIDTH = 440
# The strip of icons has a fixed width. Upstream: SideIcons.swift:22 (iconColumn).
ICON_WIDTH = 52
# A column that is dragged narrower than this becomes the strip of icons.
NARROW_LINE = 200
# Dragged out of the strip, the drag starts this far short of the line, so a
# short pull brings the titles back. Upstream: Side.swift:168 (stripPull).
STRIP_PULL = 24

# The pointer must stay this close to the window edge to bring the column out.
# Upstream: Fold.swift:376 (Fold.edge, 6) is for a column that Ctrl+S folded.
# For a column that is hidden for good the band is wider: Fold.swift:382
# (Fold.hiddenEdge, 28). This setting is the second case.
EDGE_PX = 28
# The pointer must rest this long on the edge. Upstream: Fold.swift:409
# (Fold.columnDwell, 0.05 s).
SHOW_MS = 50
# The column goes back in after this grace. Upstream: Fold.swift:393
# (Fold.grace, 0.065 s).
HIDE_MS = 65


def clean_width(value):
    """Return VALUE as a column width (an int in range), or None if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(min(MAX_WIDTH, max(MIN_WIDTH, round(value))))


def resolve_width(raw, narrow_on):
    """Return (width, icons) for a column that was dragged to RAW px.

    Upstream: Side.swift:174-178 (SideBar.held). With NARROW_ON, a width under
    NARROW_LINE gives the strip of icons.
    """
    if clean_width(raw) is None:
        raw = DEFAULT_WIDTH
    if narrow_on and raw < NARROW_LINE:
        return ICON_WIDTH, True
    return clean_width(raw), False


def pins_per_line(width, pad, tile, gap):
    """Return how many pinned tiles fit in one line of a column WIDTH px wide."""
    return max(1, (width - 2 * pad + gap) // (tile + gap))


def clean_fraction(value):
    """Return VALUE as a read fraction from 0 to 1, or None if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return min(1.0, max(0.0, float(value)))


def reading_fraction(y, ceiling):
    """Return the read fraction for a page at Y px of CEILING px, or None if not valid.

    Upstream: Tab.swift:1646-1655 (Tab.scrolled): the fraction is in hundredths.
    """
    if clean_fraction(y) is None or clean_fraction(ceiling) is None:
        return None
    if y != y or ceiling != ceiling or abs(y) == float("inf") or abs(ceiling) == float("inf"):
        return None
    if not ceiling > 0:
        return 0.0
    return round(min(1.0, max(0.0, y / ceiling)) * 100) / 100


class EdgeHover:
    """The rules for a column that hides until the pointer reaches the edge.

    The window tells where the pointer is with moved(): "away", "edge" (within
    EDGE_PX of the window edge) or "column" (on the column that shows). The
    answer says what the caller does with its one-shot timer:
    "arm_show", "arm_hide", "cancel" or None. When the timer ends, the caller
    calls fire(). It gives "show", "hide" or None. No timer runs while the
    pointer is away from the edge and the column is hidden.
    """

    def __init__(self):
        self.shown = False
        self.pending = None

    def moved(self, where):
        if not self.shown:
            if where == "edge":
                if self.pending != "show":
                    self.pending = "show"
                    return "arm_show"
                return None
            if self.pending == "show":
                self.pending = None
                return "cancel"
            return None
        if where == "column":
            if self.pending == "hide":
                self.pending = None
                return "cancel"
            return None
        if self.pending != "hide":
            self.pending = "hide"
            return "arm_hide"
        return None

    def fire(self):
        """The timer ended. Return "show", "hide" or None."""
        action, self.pending = self.pending, None
        if action == "show" and not self.shown:
            self.shown = True
            return "show"
        if action == "hide" and self.shown:
            self.shown = False
            return "hide"
        return None

    def reset(self):
        """Forget all: the column is hidden and no timer is wanted."""
        self.shown = False
        self.pending = None


# Always-visible address entry: width in px (setting "address_width").
ADDRESS_MIN = 240
ADDRESS_MAX = 900
ADDRESS_DEFAULT = 420


def clean_address_width(value):
    """Return VALUE as an address width (an int in range), or None if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(min(ADDRESS_MAX, max(ADDRESS_MIN, round(value))))


def address_text(url):
    """Return URL as the entry shows it: no scheme, no "www.", no lone slash at the end."""
    text = url or ""
    if text == "about:blank":
        return ""
    for scheme in ("https://", "http://"):
        if text.lower().startswith(scheme):
            text = text[len(scheme):]
            break
    if text.startswith("www."):
        text = text[4:]
    if text.endswith("/") and text.count("/") == 1:
        text = text[:-1]
    return text


# One door of the helm row is 26 wide with 4 of air. Upstream: Side.swift:2762, Side.swift:200.
DOOR = 26 + 4


def doors_fit(width, helm_doors, pad=10, doors=2):
    """Return True if DOORS more doors fit in the helm row of a column WIDTH wide.

    HELM_DOORS is the number of doors that the row has already (fold, back,
    forward, reload). The bookmarks and downloads doors go up only where they
    fit; a column too narrow keeps them out. Upstream: Side.swift:205-207
    (doorsUp) and Side.swift:195-197 (folds).
    """
    return width - 2 * pad - helm_doors * DOOR >= doors * DOOR
