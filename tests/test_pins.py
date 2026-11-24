import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import pins, spaces, store  # noqa: E402


class Item:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


class SamePageTest(unittest.TestCase):
    def test_fragment_is_ignored(self):
        self.assertTrue(pins.same_page("https://a.example/x", "https://a.example/x#top"))

    def test_trailing_slash_is_ignored(self):
        self.assertTrue(pins.same_page("https://a.example", "https://a.example/"))

    def test_query_counts(self):
        self.assertFalse(pins.same_page("https://a.example/x?a=1", "https://a.example/x?a=2"))

    def test_other_path(self):
        self.assertFalse(pins.same_page("https://a.example/x", "https://a.example/y"))

    def test_empty_is_never_same(self):
        self.assertFalse(pins.same_page("", ""))
        self.assertFalse(pins.same_page("https://a.example", None))

    def test_wandered(self):
        home = "https://a.example/"
        self.assertFalse(pins.wandered(home, "https://a.example/#x"))
        self.assertTrue(pins.wandered(home, "https://b.example/"))
        # No home or no page: nothing to compare.
        self.assertFalse(pins.wandered("", "https://b.example/"))
        self.assertFalse(pins.wandered(home, ""))


class PutDownNextTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c, self.d = (Item(n) for n in "abcd")
        self.tabs = [self.a, self.b, self.c, self.d]

    def test_previous_wins(self):
        self.assertIs(pins.put_down_next(self.tabs, self.b, self.d), self.d)

    def test_next_when_no_previous(self):
        self.assertIs(pins.put_down_next(self.tabs, self.b, None), self.c)

    def test_before_when_last(self):
        self.assertIs(pins.put_down_next(self.tabs, self.d, None), self.c)

    def test_previous_gone(self):
        self.assertIs(pins.put_down_next(self.tabs, self.b, Item("x")), self.c)

    def test_previous_is_the_tab(self):
        self.assertIs(pins.put_down_next(self.tabs, self.b, self.b), self.c)

    def test_only_tab(self):
        self.assertIsNone(pins.put_down_next([self.a], self.a, None))

    def test_tab_not_listed(self):
        self.assertIsNone(pins.put_down_next(self.tabs, Item("x"), self.a))


class CleanTest(unittest.TestCase):
    def test_home_checks(self):
        self.assertEqual(pins.clean_home("https://a.example/"), "https://a.example/")
        self.assertEqual(pins.clean_home("javascript:alert(1)"), "")
        self.assertEqual(pins.clean_home("file:///etc/passwd"), "")
        self.assertEqual(pins.clean_home(5), "")
        self.assertEqual(pins.clean_home("https://a.example/" + "x" * pins.URL_MAX), "")

    def test_title(self):
        self.assertEqual(pins.clean_pin_title("  a   b "), "a b")
        self.assertEqual(len(pins.clean_pin_title("x" * 500)), pins.TITLE_MAX)
        self.assertEqual(pins.clean_pin_title(None), "")

    def test_v2_pin_takes_url_as_home(self):
        row = pins.clean_pin_row({"url": "https://a.example/", "pinned": True})
        self.assertEqual(row["home"], "https://a.example/")
        self.assertEqual(row["pin_title"], "")

    def test_bad_home_falls_back_to_url(self):
        row = pins.clean_pin_row({"url": "https://a.example/", "pinned": True,
                                  "home": "javascript:1", "pin_title": 7})
        self.assertEqual(row["home"], "https://a.example/")
        self.assertEqual(row["pin_title"], "")

    def test_loose_tab_has_no_pin_data(self):
        row = pins.clean_pin_row({"url": "https://a.example/", "pinned": False,
                                  "home": "https://b.example/", "pin_title": "x"})
        self.assertEqual((row["home"], row["pin_title"]), ("", ""))


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keys = ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")
        old = {k: os.environ.get(k) for k in keys}
        for key, name in zip(keys, "dck"):
            os.environ[key] = os.path.join(self.tmp.name, name)

        def restore():
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.addCleanup(restore)

    def load(self, raw):
        data = store.data_dir()
        os.makedirs(data, mode=0o700, exist_ok=True)
        with open(os.path.join(data, "session.json"), "w") as handle:
            json.dump(raw, handle)
        return store.Store(read_only=True).load_session()

    def test_version(self):
        self.assertEqual(spaces.SESSION_VERSION, 3)

    def test_migrate_v2(self):
        session = self.load({"version": 2, "spaces": [{"name": "Home", "tabs": [
            {"url": "https://a.example/x", "title": "A", "pinned": True, "custom_title": ""},
            {"url": "https://b.example/", "title": "B", "pinned": False, "custom_title": ""},
        ]}]})
        rows = session["tabs"]
        self.assertEqual(rows[0]["home"], "https://a.example/x")
        self.assertEqual(rows[0]["pin_title"], "")
        self.assertEqual(rows[1]["home"], "")

    def test_v3_round_trip(self):
        session = self.load({"version": 3, "spaces": [{"name": "Home", "tabs": [
            {"url": "https://a.example/other", "title": "A", "pinned": True,
             "custom_title": "", "home": "https://a.example/", "pin_title": "Mail"},
        ]}]})
        row = session["tabs"][0]
        self.assertEqual(row["home"], "https://a.example/")
        self.assertEqual(row["pin_title"], "Mail")

    def test_validate(self):
        session = self.load({"version": 3, "spaces": [{"name": "Home", "tabs": [
            {"url": "https://a.example/", "title": "A", "pinned": True, "custom_title": "",
             "home": "javascript:alert(1)", "pin_title": ["x"]},
            {"url": "https://b.example/", "title": "B", "pinned": True, "custom_title": "",
             "home": "https://b.example/" + "x" * 9000, "pin_title": "y" * 400},
            {"url": "https://c.example/", "title": "C", "pinned": True, "custom_title": "",
             "home": 5, "pin_title": None},
        ]}]})
        rows = session["tabs"]
        self.assertEqual(rows[0]["home"], "https://a.example/")
        self.assertEqual(rows[0]["pin_title"], "")
        self.assertEqual(rows[1]["home"], "https://b.example/")
        self.assertEqual(len(rows[1]["pin_title"]), pins.TITLE_MAX)
        self.assertEqual(rows[2]["home"], "https://c.example/")

    def test_settings_default_and_load(self):
        data = store.Store(read_only=True)
        self.assertIs(data.settings["pins_go_home"], True)
        self.assertIs(data.settings["pins_everywhere"], False)
        with self.assertRaises(ValueError):
            store.check_option("pins_go_home", "yes")
        self.assertIs(store.check_option("pins_everywhere", True), True)


if __name__ == "__main__":
    unittest.main()
