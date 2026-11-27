import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cruxx_browser import keymap, privacy, shortcuts, store  # noqa: E402
from cruxx_browser import settingsindex as index  # noqa: E402
from cruxx_browser import cleanlink  # noqa: E402

ALT, SHIFT, CTRL = shortcuts.ALT_BIT, shortcuts.SHIFT_BIT, shortcuts.CTRL_BIT


class HttpsFirstTest(unittest.TestCase):
    def test_upgrade(self):
        self.assertEqual(privacy.upgrade("http://example.com/a?b=1#c"),
                         "https://example.com/a?b=1#c")
        self.assertEqual(privacy.upgrade("http://example.com:80/"), "https://example.com/")

    def test_no_upgrade(self):
        for url in ("https://example.com", "http://localhost/", "http://a.localhost/",
                    "http://dev.test", "http://nas.local", "http://192.168.1.2/",
                    "http://[::1]:8080/", "http://intranet/", "http://example.com:8080/",
                    "ftp://example.com", "", "http://"):
            with self.subTest(url=url):
                self.assertIsNone(privacy.upgrade(url))


class ProxyTest(unittest.TestCase):
    def test_host(self):
        self.assertEqual(privacy.clean_proxy_host(" proxy.example.com "), "proxy.example.com")
        self.assertEqual(privacy.clean_proxy_host("[::1]"), "::1")
        for bad in ("", "a b", "http://x", "x/y", "x@y", "x:80", 5, None, "a" * 300):
            with self.subTest(bad=bad):
                self.assertIsNone(privacy.clean_proxy_host(bad))

    def test_port(self):
        self.assertEqual(privacy.clean_proxy_port(8080), 8080)
        for bad in (-1, 65536, True, "80", 1.5):
            self.assertIsNone(privacy.clean_proxy_port(bad))

    def test_uri(self):
        self.assertEqual(privacy.proxy_uri("http", "p.example", 8080), "http://p.example:8080")
        self.assertEqual(privacy.proxy_uri("socks", "::1", 1080), "socks5://[::1]:1080")
        self.assertIsNone(privacy.proxy_uri("system", "p.example", 8080))
        self.assertIsNone(privacy.proxy_uri("http", "", 8080))
        self.assertIsNone(privacy.proxy_uri("http", "p.example", 0))

    def test_problem(self):
        self.assertIsNone(privacy.proxy_problem("system", "", 0))
        self.assertTrue(privacy.proxy_problem("http", "", 80))
        self.assertTrue(privacy.proxy_problem("http", "p", 0))
        self.assertIsNone(privacy.proxy_problem("socks", "p", 1080))

    def test_gpc(self):
        self.assertEqual(privacy.GPC_HEADER, ("Sec-GPC", "1"))
        self.assertIn("globalPrivacyControl", privacy.GPC_SCRIPT)


class KeysTest(unittest.TestCase):
    def test_peek_held(self):
        self.assertTrue(shortcuts.peek_held("alt", ALT))
        self.assertFalse(shortcuts.peek_held("alt", ALT | SHIFT))
        self.assertTrue(shortcuts.peek_held("alt+shift", ALT | SHIFT))
        self.assertTrue(shortcuts.peek_held("alt+ctrl", ALT | CTRL))
        self.assertTrue(shortcuts.peek_held("shift", SHIFT))
        self.assertFalse(shortcuts.peek_held("off", ALT))
        self.assertFalse(shortcuts.peek_held("alt", 0))

    def test_number_action(self):
        self.assertEqual(shortcuts.number_action(True, False, False), "tab")
        self.assertEqual(shortcuts.number_action(False, True, False), "space")
        self.assertEqual(shortcuts.number_action(True, False, True), "space")
        self.assertEqual(shortcuts.number_action(False, True, True), "tab")
        self.assertIsNone(shortcuts.number_action(True, True, True))

    def test_defaults_match_tables(self):
        self.assertEqual(keymap.default_combo("open_tab"), "ctrl+t")
        self.assertEqual(keymap.default_combo("_close_active"), "ctrl+w")
        self.assertEqual(keymap.default_combo("reopen_closed"), "ctrl+shift+t")
        for action in keymap.ACTIONS:
            self.assertIsNotNone(keymap.split(keymap.default_combo(action)), action)
        for key, action in shortcuts.PLAIN.items():
            hit = keymap.match({}, key, False, True, True)
            self.assertEqual(hit, action)
        for key, action in shortcuts.SHIFT.items():
            self.assertEqual(keymap.match({}, key, True, True, False), action)

    def test_ctrl_t_is_new_tab(self):
        self.assertEqual(keymap.match({}, "t", False, True, False), "open_tab")

    def test_bind_and_match(self):
        custom, problem = keymap.bind({}, "_close_active", "ctrl+g")
        self.assertIsNone(problem)
        self.assertEqual(keymap.match(custom, "g", False, True, False), "_close_active")
        self.assertIsNone(keymap.match(custom, "w", False, True, False))

    def test_conflict_refused(self):
        custom, problem = keymap.bind({}, "_close_active", "ctrl+r")
        self.assertTrue(problem)
        self.assertEqual(custom, {})
        # Ctrl clashes with Super.
        _c, problem = keymap.bind({}, "_close_active", "super+r")
        self.assertTrue(problem)

    def test_reserved_and_bad_refused(self):
        for combo in ("ctrl+1", "ctrl+tab", "ctrl+z", "ctrl+shift+bracketleft", "x", "alt+x",
                      "ctrl+shift+comma", "ctrl+ab"):
            _c, problem = keymap.bind({}, "_close_active", combo)
            self.assertTrue(problem, combo)

    def test_clear_and_reset(self):
        custom, _ = keymap.bind({}, "_close_active", "")
        self.assertEqual(custom, {"_close_active": ""})
        self.assertIsNone(keymap.match(custom, "w", False, True, False))
        self.assertEqual(keymap.reset(custom, "_close_active"), {})
        self.assertEqual(keymap.reset(custom), {})

    def test_freed_key_can_move(self):
        custom, _ = keymap.bind({}, "_reload", "")
        custom, problem = keymap.bind(custom, "_close_active", "ctrl+r")
        self.assertIsNone(problem)
        # Reset of reload now clashes: it stays cleared.
        self.assertEqual(keymap.reset(custom, "_reload")["_reload"], "")

    def test_clean_custom(self):
        raw = {"_close_active": "ctrl+g", "nope": "ctrl+q", "_reload": 5,
               "open_find": "ctrl+g", "bookmark": "ctrl+1", "copy_url": "ctrl+f"}
        self.assertEqual(keymap.clean_custom(raw), {"_close_active": "ctrl+g"})
        self.assertEqual(keymap.clean_custom("x"), {})
        self.assertEqual(keymap.clean_custom({"_close_active": "ctrl+w"}), {})

    def test_label(self):
        self.assertEqual(keymap.label("ctrl+shift+t"), "Ctrl or Super+Shift+T")
        self.assertEqual(keymap.label(""), "None")
        self.assertEqual(keymap.from_event("g", False, True, False), "ctrl+g")
        self.assertEqual(keymap.from_event("g", True, True, True), "super+shift+g")
        self.assertIsNone(keymap.from_event("1", False, True, False))
        self.assertIsNone(keymap.from_event("g", False, False, False))


class StoreTest(unittest.TestCase):
    def test_defaults_and_checks(self):
        s = store.DEFAULT_SETTINGS
        self.assertTrue(s["privacy_gpc"] and s["privacy_click_ids"] and s["spaces"])
        self.assertFalse(s["privacy_https_first"])
        for key, bad in (("privacy_gpc", "yes"), ("privacy_proxy", "ftp"),
                         ("privacy_proxy_host", "http://x"), ("privacy_proxy_port", 70000),
                         ("peek_modifier", "ctrl"), ("shortcut_keys", {"_reload": "ctrl+1"}),
                         ("shortcut_keys", [])):
            with self.assertRaises(ValueError, msg=key):
                store.check_option(key, bad)
        self.assertEqual(store.check_option("peek_modifier", "alt+shift"), "alt+shift")
        self.assertEqual(store.check_option("privacy_proxy_host", ""), "")
        self.assertEqual(store.check_option("privacy_proxy_port", 8080), 8080)

    def test_load_cleans_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["XDG_CONFIG_HOME"] = tmp + "/c"
            os.environ["XDG_DATA_HOME"] = tmp + "/d"
            os.makedirs(tmp + "/c/cruxx-browser")
            with open(tmp + "/c/cruxx-browser/settings.json", "w") as handle:
                handle.write('{"privacy_proxy_host": "a b", "privacy_proxy_port": "x",'
                             ' "shortcut_keys": {"_reload": "ctrl+1", "_back": "ctrl+g"},'
                             ' "privacy_gpc": 3, "spaces": false}')
            loaded = store.Store(read_only=True).settings
            self.assertEqual(loaded["privacy_proxy_host"], "")
            self.assertEqual(loaded["privacy_proxy_port"], 0)
            self.assertEqual(loaded["shortcut_keys"], {"_back": "ctrl+g"})
            self.assertTrue(loaded["privacy_gpc"])
            self.assertFalse(loaded["spaces"])


class RowsTest(unittest.TestCase):
    def test_rows_are_live(self):
        for ident in ("spaces", "spaces.commandNumbers", "pins.commandNewTab",
                      "pins.linksNewTab", "privacy.clickIDs", "privacy.gpc",
                      "privacy.httpsFirst", "privacy.proxy", "clear.cache", "links.peek.stays",
                      "links.optionSplit", "wheel.smooth", "launcher.on", "about.feedback",
                      "about.notes"):
            self.assertFalse(index.item(ident).todo, ident)

    def test_dependent_rows(self):
        s = dict(store.DEFAULT_SETTINGS)
        self.assertFalse(index.applies(index.item("links.optionSplit"), s))
        s["split_enabled"] = True
        self.assertTrue(index.applies(index.item("links.optionSplit"), s))
        s["peek_modifier"] = "off"
        self.assertFalse(index.applies(index.item("links.peek.stays"), s))
        s["spaces"] = False
        self.assertFalse(index.applies(index.item("spaces.commandNumbers"), s))

    def test_click_ids_helper_still_cleans(self):
        self.assertEqual(cleanlink.clean_link("https://a.com/?gclid=1&x=2"), "https://a.com/?x=2")


if __name__ == "__main__":
    unittest.main()
