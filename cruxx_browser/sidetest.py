"""Hidden test driver for the column variants and the toolbar buttons
(--test-action sidebar-variants, toolbar-left).

It drives Window methods and checks the state. It sends no input events.
It serves pages from 127.0.0.1. It exits 0 if all is right and 4 if a check fails.
"""

import logging

from . import sidefold
from .pintest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("sidebar-variants", "toolbar-left")


class Driver(BaseDriver):
    fail_code = 4

    @staticmethod
    def allocated(widget, test):
        """Return a wait function: true when TEST says yes to the width WIDGET asks for.

        The width that a widget asks for is exact at once. The width that it gets
        needs a frame, and a window on a hidden workspace may get none.
        """
        return lambda: test(widget.get_preferred_width()[1])

    def run_sidebar_variants(self):
        win = self.win
        strip = win.strip
        win.set_option("reduce_motion", True)
        yield self.loaded(win.active, self.page("start"))
        yield self.settled
        yield self.allocated(strip.side, lambda w: w > 200)
        # Fold to icons: the column narrows and does not hide.
        win.set_option("sidebar_fold_icons", True)
        pin = win.open_tab(self.page("a"), pinned=True)
        yield self.loaded(pin, self.page("a"))
        yield self.settled
        win.toggle_strip()
        check(strip.folded and strip.icons and win.strip_visible, "fold did not make icons")
        yield self.allocated(strip.side, lambda w: 0 < w < 80)
        rows = [w for w in strip.items.values() if hasattr(w, "label")]
        check(rows and all(not row.label.get_visible() for row in rows), "titles still show")
        check(strip.pins_flow.get_max_children_per_line() == 1, "pins are not in one column")
        win.toggle_strip()
        check(not strip.folded and not strip.icons, "second toggle did not restore")
        yield self.allocated(strip.side, lambda w: w > 200)
        check(all(row.label.get_visible() for row in rows), "titles did not come back")
        win.set_option("sidebar_fold_icons", False)
        # Snap: pulled under 200 px (upstream narrowLine), the column becomes the strip.
        win.set_option("sidebar_narrow_icons", True)
        strip.drag_to(150)
        check(strip.icons and strip.width == sidefold.ICON_WIDTH, "no snap under 200")
        strip.drag_to(260)
        check(not strip.icons and strip.width == 260, "no width at 260")
        strip.end_drag()
        check(win.store.settings["sidebar_width"] == 260, "width was not kept")
        yield self.allocated(strip.side, lambda w: 250 < w < 270)
        win.set_option("sidebar_narrow_icons", False)
        win.set_option("sidebar_width", sidefold.DEFAULT_WIDTH)
        strip.apply_column()
        yield self.allocated(strip.side, lambda w: w > 200)
        # Buttons: back is grey on the first page and ready after a second page.
        helm = strip.side_helm
        check(helm.get_visible() and helm.back.get_visible(), "back button missing")
        check(not helm.back.get_sensitive(), "back is ready on the first page")
        check(not helm.forward.get_sensitive(), "forward is ready on the first page")
        win.select_tab(win.tabs[0])
        yield self.settled
        first = win.active
        first.load(self.page("b"))
        yield self.loaded(first, self.page("b"))
        yield lambda: helm.back.get_sensitive()
        check(helm.reload.get_child().kind == "reload", "reload shows stop after the load")
        win.set_option("helm_reload_hidden", True)
        check(not helm.reload.get_visible() and helm.back.get_visible(), "hide reload failed")
        win.set_option("helm_reload_hidden", False)
        win.set_option("sidebar_fold_button", True)
        check(helm.fold.get_visible(), "fold button missing")
        # Under the column: the space button hides.
        win.set_option("foot_profile_hidden", True)
        yield self.settled
        check(not strip.spacebar.get_visible(), "space button still shows")
        win.set_option("foot_profile_hidden", False)
        yield self.settled
        check(strip.spacebar.get_visible(), "space button did not come back")
        # How far you have read: the row of the tab fills as the page scrolls.
        win.set_option("tabs_reading", True)
        tall = win.open_tab(self.page("tall"))
        yield self.loaded(tall, self.page("tall"))
        yield self.settled
        # A window on a hidden workspace draws no frames, so the page sends no scroll
        # events. Ask the script for the number now: it is the same path.
        tall.run_in_world("window.scrollTo(0, document.documentElement.scrollHeight);"
                          "window.__cruxxRead.set(true)")
        yield lambda: tall.read_fraction > 0.9
        row = strip.items[tall]
        check(row.fraction > 0.9, "the row does not show the fraction")
        # A column that hides: the page takes the whole window.
        win.set_option("sidebar_hides", True)
        check(not win.strip_visible and strip.left.get_parent() is win.edge_overlay,
              "the column is not over the page")
        check(strip.left not in win.root.get_children(), "the column takes room")
        yield self.allocated(strip.left, lambda w: w == 0)
        check(win._hover_src == 0, "a timer runs with the pointer away")
        check(win.edge_watching(), "the edge is not watched")
        win._on_edge_motion(None, 2, 300)
        check(win.hover.pending == "show", "edge did not arm")
        win._on_hover_timer()
        check(strip.visible and win.hover.shown, "the column did not come out")
        check(not win.edge_watching(), "the edge is still watched with the column out")
        win.hover.moved("away")
        win._on_hover_timer()
        check(not strip.visible, "the column did not go back")
        yield self.allocated(strip.left, lambda w: w == 0)
        # Ctrl+S pins it open: it takes room again.
        win.toggle_strip()
        check(win.strip_visible and strip.left.get_parent() is win.root, "pin did not seat")
        yield self.allocated(strip.left, lambda w: w > 200)
        win.toggle_strip()
        check(not win.strip_visible and strip.left.get_parent() is win.edge_overlay,
              "unpin did not free the page")
        win.set_option("sidebar_hides", False)
        check(win.strip_visible and strip.left.get_parent() is win.root, "off did not restore")
        yield self.allocated(strip.left, lambda w: w > 200)
        # Final state for a shot: icons, buttons and the fill.
        win.set_option("sidebar_fold_icons", True)
        win.select_tab(tall)
        yield self.settled

    def run_toolbar_left(self):
        win = self.win
        strip = win.strip
        yield self.loaded(win.active, self.page("start"))
        win.set_side("top")
        win.set_option("toolbar_left", True)
        yield self.settled
        kids = strip.top_inner.get_children()
        check(kids.index(strip.top_helm) < kids.index(strip.top_pager),
              "buttons are not before the tabs")
        check(strip.top_helm.get_visible() and strip.top_helm.back.get_visible(),
              "buttons do not show")
        win.set_option("toolbar_left", False)
        kids = strip.top_inner.get_children()
        check(kids.index(strip.top_helm) > kids.index(strip.top_pager),
              "buttons did not go to the right")
        win.set_option("toolbar_left", True)
        win.set_option("sidebar_fold_button", True)
        check(strip.top_helm.fold.get_visible(), "no fold button in the strip")
        yield self.settled
