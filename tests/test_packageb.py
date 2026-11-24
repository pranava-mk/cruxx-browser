import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cruxx_browser import omnibox, settingsindex as index, store, tabplace  # noqa: E402


def tab(name, pinned=False):
    return SimpleNamespace(name=name, pinned=pinned)


class PlaceTest(unittest.TestCase):
    def setUp(self):
        self.p, self.a, self.b, self.c = tab("p", True), tab("a"), tab("b"), tab("c")
        self.tabs = [self.p, self.a, self.b, self.c]

    def test_next_goes_after_the_anchor(self):
        self.assertEqual(tabplace.insert_index(self.tabs, self.a, "next"), 2)

    def test_next_after_a_pin_goes_below_the_pins(self):
        self.assertEqual(tabplace.insert_index(self.tabs, self.p, "next"), 1)

    def test_top_and_end(self):
        self.assertEqual(tabplace.insert_index(self.tabs, self.b, "top"), 1)
        self.assertEqual(tabplace.insert_index(self.tabs, self.b, "end"), 4)

    def test_link_in_front(self):
        self.assertEqual(tabplace.insert_index(self.tabs, self.a, "next", True, False), 4)
        self.assertEqual(tabplace.insert_index(self.tabs, self.a, "next", True, True), 2)

    def test_anchor_not_in_list(self):
        self.assertEqual(tabplace.insert_index(self.tabs, tab("x"), "next"), 4)
        self.assertEqual(tabplace.insert_index([], None, "next"), 0)


class CloseTest(unittest.TestCase):
    def test_neighbour(self):
        a, b, c = tab("a"), tab("b"), tab("c")
        self.assertIs(tabplace.after_close([a, c], 1, None), c)
        self.assertIs(tabplace.after_close([a, b], 2, None), b)

    def test_go_back(self):
        a, b, c = tab("a"), tab("b"), tab("c")
        self.assertIs(tabplace.after_close([a, b, c], 1, a, go_back=True), a)
        self.assertIs(tabplace.after_close([a, b, c], 1, tab("gone"), go_back=True), b)

    def test_new_tab_after_last_loose(self):
        pin = tab("p", True)
        self.assertIsNone(tabplace.after_close([pin], 1, pin, new_after_last=True))
        self.assertIs(tabplace.after_close([pin], 1, pin), pin)
        self.assertIsNone(tabplace.after_close([], 0, None))

    def test_partner_wins(self):
        a, b = tab("a"), tab("b")
        self.assertIs(tabplace.after_close([a, b], 0, None, partner=b), b)


class OptionTest(unittest.TestCase):
    def test_download_folder(self):
        self.assertEqual(store.check_option("downloads_dir", ""), "")
        self.assertEqual(store.check_option("downloads_dir", "/tmp/x/../y"), "/tmp/y")
        for bad in ("relative", 3, "/a\0b", "/" + "x" * 5000, None):
            with self.assertRaises(ValueError):
                store.check_option("downloads_dir", bad)

    def test_custom_engine(self):
        self.assertEqual(store.check_option("search_custom", "https://a.b/s?q=%s"),
                         "https://a.b/s?q={q}")
        self.assertEqual(store.check_option("search_custom", "  "), "")
        for bad in ("ftp://a.b/{q}", "https://a.b/", "https://a.b/{q}{q}",
                    "javascript:{q}", "https://a b/{q}", 5):
            with self.assertRaises(ValueError):
                store.check_option("search_custom", bad)

    def test_choices_and_zoom(self):
        self.assertEqual(store.check_option("tabs_new_place", "top"), "top")
        self.assertEqual(store.check_option("search_shift", "off"), "off")
        self.assertEqual(store.check_option("page_zoom", 1.25), 1.25)
        for key, bad in (("tabs_new_place", "middle"), ("search_shift", "x"),
                         ("page_zoom", 1.33), ("page_zoom", True), ("tabs_lazy", 1)):
            with self.assertRaises(ValueError):
                store.check_option(key, bad)

    def test_bad_file_gives_defaults(self):
        with tempfile.TemporaryDirectory() as home:
            old = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = home
            try:
                os.makedirs(os.path.join(home, "cruxx-browser"))
                with open(os.path.join(home, "cruxx-browser", "settings.json"), "w") as f:
                    f.write('{"downloads_dir": "rel", "page_zoom": 9, "search_custom": "x",'
                            ' "tabs_new_place": 4, "tabs_address": "yes"}')
                data = store.Store(read_only=True)
            finally:
                if old is None:
                    del os.environ["XDG_CONFIG_HOME"]
                else:
                    os.environ["XDG_CONFIG_HOME"] = old
        self.assertEqual(data.settings["downloads_dir"], "")
        self.assertEqual(data.settings["page_zoom"], 1.0)
        self.assertEqual(data.settings["search_custom"], "")
        self.assertEqual(data.settings["tabs_new_place"], "next")
        self.assertIs(data.settings["tabs_address"], True)


class SearchTest(unittest.TestCase):
    def test_engines(self):
        self.assertIn("bing.com", omnibox.search_url("a b", "bing"))
        self.assertEqual(omnibox.search_url("a b", "custom", "https://x.y/?q={q}"),
                         "https://x.y/?q=a+b")
        self.assertIn("duckduckgo", omnibox.search_url("a", "custom", ""))

    def test_shift_engine(self):
        base = {"engine": "kagi", "search_shift": "off", "search_custom": ""}
        self.assertEqual(omnibox.engine_of(base, True)[0], "kagi")
        base["search_shift"] = "google"
        self.assertEqual(omnibox.engine_of(base, True)[0], "google")
        self.assertEqual(omnibox.engine_of(base)[0], "kagi")


class RowTest(unittest.TestCase):
    def test_rows_have_keys_that_exist(self):
        for ident in ("downloads.folder", "downloads.ask", "tabs.newPlace", "search.shift",
                      "search.custom", "pageZoom", "passwords.fill", "tabs.lazy"):
            it = index.item(ident)
            self.assertFalse(it.todo, ident)
            for key in it.keys:
                self.assertIn(key, store.DEFAULT_SETTINGS)

    def test_custom_row_needs_custom_engine(self):
        it = index.item("search.custom")
        self.assertFalse(index.applies(it, {"engine": "google"}))
        self.assertTrue(index.applies(it, {"engine": "custom"}))


class ControlNameTest(unittest.TestCase):
    def test_every_package_b_row_has_a_control(self):
        try:
            from cruxx_browser import settingswin
        except Exception as exc:  # no display or no Gtk
            self.skipTest(str(exc))
        for ident in ("downloads.folder", "tabs.newPlace", "search.shift", "search.custom",
                      "pageZoom"):
            method = "_c_" + ident.replace(".", "_")
            self.assertTrue(hasattr(settingswin.SettingsWindow, method), ident)


if __name__ == "__main__":
    unittest.main()
