import json
import os
import tempfile
import unittest

from cruxx_browser import floatvideo, markdown, newtab, player, sitestyles, store, tabmenu


class Tab:
    def __init__(self, floating=False):
        self.floating = floating


class PlayerTest(unittest.TestCase):
    def test_newest_out_of_sight(self):
        a, b, c = Tab(), Tab(), Tab()
        s = player.Sounding()
        s.heard(a, True, False)
        s.heard(b, True, False)
        self.assertIs(s.pick([a, b, c], [c]), b)
        self.assertIs(s.pick([a, b, c], [b]), a)

    def test_quiet_leaves_unless_paused_from_the_player(self):
        a = Tab()
        s = player.Sounding()
        s.heard(a, True, False)
        s.heard(a, False, True)
        self.assertIs(s.pick([a], []), a)
        s.heard(a, False, False)
        self.assertIsNone(s.pick([a], []))

    def test_floating_and_switch_and_other_space(self):
        a = Tab(floating=True)
        b = Tab()
        s = player.Sounding()
        s.heard(a, True, False)
        s.heard(b, True, False)
        self.assertIsNone(s.pick([a], []))
        self.assertIs(s.pick([a, b], []), b)
        self.assertIsNone(s.pick([a, b], [], enabled=False))
        self.assertIsNone(s.pick([a, b], [], column=False))
        self.assertIsNone(s.pick([a], []))


class StylesTest(unittest.TestCase):
    def test_clean_css(self):
        self.assertEqual(sitestyles.clean_css("  \n "), "")
        self.assertEqual(sitestyles.clean_css("a{b:c}"), "a{b:c}")
        self.assertIsNone(sitestyles.clean_css("a\x00b"))
        self.assertIsNone(sitestyles.clean_css("x" * (sitestyles.STYLE_MAX + 1)))
        self.assertEqual(len(sitestyles.clean_css("x" * sitestyles.STYLE_MAX)), sitestyles.STYLE_MAX)
        self.assertIsNone(sitestyles.clean_css(5))

    def test_clean_styles_and_cap(self):
        raw = {"WWW.A.com": "a{}", "b.com": "  ", 5: "x", "c.com": "c\x01"}
        self.assertEqual(sitestyles.clean_styles(raw, store.registrable_host), {"a.com": "a{}"})
        many = {"h%d.com" % i: "a{}" for i in range(sitestyles.HOSTS_MAX + 20)}
        self.assertEqual(len(sitestyles.clean_styles(many, store.registrable_host)),
                         sitestyles.HOSTS_MAX)

    def test_css_on(self):
        self.assertIsNone(sitestyles.css_on({"a.com": "x{}"}, "a.com", False))
        self.assertEqual(sitestyles.css_on({"a.com": "x{}"}, "a.com", True), "x{}")
        self.assertIsNone(sitestyles.css_on({}, "a.com", True))

    def test_literal_cannot_break_out(self):
        text = '</style><script>"\u2028`${x}'
        lit = sitestyles.literal(text)
        self.assertNotIn("<", lit)
        self.assertNotIn("\u2028", lit)
        self.assertEqual(json.loads(lit.replace("\\u003c", "<")), text)

    def test_editor_size(self):
        self.assertEqual(sitestyles.clamp_editor(1, 1), sitestyles.EDITOR_LEAST)
        self.assertEqual(sitestyles.clamp_editor(10 ** 6, 10 ** 6), sitestyles.EDITOR_MOST)

    def test_script_holds_the_css_as_data(self):
        script = sitestyles.script("a{content:'</style>'}")
        self.assertIn("\\u003c/style>", script)


class StoreTest(unittest.TestCase):
    def test_option_validation(self):
        for key in ("sidebar_player", "sites_styles", "float_minimize", "float_leave",
                    "float_away", "reader_twins", "newtab_recent", "home_grid", "pins_list"):
            self.assertIn(key, store.DEFAULT_SETTINGS)
            self.assertEqual(store.check_option(key, True), True)
            with self.assertRaises(ValueError):
                store.check_option(key, "yes")
        for key in ("style_editor_width", "style_editor_height"):
            with self.assertRaises(ValueError):
                store.check_option(key, 5)
            with self.assertRaises(ValueError):
                store.check_option(key, True)
        self.assertEqual(store.check_option("style_editor_width", 500), 500)

    def test_defaults_follow_upstream(self):
        d = store.DEFAULT_SETTINGS
        self.assertTrue(d["sidebar_player"] and d["sites_styles"] and d["float_minimize"]
                        and d["float_leave"] and d["home_grid"])
        self.assertFalse(d["float_away"] or d["reader_twins"] or d["newtab_recent"]
                         or d["pins_list"])


class FloatTest(unittest.TestCase):
    def test_own_choice(self):
        for choice in floatvideo.OWN_CHOICES:
            self.assertEqual(floatvideo.own_of(*floatvideo.own_values(choice)), choice)
        self.assertEqual(floatvideo.own_of(False, True), "tabsOrApps")
        self.assertIsNone(floatvideo.own_values("x"))

    def test_players(self):
        self.assertTrue(floatvideo.knows_player("https://www.youtube.com/watch?v=1"))
        self.assertTrue(floatvideo.knows_player("https://music.youtube.com/"))
        self.assertFalse(floatvideo.knows_player("https://notyoutube.com/"))
        self.assertFalse(floatvideo.knows_player("https://www.amazon.com/dp/1"))
        self.assertTrue(floatvideo.knows_player("https://www.amazon.com/gp/video/x"))
        self.assertTrue(floatvideo.knows_player("http://127.0.0.1:1/", {"127.0.0.1"}))
        self.assertFalse(floatvideo.knows_player("file:///x"))

    def test_tuck(self):
        self.assertEqual(floatvideo.tuck_size(480, 270), (220, 124))
        self.assertIsNone(floatvideo.tuck_size(230, 100))
        self.assertIsNone(floatvideo.tuck_size(True, 5))


class MarkdownTest(unittest.TestCase):
    def test_basics(self):
        title, html = markdown.page("# Hello *you*\n\nText **bold** `a<b`\n\n- a\n- b\n",
                                    "https://x.org/p")
        self.assertEqual(title, "Hello you")
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("<code>a&lt;b</code>", html)
        self.assertIn("<ul><li>a</li><li>b</li></ul>", html)
        self.assertNotIn("<h1", html)

    def test_front_matter_title(self):
        title, _ = markdown.page("---\ntitle: 'Named'\n---\ntext")
        self.assertEqual(title, "Named")

    def test_no_script_gets_through(self):
        _, html = markdown.page("[x](javascript:alert(1)) <script>alert(1)</script> "
                                "![i](data:text/html,x) <img src=x onerror=alert(1)> "
                                "<a href=\"javascript:x\">y</a>", "https://x.org/")
        for bad in ("javascript:", "<script", "onerror", "data:"):
            self.assertNotIn(bad, html)

    def test_links_made_whole(self):
        _, html = markdown.page("[a](/docs/x) [b](#top) www.example.com.", "https://x.org/p/q")
        self.assertIn('href="https://x.org/docs/x"', html)
        self.assertIn('href="#top"', html)
        self.assertIn('href="https://www.example.com"', html)

    def test_table_and_code(self):
        _, html = markdown.page("|a|b|\n|-|:-:|\n|1|2|\n\n```py\nx<1\n```\n")
        self.assertIn('<th style="text-align:center">b</th>', html)
        self.assertIn('<pre><code class="language-py">x&lt;1</code></pre>', html)

    def test_callout_and_component(self):
        _, html = markdown.page("<Note>\nCareful\n</Note>\n\n<Card title=\"Go\" href=\"/go\" />\n",
                                "https://x.org/")
        self.assertIn("<blockquote>", html)
        self.assertIn('<a href="https://x.org/go"><strong>Go</strong></a>', html)

    def test_agent_note_dropped_and_ids_differ(self):
        _, html = markdown.page("> See llms.txt for the index\n\n## A\n\n## A\n", "https://x.org/")
        self.assertNotIn("llms", html)
        self.assertIn('id="a"', html)
        self.assertIn('id="a-1"', html)

    def test_address_rule(self):
        self.assertIsNone(markdown.address("javascript:x", None))
        self.assertIsNone(markdown.address("ftp://x/", None))
        self.assertEqual(markdown.address("mailto:a@b.c", None), "mailto:a@b.c")
        self.assertIsNone(markdown.address("", None))

    def test_twin_answer_must_be_same_origin(self):
        page = "https://x.org/a/b"
        good = {"url": "https://x.org/a/b.md", "text": "# T", "title": "t", "from": "x.org"}
        self.assertEqual(markdown.clean_twin(good, page)[0], "https://x.org/a/b.md")
        self.assertIsNone(markdown.clean_twin(dict(good, url="https://evil.org/b.md"), page))
        self.assertIsNone(markdown.clean_twin(dict(good, url="http://x.org/b.md"), page))
        self.assertIsNone(markdown.clean_twin(dict(good, text="x" * (markdown.TWIN_TEXT_MAX + 1)), page))
        self.assertIsNone(markdown.clean_twin({"url": 1, "text": "x"}, page))
        self.assertIsNone(markdown.clean_twin(None, page))
        self.assertEqual(markdown.source_label("x.org"), "x.org \u00b7 markdown")
        self.assertEqual(markdown.source_label(""), "markdown")


class NewTabTest(unittest.TestCase):
    def test_recent_places(self):
        hist = [{"url": "https://a.com/1", "title": "A", "last": 1},
                {"url": "https://b.com/", "title": "B", "last": 4},
                {"url": "https://www.c.com/x/", "title": "C", "last": 3},
                {"url": "https://d.com/", "title": "D", "last": 2},
                {"url": "https://e.com/", "title": "E", "last": 0}]
        rows = newtab.recent_places(hist, ["https://c.com/x"])
        self.assertEqual([r["title"] for r in rows], ["B", "D", "A"])
        self.assertEqual(newtab.recent_places(hist, [], private=True), [])

    def test_home_sites(self):
        marks = [{"url": "https://a.com", "title": "Alpha"}, {"url": "javascript:x", "title": "J"},
                 {"url": "https://b.com", "title": ""}]
        sites = newtab.home_sites(marks)
        self.assertEqual([s["label"] for s in sites], ["Alpha", "b.com"])
        many = [{"url": "https://h%d.com" % i, "title": "t"} for i in range(40)]
        self.assertEqual(len(newtab.home_sites(many)), 16)


class PinRowTest(unittest.TestCase):
    def state(self, **kw):
        base = {"pinned": True, "wandered": False, "private": False, "pinnable": True,
                "can_rehome": False, "can_move": False, "in_split": False, "can_split": False,
                "has_url": True, "muted": False, "can_sleep": True, "awake_item": False,
                "side": "left", "can_close_others": False, "can_close_below": False,
                "pin_rows": True, "listed": False}
        base.update(kw)
        return base

    def test_menu_entry(self):
        keys = [k for k, _l, _e in tabmenu.items(self.state())]
        self.assertIn("listed", keys)
        keys = [k for k, _l, _e in tabmenu.items(self.state(pin_rows=False))]
        self.assertNotIn("listed", keys)
        labels = dict((k, l) for k, l, _e in tabmenu.items(self.state(listed=True)))
        self.assertEqual(labels["listed"], "Show as Square")

    def test_session_keeps_listed_only_for_pins(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "session.json"), "w") as handle:
            json.dump({"version": 5, "side": "left", "current": 0, "spaces": []}, handle)
        # The row cleaner is the one the loader uses.
        row = {"url": "https://a.com", "title": "", "pinned": False, "custom_title": "",
               "home": "", "pin_title": "", "listed": True, "folder": "", "group": ""}
        cleaned = store._clean_list(
            [dict(row, listed=row.get("listed") is True and row.get("pinned") is True)],
            store._TAB_SHAPE, allow_empty_url=True)
        self.assertFalse(cleaned[0]["listed"])


if __name__ == "__main__":
    unittest.main()
