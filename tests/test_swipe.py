import unittest

from cruxx_browser import motion, swipe
from cruxx_browser.swipe import SwipeTracker


def drive(tracker, steps, now=1.0, dt=0.016):
    """Feed (dx, dy) steps. Return the time after the last step."""
    for dx, dy in steps:
        tracker.feed(dx, dy, now)
        now += dt
    return now


class AxisLockTest(unittest.TestCase):
    def tracker(self, vertical=False, here=1, count=3, can_new=False):
        tracker = SwipeTracker(vertical=vertical, page=232 if not vertical else 36)
        tracker.begin(1.0, here, count, can_new)
        return tracker

    def test_small_motion_stays_undecided(self):
        tracker = self.tracker()
        self.assertFalse(tracker.feed(-2, 1, 1.0))
        self.assertEqual(tracker.state, swipe.UNDECIDED)

    def test_sideways_is_taken_in_the_column(self):
        tracker = self.tracker()
        self.assertFalse(tracker.feed(-3, 0, 1.0))
        self.assertTrue(tracker.feed(-5, 1, 1.016))
        self.assertEqual(tracker.state, swipe.TAKEN)
        self.assertEqual(tracker.offset, -8)

    def test_vertical_scroll_passes(self):
        tracker = self.tracker()
        self.assertFalse(tracker.feed(1, 10, 1.0))
        self.assertEqual(tracker.state, swipe.PASSED)
        # The rest of the gesture passes, even if it turns sideways.
        self.assertFalse(tracker.feed(-50, 0, 1.1))
        self.assertIsNone(tracker.end(1.2))

    def test_ratio_needs_one_and_a_half(self):
        tracker = self.tracker()
        tracker.feed(-10, 8, 1.0)
        self.assertEqual(tracker.state, swipe.PASSED)
        tracker = self.tracker()
        tracker.feed(-13, 8, 1.0)
        self.assertEqual(tracker.state, swipe.TAKEN)

    def test_strip_takes_vertical(self):
        tracker = self.tracker(vertical=True)
        self.assertTrue(tracker.feed(1, -12, 1.0))
        self.assertEqual(tracker.state, swipe.TAKEN)
        tracker = self.tracker(vertical=True)
        self.assertFalse(tracker.feed(-12, 1, 1.0))
        self.assertEqual(tracker.state, swipe.PASSED)


class DecisionTest(unittest.TestCase):
    def finish(self, steps, here=1, count=3, can_new=False, vertical=False, dt=0.016):
        tracker = SwipeTracker(vertical=vertical, page=36 if vertical else 232)
        tracker.begin(1.0, here, count, can_new)
        end = drive(tracker, steps, dt=dt)
        return tracker.end(end)

    def test_far_enough_commits_next(self):
        decision = self.finish([(-10, 0)] * 6, dt=0.2)
        self.assertEqual(decision.step, 1)

    def test_far_enough_back(self):
        self.assertEqual(self.finish([(10, 0)] * 6, dt=0.2).step, -1)

    def test_short_and_slow_springs_back(self):
        decision = self.finish([(-8, 0)] * 4, dt=0.2)
        self.assertEqual(decision.step, 0)

    def test_flick_commits(self):
        # 20 px in 40 ms is 500 px/s.
        decision = self.finish([(-7, 0), (-7, 0), (-6, 0)], dt=0.02)
        self.assertGreater(abs(decision.speed), swipe.FLICK_SPEED)
        self.assertEqual(decision.step, 1)

    def test_flick_the_other_way_at_the_end_does_not_commit(self):
        steps = [(-10, 0)] * 2 + [(4, 0)] * 3
        decision = self.finish(steps, dt=0.02)
        self.assertEqual(decision.step, 0)

    def test_first_space_has_no_previous(self):
        self.assertEqual(self.finish([(10, 0)] * 6, here=0, dt=0.2).step, 0)

    def test_last_space_without_new_page(self):
        self.assertEqual(self.finish([(-30, 0)] * 6, here=2, dt=0.2).step, 0)

    def test_new_page_needs_a_longer_stroke(self):
        short = self.finish([(-10, 0)] * 6, here=2, can_new=True, dt=0.2)
        self.assertEqual(short.step, 0)
        long = self.finish([(-20, 0)] * 6, here=2, can_new=True, dt=0.2)
        self.assertEqual(long.step, 1)

    def test_strip_threshold_is_a_share_of_the_height(self):
        self.assertAlmostEqual(swipe.enough_for(True, 36), 21.6)
        self.assertEqual(swipe.enough_for(False, 232), 50)
        self.assertEqual(self.finish([(0, -5)] * 5, vertical=True, dt=0.2).step, 1)
        self.assertEqual(self.finish([(0, -3)] * 5, vertical=True, dt=0.2).step, 0)

    def test_cancel_springs_back(self):
        tracker = SwipeTracker()
        tracker.begin(1.0, 1, 3, False)
        drive(tracker, [(-30, 0)] * 3, dt=0.2)
        self.assertEqual(tracker.end(2.0, cancelled=True).step, 0)

    def test_end_of_unseen_gesture(self):
        tracker = SwipeTracker()
        self.assertIsNone(tracker.end(1.0))


class ResistTest(unittest.TestCase):
    def test_rubber_band_before_first(self):
        self.assertAlmostEqual(swipe.resist(100, 0, 3, True), 30)

    def test_free_between_spaces(self):
        self.assertEqual(swipe.resist(-100, 1, 3, True), -100)
        self.assertEqual(swipe.resist(100, 1, 3, True), 100)

    def test_toward_new_page(self):
        self.assertAlmostEqual(swipe.resist(-100, 2, 3, True), -60)
        self.assertAlmostEqual(swipe.resist(-100, 2, 3, False), -30)

    def test_offset_follows_resist(self):
        tracker = SwipeTracker()
        tracker.begin(1.0, 0, 2, False)
        tracker.feed(40, 0, 1.0)
        self.assertAlmostEqual(tracker.offset, 12)


class SpeedTest(unittest.TestCase):
    def test_looks_back_80_ms(self):
        samples = [(0.0, 0.0), (0.5, 100.0), (0.52, 110.0), (0.56, 130.0)]
        self.assertAlmostEqual(swipe.speed_of(samples), (130 - 100) / 0.06)

    def test_too_short_a_span_is_zero(self):
        self.assertEqual(swipe.speed_of([(1.0, 0.0), (1.004, 50.0)]), 0.0)
        self.assertEqual(swipe.speed_of([]), 0.0)


class RestTest(unittest.TestCase):
    def test_back_stroke_just_after_a_switch_is_let_go(self):
        tracker = SwipeTracker()
        tracker.switched(10.0, 1)
        tracker.begin(10.1, 1, 3, False)
        # The stroke goes back (fingers right bring the one before).
        self.assertTrue(tracker.feed(12, 0, 10.1))
        self.assertEqual(tracker.state, swipe.IGNORED)
        self.assertTrue(tracker.feed(30, 0, 10.2))
        self.assertIsNone(tracker.end(10.3))

    def test_same_way_stroke_after_a_switch_goes_on(self):
        tracker = SwipeTracker()
        tracker.switched(10.0, 1)
        tracker.begin(10.1, 1, 3, False)
        self.assertTrue(tracker.feed(-12, 0, 10.1))
        self.assertEqual(tracker.state, swipe.TAKEN)

    def test_back_stroke_after_the_back_window_goes_on(self):
        tracker = SwipeTracker()
        tracker.switched(10.0, 1)
        tracker.begin(10.25, 1, 3, False)
        tracker.feed(12, 0, 10.25)
        self.assertEqual(tracker.state, swipe.TAKEN)

    def test_notch_rest(self):
        tracker = SwipeTracker()
        self.assertTrue(tracker.notch(1.0))
        # A run of notches is one spin.
        self.assertFalse(tracker.notch(1.1))
        self.assertFalse(tracker.notch(1.2))
        tracker.switched(1.0, 1)
        self.assertFalse(tracker.notch(1.45))
        self.assertTrue(tracker.notch(2.0))

    def test_notch_ignored_for_rest_after_a_switch(self):
        tracker = SwipeTracker()
        tracker.switched(5.0, 1)
        self.assertFalse(tracker.notch(5.3))
        self.assertTrue(tracker.notch(5.9))


class SpringTest(unittest.TestCase):
    def run_spring(self, x, v, target):
        t = 0.0
        while t < 3.0:
            x, v = motion.spring_step(x, v, target, 1 / 60, *motion.GLIDE)
            t += 1 / 60
            if x == target and v == 0.0:
                return t
        return None

    def test_release_spring_lands_on_the_page(self):
        for velocity in (-900.0, 0.0, 400.0):
            landed = self.run_spring(-120.0, velocity, -232.0)
            self.assertIsNotNone(landed)
            self.assertLess(landed, 1.5)

    def test_spring_back_lands_on_zero(self):
        self.assertIsNotNone(self.run_spring(30.0, -300.0, 0.0))


if __name__ == "__main__":
    unittest.main()
