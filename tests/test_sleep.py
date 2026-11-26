import unittest

from cruxx_browser import sleep


def info(i, **kw):
    base = {"id": i, "selected": False, "last_active": 0, "has_view": True,
            "playing": False, "downloading": False, "pinned": False,
            "keep_awake": False}
    base.update(kw)
    return base


class SleepTest(unittest.TestCase):
    S = {"sleep_after_min": 30, "sleep_pinned": False}

    def test_old_tab_sleeps(self):
        self.assertEqual(sleep.candidates([info(1)], 1800, self.S), [1])

    def test_recent_tab_stays(self):
        self.assertEqual(sleep.candidates([info(1)], 1799, self.S), [])

    def test_never(self):
        self.assertEqual(sleep.candidates([info(1)], 10 ** 9, {"sleep_after_min": 0}), [])

    def test_exclusions(self):
        tabs = [info(1, selected=True), info(2, playing=True), info(3, downloading=True),
                info(4, pinned=True), info(5, keep_awake=True), info(6, has_view=False),
                info(7)]
        self.assertEqual(sleep.candidates(tabs, 99999, self.S), [7])

    def test_pinned_allowed(self):
        s = dict(self.S, sleep_pinned=True)
        self.assertEqual(sleep.candidates([info(1, pinned=True)], 99999, s), [1])

    def test_bad_setting_uses_default(self):
        self.assertEqual(sleep.clean_minutes("x"), 30)
        self.assertEqual(sleep.clean_minutes(True), 30)
        self.assertEqual(sleep.clean_minutes(-1), 30)
        self.assertEqual(sleep.clean_minutes(0.5), 0.5)


class PaceTest(unittest.TestCase):
    def test_wait_default_and_never(self):
        self.assertEqual(sleep.wait_seconds(30), 1800)
        self.assertIsNone(sleep.wait_seconds(0))

    def test_low_power_caps_at_ten_minutes(self):
        self.assertEqual(sleep.wait_seconds(30, True), 600)
        self.assertEqual(sleep.wait_seconds(5, True), 300)
        self.assertIsNone(sleep.wait_seconds(0, True))

    def test_sweep_interval_formula(self):
        self.assertEqual(sleep.sweep_seconds(1800), 60)
        self.assertEqual(sleep.sweep_seconds(600), 60)
        self.assertEqual(sleep.sweep_seconds(120), 30)
        self.assertEqual(sleep.sweep_seconds(30), 7)
        self.assertEqual(sleep.sweep_seconds(6), 5)
        self.assertEqual(sleep.sweep_seconds(0.06), 5)

    def test_light_candidates(self):
        tabs = [info(1, last_active=0)]
        self.assertEqual(sleep.candidates(tabs, 700, {"sleep_after_min": 30}), [])
        self.assertEqual(sleep.candidates(tabs, 700, {"sleep_after_min": 30, "light": True}), [1])


class PressureTest(unittest.TestCase):
    def test_level_mapping(self):
        self.assertEqual(sleep.pressure_wait(50), 300)
        self.assertEqual(sleep.pressure_wait(100), 0)
        self.assertEqual(sleep.pressure_wait(255), 0)

    def test_critical_sleeps_all_eligible(self):
        tabs = [info(1, last_active=100), info(2, last_active=50), info(3, selected=True)]
        S = {"sleep_after_min": 30}
        self.assertEqual(sleep.candidates(tabs, 101, S, wait=0), [2, 1])

    def test_warning_needs_300_seconds(self):
        tabs = [info(1, last_active=0), info(2, last_active=500)]
        S = {"sleep_after_min": 30}
        self.assertEqual(sleep.candidates(tabs, 600, S, wait=300), [1])

    def test_never_blocks_pressure(self):
        self.assertEqual(sleep.candidates([info(1)], 10 ** 9, {"sleep_after_min": 0}, wait=0), [])


class ExemptionTest(unittest.TestCase):
    S = {"sleep_after_min": 30}

    def test_exemptions(self):
        tabs = [info(1, loading=True), info(2, busy=True), info(3, blank=True), info(4)]
        self.assertEqual(sleep.candidates(tabs, 99999, self.S), [4])

    def test_sleepers_possible(self):
        self.assertFalse(sleep.sleepers_possible([info(1, selected=True)], self.S))
        self.assertFalse(sleep.sleepers_possible([info(1, has_view=False)], self.S))
        self.assertFalse(sleep.sleepers_possible([info(1, pinned=True)], self.S))
        self.assertTrue(sleep.sleepers_possible([info(1, pinned=True)], dict(self.S, sleep_pinned=True)))
        self.assertTrue(sleep.sleepers_possible([info(1, selected=True), info(2)], self.S))
        self.assertFalse(sleep.sleepers_possible([info(2)], {"sleep_after_min": 0}))


if __name__ == "__main__":
    unittest.main()
