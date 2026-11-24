import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import cleanlink, importer, keymap, privacy, store  # noqa: E402


class FallbackTest(unittest.TestCase):
    def test_only_network_failures_fall_back(self):
        self.assertTrue(privacy.fallback_ok("WebKitNetworkError", 300))
        self.assertTrue(privacy.fallback_ok("WebKitNetworkError", 399))
        self.assertTrue(privacy.fallback_ok("g-io-error-quark", 39))
        self.assertTrue(privacy.fallback_ok("g-resolver-error-quark", 0))
        self.assertTrue(privacy.fallback_ok("g-tls-error-quark", 2))

    def test_cancel_and_policy_do_not(self):
        self.assertFalse(privacy.fallback_ok("WebKitNetworkError", 302))
        self.assertFalse(privacy.fallback_ok("WebKitPolicyError", 102))
        self.assertFalse(privacy.fallback_ok("WebKitPolicyError", 399))
        self.assertFalse(privacy.fallback_ok("WebKitNetworkError", 303))
        self.assertFalse(privacy.fallback_ok("g-io-error-quark", 19))
        self.assertFalse(privacy.fallback_ok("WebKitDownloadError", 399))


class ScriptConfigTest(unittest.TestCase):
    def test_config_is_json_and_matches(self):
        cfg = json.loads(json.dumps(cleanlink.script_config()))
        self.assertIn("fbclid", cfg["names"])
        self.assertEqual(cfg["prefix"], "utm_")
        self.assertIn("sig", cfg["signatures"])
        self.assertIn("youtube.com", cfg["sites"]["si"])


class KeymapOrderTest(unittest.TestCase):
    def test_default_of_cleared_action_is_free(self):
        # "open_tab" comes before "reopen_closed" in ACTIONS.
        out = keymap.clean_custom({"reopen_closed": "", "open_tab": "ctrl+shift+t"})
        self.assertEqual(out, {"reopen_closed": "", "open_tab": "ctrl+shift+t"})
        self.assertIsNone(keymap.owner(out, "ctrl+shift+t", "open_tab"))

    def test_default_of_kept_action_clashes(self):
        self.assertEqual(keymap.clean_custom({"open_tab": "ctrl+shift+t"}), {})

    def test_first_of_two_clashing_customs_stays(self):
        out = keymap.clean_custom({"open_tab": "ctrl+shift+x", "copy_url": "ctrl+shift+x"})
        self.assertEqual(out, {"open_tab": "ctrl+shift+x"})


class ImporterTest(unittest.TestCase):
    def test_deep_json_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "Bookmarks"), "w") as handle:
                handle.write("[" * 100000 + "]" * 100000)
            self.assertEqual(importer.chromium_bookmarks(tmp), [])

    def test_big_wal_is_not_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "db")
            open(db, "wb").close()
            with open(db + "-wal", "wb") as handle:
                handle.write(b"x")
            dest = os.path.join(tmp, "out")
            os.mkdir(dest)
            with mock.patch.object(importer, "FILE_MAX", 0):
                with mock.patch("os.path.getsize", side_effect=lambda p: 0 if p == db else 1):
                    try:
                        importer._open_copy(db, dest)
                    except Exception:  # noqa: BLE001 - the copy is not a real database
                        pass
            self.assertFalse(os.path.exists(os.path.join(dest, "db.sqlite-wal")))


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._old = {k: os.environ.get(k) for k in
                     ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")}
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp.name, "d")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.tmp.name, "c")
        os.environ["XDG_CACHE_HOME"] = os.path.join(self.tmp.name, "k")
        self.addCleanup(self._restore)

    def _restore(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_import_has_one_total_cap(self):
        with mock.patch.object(store, "BOOKMARKS_TOTAL_CAP", 3):
            data = store.Store()
            marks = [{"url": "https://a.com/%d" % n, "title": "t"} for n in range(5)]
            self.assertEqual(data.import_entries(marks, [])[0], 3)
            more = [{"url": "https://b.com/%d" % n, "title": "t"} for n in range(5)]
            self.assertEqual(data.import_entries(more, [])[0], 0)
            self.assertEqual(len(data.bookmarks), 3)

    def test_bad_proxy_fields_reset_mode(self):
        cfg = os.path.join(self.tmp.name, "c", store.APP_DIR)
        os.makedirs(cfg)
        with open(os.path.join(cfg, "settings.json"), "w") as handle:
            json.dump({"privacy_proxy": "http", "privacy_proxy_host": "",
                       "privacy_proxy_port": 0}, handle)
        self.assertEqual(store.Store(read_only=True).settings["privacy_proxy"], "system")
        with open(os.path.join(cfg, "settings.json"), "w") as handle:
            json.dump({"privacy_proxy": "socks", "privacy_proxy_host": "p.example",
                       "privacy_proxy_port": 1080}, handle)
        self.assertEqual(store.Store(read_only=True).settings["privacy_proxy"], "socks")


if __name__ == "__main__":
    unittest.main()
