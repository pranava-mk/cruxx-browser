"""Tests for link rules, the little window size and the store keys of the link rows."""

import json
import os
import tempfile
import unittest
from unittest import mock

from cruxx_browser import linkroutes, store

A = "a" * 32
B = "b" * 32


def rules(*pairs):
    return [{"host": h, "space_id": s} for h, s in pairs]


class HostTest(unittest.TestCase):
    def test_clean_host(self):
        self.assertEqual(linkroutes.clean_host(" Example.COM "), "example.com")
        self.assertEqual(linkroutes.clean_host("*.Example.com"), "*.example.com")
        self.assertEqual(linkroutes.clean_host("localhost"), "localhost")
        self.assertEqual(linkroutes.clean_host("bücher.example"), "xn--bcher-kva.example")
        for bad in (None, 3, "", "*.", "*", "a..b", "-a.com", "a-.com", "a b.com", ".a.com",
                    "a.com.", "a/b.com", "x*.com", "*.*.com", "a" * 64 + ".com",
                    "a.com:80", "http://a.com"):
            self.assertIsNone(linkroutes.clean_host(bad), bad)

    def test_clean_rules(self):
        good = rules(("a.com", A), ("*.b.com", B))
        self.assertEqual(linkroutes.clean_rules(good), good)
        self.assertEqual(linkroutes.clean_rules(rules(("A.com", A), ("a.com", B))),
                         rules(("a.com", A)))
        for bad in (None, {}, [1], rules(("a.com", "short")), rules(("bad host", A)),
                    [{"host": "a.com"}], rules(*[("h%d.com" % i, A) for i in range(201)])):
            self.assertIsNone(linkroutes.clean_rules(bad))
        full = rules(*[("h%d.com" % i, A) for i in range(200)])
        self.assertEqual(len(linkroutes.clean_rules(full)), 200)

    def test_clean_other(self):
        self.assertEqual(linkroutes.clean_other(""), "")
        self.assertEqual(linkroutes.clean_other(A), A)
        for bad in (None, "x", 1, A.upper()):
            self.assertIsNone(linkroutes.clean_other(bad))


class MatchTest(unittest.TestCase):
    def test_exact_and_suffix(self):
        table = rules(("example.com", A), ("*.docs.example.com", B))
        self.assertEqual(linkroutes.match("example.com", table), A)
        self.assertEqual(linkroutes.match("EXAMPLE.com", table), A)
        self.assertEqual(linkroutes.match("www.example.com", table), A)
        self.assertEqual(linkroutes.match("x.docs.example.com", table), B)
        self.assertEqual(linkroutes.match("a.b.docs.example.com", table), B)
        self.assertIsNone(linkroutes.match("docs.example.com", table))
        self.assertIsNone(linkroutes.match("mail.example.com", table))

    def test_traps(self):
        table = rules(("*.host.com", A), ("host.com", B))
        self.assertIsNone(linkroutes.match("evilhost.com", table[:1]))
        self.assertIsNone(linkroutes.match("host.com.evil.net", table))
        self.assertIsNone(linkroutes.match("host.com", table[:1]))
        self.assertEqual(linkroutes.match("x.host.com", table), A)
        self.assertEqual(linkroutes.match("host.com", table), B)
        self.assertIsNone(linkroutes.match("", table))
        self.assertIsNone(linkroutes.match(None, table))

    def test_longer_suffix_wins_and_exact_wins(self):
        table = rules(("*.com", A), ("*.shop.example.com", B), ("a.shop.example.com", A))
        self.assertEqual(linkroutes.match("b.shop.example.com", table), B)
        self.assertEqual(linkroutes.match("a.shop.example.com", table), A)
        self.assertEqual(linkroutes.match("other.com", table), A)

    def test_idn_and_dot(self):
        table = rules(("xn--bcher-kva.example", A))
        self.assertEqual(linkroutes.match("BÜCHER.example", table), A)
        self.assertEqual(linkroutes.match("xn--bcher-kva.example.", table), A)

    def test_drop_missing(self):
        table = rules(("a.com", A), ("b.com", B))
        self.assertEqual(linkroutes.drop_missing(table, {B}), rules(("b.com", B)))


class SizeTest(unittest.TestCase):
    def test_clamp(self):
        self.assertEqual(linkroutes.clamp_size(420, 300), (420, 300))
        self.assertEqual(linkroutes.clamp_size(10, 10), (200, 150))
        self.assertEqual(linkroutes.clamp_size(9999, 9999), (1600, 1200))
        self.assertEqual(linkroutes.clamp_size(300.7, 200.2), (300, 200))
        for bad in ((0, 300), (300, 0), (-1, 5), (None, 4), (True, 4),
                    (float("nan"), 3), ("3", 4)):
            self.assertIsNone(linkroutes.clamp_size(*bad))


class AskedSizeTest(unittest.TestCase):
    def test_asked_size(self):
        self.assertEqual(linkroutes.asked_size(420, 300, 1280, 1410), (420, 300))
        self.assertEqual(linkroutes.asked_size(5000, 300, 1280, 1410), (1600, 300))
        # The size of the main window means that the page asked for no size.
        self.assertIsNone(linkroutes.asked_size(1280, 1410, 1280, 1410))
        self.assertIsNone(linkroutes.asked_size(1281, 1409, 1280, 1410))
        self.assertIsNone(linkroutes.asked_size(0, 0, 1280, 1410))


class StoreTest(unittest.TestCase):
    def test_defaults_and_check(self):
        d = store.DEFAULT_SETTINGS
        self.assertFalse(d["spaces_links"])
        self.assertEqual(d["spaces_link_rules"], [])
        self.assertEqual(d["spaces_link_other"], "")
        for key in ("links_ask", "links_little", "launcher_little"):
            self.assertIs(d[key], False)
        self.assertIs(d["tabs_popup_windows"], True)
        good = rules(("a.com", A))
        self.assertEqual(store.check_option("spaces_link_rules", good), good)
        for key, bad in (("spaces_link_rules", [{"host": "x y", "space_id": A}]),
                         ("spaces_link_other", "nope"), ("links_ask", "yes"),
                         ("tabs_popup_windows", 1)):
            with self.assertRaises(ValueError):
                store.check_option(key, bad)
        self.assertEqual(store.check_option("spaces_link_other", A), A)

    def test_load_drops_bad_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_DATA_HOME": tmp + "/d", "XDG_CONFIG_HOME": tmp + "/c",
                   "XDG_CACHE_HOME": tmp + "/k"}
            with mock.patch.dict(os.environ, env):
                os.makedirs(tmp + "/c/cruxx-browser", mode=0o700)
                path = os.path.join(store.config_dir(), "settings.json")
                with open(path, "w") as handle:
                    json.dump({"spaces_link_rules": [{"host": "bad host", "space_id": A}],
                               "spaces_link_other": 5, "links_little": True}, handle)
                settings = store.Store(read_only=True).settings
                self.assertEqual(settings["spaces_link_rules"], [])
                self.assertEqual(settings["spaces_link_other"], "")
                self.assertTrue(settings["links_little"])
                with open(path, "w") as handle:
                    json.dump({"spaces_link_rules": rules(("a.com", A)),
                               "spaces_link_other": B}, handle)
                settings = store.Store(read_only=True).settings
                self.assertEqual(settings["spaces_link_rules"], rules(("a.com", A)))
                self.assertEqual(settings["spaces_link_other"], B)


if __name__ == "__main__":
    unittest.main()
