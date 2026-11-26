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
        # Upstream: SpaceRoutes.swift:62-90. All three are "notion.so".
        for typed in ("https://www.Notion.so/x", "notion.so", "*.notion.so", "www.notion.so",
                      "notion.so."):
            self.assertEqual(linkroutes.clean_host(typed), "notion.so", typed)
        self.assertEqual(linkroutes.clean_host("www.com"), "www.com")
        self.assertEqual(linkroutes.clean_host("localhost"), "localhost")
        self.assertEqual(linkroutes.clean_host("[::1]"), "::1")
        self.assertEqual(linkroutes.clean_host("bücher.example"), "xn--bcher-kva.example")
        for bad in (None, 3, "", "*.", "*", "a..b", "-a.com", "a-.com", "a b.com", ".a.com",
                    "a/b.com", "x*.com", "*.*.com", "a" * 64 + ".com",
                    "a.com:80", "com", "::zz"):
            self.assertIsNone(linkroutes.clean_host(bad), bad)

    def test_clean_rules(self):
        good = rules(("a.com", A), ("b.com", B))
        self.assertEqual(linkroutes.clean_rules(good), good)
        # An older version saved "*.b.com": it is read as "b.com".
        self.assertEqual(linkroutes.clean_rules(rules(("*.b.com", B), ("b.com", A))),
                         rules(("b.com", B)))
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
    def test_site_and_subdomains(self):
        # Upstream: SpaceRoutes.swift:97-102. A site covers its sub-sites.
        table = rules(("example.com", A), ("docs.example.com", B))
        self.assertEqual(linkroutes.match("example.com", table), A)
        self.assertEqual(linkroutes.match("EXAMPLE.com", table), A)
        self.assertEqual(linkroutes.match("www.example.com", table), A)
        self.assertEqual(linkroutes.match("mail.example.com", table), A)
        self.assertEqual(linkroutes.match("docs.example.com", table), B)
        self.assertEqual(linkroutes.match("x.docs.example.com", table), B)
        self.assertEqual(linkroutes.match("a.b.docs.example.com", table), B)

    def test_traps(self):
        table = rules(("host.com", B))
        self.assertIsNone(linkroutes.match("evilhost.com", table))
        self.assertIsNone(linkroutes.match("host.com.evil.net", table))
        self.assertEqual(linkroutes.match("x.host.com", table), B)
        self.assertEqual(linkroutes.match("host.com", table), B)
        self.assertIsNone(linkroutes.match("", table))
        self.assertIsNone(linkroutes.match(None, table))

    def test_longest_site_wins(self):
        table = rules(("example.com", A), ("shop.example.com", B), ("a.shop.example.com", A))
        self.assertEqual(linkroutes.match("b.shop.example.com", table), B)
        self.assertEqual(linkroutes.match("a.shop.example.com", table), A)
        self.assertEqual(linkroutes.match("other.example.com", table), A)
        self.assertIsNone(linkroutes.match("other.com", table))

    def test_ipv6_only_its_own_rule(self):
        table = rules(("::1", A), ("example.com", B))
        self.assertEqual(linkroutes.match("::1", table), A)
        self.assertIsNone(linkroutes.match("::2", table))

    def test_idn_and_dot(self):
        table = rules(("xn--bcher-kva.example", A))
        self.assertEqual(linkroutes.match("BÜCHER.example", table), A)
        self.assertEqual(linkroutes.match("xn--bcher-kva.example.", table), A)

    def test_drop_missing(self):
        table = rules(("a.com", A), ("b.com", B))
        self.assertEqual(linkroutes.drop_missing(table, {B}), rules(("b.com", B)))


class SizeTest(unittest.TestCase):
    def test_popup_size(self):
        # Upstream: Windows.swift:350-354. Default 480 by 600, least 200 by 150,
        # most the screen.
        self.assertEqual(linkroutes.popup_size(420, 300, 1920, 1080), (420, 300))
        self.assertEqual(linkroutes.popup_size(10, 10, 1920, 1080), (200, 150))
        self.assertEqual(linkroutes.popup_size(9999, 9999, 1920, 1080), (1920, 1080))
        self.assertEqual(linkroutes.popup_size(300.7, 200.2, 1920, 1080), (300, 200))
        self.assertEqual(linkroutes.popup_size(None, 300, 1920, 1080), (480, 300))
        self.assertEqual(linkroutes.popup_size(300, 0, 1920, 1080), (300, 600))
        self.assertEqual(linkroutes.popup_size(float("nan"), True, 1920, 1080), (480, 600))
        self.assertEqual(linkroutes.popup_size(float("inf"), "3", 1920, 1080), (480, 600))
        self.assertEqual(linkroutes.popup_size(500, 700, 300, 100), (300, 150))


class AskedSizeTest(unittest.TestCase):
    def test_asked_size(self):
        self.assertEqual(linkroutes.asked_size(420, 300, 1280, 1410, 1920, 1080), (420, 300))
        self.assertEqual(linkroutes.asked_size(5000, 300, 1280, 1410, 1920, 1080), (1920, 300))
        # A width or a height alone is a size: the other one is the default.
        self.assertEqual(linkroutes.asked_size(400, 0, 1280, 1410, 1920, 1080), (400, 600))
        self.assertEqual(linkroutes.asked_size(0, 400, 1280, 1410, 1920, 1080), (480, 400))
        # The size of the main window means that the page asked for no size.
        self.assertIsNone(linkroutes.asked_size(1280, 1410, 1280, 1410, 1920, 1080))
        self.assertIsNone(linkroutes.asked_size(1281, 1409, 1280, 1410, 1920, 1080))
        self.assertIsNone(linkroutes.asked_size(0, 0, 1280, 1410, 1920, 1080))
        self.assertIsNone(linkroutes.asked_size(None, True, 1280, 1410, 1920, 1080))
