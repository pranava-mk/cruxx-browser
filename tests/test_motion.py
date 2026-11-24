import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import motion  # noqa: E402


class FakeClock:
    def __init__(self):
        self.time = 0

    def get_frame_time(self):
        return self.time


class FakeWidget:
    """A widget with a frame clock. The test calls frame() to draw one frame."""

    def __init__(self, mapped=True):
        self.mapped = mapped
        self.callbacks = {}
        self.next_id = 1
        self.clock = FakeClock()
        self.opacity = 1.0
        self.visible = True

    def get_mapped(self):
        return self.mapped

    def add_tick_callback(self, func):
        number = self.next_id
        self.next_id += 1
        self.callbacks[number] = func
        return number

    def remove_tick_callback(self, number):
        self.callbacks.pop(number, None)

    def frame(self, seconds=1 / 60):
        self.clock.time += int(seconds * 1_000_000)
        for number, func in list(self.callbacks.items()):
            if not func(self, self.clock):
                self.callbacks.pop(number, None)

    def set_opacity(self, value):
        self.opacity = value

    def get_opacity(self):
        return self.opacity

    def get_visible(self):
        return self.visible

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


class MotionTestCase(unittest.TestCase):
    def setUp(self):
        self._system = motion._system_reduced
        motion._system_reduced = lambda: False
        motion.set_reduce(False)

    def tearDown(self):
        motion._system_reduced = self._system
        motion.set_reduce(False)

    def run_until_rest(self, widget, limit=600):
        for count in range(limit):
            if not widget.callbacks:
                return count
            widget.frame()
        self.fail("still moving after %d frames" % limit)


class SpringTest(MotionTestCase):
    def test_converges_and_snaps(self):
        for preset in (motion.GLIDE, motion.SETTLE):
            x, v = 0.0, 0.0
            for _ in range(300):
                x, v = motion.spring_step(x, v, 100.0, 1 / 60, *preset)
            self.assertEqual((x, v), (100.0, 0.0))

    def test_moves_toward_target(self):
        x, v = motion.spring_step(0.0, 0.0, 100.0, 1 / 60, *motion.GLIDE)
        self.assertGreater(x, 0.0)
        self.assertLess(x, 100.0)
        self.assertGreater(v, 0.0)

    def test_long_step_is_cut(self):
        long = motion.spring_step(0.0, 0.0, 100.0, 5.0, *motion.GLIDE)
        cut = motion.spring_step(0.0, 0.0, 100.0, 1 / 30, *motion.GLIDE)
        self.assertEqual(long, cut)

    def test_negative_step_does_nothing(self):
        self.assertEqual(motion.spring_step(3.0, 0.0, 100.0, -1.0, *motion.GLIDE),
                         (3.0, 0.0))

    def test_rest_snap(self):
        self.assertEqual(motion.spring_step(99.8, 1.0, 100.0, 1 / 240, *motion.GLIDE),
                         (100.0, 0.0))

    def test_settles_under_a_second(self):
        x, v = 0.0, 0.0
        frames = 0
        while (x, v) != (100.0, 0.0):
            x, v = motion.spring_step(x, v, 100.0, 1 / 60, *motion.GLIDE)
            frames += 1
            self.assertLess(frames, 90)

    def test_ease_out(self):
        self.assertEqual(motion.ease_out(0), 0.0)
        self.assertEqual(motion.ease_out(1), 1.0)
        self.assertEqual(motion.ease_out(2), 1.0)
        self.assertGreater(motion.ease_out(0.5), 0.5)


class AnimatorTest(MotionTestCase):
    def make(self, value=0.0, mapped=True):
        widget = FakeWidget(mapped)
        seen = []
        return widget, motion.Animator(widget, seen.append, value), seen

    def test_spring_runs_then_stops_its_callback(self):
        widget, anim, seen = self.make()
        done = []
        anim.spring_to(100, done=lambda: done.append(True))
        self.assertEqual(len(widget.callbacks), 1)
        self.assertTrue(anim.running)
        self.run_until_rest(widget)
        self.assertEqual(widget.callbacks, {})
        self.assertFalse(anim.running)
        self.assertEqual(seen[-1], 100.0)
        self.assertEqual(done, [True])

    def test_timed_ends_on_target(self):
        widget, anim, seen = self.make()
        anim.timed_to(1.0, 0.14)
        frames = self.run_until_rest(widget)
        self.assertEqual(seen[-1], 1.0)
        self.assertTrue(7 <= frames <= 10, frames)
        self.assertEqual(widget.callbacks, {})

    def test_initial_velocity(self):
        widget, slow, _ = self.make()
        slow.spring_to(100)
        widget.frame()
        widget2, fast, _ = self.make()
        fast.spring_to(100, velocity=2000)
        widget2.frame()
        self.assertGreater(fast.value, slow.value)

    def test_retarget_keeps_position_and_speed(self):
        widget, anim, _ = self.make()
        anim.spring_to(100)
        for _ in range(5):
            widget.frame()
        position, speed = anim.value, anim.velocity
        self.assertGreater(speed, 0)
        anim.spring_to(-50)
        self.assertEqual(len(widget.callbacks), 1)
        self.assertEqual((anim.value, anim.velocity), (position, speed))
        self.run_until_rest(widget)
        self.assertEqual(anim.value, -50.0)

    def test_stop_removes_callback(self):
        widget, anim, _ = self.make()
        done = []
        anim.spring_to(100, done=lambda: done.append(True))
        widget.frame()
        anim.stop()
        self.assertEqual(widget.callbacks, {})
        self.assertFalse(anim.running)
        self.assertEqual(done, [])

    def test_reduced_jumps(self):
        motion.set_reduce(True)
        widget, anim, seen = self.make()
        done = []
        anim.spring_to(100, done=lambda: done.append(True))
        self.assertEqual(widget.callbacks, {})
        self.assertEqual((anim.value, seen[-1]), (100.0, 100.0))
        self.assertEqual(done, [True])
        anim.timed_to(0.0)
        self.assertEqual(anim.value, 0.0)
        self.assertEqual(widget.callbacks, {})

    def test_system_setting_reduces(self):
        motion._system_reduced = lambda: True
        self.assertTrue(motion.reduced())
        self.assertEqual(motion.ms(200), 0)
        motion._system_reduced = lambda: False
        self.assertFalse(motion.reduced())
        self.assertEqual(motion.ms(200), 200)

    def test_unmapped_jumps(self):
        widget, anim, seen = self.make(mapped=False)
        anim.spring_to(100)
        self.assertEqual(widget.callbacks, {})
        self.assertEqual(seen[-1], 100.0)

    def test_idle_after_many_moves(self):
        widget, anim, _ = self.make()
        for target in (10, 0, 50, 0):
            anim.spring_to(target)
            self.run_until_rest(widget)
        self.assertEqual(widget.callbacks, {})

    def test_jump_sets_value(self):
        widget, anim, seen = self.make()
        anim.spring_to(100)
        anim.jump(7)
        self.assertEqual(widget.callbacks, {})
        self.assertEqual((anim.value, seen[-1]), (7.0, 7.0))


class FadeTest(MotionTestCase):
    def test_fade_in_and_out(self):
        widget = FakeWidget()
        widget.visible = False
        motion.fade(widget, True)
        self.assertTrue(widget.visible)
        self.assertEqual(widget.opacity, 0.0)
        self.run_until_rest(widget)
        self.assertEqual(widget.opacity, 1.0)
        motion.fade(widget, False)
        self.assertTrue(widget.visible)
        self.run_until_rest(widget)
        self.assertFalse(widget.visible)
        self.assertEqual(widget.opacity, 0.0)

    def test_show_during_fade_out_cancels_the_hide(self):
        widget = FakeWidget()
        motion.fade(widget, False)
        widget.frame()
        motion.fade(widget, True)
        self.run_until_rest(widget)
        self.assertTrue(widget.visible)
        self.assertEqual(widget.opacity, 1.0)

    def test_reduced_fade_is_instant(self):
        motion.set_reduce(True)
        widget = FakeWidget()
        motion.fade(widget, False)
        self.assertFalse(widget.visible)
        self.assertEqual(widget.callbacks, {})
        motion.fade(widget, True)
        self.assertTrue(widget.visible)
        self.assertEqual(widget.opacity, 1.0)


if __name__ == "__main__":
    unittest.main()
