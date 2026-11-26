"""Tests for the background writer, the history index and the debounced saves."""

import json
import os
import stat
import tempfile
import threading
import time
import unittest
from unittest import mock

from cruxx_browser import diskq, store


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def path(self, name="a.json"):
        return os.path.join(self.tmp.name, name)

    def test_atomic_write_mode_and_no_temp_file(self):
        path = self.path()
        queue = diskq.DiskQueue()
        queue.put(path, b'{"a": 1}')
        queue.drain()
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), b'{"a": 1}')
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(os.listdir(self.tmp.name), ["a.json"])

    def test_newer_write_replaces_waiting_older_write(self):
        gate = threading.Event()
        seen = []

        def slow(path, data):
            if not seen:
                gate.wait(5)
            seen.append(data)

        queue = diskq.DiskQueue(writer=slow)
        queue.put(self.path("a"), b"first")
        deadline = time.time() + 5
        while not queue._busy and time.time() < deadline:
            time.sleep(0.01)
        # The worker holds "first". These two wait. The older one is dropped.
        queue.put(self.path("b"), b"old")
        queue.put(self.path("b"), b"new")
        self.assertEqual(queue.waiting(), 1)
        gate.set()
        queue.drain()
        self.assertEqual(seen, [b"first", b"new"])

    def test_write_now_drops_waiting_write(self):
        gate = threading.Event()
        seen = []

        def writer(path, data):
            if path.endswith("hold"):
                gate.wait(5)
            seen.append((os.path.basename(path), data))

        queue = diskq.DiskQueue(writer=writer)
        queue.put(self.path("hold"), b"x")
        deadline = time.time() + 5
        while not queue._busy and time.time() < deadline:
            time.sleep(0.01)
        queue.put(self.path("p"), b"old")
        gate.set()
        queue.write_now(self.path("p"), b"now")
        queue.drain()
        self.assertEqual([d for n, d in seen if n == "p"][-1], b"now")

    def test_error_is_logged_not_raised_and_callback_runs(self):
        failed = []

        def bad(path, data):
            raise OSError("disk full")

        queue = diskq.DiskQueue(writer=bad)
        with self.assertLogs("cruxx_browser.diskq", "WARNING"):
            queue.put(self.path(), b"x", failed.append)
            queue.drain()
        self.assertEqual(failed, [self.path()])
        # The worker still runs after an error.
        queue._writer = lambda p, d: failed.append(d)
        queue.put(self.path(), b"y")
        queue.drain()
        self.assertEqual(failed[-1], b"y")

    def test_failed_write_keeps_old_file(self):
        path = self.path()
        diskq.write_atomic(path, b"old")
        with mock.patch("os.replace", side_effect=OSError("no")):
            with self.assertRaises(OSError):
                diskq.write_atomic(path, b"new")
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), b"old")
        self.assertEqual(os.listdir(self.tmp.name), ["a.json"])


class StoreWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME")}
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp.name, "d")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.tmp.name, "c")
        self.addCleanup(self.restore)

    def restore(self):
        diskq.drain()
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_close_flushes_history_and_session(self):
        data = store.Store()
        data.add_visit("https://a.example/", "A")
        data.save_session([], 0, "left")
        data.close()
        with open(os.path.join(store.data_dir(), "history.json")) as handle:
            self.assertEqual(json.load(handle)[0]["url"], "https://a.example/")
        self.assertTrue(os.path.exists(os.path.join(store.data_dir(), "session.json")))

    def test_same_session_bytes_are_not_written_again(self):
        data = store.Store()
        with mock.patch.object(diskq, "put") as put:
            data.save_session([], 0, "left", space_rows=[
                {"name": "H", "icon": "H", "tabs": [], "active": 0, "splits": [],
                 "id": "x", "colour": 0, "shares_sign_ins": True}])
            data.save_session([], 0, "left", space_rows=[
                {"name": "H", "icon": "H", "tabs": [], "active": 0, "splits": [],
                 "id": "x", "colour": 0, "shares_sign_ins": True}])
            self.assertEqual(put.call_count, 1)
            data.save_session([], 0, "top")
            self.assertEqual(put.call_count, 2)

    def test_failed_write_is_tried_again(self):
        data = store.Store()
        with mock.patch.object(diskq, "put") as put:
            data.save_session([], 0, "left")
            callback = put.call_args[0][2]
            callback(put.call_args[0][0])
            data.save_session([], 0, "left")
            self.assertEqual(put.call_count, 2)

    def test_clean_history_arms_no_timer_and_change_does(self):
        data = store.Store()
        calls = []
        data.on_dirty = lambda: calls.append(1)
        data.flush()
        self.assertEqual(calls, [])
        data.add_visit("https://a.example/", "A")
        self.assertEqual(calls, [1])

    def test_read_only_store_writes_nothing(self):
        data = store.Store(read_only=True)
        data.add_visit("https://a.example/", "A")
        data.close()
        self.assertFalse(os.path.exists(os.path.join(store.data_dir(), "history.json")))


def old_add_visit(history, url, title, now, cap):
    """The linear scan that the index replaced."""
    for entry in history:
        if entry["url"] == url:
            entry["visits"] += 1
            entry["last"] = now
            if title:
                entry["title"] = title
            break
    else:
        history.append({"url": url, "title": title or "", "visits": 1, "last": now})
        if len(history) > cap:
            history.sort(key=lambda e: e["last"])
            del history[:len(history) - cap]


class HistoryIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME")}
        os.environ["XDG_DATA_HOME"] = os.path.join(self.tmp.name, "d")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.tmp.name, "c")
        self.addCleanup(self.restore)

    def restore(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_index_gives_same_result_as_scan_with_cap(self):
        data = store.Store(read_only=True)
        old = []
        clock = [1000.0]
        urls = ["https://s%d.example/" % (i % 7) for i in range(40)] + \
               ["https://t%d.example/" % i for i in range(30)] + \
               ["https://s%d.example/" % (i % 3) for i in range(20)]
        with mock.patch.object(store, "HISTORY_CAP", 10), \
                mock.patch.object(store.time, "time", lambda: clock[0]):
            for i, url in enumerate(urls):
                clock[0] += 1
                title = "" if i % 4 == 0 else "T%d" % i
                data.add_visit(url, title)
                old_add_visit(old, url, title, clock[0], 10)
                self.assertEqual(data.history, old)
        self.assertEqual(len(data.history), 10)

    def test_index_follows_remove_clear_and_assign(self):
        data = store.Store(read_only=True)
        data.add_visit("https://a.example/", "A")
        data.add_visit("https://b.example/", "B")
        data.remove_history("https://a.example/")
        data.add_visit("https://a.example/", "A2")
        self.assertEqual([e["url"] for e in data.history],
                         ["https://b.example/", "https://a.example/"])
        self.assertEqual(data.history[1]["visits"], 1)
        data.clear_history()
        data.add_visit("https://b.example/", "B")
        self.assertEqual(data.history[0]["visits"], 1)
        data.history = [{"url": "https://c.example/", "title": "", "visits": 4, "last": 1.0}]
        data.add_visit("https://c.example/", "C")
        self.assertEqual(data.history[0]["visits"], 5)

    def test_non_web_url_is_ignored(self):
        data = store.Store(read_only=True)
        data.add_visit("file:///etc/passwd", "x")
        self.assertEqual(data.history, [])


if __name__ == "__main__":
    unittest.main()
