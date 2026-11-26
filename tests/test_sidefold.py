"""Tests for the column variants: edge hover, width snap, read fraction, store keys."""

import json
import os
import tempfile
import unittest
from unittest import mock

from cruxx_browser import settingsindex as index
from cruxx_browser import sidefold, store


class WidthTest(unittest.TestCase):
    def test_clean_width(self):
        self.assertEqual(sidefold.clean_width(232), 232)
        self.assertEqual(sidefold.clean_width(10), 176)
        self.assertEqual(sidefold.clean_width(9000), 440)
        self.assertEqual(sidefold.clean_width(200.4), 200)
        for bad in (None, "232", True, float("nan"), float("inf"), [1]):
            self.assertIsNone(sidefold.clean_width(bad))

    def test_snap_below_200(self):
        self.assertEqual(sidefold.resolve_width(199, True), (52, True))
        self.assertEqual(sidefold.resolve_width(60, True), (52, True))
        self.assertEqual(sidefold.resolve_width(200, True), (200, False))
        self.assertEqual(sidefold.resolve_width(300, True), (300, False))
        self.assertEqual(sidefold.resolve_width(900, True), (440, False))

    def test_no_snap_when_off(self):
        self.assertEqual(sidefold.resolve_width(190, False), (190, False))
        self.assertEqual(sidefold.resolve_width(5, False), (176, False))

    def test_bad_width_uses_default(self):
        self.assertEqual(sidefold.resolve_width("x", True), (232, False))

    def test_pins_per_line(self):
        self.assertEqual(sidefold.pins_per_line(232, 10, 34, 4), 5)
        self.assertEqual(sidefold.pins_per_line(52, 8, 34, 4), 1)
        self.assertEqual(sidefold.pins_per_line(10, 10, 34, 4), 1)


class FractionTest(unittest.TestCase):
    def test_good(self):
        self.assertEqual(sidefold.clean_fraction(0), 0.0)
        self.assertEqual(sidefold.clean_fraction(0.5), 0.5)
        self.assertEqual(sidefold.clean_fraction(1), 1.0)

    def test_clamped(self):
        self.assertEqual(sidefold.clean_fraction(-3), 0.0)
        self.assertEqual(sidefold.clean_fraction(7.5), 1.0)

    def test_bad(self):
        for bad in (None, "0.5", True, float("nan"), float("inf"), float("-inf"), {}):
            self.assertIsNone(sidefold.clean_fraction(bad))


class ReadingFractionTest(unittest.TestCase):
    def test_hundredths(self):
        self.assertEqual(sidefold.reading_fraction(500, 2000), 0.25)
        self.assertEqual(sidefold.reading_fraction(1, 3), 0.33)
        self.assertEqual(sidefold.reading_fraction(5000, 2000), 1.0)
        self.assertEqual(sidefold.reading_fraction(-5, 2000), 0.0)
        self.assertEqual(sidefold.reading_fraction(10, 0), 0.0)

    def test_bad(self):
        for bad in (None, "1", True, float("nan"), float("inf")):
            self.assertIsNone(sidefold.reading_fraction(bad, 100))
            self.assertIsNone(sidefold.reading_fraction(1, bad))


class EdgeHoverTest(unittest.TestCase):
    def test_edge_arms_show_once(self):
        hover = sidefold.EdgeHover()
        self.assertEqual(hover.moved("edge"), "arm_show")
        self.assertIsNone(hover.moved("edge"))
        self.assertEqual(hover.fire(), "show")
        self.assertTrue(hover.shown)

    def test_leaving_the_edge_cancels(self):
        hover = sidefold.EdgeHover()
        hover.moved("edge")
        self.assertEqual(hover.moved("away"), "cancel")
        self.assertIsNone(hover.fire())
        self.assertFalse(hover.shown)

    def test_away_with_nothing_armed_does_nothing(self):
        hover = sidefold.EdgeHover()
        self.assertIsNone(hover.moved("away"))
        self.assertIsNone(hover.moved("column"))
        self.assertIsNone(hover.pending)

    def test_leaving_the_column_arms_hide(self):
        hover = sidefold.EdgeHover()
        hover.moved("edge")
        hover.fire()
        self.assertIsNone(hover.moved("column"))
        self.assertEqual(hover.moved("away"), "arm_hide")
        self.assertIsNone(hover.moved("away"))
        self.assertEqual(hover.fire(), "hide")
        self.assertFalse(hover.shown)

    def test_return_to_the_column_cancels_hide(self):
        hover = sidefold.EdgeHover()
        hover.moved("edge")
        hover.fire()
        hover.moved("away")
        self.assertEqual(hover.moved("column"), "cancel")
        self.assertIsNone(hover.fire())
        self.assertTrue(hover.shown)

    def test_reset(self):
        hover = sidefold.EdgeHover()
        hover.moved("edge")
        hover.fire()
        hover.moved("away")
        hover.reset()
        self.assertFalse(hover.shown)
        self.assertIsNone(hover.pending)
        self.assertIsNone(hover.fire())

    def test_times(self):
        self.assertEqual(sidefold.EDGE_PX, 28)
        self.assertEqual(sidefold.SHOW_MS, 50)
        self.assertEqual(sidefold.HIDE_MS, 65)


class StoreKeysTest(unittest.TestCase):
    BOOLS = ("sidebar_hides", "sidebar_fold_icons", "sidebar_narrow_icons",
             "sidebar_fold_button", "helm_back_hidden", "helm_forward_hidden",
             "helm_reload_hidden", "toolbar_left", "foot_profile_hidden", "tabs_reading")

    def test_defaults(self):
        for key in self.BOOLS:
            self.assertIs(store.DEFAULT_SETTINGS[key], False, key)
        self.assertEqual(store.DEFAULT_SETTINGS["sidebar_width"], 232)

    def test_bool_validation(self):
        for key in self.BOOLS:
            self.assertIs(store.check_option(key, True), True)
            for bad in (1, "yes", None):
                with self.assertRaises(ValueError):
                    store.check_option(key, bad)

    def test_width_validation(self):
        self.assertEqual(store.check_option("sidebar_width", 300), 300)
        for bad in (10, 150, 441, 300.5, "150", True, None):
            with self.assertRaises(ValueError):
                store.check_option("sidebar_width", bad)

    def test_load_cleans_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_DATA_HOME": tmp + "/d", "XDG_CONFIG_HOME": tmp + "/c",
                   "XDG_CACHE_HOME": tmp + "/k"}
            with mock.patch.dict(os.environ, env):
                os.makedirs(store.config_dir(), exist_ok=True)
                path = os.path.join(store.config_dir(), "settings.json")
                with open(path, "w") as handle:
                    json.dump({"sidebar_width": 9999, "sidebar_hides": "yes",
                               "tabs_reading": True, "toolbar_left": True}, handle)
                settings = store.Store(read_only=True).settings
                self.assertEqual(settings["sidebar_width"], 440)
                self.assertIs(settings["sidebar_hides"], False)
                self.assertIs(settings["tabs_reading"], True)
                self.assertIs(settings["toolbar_left"], True)
                with open(path, "w") as handle:
                    json.dump({"sidebar_width": "wide"}, handle)
                self.assertEqual(store.Store(read_only=True).settings["sidebar_width"], 232)


class IndexTest(unittest.TestCase):
    def test_rows_are_ready(self):
        for ident in ("sidebar.hides", "sidebar.foldIcons", "sidebar.narrowIcons",
                      "sidebar.foldButton", "toolbar.left", "helm.shown", "foot.shown",
                      "tabs.reading"):
            it = index.item(ident)
            self.assertFalse(it.todo, ident)
            self.assertTrue(it.keys, ident)
            for key in it.keys:
                self.assertIn(key, store.DEFAULT_SETTINGS)

    def test_wide_rows(self):
        self.assertEqual(index.item("helm.shown").kind, index.WIDE)
        self.assertEqual(index.item("foot.shown").kind, index.WIDE)
        self.assertEqual(len(index.item("helm.shown").keys), 3)


if __name__ == "__main__":
    unittest.main()
