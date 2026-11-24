import types
import unittest

from cruxx_browser import popups, bookmarkbar, downloadbutton, sitesearch, tabswitch


def tab(active, pinned=False):
    return types.SimpleNamespace(last_active=active, pinned=pinned)


class RingTest(unittest.TestCase):
    def test_previous_second(self):
        cur, prev, newer, old = tab(5), tab(4), tab(9), tab(1)
        ring = tabswitch.ring_order([old, newer, prev, cur], cur, prev, False, False)
        self.assertEqual(ring, [cur, prev, newer, old])

    def test_behind_first(self):
        cur, prev, newer = tab(5), tab(4), tab(9)
        ring = tabswitch.ring_order([newer, prev, cur], cur, prev, True, False)
        self.assertEqual(ring, [cur, newer, prev])

    def test_leaves_out_pins(self):
        cur, pin = tab(5), tab(4, True)
        self.assertEqual(tabswitch.ring_order([cur, pin], cur, None, False, True), [cur])
        pinned_cur = tab(5, True)
        self.assertEqual(tabswitch.ring_order([pinned_cur], pinned_cur, None, False, True),
                         [pinned_cur])


class KeywordTest(unittest.TestCase):
    def test_accepts(self):
        self.assertTrue(sitesearch.accepts("https://a.com/s?q=%s"))
        self.assertFalse(sitesearch.accepts("https://%s.com/"))
        self.assertFalse(sitesearch.accepts("https://a.com/%s%s"))
        self.assertFalse(sitesearch.accepts("ftp://a.com/%s"))
        self.assertFalse(sitesearch.accepts("https://u@%s/"))

    def test_match(self):
        words = [{"keyword": "ex", "template": "https://e.com/?q=%s"}]
        self.assertEqual(sitesearch.match("EX a b", words), ("https://e.com/?q=%s", "a b"))
        self.assertIsNone(sitesearch.match("ex", words))
        self.assertIsNone(sitesearch.match("ex  ", words))
        self.assertIn("youtube", sitesearch.match("yt cats", [])[0])

    def test_clean(self):
        good = [{"keyword": "a", "template": "https://e.com/%s"}]
        self.assertEqual(sitesearch.clean_keywords(good), good)
        self.assertIsNone(sitesearch.clean_keywords(good + good))
        self.assertIsNone(sitesearch.clean_keywords([{"keyword": "a b", "template": "https://e.com/%s"}]))
        self.assertIsNone(sitesearch.clean_keywords("x"))

    def test_sites(self):
        self.assertEqual(sitesearch.sites_for("red")[0][0], "Reddit")
        self.assertEqual(sitesearch.sites_for(""), [])


class PopupTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(popups.clean_hosts(["WWW.Example.com", "example.com"]), ["example.com"])
        self.assertIsNone(popups.clean_hosts(["a b"]))
        self.assertIsNone(popups.clean_hosts(["a/b"]))
        self.assertIsNone(popups.clean_hosts("x"))
        self.assertTrue(popups.allowed("www.a.com", ["a.com"]))
        self.assertFalse(popups.allowed("", ["a.com"]))


class MiscTest(unittest.TestCase):
    def test_button_state(self):
        run = {"done": False, "failed": False, "progress": 0.5}
        self.assertEqual(downloadbutton.button_state([run], False), (True, "50%"))
        done = dict(run, done=True)
        self.assertEqual(downloadbutton.button_state([done], False), (False, ""))
        self.assertEqual(downloadbutton.button_state([], True), (True, ""))

    def test_bar_place(self):
        self.assertEqual(bookmarkbar.bar_place({}), "off")
        self.assertEqual(bookmarkbar.bar_place({"bookmarks_bar": True}), "bar")
        self.assertEqual(bookmarkbar.bar_place({"bookmarks_bar": True, "bookmarks_side": True}), "side")
        self.assertEqual(bookmarkbar.bar_place({"bookmarks_side": True}), "off")


if __name__ == "__main__":
    unittest.main()
