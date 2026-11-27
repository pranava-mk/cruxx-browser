"""Pass M, agent B: data safety, spelling, download helpers."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cruxx_browser import diskq, downloadbutton, spelllang, store  # noqa: E402


class SpellLanguages(unittest.TestCase):
    def test_region_first(self):
        self.assertEqual(spelllang.languages(["de_AT.UTF-8", "de_AT", "de.UTF-8", "de", "C"]),
                         ["de_AT", "de"])

    def test_fallback(self):
        self.assertEqual(spelllang.languages(["C", "POSIX", ""]), ["en_US"])
        self.assertEqual(spelllang.languages(None), ["en_US"])

    def test_locale_names(self):
        env = {"LANG": "fr_FR.UTF-8", "LANGUAGE": "fr_FR:en"}
        self.assertEqual(spelllang.locale_names(env), ["fr_FR", "en", "fr_FR.UTF-8"])

    def test_row_text_without_dictionary(self):
        text = spelllang.row_text(["en_US"], {"XDG_DATA_DIRS": "/nonexistent"},
                                  exists=lambda p: False)
        self.assertIn("Install a hunspell dictionary", text)

    def test_row_text_with_dictionary(self):
        text = spelllang.row_text(["en_US"], {}, exists=lambda p: p.endswith("en_US.dic"))
        self.assertNotIn("Install", text)


class MayOpen(unittest.TestCase):
    def test_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            def make(name, mode=0o600):
                path = os.path.join(tmp, name)
                with open(path, "w") as handle:
                    handle.write("x")
                os.chmod(path, mode)
                return path
            self.assertTrue(downloadbutton.may_open(make("a.pdf")))
            self.assertFalse(downloadbutton.may_open(make("a.desktop")))
            self.assertFalse(downloadbutton.may_open(make("run.SH")))
            self.assertFalse(downloadbutton.may_open(make("tool", 0o755)))
            self.assertFalse(downloadbutton.may_open(os.path.join(tmp, "missing.pdf")))


class DrainTimeout(unittest.TestCase):
    def test_hung_write_does_not_hang_drain(self):
        gate = []

        def slow(path, data):
            while not gate:
                time.sleep(0.01)

        queue = diskq.DiskQueue(writer=slow)
        queue.put("/x", b"1")
        start = time.monotonic()
        self.assertFalse(queue.drain(timeout=0.2))
        self.assertLess(time.monotonic() - start, 2)
        gate.append(1)
        self.assertTrue(queue.drain(timeout=2))


class DataSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = {k: os.environ.get(k) for k in
               ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")}
        for key, sub in (("XDG_DATA_HOME", "d"), ("XDG_CONFIG_HOME", "c"),
                         ("XDG_CACHE_HOME", "k")):
            os.environ[key] = os.path.join(self.tmp.name, sub)

        def restore():
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.addCleanup(restore)

    def test_caps_on_visit(self):
        st = store.Store()
        st.add_visit("http://a.test/", "t" * 5000)
        self.assertEqual(len(st.history[0]["title"]), store.TITLE_MAX)
        st.add_visit("http://a.test/" + "x" * 3000, "long")
        self.assertEqual(len(st.history), 1)

    def test_caps_on_load(self):
        os.makedirs(os.path.join(self.tmp.name, "d", "cruxx-browser"), exist_ok=True)
        st = store.Store()
        path = st._p("history.json")
        rows = [{"url": "http://a.test/", "title": "t" * 5000, "visits": 1, "last": 1},
                {"url": "http://b.test/" + "x" * 3000, "title": "", "visits": 1, "last": 1}]
        with open(path, "w") as handle:
            json.dump(rows, handle)
        st = store.Store()
        self.assertEqual([len(e["title"]) for e in st.history], [store.TITLE_MAX])

    def test_session_caps_save_and_load(self):
        st = store.Store()
        row = {"url": "http://a.test/" + "x" * 3000, "title": "t" * 900, "pinned": False,
               "custom_title": "", "home": "", "pin_title": "", "listed": False,
               "folder": "", "group": ""}
        st.save_session([row], 0, "left")
        diskq.drain()
        with open(st._p("session.json")) as handle:
            saved = json.load(handle)
        tab = saved["spaces"][0]["tabs"][0]
        self.assertEqual(tab["url"], "")
        self.assertEqual(len(tab["title"]), store.TITLE_MAX)
        loaded = store.Store().load_session()
        self.assertEqual(len(loaded["tabs"]), 1)

    def test_corrupt_session_is_reported_and_pruned(self):
        st = store.Store()
        path = st._p("session.json")
        for n in range(5):
            with open(path, "w") as handle:
                handle.write("{bad")
            # Old copies with different times.
            with open("%s.bad-%d" % (path, 100 + n), "w") as handle:
                handle.write("old")
        loaded = st.load_session()
        self.assertTrue(st.recovered.startswith(path + ".bad-"))
        self.assertTrue(os.path.exists(st.recovered))
        self.assertEqual(len(loaded["tabs"]), 0)
        copies = [n for n in os.listdir(os.path.dirname(path)) if ".bad-" in n]
        self.assertEqual(len(copies), store.KEEP_MOVED)
        # A good file clears the report.
        st.load_session()
        self.assertEqual(st.recovered, "")

    def test_failed_write_calls_hook_and_keeps_memory(self):
        st = store.Store()
        seen = []
        st.on_write_error = seen.append
        st.add_bookmark("http://a.test/", "a")
        path = st._p("bookmarks.json")
        os.unlink(path)
        os.makedirs(path)  # a folder in the way: the rename fails
        with self.assertRaises(OSError):
            st.add_bookmark("http://b.test/", "b")
        self.assertEqual([b["url"] for b in st.bookmarks], ["http://a.test/"])
        with self.assertRaises(OSError):
            st.remove_bookmark("http://a.test/")
        self.assertEqual([b["url"] for b in st.bookmarks], ["http://a.test/"])
        self.assertEqual(seen, ["bookmarks.json", "bookmarks.json"])

    def test_background_failure_calls_hook(self):
        st = store.Store()
        seen = []
        st.on_write_error = seen.append
        st._background_failed(st._p("session.json"))
        self.assertEqual(seen, ["session.json"])


if __name__ == "__main__":
    unittest.main()
