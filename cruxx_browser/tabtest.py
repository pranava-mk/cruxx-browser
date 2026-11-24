"""Hidden test driver for the tab menu (--test-action tab-menu, tab-mute,
tab-move, tab-split, tab-close, blank-field, address-commands).

It drives Window methods and checks the state. It serves pages from 127.0.0.1.
It exits 0 if all is right and 5 if a check fails.
"""

import logging

from . import tabmenu
from .pintest import Driver as BaseDriver
from .pintest import check

log = logging.getLogger(__name__)
ACTIONS = ("tab-menu", "tab-mute", "tab-move", "tab-split", "tab-close", "blank-field",
           "address-commands")


class Driver(BaseDriver):
    def labels(self, tab):
        """Return the labels of the menu of TAB that are on, from the menu model."""
        entries = tabmenu.items(self.win.menu_state(tab))
        return {label: enabled for key, label, enabled in entries if key}

    def open_page(self, name, **kwargs):
        tab = self.win.open_tab(self.page(name), **kwargs)
        return tab

    # tab-menu: the Gtk menu has the items of the model, in order
    def run_tab_menu(self):
        win = self.win
        one = self.open_page("a")
        yield self.loaded(one, self.page("a"))
        two = self.open_page("b")
        yield self.loaded(two, self.page("b"))
        win.select_tab(one)
        win.new_space("Other")
        win.switch_space(0)
        for tab in (one, two):
            menu = win.build_tab_menu(tab)
            shown = [item for item in menu.get_children()]
            entries = tabmenu.items(win.menu_state(tab))
            check(len(shown) == len(entries), "menu item count differs from the model")
            for item, (key, label, enabled) in zip(shown, entries):
                if key is None:
                    check(item.get_label() is None or item.get_label() == "" or
                          type(item).__name__ == "SeparatorMenuItem", "separator is wrong")
                    continue
                check(item.get_label() == label, "label %r is wrong" % label)
                check(item.get_sensitive() == enabled, "%r enabled is wrong" % label)
                if key == "move":
                    sub = item.get_submenu().get_children()
                    names = [i.get_label() for i in sub if i.get_label()]
                    check(names == ["Other", "New Space…"], "move menu: %r" % names)
            menu.destroy()
        labels = self.labels(one)
        check(labels["Put to Sleep"] is False, "the active tab can sleep")
        check(labels["Open in Split View"] is True, "split is not offered")
        check(labels["Close Tabs Below"] is True, "close below is off")
        pin = self.open_page("c", pinned=True)
        yield self.loaded(pin, self.page("c"))
        labels = self.labels(pin)
        check("Unpin" in labels and "Pin" not in labels, "pin menu is wrong")
        check(labels["Open in Split View"] is False, "a pin can split")
        pin.load(self.page("a"))
        yield self.loaded(pin, self.page("a"))
        labels = self.labels(pin)
        check("Back to Pinned Page" in labels, "wandered pin has no way home")
        check(labels["Replace Pinned Page with Current URL"], "rehome is off")
        win.pin_rehome(pin)
        check(pin.home == self.page("a") and not pin.wandered, "rehome did not work")
        private = win.open_tab(private=True)
        check(self.labels(private)["Pin"] is False, "a private tab can be pinned")
        yield self.settled

    # tab-mute: mute state stays through sleep and wake
    def run_tab_mute(self):
        win = self.win
        tab = self.open_page("a")
        yield self.loaded(tab, self.page("a"))
        other = self.open_page("b")
        yield self.loaded(other, self.page("b"))
        check(self.labels(tab)["Mute Tab"] is True, "no Mute Tab")
        win.toggle_mute(tab)
        check(tab.muted and tab.view.get_is_muted(), "view is not muted")
        check("Unmute Tab" in self.labels(tab), "label did not change")
        yield self.settled
        row = win.strip.items[tab]
        check(row.audio.get_visible() and row.audio_glyph.get_visible()
              and row.audio_glyph.kind == "speaker-muted",
              "no crossed speaker on the row")
        win.sleep_tab(tab)
        check(tab.asleep and tab.muted, "sleep lost the mute state")
        win.select_tab(tab)
        check(tab.view is not None and tab.view.get_is_muted(), "wake lost the mute")
        yield self.loaded(tab, self.page("a"))
        win.toggle_mute(tab)
        check(not tab.muted and not tab.view.get_is_muted(), "unmute failed")
        yield self.settled
        check(not win.strip.items[tab].audio.get_visible()
              or win.strip.items[tab].audio_glyph.kind == "speaker",
              "speaker still crossed")
        win.toggle_mute(other)
        yield self.settled

    # tab-move: the view follows the sign-in store of the new space
    def run_tab_move(self):
        win = self.win
        home = win.space
        tab = self.open_page("a")
        yield self.loaded(tab, self.page("a"))
        own = win.new_space("Own", "", 2, False)
        same = win.new_space("Same", "", 1, True)
        win.switch_space(0)
        # A move to a space with the same store keeps the view.
        view = tab.view
        keep = self.open_page("b")
        yield self.loaded(keep, self.page("b"))
        check(win.move_to_space(tab, win.spaces.index(same)), "move refused")
        check(tab not in home.tabs and tab in same.tabs, "tab is in the wrong space")
        check(tab.view is view, "same store: the view was recreated")
        check(win.move_to_space(tab, 0), "move back refused")
        # A move to a space with its own store recreates the view there.
        win.select_tab(tab)
        check(win.move_to_space(tab, win.spaces.index(own)), "move to own refused")
        check(tab in own.tabs and tab not in home.tabs, "tab did not move")
        check(tab.asleep and tab.stored_url == self.page("a"),
              "view stayed on the wrong store")
        check(win.active is not tab and win.active in win.tabs, "no active tab left")
        win.switch_space(win.spaces.index(own))
        win.select_tab(tab)
        check(tab.view.get_context() is win.space_ctxs[own.id], "view is on the wrong store")
        yield self.loaded(tab, self.page("a"))
        # And back to the main store.
        win.switch_space(0)
        check(win.move_to_space(tab, 0), "move home refused")
        check(tab.asleep, "view stayed on the own store")
        win.select_tab(tab)
        check(tab.view.get_context() is win.persistent_ctx, "main store view is wrong")
        yield self.loaded(tab, self.page("a"))
        # A private tab keeps its ephemeral context and its view.
        private = win.open_tab(self.page("c"), private=True)
        yield self.loaded(private, self.page("c"))
        pview = private.view
        check(win.move_to_space(private, win.spaces.index(own)), "private move refused")
        check(private.view is pview and pview.get_context() is win.ephemeral_ctx,
              "private view lost its context")
        win.move_to_space(private, 0)
        # A pin moves as a pin.
        pin = self.open_page("b", pinned=True)
        yield self.loaded(pin, self.page("b"))
        check(win.move_to_space(pin, win.spaces.index(same)), "pin move refused")
        check(pin.pinned and pin in same.tabs, "pin did not stay a pin")
        # A tab in a split leaves the split first.
        win.switch_space(0)
        win.set_option("split_enabled", True)
        one = self.open_page("a")
        yield self.loaded(one, self.page("a"))
        two = self.open_page("b")
        yield self.loaded(two, self.page("b"))
        check(win.open_in_split(one), "split refused")
        check(win.split_of(one) is not None, "no split")
        check(win.move_to_space(one, win.spaces.index(same)), "split tab move refused")
        check(win.split_of(one) is None and win.split_of(two) is None, "split stayed")
        check(win.active in win.tabs, "active tab is gone")
        win.delete_space(win.spaces.index(own), confirm=False)
        yield self.settled

    # tab-split: open in split, swap, separate, close both, drag zone
    def run_tab_split(self):
        win = self.win
        win.set_option("split_enabled", False)
        one = self.open_page("a")
        yield self.loaded(one, self.page("a"))
        two = self.open_page("b")
        yield self.loaded(two, self.page("b"))
        pin = self.open_page("c", pinned=True)
        yield self.loaded(pin, self.page("c"))
        win.select_tab(two)
        check(self.labels(two)["Open in Split View"] is True, "split not offered")
        check(not win.can_drop_on_page(pin), "a pin can be dropped")
        # The drag zone shows with Split View off.
        check(win.can_drop_on_page(one), "drop is not allowed")
        win.drag_begin(one)
        check(win.dropzone.get_visible(), "no drop zone with split off")
        win.drag_end()
        check(not win.dropzone.get_visible(), "drop zone stays")
        # A drop turns Split View on and pairs the tab with the active one.
        win.dragging = None
        check(win.drop_on_page(one), "drop did not split")
        check(win.split_on(), "drop did not turn Split View on")
        split = win.split_of(one)
        check(split is not None and win.split_of(two) is split, "pair is wrong")
        labels = self.labels(one)
        check("Swap Pages" in labels and "Separate Split Tabs" in labels
              and "Close Both Pages" in labels and "Open in Split View" not in labels,
              "split menu is wrong")
        yield self.settled
        first = split.a
        check(win.swap_split(one), "swap refused")
        check(split.b is first and win.split_of(one) is split, "swap did not swap")
        check(win.tabs.index(split.a) + 1 == win.tabs.index(split.b), "pair is not together")
        check(one.view.get_parent() is not None and two.view.get_parent() is not None,
              "a view lost its pane")
        check(win.separate_split(one), "separate refused")
        check(win.split_of(one) is None and win.split_of(two) is None, "pair stayed")
        # The active tab: pairs with the next loose tab.
        win.select_tab(one)
        partner = win.split_partner(one)
        check(partner is not None and not partner.pinned, "no partner for the active tab")
        check(win.open_in_split(one) and win.split_of(one) is not None, "active split failed")
        count = len(win.tabs)
        check(win.close_split(one), "close both refused")
        check(len(win.tabs) <= count - 2 + 1, "both pages did not close")
        check(win.split_of(one) is None, "pair stayed")
        yield self.settled

    # tab-close: close others and close below leave the pins
    def run_tab_close(self):
        win = self.win
        # This test counts on new tabs at the end of the row.
        win.set_option("tabs_new_place", "end")
        first = win.tabs[0]
        pin = self.open_page("a", pinned=True)
        yield self.loaded(pin, self.page("a"))
        win.close_tab(first)
        tabs = []
        for name in ("b", "c", "a", "b"):
            tabs.append(self.open_page(name, background=True))
        win.select_tab(tabs[1])
        check(self.labels(tabs[1])["Close Tabs Below"] is True, "close below off")
        check(self.labels(tabs[3])["Close Tabs Below"] is False, "close below on at the end")
        win.close_below(tabs[1])
        check(win.tabs == [pin, tabs[0], tabs[1]], "close below left %r" % win.tabs)
        win.close_others(tabs[1])
        check(win.tabs == [pin, tabs[1]] and win.active is tabs[1],
              "close others left %r" % win.tabs)
        check(self.labels(tabs[1])["Close Other Tabs"] is False, "close others still on")
        win.close_tab(pin)
        check(pin in win.tabs and pin.asleep, "close tab removed a pin")
        yield self.settled

    # blank-field: every path to a blank active tab shows the address field
    def field_open(self, why):
        win = self.win
        check(win.active is not None and win._is_blank(win.active), "%s: tab is not blank" % why)
        check(win.prompt.is_open(), "%s: no address field" % why)

    def run_blank_field(self):
        win = self.win
        page = self.open_page("a")
        yield self.loaded(page, self.page("a"))
        check(not win.prompt.is_open(), "field open over a page")
        # A new tab.
        blank = win.open_tab()
        self.field_open("new tab")
        # Select a page, then the blank tab: click, number key, cycle.
        win.select_tab(page)
        check(not win.prompt.is_open(), "field stays over a page")
        win.select_tab(blank)
        self.field_open("select_tab")
        win.select_tab(page)
        win.jump(win.tabs.index(blank) + 1)
        self.field_open("jump")
        win.select_tab(page)
        win.cycle(win.tabs.index(blank) - win.tabs.index(page))
        self.field_open("cycle")
        # Escape on a blank tab keeps the field (upstream: the field is the tab).
        win.prompt.entry.set_text("abc")
        win._escape()
        self.field_open("escape")
        check(win.prompt.entry.get_text() == "", "escape did not clear the text")
        # A switch to a space with a blank tab, and to an empty space.
        win.new_space("Two")
        self.field_open("new space")
        win.switch_space(0)
        self.field_open("switch to blank")
        win.select_tab(page)
        win.switch_space(1)
        self.field_open("switch to a blank space")
        win.switch_space(0)
        # Close the active page tab and land on a blank tab.
        win.select_tab(page)
        win.close_tab(page)
        self.field_open("close")
        # Put down a pin: the previous tab is blank.
        pin = self.open_page("b", pinned=True)
        yield self.loaded(pin, self.page("b"))
        win.select_tab(blank)
        win.select_tab(pin)
        check(not win.prompt.is_open(), "field open over a pin")
        win.close_tab(pin)
        self.field_open("put down")
        # A tab in a pair has no field. A floating tab has none.
        win.hide_prompts()
        win.set_option("split_enabled", True)
        win.split_current()
        # split_current opens a fresh partner and its field on purpose.
        win.hide_prompts()
        check(win.split_of(win.active) is not None, "no split")
        win.show_field_if_blank()
        check(not win.prompt.is_open(), "field opened in a pair")
        # A page tab never gets the field.
        other = self.open_page("c")
        yield self.loaded(other, self.page("c"))
        check(not win.prompt.is_open(), "field over a loaded tab")
        yield self.settled

    # address-commands: typed words give command rows, Enter runs the first row
    def type_words(self, text):
        win = self.win
        win.focus_omnibox()
        win.prompt.entry.set_text(text)
        return win.prompt.rows

    def run_address_commands(self):
        win = self.win
        win.set_option("reduce_motion", True)
        for text, section in (("themes", "Themes"), ("pass", "Passwords"),
                              ("set them", "Themes"), ("about", "About"),
                              ("privacy", "Privacy"), ("shortcuts", "Keyboard & Mouse"),
                              ("tabs", "Tabs"), ("general", "General")):
            rows = self.type_words(text)
            check(rows and rows[0].offer["kind"] == "command", "%r: no command first" % text)
            check(win.prompt.picked == 0, "%r: first row is not picked" % text)
            for row in rows:
                check(row.offer["kind"] in ("command", "search", "go", "history", "bookmark"),
                      "%r: row of a remote kind" % text)
            win.prompt.activate_picked()
            settings = win._settings_win
            check(settings is not None, "%r: no settings window" % text)
            check(settings.stack.get_visible_child_name() == section,
                  "%r: wrong section %r" % (text, settings.stack.get_visible_child_name()))
            settings.destroy()
            yield None
        rows = self.type_words("hello world")
        check(rows[0].offer["kind"] == "search" and len(rows) == 1,
              "a plain search has extra rows")
        rows = self.type_words("bookmarks")
        check(rows[0].offer["method"] == "_toggle_bookmarks", "no bookmarks command")
        win.prompt.activate_picked()
        check(win.panel.is_open(), "bookmarks panel did not open")
        win.panel.close()
        win.show_field_if_blank()
        self.type_words("set them")
        yield self.settled
