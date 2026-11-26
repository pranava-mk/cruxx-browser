"""Tests for the drawn icons, the continuous corner and the site marks."""

import unittest

import cairo
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # noqa: E402

from cruxx_browser import widgets  # noqa: E402

WHITE = Gdk.RGBA(1, 1, 1, 1)


def extents(w, h, r, x=3.0, y=4.0):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr = cairo.Context(surface)
    widgets.rounded_path(cr, x, y, w, h, r)
    return cr.path_extents()


class RoundedPathTest(unittest.TestCase):
    def test_stays_inside_the_rectangle(self):
        for w, h, r in ((15, 15, 3.3), (100, 40, 9), (100, 40, 20), (30, 30, 999),
                        (10, 60, 14)):
            left, top, right, bottom = extents(w, h, r)
            self.assertGreaterEqual(left, 3.0 - 1e-6)
            self.assertGreaterEqual(top, 4.0 - 1e-6)
            self.assertLessEqual(right, 3.0 + w + 1e-6)
            self.assertLessEqual(bottom, 4.0 + h + 1e-6)

    def test_touches_the_four_sides(self):
        left, top, right, bottom = extents(100, 40, 9)
        self.assertAlmostEqual(left, 3.0, places=4)
        self.assertAlmostEqual(top, 4.0, places=4)
        self.assertAlmostEqual(right, 103.0, places=4)
        self.assertAlmostEqual(bottom, 44.0, places=4)

    def test_radius_is_clamped(self):
        self.assertEqual(widgets.clamp_radius(100, 40, 999), 20)
        self.assertEqual(widgets.clamp_radius(100, 40, -3), 0)
        self.assertEqual(widgets.clamp_radius(100, 40, 9), 9)

    def test_zero_radius_is_a_rectangle(self):
        self.assertEqual(extents(10, 10, 0), (3.0, 4.0, 13.0, 14.0))

    def test_corner_is_cut_more_than_a_circle(self):
        # A continuous corner reaches 1.528665 radii along the edge. So the
        # path must leave the top edge before 9 px from the corner.
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
        cr = cairo.Context(surface)
        widgets.rounded_path(cr, 0, 0, 100, 100, 10)
        first = cr.copy_path()
        points = [d for kind, d in first if kind == cairo.PATH_MOVE_TO]
        self.assertAlmostEqual(points[0][0], 100 - 15.28665, places=2)
        self.assertEqual(points[0][1], 0)


@unittest.skipUnless(Gdk.Display.get_default(), "no display")
class GlyphTest(unittest.TestCase):
    def test_every_kind_draws_at_1x_and_2x(self):
        for scale in (1, 2):
            for kind in widgets.KINDS:
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 30 * scale, 30 * scale)
                cr = cairo.Context(surface)
                cr.scale(scale, scale)
                widgets.Glyph(kind, 30, 11, "medium").draw_into(cr, 15, 15, WHITE)
                self.assertTrue(any(surface.get_data()), kind)

    def test_stroke_table(self):
        self.assertEqual(widgets.stroke_width(1.7, 11), 1.7)
        self.assertGreater(widgets.stroke_width("semibold", 20),
                           widgets.stroke_width("medium", 20))
        self.assertGreater(widgets.stroke_width("medium", 20),
                           widgets.stroke_width("regular", 20))
        self.assertEqual(widgets.stroke_width("regular", 4), widgets.STROKE_MIN)

    def test_set_kind(self):
        glyph = widgets.Glyph("reload", 26, 11)
        glyph.set_kind("close")
        self.assertEqual(glyph.kind, "close")


class MarkTest(unittest.TestCase):
    def test_fit_keeps_aspect(self):
        scale, dx, dy = widgets.fit_scale(32, 16, 16)
        self.assertEqual(scale, 0.5)
        self.assertEqual((dx, dy), (0, 4))
        scale, dx, dy = widgets.fit_scale(8, 64, 16)
        self.assertEqual(scale, 0.25)
        self.assertEqual((dx, dy), (7, 0))

    def test_shrink_stops_under_twice_the_target(self):
        icon = cairo.ImageSurface(cairo.FORMAT_ARGB32, 256, 256)
        out = widgets._shrunk(icon, 32)
        self.assertLess(out.get_width(), 64)
        self.assertGreaterEqual(out.get_width(), 32)
        small = cairo.ImageSurface(cairo.FORMAT_ARGB32, 16, 16)
        self.assertIs(widgets._shrunk(small, 16), small)

    def test_monogram(self):
        self.assertEqual(widgets.monogram("https://www.example.com/", ""), "E")
        self.assertEqual(widgets.monogram("https://münchen.de/", ""), "M")
        self.assertEqual(widgets.monogram("https://école.fr/", ""), "É")
        self.assertEqual(widgets.monogram("http://192.168.0.1/", "Router"), "1")
        self.assertEqual(widgets.monogram("about:blank", "  docs"), "D")
        self.assertEqual(widgets.monogram("http://192.168.0.1/", ""), "1")
        self.assertEqual(widgets.monogram("file:///home/a/.notes.txt", ""), "N")
        self.assertEqual(widgets.monogram("file:///", ""), widgets.MARK_FALLBACK)
        self.assertEqual(widgets.monogram("", ""), widgets.MARK_FALLBACK)
        self.assertEqual(widgets.letter_for("https://a.b/", "x"), "A")

    def test_mix_fallback(self):
        self.assertEqual(widgets.mix("#ffffff", "#000000", 0.5), "#808080")
        self.assertEqual(widgets.mix("#102030", "#000000", 0.0), "#000000")
        self.assertEqual(widgets.mix("#102030", "#000000", 1.0), "#102030")


if __name__ == "__main__":
    unittest.main()
