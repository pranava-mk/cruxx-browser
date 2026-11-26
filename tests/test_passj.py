"""Tests for pass J: gradients of spaces (more classes are added below)."""

import unittest

import json
import os
import tempfile

from cruxx_browser import panelsites, pinfolders, spacegrad, spaces, store, tabgroups, tabmenu


class GradientTests(unittest.TestCase):
    def test_clean_needs_two_colours(self):
        self.assertIsNone(spacegrad.clean_gradient({"colours": ["#112233"]}))
        self.assertIsNone(spacegrad.clean_gradient({"colours": ["#112233", "red"]}))
        self.assertIsNone(spacegrad.clean_gradient("x"))
        self.assertIsNone(spacegrad.clean_gradient({"colours": "#112233"}))

    def test_clean_caps_colours_and_normalises(self):
        got = spacegrad.clean_gradient(
            {"colours": ["#aabbcc", "112233", 5, "#000000", "#ffffff"], "angle": 400})
        self.assertEqual(got["colours"], ["#AABBCC", "#112233", "#000000"])
        self.assertEqual(got["angle"], 40.0)
        self.assertFalse(got["grain"])

    def test_clean_angle_and_grain(self):
        base = {"colours": ["#112233", "#445566"]}
        for bad in (float("nan"), float("inf"), True, "90", None):
            got = spacegrad.clean_gradient(dict(base, angle=bad, grain="yes"))
            self.assertEqual(got["angle"], spacegrad.DEFAULT_ANGLE)
            self.assertFalse(got["grain"])
        self.assertTrue(spacegrad.clean_gradient(dict(base, grain=True))["grain"])

    def test_strength(self):
        self.assertEqual(spacegrad.clean_strength("vivid"), "vivid")
        self.assertEqual(spacegrad.clean_strength("loud"), "subtle")
        self.assertEqual(spacegrad.clean_strength(3), "subtle")
        self.assertEqual(spacegrad.opacity("subtle", False), spaces.WASH_LIGHT)
        self.assertEqual(spacegrad.opacity("subtle", True), spaces.WASH_DARK)

    def test_stops_are_hex_and_even(self):
        got = spacegrad.stops(spacegrad.make(spacegrad.PRESETS[3][1]), count=7)
        self.assertEqual(len(got), 7)
        self.assertTrue(all(len(c) == 7 and c[0] == "#" for c in got))
        self.assertEqual(spacegrad.stops({"colours": []}), [])

    def test_hold_band(self):
        black = spacegrad.held(spacegrad.from_hex("#000000"))
        white = spacegrad.held(spacegrad.from_hex("#FFFFFF"))
        self.assertAlmostEqual(black[0], spacegrad.LIGHTNESS_BAND[0])
        self.assertAlmostEqual(white[0], spacegrad.LIGHTNESS_BAND[1])

    def test_css_only_safe_text(self):
        css = spacegrad.wash_css(spacegrad.make(spacegrad.PRESETS[0][1], 90, True),
                                 None, "rich", True, "file:///tmp/g.png")
        self.assertIn("linear-gradient(90deg", css)
        self.assertIn('url("file:///tmp/g.png")', css)
        self.assertEqual(spacegrad.wash_css(None, "#4285F5", "subtle", False), "")
        self.assertIn("linear-gradient(", spacegrad.wash_css(None, "#4285F5", "vivid", False))

    def test_starting_from_colour(self):
        self.assertEqual(spacegrad.starting_from(0)["colours"], list(spacegrad.PRESETS[1][1]))
        self.assertEqual(len(spacegrad.starting_from(1)["colours"]), 2)
        self.assertEqual(spacegrad.starting_from(99)["colours"], list(spacegrad.PRESETS[1][1]))


class SpaceMigrationTests(unittest.TestCase):
    def _tabs(self, rows):
        return [r for r in rows if isinstance(r, dict)]

    def test_old_session_keeps_colour_no_gradient(self):
        got = spaces.migrate({"spaces": [{"name": "A", "colour": 3, "tabs": []}]}, self._tabs)
        space = got["spaces"][0]
        self.assertEqual(space["colour"], 3)
        self.assertIsNone(space["gradient"])
        self.assertEqual(space["strength"], "subtle")

    def test_bad_fields_drop(self):
        raw = {"spaces": [{"name": "A", "colour": 2, "tabs": [], "strength": {},
                           "gradient": {"colours": ["#zzzzzz", "#112233"]}}]}
        space = spaces.migrate(raw, self._tabs)["spaces"][0]
        self.assertIsNone(space["gradient"])
        self.assertEqual(space["strength"], "subtle")
        self.assertEqual(space["colour"], 2)

    def test_gradient_kept(self):
        raw = {"spaces": [{"name": "A", "tabs": [], "strength": "rich",
                           "gradient": {"colours": ["#112233", "#445566"], "angle": 10}}]}
        space = spaces.migrate(raw, self._tabs)["spaces"][0]
        self.assertEqual(space["gradient"]["angle"], 10.0)
        self.assertEqual(space["strength"], "rich")
        made = spaces.Space("A", gradient=space["gradient"], strength="bad")
        self.assertEqual(made.strength, "subtle")


class Pin:
    def __init__(self, folder=""):
        self.folder = folder


class FolderTests(unittest.TestCase):
    def chain(self, count):
        folders, parent = [], ""
        for number in range(count):
            folder = pinfolders.make("F%d" % number, parent)
            folders.append(folder)
            parent = folder["id"]
        return folders

    def test_depth_limit(self):
        folders = self.chain(5)
        clean = pinfolders.sanitized(folders)
        for folder in clean:
            self.assertLessEqual(pinfolders.depth_of(folder["id"], clean), pinfolders.MAX_DEPTH)
        self.assertEqual(len(clean), 5)

    def test_can_make_and_move(self):
        folders = self.chain(3)
        self.assertTrue(pinfolders.can_make("", folders))
        self.assertTrue(pinfolders.can_make(folders[1]["id"], folders))
        self.assertFalse(pinfolders.can_make(folders[2]["id"], folders))
        self.assertFalse(pinfolders.can_make("0" * 32, folders))
        other = pinfolders.make("O")
        both = folders + [other]
        self.assertFalse(pinfolders.can_move(folders[0]["id"], folders[1]["id"], folders))
        self.assertFalse(pinfolders.can_move(other["id"], folders[2]["id"], both))
        self.assertTrue(pinfolders.can_move(folders[2]["id"], "", folders))

    def test_cycle_and_self_parent_cut(self):
        a, b = pinfolders.make("A"), pinfolders.make("B")
        a["parent"], b["parent"] = b["id"], a["id"]
        clean = pinfolders.sanitized([a, b, dict(a), {"id": "x"}, "no"])
        self.assertEqual(len(clean), 2)
        self.assertTrue(any(f["parent"] == "" for f in clean))
        c = pinfolders.make("C")
        c["parent"] = c["id"]
        self.assertEqual(pinfolders.sanitized([c])[0]["parent"], "")

    def test_name_and_flags_validated(self):
        raw = {"id": pinfolders.new_id(), "name": "x" * 500, "parent": 5, "collapsed": "yes"}
        got = pinfolders.sanitized([raw])[0]
        self.assertEqual(len(got["name"]), pinfolders.NAME_MAX)
        self.assertEqual(got["parent"], "")
        self.assertFalse(got["collapsed"])
        self.assertEqual(pinfolders.sanitized([dict(raw, name="  ")])[0]["name"],
                         pinfolders.DEFAULT_NAME)

    def test_count_cap(self):
        many = [pinfolders.make("F") for _ in range(pinfolders.MAX_FOLDERS + 10)]
        self.assertEqual(len(pinfolders.sanitized(many)), pinfolders.MAX_FOLDERS)
        self.assertFalse(pinfolders.can_make("", pinfolders.sanitized(many)))
        self.assertEqual(pinfolders.sanitized("x"), [])

    def test_lines_order_and_fold(self):
        a, b = pinfolders.make("A"), pinfolders.make("B")
        inner = pinfolders.make("In", a["id"])
        pins = [(1, ""), (2, a["id"]), (3, inner["id"]), (4, b["id"]), (5, "gone")]
        got = pinfolders.lines(pins, [a, b, inner])
        kinds = [(k, v if k == "pin" else v["name"], d) for k, v, d in got]
        self.assertEqual(kinds, [("folder", "A", 0), ("folder", "In", 1), ("pin", 3, 2),
                                 ("pin", 2, 1), ("folder", "B", 0), ("pin", 4, 1),
                                 ("pin", 1, 0), ("pin", 5, 0)])
        a["collapsed"] = True
        got = pinfolders.lines(pins, [a, b, inner], showing=3)
        self.assertEqual([(k, v if k == "pin" else v["name"]) for k, v, _d in got],
                         [("folder", "A"), ("pin", 3), ("folder", "B"), ("pin", 4),
                          ("pin", 1), ("pin", 5)])

    def test_removing_moves_up(self):
        a = pinfolders.make("A")
        b = pinfolders.make("B", a["id"])
        pin, other = Pin(b["id"]), Pin(a["id"])
        kept = pinfolders.removing(b["id"], [a, b], [pin, other])
        self.assertEqual([f["name"] for f in kept], ["A"])
        self.assertEqual(pin.folder, a["id"])
        kept = pinfolders.removing(a["id"], kept, [pin, other])
        self.assertEqual(kept, [])
        self.assertEqual((pin.folder, other.folder), ("", ""))

    def test_ordered_ids_open(self):
        a = pinfolders.make("A")
        a["collapsed"] = True
        self.assertEqual(pinfolders.ordered_ids([(1, ""), (2, a["id"])], [a]), [2, 1])

    def test_menu_items(self):
        state = {"pinned": True, "wandered": False, "private": False, "pinnable": True,
                 "can_rehome": False, "can_move": True, "in_split": False,
                 "can_split": False, "has_url": True, "muted": False, "can_sleep": False,
                 "awake_item": False, "side": "left", "can_close_others": False,
                 "can_close_below": False, "listed": True, "pin_rows": True}
        keys = [k for k, _l, _e in tabmenu.items(state)]
        self.assertNotIn("folder_new", keys)
        keys = [k for k, _l, _e in tabmenu.items(dict(state, folder_ok=True, folder_list=True,
                                                      in_folder=True))]
        for key in ("folder_new", "folder_move", "folder_out"):
            self.assertIn(key, keys)


class FolderSessionTests(unittest.TestCase):
    def load(self, raw):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "session.json"), "w") as handle:
            json.dump(raw, handle)
        os.chmod(d, 0o700)
        return self._store(d).load_session()

    def _store(self, d):
        found = store.Store(read_only=True)
        found._p = lambda name: os.path.join(d, name)
        return found

    def row(self, **kw):
        return dict({"url": "https://a.com", "title": "", "pinned": True, "custom_title": "",
                     "home": "", "pin_title": "", "listed": True}, **kw)

    def test_version_4_loads_without_folders(self):
        got = self.load({"version": 4, "spaces": [{"name": "A", "tabs": [self.row()]}]})
        space = got["spaces"][0]
        self.assertEqual(space["folders"], [])
        self.assertEqual(space["tabs"][0]["folder"], "")

    def test_folders_kept_and_bad_ids_dropped(self):
        folder = pinfolders.make("Work")
        rows = [self.row(folder=folder["id"]), self.row(folder="0" * 32),
                self.row(folder=folder["id"], listed=False), self.row(folder=7)]
        got = self.load({"version": 5, "spaces": [{
            "name": "A", "tabs": rows, "folders": [folder, "junk", {"id": 3}]}]})
        space = got["spaces"][0]
        self.assertEqual([f["name"] for f in space["folders"]], ["Work"])
        self.assertEqual([r["folder"] for r in space["tabs"]], [folder["id"], "", "", ""])

    def test_folders_not_a_list(self):
        got = self.load({"version": 5, "spaces": [{"name": "A", "tabs": [],
                                                   "folders": {"a": 1}}]})
        self.assertEqual(got["spaces"][0]["folders"], [])

    def test_setting_default_and_check(self):
        self.assertIs(store.DEFAULT_SETTINGS["pins_folders"], True)


class T:
    def __init__(self, name, group="", pinned=False):
        self.name, self.group, self.pinned = name, group, pinned


class GroupTests(unittest.TestCase):
    def test_sanitized(self):
        good = tabgroups.make("A")
        raw = [good, dict(good), {"id": "no"}, "x",
               {"id": tabgroups.new_id(), "name": "y" * 999, "collapsed": 1, "colour": 99}]
        got = tabgroups.sanitized(raw)
        self.assertEqual(len(got), 2)
        self.assertEqual(len(got[1]["name"]), tabgroups.NAME_MAX)
        self.assertEqual((got[1]["collapsed"], got[1]["colour"]), (False, 0))
        self.assertEqual(tabgroups.sanitized("x"), [])
        many = [tabgroups.make() for _ in range(tabgroups.MAX_GROUPS + 5)]
        self.assertEqual(len(tabgroups.sanitized(many)), tabgroups.MAX_GROUPS)

    def test_arrange_and_lines(self):
        g = tabgroups.make("G")
        a, b, c, d = T("a"), T("b", g["id"]), T("c"), T("d", g["id"])
        pin = T("p", pinned=True)
        order = tabgroups.arrange([pin, a, b, c, d])
        self.assertEqual([t.name for t in order], ["p", "a", "b", "d", "c"])
        got = tabgroups.lines(order[1:], [g])
        self.assertEqual([x[0] for x in got], ["tab", "group", "tab", "tab", "tab"])
        g["collapsed"] = True
        got = tabgroups.lines(order[1:], [g], showing=d)
        self.assertEqual([(k, v.name) for k, v in got if k == "tab"],
                         [("tab", "a"), ("tab", "d"), ("tab", "c")])

    def test_session_groups(self):
        d = tempfile.mkdtemp()
        group = tabgroups.make("Work")
        rows = [{"url": "https://a.com", "title": "", "pinned": False, "custom_title": "",
                 "home": "", "pin_title": "", "listed": False, "group": g}
                for g in (group["id"], "0" * 32, 5)]
        rows.append(dict(rows[0], pinned=True))
        with open(os.path.join(d, "session.json"), "w") as handle:
            json.dump({"version": 6, "spaces": [{"name": "A", "tabs": rows,
                                                 "groups": [group, "junk"]}]}, handle)
        st = store.Store(read_only=True)
        st._p = lambda name: os.path.join(d, name)
        space = st.load_session()["spaces"][0]
        self.assertEqual([g["name"] for g in space["groups"]], ["Work"])
        self.assertEqual([r["group"] for r in space["tabs"]], [group["id"], "", "", ""])
        with open(os.path.join(d, "session.json"), "w") as handle:
            json.dump({"version": 5, "spaces": [{"name": "A", "tabs": rows[:1]}]}, handle)
        self.assertEqual(st.load_session()["spaces"][0]["groups"], [])

    def test_menu_items(self):
        state = {"pinned": False, "wandered": False, "private": False, "pinnable": True,
                 "can_rehome": False, "can_move": True, "in_split": False,
                 "can_split": False, "has_url": True, "muted": False, "can_sleep": False,
                 "awake_item": False, "side": "left", "can_close_others": False,
                 "can_close_below": False}
        self.assertNotIn("group_new", [k for k, _l, _e in tabmenu.items(state)])
        keys = [k for k, _l, _e in tabmenu.items(dict(state, group_ok=True, in_group=True,
                                                      group_list=True))]
        for key in ("group_new", "group_move", "group_out"):
            self.assertIn(key, keys)


class PanelTests(unittest.TestCase):
    def test_allowed(self):
        self.assertTrue(panelsites.allowed("https://claude.ai/new"))
        self.assertTrue(panelsites.allowed("http://127.0.0.1:8000/x"))
        for bad in ("file:///etc/passwd", "javascript:alert(1)", "https://", "ftp://a.com",
                    "https://a.com/ b", "", None, 5, "https://a.com/" + "x" * 3000):
            self.assertFalse(panelsites.allowed(bad), bad)

    def test_width_and_site(self):
        self.assertEqual(panelsites.clean_width(10), 300)
        self.assertEqual(panelsites.clean_width(9999), 640)
        self.assertEqual(panelsites.clean_width("x"), 380)
        self.assertEqual(panelsites.clean_width(True), 380)
        self.assertEqual(panelsites.last_or_first("nope"), panelsites.OFFERED[0][1])
        self.assertEqual(panelsites.last_or_first("https://a.com/"), "https://a.com/")

    def test_store_validates_site(self):
        self.assertEqual(store.check_option("panel_site", ""), "")
        self.assertEqual(store.check_option("panel_site", "https://a.com/"), "https://a.com/")
        with self.assertRaises(ValueError):
            store.check_option("panel_site", "file:///x")
        self.assertIs(store.DEFAULT_SETTINGS["panel_sites"], True)


if __name__ == "__main__":
    unittest.main()
