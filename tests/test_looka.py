"""Pass K, part A: solid colours, the opaque window, one motion table."""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import motion, spacegrad, theme  # noqa: E402

# Rules that may set a widget opacity: dimming, disabled, the close fade-in.
OPACITY_OK = (".cruxx-row.dim label", ".cruxx-row.dim.hover label", ".cruxx-close",
              ".cruxx-row.hover .cruxx-close", ".cruxx-nav row.empty",
              ".cruxx-setrow.off")


def declarations(css):
    """Yield (selector, property, value) for each declaration of CSS."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for part in body.split(";"):
            if ":" in part:
                name, value = part.split(":", 1)
                yield selector.strip(), name.strip(), value.strip()


class MixTest(unittest.TestCase):
    def test_ends_and_middle(self):
        self.assertEqual(theme.mix("#ffffff", "#000000", 0), "#000000")
        self.assertEqual(theme.mix("#ffffff", "#000000", 1), "#ffffff")
        self.assertEqual(theme.mix("#ffffff", "#000000", 0.5), "#808080")
        self.assertEqual(theme.mix("#102030", "#102030", 0.3), "#102030")

    def test_clamps(self):
        self.assertEqual(theme.mix("#ffffff", "#000000", 7), "#ffffff")
        self.assertEqual(theme.mix("#ffffff", "#000000", -1), "#000000")

    def test_solid_shape(self):
        for amount in (0.04, 0.075, 0.3333):
            self.assertRegex(theme.mix("#123456", "#abcdef", amount), r"^#[0-9a-f]{6}$")

    def test_steps_have_frame_forms(self):
        steps = theme.steps(theme.FALLBACK)
        for name in theme.INK_STEPS:
            self.assertIn(name, steps)
            self.assertIn(name + "_f", steps)
        self.assertEqual(steps["frame"], theme.frame_of(theme.FALLBACK))


class CssSolidTest(unittest.TestCase):
    def palettes(self):
        return (theme.FALLBACK, theme.LIGHT)

    def test_no_see_through_colour(self):
        for palette in self.palettes():
            css = theme.css(palette)
            for selector, name, value in declarations(css):
                if name == "box-shadow":
                    continue
                self.assertNotIn("rgba(", value, (selector, name))
                self.assertNotIn("alpha(", value, (selector, name))

    def test_opacity_only_for_dimming(self):
        for selector, name, value in declarations(theme.css(theme.FALLBACK)):
            if name == "opacity":
                self.assertIn(selector, OPACITY_OK, selector)

    def test_popups_are_opaque(self):
        css = theme.css(theme.FALLBACK)
        for node in ("popover", "menu", "tooltip", ".background"):
            self.assertTrue(any(node in sel and name == "background-color"
                                and value.startswith("#")
                                for sel, name, value in declarations(css)), node)

    def test_no_glass(self):
        self.assertNotIn("glass", theme.css(theme.FALLBACK))

    def test_no_hard_coded_red(self):
        self.assertNotIn("#ed3d36", theme.css(theme.FALLBACK))

    def test_one_card_rule_each(self):
        css = theme.css(theme.FALLBACK)
        selectors = [s for s, n, _v in declarations(css) if n == "background-color"]
        self.assertEqual(selectors.count(".cruxx-card"), 1)
        self.assertEqual(selectors.count(".cruxx-setcard"), 1)

    def test_no_font_family(self):
        self.assertNotIn("font-family", theme.css(theme.FALLBACK))

    def test_spaces_are_solid(self):
        css = theme._space_css(theme.frame_of(theme.FALLBACK), theme.FALLBACK)
        self.assertNotIn("alpha(", css)
        self.assertNotIn("mix(", css)

    def test_gtk_accepts_css(self):
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
        except (ImportError, ValueError):
            self.skipTest("no GTK")
        for palette in self.palettes():
            Gtk.CssProvider().load_from_data(theme.css(palette).encode("utf-8"))


class WashTest(unittest.TestCase):
    def test_wash_is_a_blend(self):
        gradient = {"colours": ["#ff0000", "#0000ff"], "angle": 90, "grain": False}
        css = spacegrad.wash_css(gradient, None, "subtle", True)
        self.assertIn("mix(@cruxx_frame", css)
        self.assertNotIn("rgba", css)


class MotionTableTest(unittest.TestCase):
    def test_quick_agrees(self):
        self.assertEqual(motion.QUICK_MS, round(motion.QUICK_SECONDS * 1000))
        self.assertEqual(theme.QUICK, "140ms ease-out")

    def test_theme_uses_quick_only(self):
        css = theme.css(theme.FALLBACK)
        for ms in re.findall(r"(\d+)ms", css):
            self.assertEqual(ms, "140")


if __name__ == "__main__":
    unittest.main()
