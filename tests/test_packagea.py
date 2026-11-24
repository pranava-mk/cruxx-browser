import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cruxx_browser import (defaults, glass, importer, pins, power, store,  # noqa: E402
                           theme, webmail)


class WebmailTest(unittest.TestCase):
    def test_gmail(self):
        url = webmail.compose_url("gmail", "mailto:a@b.c?subject=Hi%20there&body=x")
        self.assertTrue(url.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.c"))
        self.assertIn("su=Hi%20there", url)

    def test_plus_stays(self):
        self.assertEqual(webmail.parse("mailto:a+t@b.c")["to"], ["a+t@b.c"])

    def test_none_and_junk(self):
        self.assertIsNone(webmail.compose_url("none", "mailto:a@b.c"))
        self.assertIsNone(webmail.compose_url("gmail", "http://x"))
        self.assertIsNone(webmail.compose_url("evil", "mailto:a@b.c"))

    def test_fields_cannot_start_another(self):
        url = webmail.compose_url("outlook", "mailto:a@b.c?subject=x%26cc%3Devil@x.y")
        self.assertNotIn("cc=evil", url)

    def test_proton_fragment_and_cut(self):
        self.assertTrue(webmail.compose_url("proton", "mailto:a@b.c").startswith(
            "https://mail.proton.me/inbox#mailto="))
        big = "mailto:a@b.c?body=" + "x" * 20000
        self.assertLessEqual(len(webmail.compose_url("gmail", big)), webmail.MAX_LENGTH)


class ImporterTest(unittest.TestCase):
    def test_clean_entry(self):
        self.assertIsNone(importer.clean_entry("javascript:alert(1)", "x"))
        self.assertIsNone(importer.clean_entry("file:///etc/passwd", "x"))
        self.assertEqual(importer.clean_entry("https://a.b/", "T")["title"], "T")

    def test_chromium_json(self):
        data = {"roots": {"bookmark_bar": {"type": "folder", "children": [
            {"type": "url", "url": "https://a.b/", "name": "A"},
            {"type": "url", "url": "javascript:1", "name": "bad"}]}}}
        self.assertEqual(importer.parse_chromium_bookmarks(data),
                         [{"url": "https://a.b/", "title": "A"}])
        self.assertEqual(importer.parse_chromium_bookmarks("junk"), [])

    def test_html(self):
        text = '<DL><DT><A HREF="https://x.y/" ADD_DATE="1">X &amp; Y</A><A HREF="ftp://q">no</A>'
        self.assertEqual(importer.parse_bookmarks_html(text),
                         [{"url": "https://x.y/", "title": "X & Y"}])

    def test_firefox_db(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(os.path.join(tmp, "places.sqlite"))
            conn.executescript(
                "create table moz_places(id integer primary key,url text,title text,"
                "visit_count int,last_visit_date int);"
                "create table moz_bookmarks(id integer primary key,type int,fk int,"
                "title text,dateAdded int);"
                "insert into moz_places values(1,'https://a.b/','A',3,1700000000000000);"
                "insert into moz_places values(2,'javascript:1','B',1,1700000000000000);"
                "insert into moz_bookmarks values(1,1,1,'A',5);"
                "insert into moz_bookmarks values(2,1,2,'B',6);")
            conn.commit()
            conn.close()
            self.assertEqual(importer.firefox_bookmarks(tmp)[0]["url"], "https://a.b/")
            hist = importer.firefox_history(tmp)
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["visits"], 3)
            self.assertAlmostEqual(hist[0]["last"], 1700000000)
            self.assertEqual(importer.find_sources(tmp), [])

    def test_merge(self):
        have = [{"url": "https://a.b/", "title": ""}]
        new = [{"url": "https://a.b/", "title": "A"}, {"url": "https://c.d/", "title": "C"}]
        self.assertEqual([b["url"] for b in importer.merge_bookmarks(have, new)], ["https://c.d/"])
        h = importer.merge_history([{"url": "https://a.b/", "title": "", "visits": 1, "last": 5}],
                                   [{"url": "https://a.b/", "title": "A", "visits": 2, "last": 9}], 10)
        self.assertEqual((h[0]["visits"], h[0]["last"], h[0]["title"]), (3, 9, "A"))


class LookTest(unittest.TestCase):
    def test_apply_look(self):
        dark = dict(theme.FALLBACK)
        self.assertIs(theme.apply_look(dark, "system"), dark)
        self.assertIs(theme.apply_look(dark, "dark"), dark)
        self.assertEqual(theme.apply_look(dark, "light")["mode"], "light")
        self.assertEqual(theme.apply_look(theme.LIGHT, "dark")["mode"], "dark")

    def test_css_glass(self):
        css = theme.css(theme.FALLBACK, {"alpha": 0.5, "grain": "file:///tmp/g.png"})
        self.assertIn("window.glass", css)
        self.assertIn("g.png", css)
        bad = theme.css(theme.FALLBACK, {"alpha": 0.5, "grain": 'file:///x");evil'})
        self.assertNotIn("evil", bad)
        self.assertNotIn("window.glass", theme.css(theme.FALLBACK))


class GlassTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(glass.frame_alpha(0), 1.0)
        self.assertEqual(glass.frame_alpha(1), 0.1)
        self.assertEqual(glass.clean_unit("x", 0.3), 0.3)
        self.assertEqual(glass.clean_unit(7, 0.3), 1.0)
        self.assertEqual(glass.grain_step(0), 0)

    def test_tile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = glass.make_grain(tmp, 3)
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
            self.assertIsNone(glass.make_grain(tmp, 0))


class SmallTest(unittest.TestCase):
    def test_unread(self):
        for title, want in (("(3) Chat", "3"), ("(12+) Chat", "12+"), ("(500) x", "99+"),
                            ("Dune (2021)", None), ("(0) x", None), ("(a) x", None), ("", None)):
            self.assertEqual(pins.unread_count(title), want, title)

    def test_power(self):
        self.assertTrue(power.is_light(True, "balanced"))
        self.assertTrue(power.is_light(False, "power-saver"))
        self.assertFalse(power.is_light(False, "balanced"))

    def test_defaults(self):
        self.assertTrue(defaults.is_ours("cruxx-browser.desktop\n"))
        self.assertFalse(defaults.is_ours("firefox.desktop"))
        self.assertTrue(defaults.browser_set()[-1].endswith(".desktop"))
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_DATA_HOME": tmp, "XDG_DATA_DIRS": "/nonexistent"}
            self.assertFalse(defaults.desktop_installed(env))
            os.makedirs(os.path.join(tmp, "applications"))
            open(os.path.join(tmp, "applications", defaults.DESKTOP), "w").close()
            self.assertTrue(defaults.desktop_installed(env))


class OptionTest(unittest.TestCase):
    def test_check(self):
        self.assertEqual(store.check_option("look", "dark"), "dark")
        self.assertEqual(store.check_option("window_glass_clear", 0.25), 0.25)
        for key, bad in (("look", "x"), ("glyph", 1), ("mail_webmail", "evil"),
                         ("window_glass_grain", "a"), ("window_glass_grain", True),
                         ("quit_confirm", "yes")):
            with self.assertRaises(ValueError):
                store.check_option(key, bad)

    def test_load_validates(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "c", "cruxx-browser"))
            with open(os.path.join(tmp, "c", "cruxx-browser", "settings.json"), "w") as f:
                json.dump({"look": "x", "glyph": "letters", "window_glass_clear": 9,
                           "tabs_compact": "no"}, f)
            old = os.environ.get("XDG_CONFIG_HOME"), os.environ.get("XDG_DATA_HOME")
            os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, "c")
            os.environ["XDG_DATA_HOME"] = os.path.join(tmp, "d")
            try:
                got = store.Store(read_only=True).settings
            finally:
                for k, v in zip(("XDG_CONFIG_HOME", "XDG_DATA_HOME"), old):
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            self.assertEqual((got["look"], got["glyph"], got["window_glass_clear"],
                              got["tabs_compact"]), ("system", "letters", 1.0, False))

    def test_import_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, "c")
            os.environ["XDG_DATA_HOME"] = os.path.join(tmp, "d")
            try:
                st = store.Store()
                added, merged = st.import_entries(
                    [{"url": "https://a.b/", "title": "A"}, {"url": "javascript:1", "title": ""}],
                    [{"url": "https://a.b/", "title": "A", "visits": 2, "last": 100.0}])
                self.assertEqual((added, merged), (1, 1))
                self.assertEqual(len(st.bookmarks), 1)
            finally:
                os.environ.pop("XDG_CONFIG_HOME")
                os.environ.pop("XDG_DATA_HOME")


if __name__ == "__main__":
    unittest.main()
