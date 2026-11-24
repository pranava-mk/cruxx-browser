import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import commands, omnibox, settingswin, shortcuts  # noqa: E402

HISTORY = [
    {"url": "https://themes.example.com/", "title": "Themes site", "visits": 3, "last": 5},
    {"url": "https://example.org/pass", "title": "Pass", "visits": 1, "last": 1},
]
MARKS = [{"url": "https://marked.example.net/", "title": "Marked"}]


def rows_for(text, **kwargs):
    base = omnibox.suggestions(text, HISTORY, MARKS)
    return commands.mix(text, base, **kwargs)


class ModifierTest(unittest.TestCase):
    def test_ctrl_super_mod4(self):
        for bits in (shortcuts.CTRL_BIT, shortcuts.SUPER_BIT, shortcuts.MOD4_BIT):
            self.assertEqual(shortcuts.modifiers(bits), (True, False, False))

    def test_plain_and_locks(self):
        self.assertEqual(shortcuts.modifiers(0), (False, False, False))
        # Caps Lock (bit 1) and Num Lock (bit 4) do not count.
        self.assertEqual(shortcuts.modifiers(2 | 16), (False, False, False))

    def test_shift_alt_with_super(self):
        state = shortcuts.SUPER_BIT | shortcuts.SHIFT_BIT
        self.assertEqual(shortcuts.modifiers(state), (True, True, False))
        state = shortcuts.CTRL_BIT | shortcuts.ALT_BIT
        self.assertEqual(shortcuts.modifiers(state), (True, False, True))

    def test_bits_match_gdk(self):
        try:
            import gi
            gi.require_version("Gdk", "3.0")
            from gi.repository import Gdk
        except (ImportError, ValueError):
            self.skipTest("no Gdk")
        mod = Gdk.ModifierType
        self.assertEqual(shortcuts.CTRL_BIT, int(mod.CONTROL_MASK))
        self.assertEqual(shortcuts.SHIFT_BIT, int(mod.SHIFT_MASK))
        self.assertEqual(shortcuts.ALT_BIT, int(mod.MOD1_MASK))
        self.assertEqual(shortcuts.MOD4_BIT, int(mod.MOD4_MASK))
        self.assertEqual(shortcuts.SUPER_BIT, int(mod.SUPER_MASK))

    def test_rows_say_super(self):
        rows = dict(shortcuts.rows())
        self.assertEqual(rows["Ctrl or Super+S"], "Hide or show tab strip")
        self.assertEqual(rows["Ctrl or Super+R"], "Reload")
        self.assertEqual(rows["Ctrl or Super+Shift+C"], "Copy URL")


class MatchTest(unittest.TestCase):
    def labels(self, text):
        return [row["label"] for row in rows_for(text)]

    def test_sections_exist(self):
        found = {c["section"] for c in commands.COMMANDS if c["section"]}
        self.assertEqual(found, set(settingswin.SECTIONS))

    def test_methods_exist_in_window(self):
        src = open(os.path.join(os.path.dirname(commands.__file__), "window.py")).read()
        for command in commands.COMMANDS:
            if command["method"]:
                self.assertIn("def %s(" % command["method"], src)

    def test_exact_section_first(self):
        for name in settingswin.SECTIONS:
            with self.subTest(name=name):
                first = rows_for(name.lower())[0]
                self.assertEqual(first["kind"], "command")
                self.assertEqual(first["section"], name)
                self.assertEqual(first["label"], "Settings › " + name)

    def test_prefix_and_fuzzy(self):
        self.assertEqual(rows_for("pass")[0]["section"], "Passwords")
        self.assertEqual(rows_for("set them")[0]["section"], "Themes")
        self.assertEqual(rows_for("settings")[0]["section"], "General")
        self.assertEqual(rows_for("priv")[0]["section"], "Privacy")
        self.assertEqual(rows_for("clear history")[0]["section"], "Privacy")

    def test_typo_is_listed_after_the_first_row(self):
        rows = rows_for("pasword")
        self.assertNotEqual(rows[0]["kind"], "command")
        self.assertIn("Settings › Passwords", [r["label"] for r in rows])

    def test_actions(self):
        self.assertEqual(rows_for("bookmarks")[0]["method"], "_toggle_bookmarks")
        self.assertEqual(rows_for("new space")[0]["method"], "open_space_card")
        self.assertEqual(rows_for("toggle sidebar")[0]["method"], "toggle_strip")
        self.assertEqual(rows_for("downloads")[0]["method"], "_toggle_downloads")

    def test_search_stays_first_when_no_command(self):
        for text in ("cats and dogs", "ab", "example.com", "about:blank", "weather today"):
            with self.subTest(text=text):
                self.assertNotIn("command", [r["kind"] for r in rows_for(text)][:1])

    def test_enter_row_stays_second(self):
        rows = rows_for("themes")
        self.assertEqual(rows[1]["kind"], "search")

    def test_short_text_is_no_command(self):
        self.assertEqual(commands.match("th"), [])
        self.assertEqual(commands.match(""), [])
        self.assertEqual(commands.match(None), [])

    def test_no_non_local_rows(self):
        kinds = {"search", "go", "history", "bookmark", "command"}
        for text in ("themes", "exam", "pass", "set", "zzzz", "example.com"):
            for row in rows_for(text):
                self.assertIn(row["kind"], kinds)
                if row["kind"] in ("history", "bookmark"):
                    self.assertTrue(
                        row["url"] in {e["url"] for e in HISTORY + MARKS})

    def test_limit(self):
        self.assertLessEqual(len(rows_for("set")), 8)
        self.assertLessEqual(len([r for r in rows_for("set") if r["kind"] == "command"]),
                             commands.MAX_COMMANDS)

    def test_available_hides(self):
        hide = lambda c: not c["needs_page"]  # noqa: E731
        labels = [r["label"] for r in rows_for("reader", available=hide)]
        self.assertNotIn("Reader", labels)
        self.assertIn("Reader", self.labels("reader"))

    def test_key_hint(self):
        row = rows_for("toggle sidebar")[0]
        self.assertEqual(row["title"], "Ctrl+S")


if __name__ == "__main__":
    unittest.main()


class SuperOnlyNewTab(unittest.TestCase):
    """The user chose Super+T for a new tab. Ctrl+T must not open one."""

    def test_ctrl_t_is_not_new_tab(self):
        from cruxx_browser import shortcuts
        self.assertIsNone(shortcuts.plain_action("t", shortcuts.CTRL_BIT))

    def test_super_t_is_new_tab(self):
        from cruxx_browser import shortcuts
        self.assertEqual(shortcuts.plain_action("t", shortcuts.SUPER_BIT), "open_tab")
        self.assertEqual(shortcuts.plain_action("t", shortcuts.MOD4_BIT), "open_tab")

    def test_ctrl_still_works_for_others(self):
        from cruxx_browser import shortcuts
        self.assertEqual(shortcuts.plain_action("r", shortcuts.CTRL_BIT), "_reload")

    def test_rows_say_super_t(self):
        from cruxx_browser import shortcuts
        keys = [k for k, _a in shortcuts.rows()]
        self.assertIn("Super+T", keys)
        self.assertNotIn("Ctrl or Super+T", keys)
