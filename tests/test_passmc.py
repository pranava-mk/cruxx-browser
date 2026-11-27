import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cruxx_browser import player, settingsindex as index, sitesearch, store, tabplace  # noqa: E402


def tab(name, pinned=False, asleep=False, floating=False):
    return SimpleNamespace(name=name, pinned=pinned, asleep=asleep, floating=floating)


class BlankCloseTest(unittest.TestCase):
    def test_blank_goes_back_to_an_open_pin(self):
        pin = tab("p", True)
        self.assertIs(tabplace.after_close([pin], 1, pin, new_after_last=True, blank=True), pin)

    def test_blank_prefers_the_pin_seen_before(self):
        a, b = tab("a", True), tab("b", True)
        self.assertIs(tabplace.after_close([a, b], 2, b, blank=True), b)

    def test_blank_does_not_wake_a_pin_put_down(self):
        down, up = tab("d", True, asleep=True), tab("u", True)
        self.assertIs(tabplace.after_close([down, up], 2, down, blank=True), up)

    def test_blank_with_only_put_down_pins_does_not_loop(self):
        down = tab("d", True, asleep=True)
        self.assertIsNone(tabplace.after_close([down], 1, down, blank=True))
        self.assertEqual(tabplace.after_close([down], 1, down, blank=True, empty_closes=True),
                         tabplace.CLOSE_WINDOW)

    def test_blank_beside_loose_tabs_is_normal(self):
        a, b = tab("a"), tab("b")
        self.assertIs(tabplace.after_close([a, b], 0, None, blank=True), a)

    def test_go_back_skips_a_pin_put_down(self):
        down, a, b = tab("d", True, asleep=True), tab("a"), tab("b")
        self.assertIs(tabplace.after_close([down, a, b], 1, down, go_back=True), a)

    def test_loose_last_tab_still_makes_a_new_tab(self):
        pin = tab("p", True)
        self.assertIsNone(tabplace.after_close([pin], 1, pin, new_after_last=True))


class PlayerListTest(unittest.TestCase):
    def test_every_tab_out_of_sight_newest_first(self):
        a, b, c, seen = tab("a"), tab("b"), tab("c"), tab("s")
        s = player.Sounding()
        for t in (a, seen, b, c):
            s.heard(t, True, False)
        row = [a, b, c, seen]
        self.assertEqual(s.pick_all(row, [seen]), [c, b, a])
        self.assertIs(s.pick(row, [seen]), c)

    def test_floating_and_other_spaces_stay_out(self):
        a, f, away = tab("a"), tab("f", floating=True), tab("x")
        s = player.Sounding()
        for t in (a, f, away):
            s.heard(t, True, False)
        self.assertEqual(s.pick_all([a, f], []), [a])

    def test_off_and_no_column(self):
        a = tab("a")
        s = player.Sounding()
        s.heard(a, True, False)
        self.assertEqual(s.pick_all([a], [], enabled=False), [])
        self.assertEqual(s.pick_all([a], [], column=False), [])
        self.assertIsNone(s.pick([a], [], enabled=False))


class FindSettingTest(unittest.TestCase):
    def test_one_letter_starts_a_word(self):
        found = index.find("d")
        self.assertTrue(found)
        for item in found:
            words = index._sought(item)[1]
            self.assertIn("d", words)
        self.assertLess(len(found), len([i for i in index.ITEMS if not i.todo]))

    def test_words_still_match_inside(self):
        self.assertTrue(index.find("loading line"))
        self.assertTrue(any(i.id == "fold.loadingLine" for i in index.find("progress")))

    def test_empty_finds_nothing(self):
        self.assertEqual(index.find("  "), [])


class ShortcutAddressTest(unittest.TestCase):
    def test_scheme_is_added(self):
        self.assertEqual(sitesearch.address(" youtube.com/results?search_query=%s "),
                         "https://youtube.com/results?search_query=%s")

    def test_given_scheme_stays(self):
        self.assertEqual(sitesearch.address("http://a.test/?q=%s"), "http://a.test/?q=%s")
        self.assertEqual(sitesearch.address("ftp://a.test/%s"), "ftp://a.test/%s")

    def test_odd_start_stays(self):
        self.assertEqual(sitesearch.address("//a.test/%s"), "//a.test/%s")
        self.assertEqual(sitesearch.address(""), "")

    def test_problem_accepts_a_bare_site(self):
        self.assertIsNone(sitesearch.problem("yt", "youtube.com/results?q=%s", []))
        self.assertIsNotNone(sitesearch.problem("yt", "youtube.com/results", []))


class DefaultsTest(unittest.TestCase):
    def test_wheel_smooth_off(self):
        self.assertIs(store.DEFAULT_SETTINGS["wheel_smooth"], False)
        self.assertIs(store.DEFAULT_SETTINGS["fold_loading_line"], False)


if __name__ == "__main__":
    unittest.main()
