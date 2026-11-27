"""Pure rules for the player row at the foot of the column. No Gtk here.

The player has one row for each tab that makes a sound out of sight, the newest
first. Each row has its pause and play. Upstream: Player.swift:84-110 (Browser.player and Browser.heard).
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

    def pick_all(self, in_row, shown, enabled=True, column=True):
        """Return every tab the player is for, the newest first.

        The tabs IN_ROW that make a sound, are not in SHOWN and do not float.
        The list is empty with the switch off or with no column of titles.
        Upstream: Player.swift (Browser.players), commit 056958d.
        """
        if not enabled or not column:
            return []
        return [tab for tab in reversed(self.order)
                if tab not in shown and not tab.floating and tab in in_row]

    def pick(self, in_row, shown, enabled=True, column=True):
        """Return the newest tab the player is for, or None.

        Upstream: Player.swift:84-95 (Browser.player, the first of Browser.players).
        """
        tabs = self.pick_all(in_row, shown, enabled, column)
        return tabs[0] if tabs else None
