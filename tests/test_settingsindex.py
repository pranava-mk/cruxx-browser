import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cruxx_browser import settingsindex as index, store  # noqa: E402


class StructureTest(unittest.TestCase):
    def test_pages_in_upstream_order(self):
        self.assertEqual(index.PAGE_TITLES, (
            "General", "Appearance", "Themes", "Tabs", "Browsing", "Spaces & Pins",
            "Passwords", "Privacy", "Extensions", "Keyboard & Mouse", "About"))

    def test_ids_are_unique(self):
        ids = [i.id for i in index.ITEMS]
        self.assertEqual(len(ids), len(set(ids)))
        groups = [g.id for g in index.GROUPS]
        self.assertEqual(len(groups), len(set(groups)))

    def test_every_item_has_a_group_and_every_group_a_page(self):
        for it in index.ITEMS:
            with self.subTest(item=it.id):
                self.assertIsNotNone(index.group(it.group))
                self.assertIn(it.kind, index.KINDS)
        for grp in index.GROUPS:
            with self.subTest(group=grp.id):
                self.assertIn(grp.page, index.PAGE_IDS)

    def test_parents_exist_and_are_not_cycles(self):
        for it in index.ITEMS:
            if it.parent is None:
                continue
            with self.subTest(item=it.id):
                self.assertIsNotNone(index.item(it.parent))
                seen = {it.id}
                node = index.item(it.parent)
                while node is not None:
                    self.assertNotIn(node.id, seen)
                    seen.add(node.id)
                    node = index.item(node.parent) if node.parent else None

    def test_keys_of_ready_items_are_store_defaults(self):
        for it in index.ITEMS:
            if it.todo:
                continue
            for key in it.keys:
                with self.subTest(item=it.id, key=key):
                    self.assertIn(key, store.DEFAULT_SETTINGS)

    def test_every_default_setting_has_a_row(self):
        # Lists of data that other code owns have no row.
        used = {key for it in index.ITEMS for key in it.keys} | {"keep_awake_hosts", "zoom_by_host", "sidebar_width"}
        for key in store.DEFAULT_SETTINGS:
            with self.subTest(key=key):
                self.assertIn(key, used)

    def test_page_names(self):
        self.assertEqual(index.page_named("Shortcuts"), "keyboard")
        self.assertEqual(index.page_named("Keyboard & Mouse"), "keyboard")
        self.assertEqual(index.page_named("downloads"), "general")
        self.assertEqual(index.page_named("Spaces & Pins"), "spaces")
        self.assertEqual(index.page_named("themes"), "themes")
        self.assertIsNone(index.page_named("nothing"))
        self.assertIsNone(index.page_named(None))


class FindTest(unittest.TestCase):
    def ids(self, text, **kw):
        return [i.id for i in index.find(text, **kw)]

    def test_empty_finds_nothing(self):
        self.assertEqual(index.find(""), [])
        self.assertEqual(index.find("   "), [])

    def test_title_detail_and_words(self):
        self.assertIn("shield", self.ids("adblock"))
        self.assertIn("search.engine", self.ids("duckduckgo"))
        self.assertIn("motion.instant", self.ids("reduce motion"))
        self.assertIn("tabs.sleep", self.ids("RAM"))

    def test_all_words_must_match(self):
        self.assertIn("motion.instant", self.ids("animations instant"))
        self.assertEqual(self.ids("animations zzzzqq"), [])

    def test_group_and_page_names_match(self):
        self.assertIn("clear.history", self.ids("clear"))
        self.assertIn("passwords.save", self.ids("passwords"))

    def test_todo_rows_do_not_show_unless_asked(self):
        self.assertNotIn("sync", self.ids("syncthing"))
        self.assertIn("sync", self.ids("syncthing", include_todo=True))
        self.assertIn("quit.confirm", self.ids("quit"))

    def test_order_follows_pages(self):
        pages = [i.page for i in index.find("s", include_todo=True)]
        order = [index.PAGE_IDS.index(p) for p in pages]
        self.assertEqual(order, sorted(order))

    def test_counts(self):
        counts = index.result_counts(index.find("tab"))
        self.assertTrue(counts)
        self.assertTrue(all(page in index.PAGE_IDS for page in counts))


class ParentTest(unittest.TestCase):
    def test_child_hides_with_parent_off(self):
        child = index.item("tabs.sleep.pinned")
        self.assertTrue(index.applies(child, {"sleep_after_min": 30}))
        self.assertFalse(index.applies(child, {"sleep_after_min": 0}))
        self.assertTrue(index.needs(child))

    def test_parent_without_a_setting_does_not_hide(self):
        self.assertTrue(index.applies(index.item("spaces.buttons"), {}))

    def test_special_rules(self):
        dusk = index.item("pages.dusk")
        self.assertFalse(index.applies(dusk, {"look": "light"}))
        self.assertTrue(index.applies(dusk, {"look": "dark"}))
        mail = index.item("mail.default")
        self.assertFalse(index.applies(mail, {"mail_webmail": "none"}))
        self.assertTrue(index.applies(mail, {"mail_webmail": "gmail"}))

    def test_grandchild_follows_grandparent(self):
        self.assertFalse(index.applies(index.item("pages.dusk"), {"look": "light"}))
        # layout.cardsFullScreen has parent layout.cards, whose parent is tabs.layout.
        child = index.item("layout.cardsFullScreen")
        self.assertTrue(index.applies(child, {}))
        self.assertFalse(index.applies(child, {"layout_cards": False}))


if __name__ == "__main__":
    unittest.main()
