"""Pure rules for the column variants. No Gtk here.

The column can hide until the pointer reaches the window edge, narrow to a
strip of icons, and be dragged to a new width. The tab row can show how far
the page is read. Each rule is a small function or class that a test can run
without a display.
"""

# Width of the column, in px, with its divider line.
DEFAULT_WIDTH = 232
MIN_WIDTH = 52
MAX_WIDTH = 420
# The strip of icons has the least width.
ICON_WIDTH = MIN_WIDTH
# A column that is dragged narrower than this becomes the strip of icons.
SNAP_BELOW = 100

# The pointer must stay this close to the window edge to bring the column out.
EDGE_PX = 6
SHOW_MS = 150
HIDE_MS = 400


def clean_width(value):
    """Return VALUE as a column width (an int in range), or None if it is not valid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(min(MAX_WIDTH, max(MIN_WIDTH, round(value))))


def resolve_width(raw, narrow_on):
    """Return (width, icons) for a column that was dragged to RAW px.

    With NARROW_ON, a width under SNAP_BELOW gives the strip of icons.
    """
    width = clean_width(raw)
    if width is None:
        width = DEFAULT_WIDTH
    if narrow_on and width < SNAP_BELOW:
        return ICON_WIDTH, True
    return width, width <= ICON_WIDTH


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
