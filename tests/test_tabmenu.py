import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import tabmenu  # noqa: E402


class Item:
    def __init__(self, name, pinned=False):
        self.name = name
        self.pinned = pinned

    def __repr__(self):
        return self.name


def state(**changes):
    base = {
        "pinned": False, "wandered": False, "private": False, "pinnable": True,
        "can_rehome": False, "can_move": True, "in_split": False, "can_split": True,
        "has_url": True, "muted": False, "can_sleep": True, "awake_item": False,
        "side": "left", "can_close_others": True, "can_close_below": True,
    }
    base.update(changes)
    return base


def labels(**changes):
    return [(label, enabled) for key, label, enabled in tabmenu.items(state(**changes))
            if key]


def names(**changes):
    return [label for label, _on in labels(**changes)]


class MenuModelTest(unittest.TestCase):
    def test_loose_tab_order(self):
        self.assertEqual(names(), [
            "Pin", "Move to Space", "Open in Split View", "Rename", "Duplicate",
            "Site Information…", "Copy Address", "Copy as Markdown Link",
            "Copy Clean Link", "Mute Tab", "Put to Sleep", "Close Tab",
            "Close Other Tabs", "Close Tabs Below"])

    def test_separators(self):
        keys = [key for key, _l, _e in tabmenu.items(state())]
        self.assertEqual(keys.count(None), 2)
        self.assertIsNone(keys[keys.index("split") + 1])
        self.assertIsNone(keys[keys.index("close") - 1])

    def test_pin_items(self):
        out = names(pinned=True, wandered=True)
        self.assertEqual(out[:3], ["Back to Pinned Page",
                                   "Replace Pinned Page with Current URL", "Unpin"])
        self.assertNotIn("Pin", out)

    def test_pin_at_home_has_no_back(self):
        self.assertNotIn("Back to Pinned Page", names(pinned=True))

    def test_rehome_off_at_home(self):
        self.assertIn(("Replace Pinned Page with Current URL", False),
                      labels(pinned=True, can_rehome=False))

    def test_private_cannot_pin(self):
        self.assertIn(("Pin", False), labels(private=True))
        self.assertIn(("Pin", True), labels())

    def test_split_items(self):
        out = names(in_split=True)
        self.assertIn("Swap Pages", out)
        self.assertIn("Separate Split Tabs", out)
        self.assertIn("Close Both Pages", out)
        self.assertNotIn("Open in Split View", out)

    def test_split_off_when_no_partner(self):
        self.assertIn(("Open in Split View", False), labels(can_split=False))

    def test_mute_label(self):
        self.assertIn("Unmute Tab", names(muted=True))
        self.assertNotIn("Mute Tab", names(muted=True))

    def test_sleep_off(self):
        self.assertIn(("Put to Sleep", False), labels(can_sleep=False))

    def test_awake_item_only_when_asked(self):
        self.assertNotIn("Keep This Site Awake", names())
        self.assertIn("Keep This Site Awake", names(awake_item=True))

    def test_below_label_by_side(self):
        self.assertIn("Close Tabs Below", names(side="left"))
        self.assertIn("Close Tabs to the Right", names(side="top"))

    def test_url_items_off_for_blank(self):
        out = dict(labels(has_url=False))
        for label in ("Duplicate", "Copy Address", "Copy as Markdown Link",
                      "Copy Clean Link"):
            self.assertFalse(out[label])
        self.assertTrue(out["Rename"])

    def test_move_hidden(self):
        self.assertNotIn("Move to Space", names(can_move=False))


class MarkdownTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(tabmenu.markdown_link("Home", "https://a.example/"),
                         "[Home](https://a.example/)")

    def test_brackets_and_paren_in_title(self):
        self.assertEqual(tabmenu.markdown_link("a ] b [ c ) d", "https://a.example/"),
                         "[a \\] b \\[ c \\) d](https://a.example/)")

    def test_backslash_first(self):
        self.assertEqual(tabmenu.markdown_link("a\\]", "https://a.example/"),
                         "[a\\\\\\]](https://a.example/)")

    def test_paren_in_address(self):
        self.assertEqual(tabmenu.markdown_link("W", "https://a.example/x_(y)"),
                         "[W](https://a.example/x_%28y%29)")

    def test_empty_title_uses_address(self):
        self.assertEqual(tabmenu.markdown_link("", "https://a.example/"),
                         "[https://a.example/](https://a.example/)")


class CloseSelectionTest(unittest.TestCase):
    def setUp(self):
        self.p = Item("p", True)
        self.a, self.b, self.c, self.d = (Item(n) for n in "abcd")
        self.tabs = [self.p, self.a, self.b, self.c, self.d]

    def test_others_keep_pins_and_tab(self):
        self.assertEqual(tabmenu.others_to_close(self.tabs, self.b), [self.a, self.c, self.d])

    def test_others_keep_partner(self):
        self.assertEqual(tabmenu.others_to_close(self.tabs, self.b, self.c), [self.a, self.d])

    def test_others_none(self):
        self.assertEqual(tabmenu.others_to_close([self.p, self.a], self.a), [])

    def test_below(self):
        self.assertEqual(tabmenu.tabs_below(self.tabs, self.b), [self.c, self.d])

    def test_below_last(self):
        self.assertEqual(tabmenu.tabs_below(self.tabs, self.d), [])

    def test_below_split_keeps_both(self):
        self.assertEqual(tabmenu.tabs_below(self.tabs, self.a, self.b), [self.c, self.d])

    def test_below_pin_skips_pins(self):
        pin2 = Item("q", True)
        tabs = [self.p, pin2, self.a]
        self.assertEqual(tabmenu.tabs_below(tabs, self.p), [self.a])

    def test_below_unknown_tab(self):
        self.assertEqual(tabmenu.tabs_below(self.tabs, Item("z")), [])


if __name__ == "__main__":
    unittest.main()
