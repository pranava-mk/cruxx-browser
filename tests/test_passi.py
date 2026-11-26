import time
import unittest

from cruxx_browser import addressbar, capture, commands, histhold, newtab, settingsindex, sidefold, store


def tab(label, url, pinned=False, touched=0, front=False):
    return {"key": label, "label": label, "url": url, "pinned": pinned, "touched": touched,
            "front": front}


class FieldTest(unittest.TestCase):
    def test_window_spot(self):
        x, y, w = addressbar.field_spot((800, 600), (1000, 700), (200, 30), True, False)
        self.assertEqual((w, y), (560, 168 - 30))
        self.assertEqual(x + 200 + w // 2, 500)

    def test_page_spot(self):
        x, y, w = addressbar.field_spot((800, 600), (1000, 700), (200, 30), True, True)
        self.assertEqual((x, w), ((800 - 560) // 2, 560))
        self.assertEqual(y, (600 - addressbar.FIELD_HEIGHT) // 2 - addressbar.LIFT)


class TabOffersTest(unittest.TestCase):
    def test_rank_and_limits(self):
        tabs = [tab("Mail", "https://mail.test/", touched=1), tab("Maps", "https://maps.test/", touched=2),
                tab("Man page", "https://man.test/x", touched=3), tab("Mac", "https://mac.test/", touched=4),
                tab("Mab", "https://mab.test/", pinned=True), tab("Mad", "https://mad.test/", pinned=True),
                tab("Mae", "https://mae.test/", pinned=True),
                tab("Maf", "https://maf.test/", front=True), tab("Blank", "about:blank")]
        got = newtab.tab_offers("ma", tabs)
        self.assertEqual([o["label"] for o in got], ["Mac", "Man page", "Maps", "Mab", "Mad"])
        self.assertEqual(newtab.tab_offers("  ", tabs), [])

    def test_relevance(self):
        w = ["x"]
        self.assertEqual(newtab.relevance("Xray", "https://a.test", w, "x"), 3)
        self.assertEqual(newtab.relevance("Big x", "https://a.test", w, "x"), 2)
        self.assertEqual(newtab.relevance("Fox", "https://a.test", w, "x"), 0)
        self.assertEqual(newtab.relevance("Fox", "https://a.test", ["ox"], "ox"), 1)
        self.assertEqual(newtab.pretty("https://www.a.test/p"), "a.test/p")


class HistoryTest(unittest.TestCase):
    def test_stops(self):
        self.assertIsNone(histhold.stops([1], [], True))
        pages, picked = histhold.stops(list(range(12)), [], True)
        self.assertEqual((pages, picked), (list(range(4, 12)), 7))
        pages, picked = histhold.stops([], list(range(12)), False)
        self.assertEqual((pages, picked), (list(range(8)), 0))

    def test_climb(self):
        self.assertEqual(histhold.climb(0, -22, 3, 8), (4, 0, True))
        self.assertEqual(histhold.climb(0, 22, 0, 8), (0, -22, False))
        self.assertEqual(histhold.climb(0, 100, 7, 8, inverted=False)[0], 7)


class CaptureTest(unittest.TestCase):
    def test_name(self):
        when = time.struct_time((2026, 11, 17, 14, 3, 22, 0, 321, -1))
        self.assertEqual(capture.file_name("png", when), "Capture 2026-11-17 at 14.03.22.png")
        with self.assertRaises(ValueError):
            capture.file_name("exe")
        self.assertEqual(capture.with_extension("/a/b", "pdf"), "/a/b.pdf")
        self.assertEqual(capture.with_extension("/a/b.PDF", "pdf"), "/a/b.PDF")

    def test_fit(self):
        self.assertEqual(capture.fit(100, 50000), (100, 30000))
        self.assertEqual(capture.fit(4000, 30000), (4000, 16000))
        self.assertEqual(capture.fit(0, 5), (0, 0))


class RowsTest(unittest.TestCase):
    def test_store_and_rows(self):
        d = store.DEFAULT_SETTINGS
        self.assertTrue(d["commandbar"] and d["swipe_history"] and d["pages_capture"] and d["sites_keep"])
        self.assertFalse(d["field_window"] or d["newtab_arc"] or d["sidebar_doors_up"])
        for key in ("field_window", "newtab_arc", "commandbar", "swipe_history", "pages_capture",
                    "sites_keep", "sidebar_doors_up"):
            self.assertEqual(store.check_option(key, False), False)
            with self.assertRaises(ValueError):
                store.check_option(key, 1)
        for ident in ("field.window", "newtab.arc", "commandbar", "swipe.history", "sites.keep",
                      "sidebar.doorsUp", "pages.capture"):
            self.assertTrue(any(i.id == ident and i.keys for i in settingsindex.ITEMS), ident)

    def test_doors_fit(self):
        self.assertTrue(sidefold.doors_fit(232, 3))
        self.assertFalse(sidefold.doors_fit(176, 4))

    def test_capture_commands(self):
        names = [c["method"] for c in commands.COMMANDS]
        self.assertIn("capture_png", names)
        self.assertIn("capture_pdf", names)


if __name__ == "__main__":
    unittest.main()
