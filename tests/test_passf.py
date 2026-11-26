import json
import unittest

from cruxx_browser import sidefold, sleep, store, suggest, tabplace


def info(i, **kw):
    base = {"id": i, "selected": False, "last_active": 0, "playing": False,
            "downloading": False, "pinned": False, "blank": False, "named": False,
            "private": False}
    base.update(kw)
    return base


class CloseAfterTest(unittest.TestCase):
    def test_old_tab_closes(self):
        self.assertEqual(sleep.close_candidates([info(1)], 12 * 3600, 12), [1])

    def test_recent_tab_stays(self):
        self.assertEqual(sleep.close_candidates([info(1)], 12 * 3600 - 1, 12), [])

    def test_never(self):
        self.assertEqual(sleep.close_candidates([info(1)], 10 ** 9, 0), [])

    def test_stays(self):
        tabs = [info(1, selected=True), info(2, pinned=True), info(3, playing=True),
                info(4, downloading=True), info(5, blank=True), info(6, named=True),
                info(7, private=True), info(8)]
        self.assertEqual(sleep.close_candidates(tabs, 10 ** 9, 24), [8])

    def test_clean_hours(self):
        self.assertEqual([sleep.clean_close_hours(v) for v in (12, 24, 168, 720)], [12, 24, 168, 720])
        for bad in (True, 5, "12", None, -1, 1.5):
            self.assertEqual(sleep.clean_close_hours(bad), 0)


class SuggestTest(unittest.TestCase):
    def test_parse_good(self):
        body = json.dumps(["cat", ["cat", "cats", " cat food ", "cats", 5, "a\nb"]]).encode()
        self.assertEqual(suggest.parse(body, "cat"), ["cats", "cat food"])

    def test_parse_bad(self):
        for body in (b"", b"not json", b"{}", b"[]", b'["a"]', b'["a", "b"]', b'["a", {}]',
                     b'["a", [NaN]]', b"\xff\xfe", None, "text"):
            self.assertEqual(suggest.parse(body, "a"), [])

    def test_parse_too_big(self):
        words = ["w%d" % i for i in range(20000)]
        body = json.dumps(["a", words]).encode()
        self.assertGreater(len(body), suggest.MAX_REPLY)
        self.assertEqual(suggest.parse(body, "a"), [])

    def test_parse_limits(self):
        body = json.dumps(["a", ["x" * 201, "ok"] + ["w%d" % i for i in range(20)]]).encode()
        out = suggest.parse(body, "a")
        self.assertEqual(len(out), suggest.MAX_ROWS)
        self.assertNotIn("x" * 201, out)

    def test_sendable(self):
        for good in ("cat food", "how to tie a tie"):
            self.assertTrue(suggest.sendable(good), good)
        for bad in ("example.com", "http://x.org", "localhost:3000", "mailto:a@b.co", "/etc/passwd",
                    "~/x", "a@b.com", "abc123def456ghi", "192.168.0.1", "x" * 81, "", "a\nb",
                    "mailto:x"):
            self.assertFalse(suggest.sendable(bad), bad)

    def test_should_ask(self):
        on = {"search_suggest": True, "engine": "duckduckgo", "privacy_proxy": "system"}
        self.assertTrue(suggest.should_ask(on, "cats", False).startswith("https://duckduckgo.com/ac/?q=cats"))
        self.assertIsNone(suggest.should_ask(on, "cats", True))
        self.assertIsNone(suggest.should_ask(dict(on, search_suggest=False), "cats", False))
        self.assertIsNone(suggest.should_ask(dict(on, engine="custom"), "cats", False))
        self.assertIsNone(suggest.should_ask(dict(on, privacy_proxy="http"), "cats", False))
        self.assertIsNone(suggest.should_ask(on, "example.com", False))

    def test_endpoints_are_https(self):
        for url in suggest.ENDPOINTS.values():
            self.assertTrue(url.startswith("https://") and url.count("%s") == 1)


class SwipeBackTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(tabplace.back_closes(True, True, False))
        self.assertFalse(tabplace.back_closes(False, True, False))
        self.assertFalse(tabplace.back_closes(True, False, False))
        self.assertFalse(tabplace.back_closes(True, True, True))


class AddressTest(unittest.TestCase):
    def test_width_clamp(self):
        self.assertEqual(sidefold.clean_address_width(100), 240)
        self.assertEqual(sidefold.clean_address_width(5000), 900)
        self.assertEqual(sidefold.clean_address_width(420.4), 420)
        for bad in (True, "420", None, float("nan"), float("inf")):
            self.assertIsNone(sidefold.clean_address_width(bad))

    def test_text(self):
        self.assertEqual(sidefold.address_text("https://www.example.com/"), "example.com")
        self.assertEqual(sidefold.address_text("http://a.org/x/y?q=1"), "a.org/x/y?q=1")
        self.assertEqual(sidefold.address_text("about:blank"), "")
        self.assertEqual(sidefold.address_text(None), "")


class StoreTest(unittest.TestCase):
    def test_defaults(self):
        d = store.DEFAULT_SETTINGS
        self.assertEqual((d["tabs_close_after"], d["autoscroll"], d["notifications_ask"],
                          d["search_suggest"], d["tabs_swipe_back_closes"], d["layout_cards"],
                          d["layout_cards_full"], d["address_shown"], d["address_width"]),
                         (0, False, True, False, True, True, False, False, 420))

    def test_check_option(self):
        self.assertEqual(store.check_option("tabs_close_after", 168), 168)
        self.assertEqual(store.check_option("address_width", 600), 600)
        self.assertEqual(store.check_option("search_suggest", True), True)
        for key, bad in (("tabs_close_after", 7), ("tabs_close_after", True), ("tabs_close_after", "12"),
                         ("address_width", 100), ("address_width", True), ("address_width", 500.5),
                         ("autoscroll", 1), ("notifications_ask", "yes"), ("layout_cards", None)):
            with self.assertRaises(ValueError, msg=(key, bad)):
                store.check_option(key, bad)


if __name__ == "__main__":
    unittest.main()
