"""Pure rules for the player row at the foot of the column. No Gtk here.

The row shows the newest tab that makes a sound out of sight, with its pause
and play. Upstream: Player.swift:84-110 (Browser.player and Browser.heard).
"""


class Sounding:
    """The tabs that make sound, the newest last. Upstream: Browser.swift:209."""

    def __init__(self):
        self.order = []

    def heard(self, tab, noisy, stilled):
        """A tab's sound started or stopped, or the player paused it.

        Started, it is the newest. Quiet and not paused from the player, it
        has nothing to show. Upstream: Player.swift:101-110 (Browser.heard).
        """
        if noisy:
            if self.order and self.order[-1] is tab:
                return
            self.order = [t for t in self.order if t is not tab]
            self.order.append(tab)
        elif not stilled:
            self.order = [t for t in self.order if t is not tab]

    def forget(self, tab):
        self.order = [t for t in self.order if t is not tab]

    def pick(self, in_row, shown, enabled=True, column=True):
        """Return the tab the player is for, or None.

        The newest to make a sound, of the tabs IN_ROW that are not in SHOWN
        and not floating. Nil with the switch off or with no column of titles.
        Upstream: Player.swift:84-95 (Browser.player).
        """
        if not enabled or not column:
            return None
        for tab in reversed(self.order):
            if tab not in shown and not tab.floating and tab in in_row:
                return tab
        return None
