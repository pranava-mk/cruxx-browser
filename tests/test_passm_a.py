import unittest

from cruxx_browser import crashpage, dnsretry, errorpage, loadturns, privacy, security, trust


class Clock:
    """A fake timer: LATER stores calls, RUN fires the first one that is due."""

    def __init__(self):
        self.items = {}
        self.next_id = 1

    def later(self, seconds, call):
        handle = self.next_id
        self.next_id += 1
        self.items[handle] = (seconds, call)
        return handle

    def cancel(self, handle):
        self.items.pop(handle, None)

    def fire(self, seconds):
        for handle, (when, call) in list(self.items.items()):
            if when == seconds and handle in self.items:
                del self.items[handle]
                call()
                return True
        return False


class CrashTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(crashpage.end_kind("crashed"), "crash")
        self.assertEqual(crashpage.end_kind("exceeded-memory-limit"), "memory")
        self.assertIsNone(crashpage.end_kind("terminated-by-api"))
        self.assertEqual(crashpage.end_kind("new-reason"), "crash")

    def test_count_gives_up_on_third_in_a_minute(self):
        count = crashpage.CrashCount()
        self.assertTrue(count.another(0))
        self.assertTrue(count.another(10))
        self.assertFalse(count.another(20))
        self.assertTrue(count.gave_up)

    def test_count_forgets_old_deaths(self):
        count = crashpage.CrashCount()
        count.another(0)
        count.another(1)
        self.assertTrue(count.another(100))
        self.assertFalse(count.gave_up)

    def test_messages(self):
        self.assertIn("memory", crashpage.message("memory"))
        self.assertIn("crashing", crashpage.message("crash"))


class ErrorPageTest(unittest.TestCase):
    COLORS = {"background": "#101010", "foreground": "#eeeeee", "muted": "#888888",
              "accent": "#3366ff", "red": "#ff0000"}

    def test_cancel_is_not_a_failure(self):
        self.assertTrue(errorpage.is_cancel("WebKitNetworkError", 302))
        self.assertTrue(errorpage.is_cancel("WebKitPolicyError", 102))
        self.assertTrue(errorpage.is_cancel("WebKitPluginError", 204))
        self.assertFalse(errorpage.is_cancel("g-io-error-quark", 39))

    def test_messages(self):
        self.assertEqual(errorpage.failure_message("g-resolver-error-quark", 0),
                         errorpage.DNS_GAVE_UP)
        self.assertEqual(errorpage.failure_message("g-io-error-quark", 39),
                         "The site refused the connection.")
        self.assertEqual(errorpage.failure_message("g-io-error-quark", 24),
                         "The site took too long to answer.")
        self.assertEqual(errorpage.failure_message("g-io-error-quark", 38), "No connection.")
        self.assertEqual(errorpage.failure_message("g-tls-error-quark", 1),
                         "The connection isn't secure.")
        self.assertEqual(errorpage.failure_message("x", 1), "The page didn't load.")

    def test_page_is_opaque_and_escaped(self):
        page = errorpage.failure_page(self.COLORS, "Text", "https://a.test/<script>")
        self.assertIn("#101010", page)
        self.assertNotIn("rgba", page)
        self.assertNotIn("<script>", page)
        self.assertIn(errorpage.RETRY, page)

    def test_tls_page_has_continue_and_warning(self):
        page = errorpage.tls_page(self.COLORS, "https://x.test/", "x.test", ["Expired."], True)
        self.assertIn("x.test can't prove who it is", page)
        self.assertIn(errorpage.TRUST, page)
        self.assertIn(errorpage.BACK, page)
        self.assertIn("Expired.", page)
        none = errorpage.tls_page(self.COLORS, "https://x.test/", "x.test", [], False)
        self.assertNotIn(errorpage.BACK, none)

    def test_tls_reasons(self):
        self.assertEqual(errorpage.tls_reasons(lambda name: name == "EXPIRED"),
                         ["The certificate has expired."])


class TrustTest(unittest.TestCase):
    def test_loopback(self):
        for host in ("localhost", "127.0.0.1", "127.9.9.9", "::1", "[::1]"):
            self.assertTrue(trust.is_loopback(host), host)
        for host in ("127.0.0.1.example.com", "10.0.0.1", "192.168.1.1", "nas.local", "",
                     "127.0.0", "localhost.example.com"):
            self.assertFalse(trust.is_loopback(host), host)

    def test_excuse_is_per_host_and_certificate(self):
        one = trust.excuse("A.test", "pem1")
        self.assertEqual(one, trust.excuse("a.test", "pem1"))
        self.assertNotEqual(one, trust.excuse("a.test", "pem2"))
        self.assertNotEqual(one, trust.excuse("b.test", "pem1"))


class LoadTurnsTest(unittest.TestCase):
    def make(self, limit=2):
        clock = Clock()
        return loadturns.LoadTurns(limit, clock.later, clock.cancel), clock

    def test_limit_value(self):
        self.assertEqual(loadturns.default_limit(1), 2)
        self.assertEqual(loadturns.default_limit(8), 4)
        self.assertEqual(loadturns.default_limit(64), 8)

    def test_waits_after_limit_and_goes_in_order(self):
        turns, _clock = self.make(2)
        ran = []
        keys = [object() for _ in range(4)]
        for index, key in enumerate(keys):
            turns.start(key, lambda i=index: ran.append(i) or True, False)
        self.assertEqual(ran, [0, 1])
        self.assertEqual(turns.waiting_count, 2)
        turns.finish(keys[0])
        self.assertEqual(ran, [0, 1, 2])
        turns.finish(keys[1])
        self.assertEqual(ran, [0, 1, 2, 3])

    def test_in_sight_never_waits(self):
        turns, _clock = self.make(1)
        ran = []
        a, b = object(), object()
        turns.start(a, lambda: ran.append("a") or True, False)
        turns.start(b, lambda: ran.append("b") or True, True)
        self.assertEqual(ran, ["a", "b"])

    def test_shown_loads_at_once(self):
        turns, _clock = self.make(1)
        ran = []
        a, b = object(), object()
        turns.start(a, lambda: ran.append("a") or True, False)
        turns.start(b, lambda: ran.append("b") or True, False)
        turns.shown(b)
        self.assertEqual(ran, ["a", "b"])
        self.assertEqual(turns.waiting_count, 0)

    def test_turn_ends_after_two_seconds_if_never_started(self):
        turns, clock = self.make(1)
        ran = []
        a, b = object(), object()
        turns.start(a, lambda: ran.append("a") or True, False)
        turns.start(b, lambda: ran.append("b") or True, False)
        self.assertTrue(clock.fire(2.0))
        self.assertEqual(ran, ["a", "b"])

    def test_two_second_end_is_ignored_when_started(self):
        turns, clock = self.make(1)
        ran = []
        a, b = object(), object()
        turns.start(a, lambda: ran.append("a") or True, False)
        turns.start(b, lambda: ran.append("b") or True, False)
        turns.started(a)
        clock.fire(2.0)
        self.assertEqual(ran, ["a"])
        clock.fire(20.0)
        self.assertEqual(ran, ["a", "b"])

    def test_finish_cancels_timers(self):
        turns, clock = self.make(1)
        a = object()
        turns.start(a, lambda: True, False)
        self.assertEqual(len(clock.items), 2)
        turns.finish(a)
        self.assertEqual(clock.items, {})

    def test_gone_key_gives_turn_back(self):
        turns, _clock = self.make(1)
        ran = []
        a, b = object(), object()
        alive = {"b": True}
        turns.start(a, lambda: True, False)
        turns.start(b, lambda: ran.append("b") or True, False, lambda: alive["b"])
        alive["b"] = False
        turns.finish(a)
        self.assertEqual(ran, [])

    def test_load_that_declines_frees_turn(self):
        turns, clock = self.make(1)
        turns.start(object(), lambda: False, False)
        self.assertEqual(turns.loading_count, 0)
        self.assertEqual(clock.items, {})

    def test_drop_removes_wait(self):
        turns, _clock = self.make(1)
        ran = []
        a, b = object(), object()
        turns.start(a, lambda: True, False)
        turns.start(b, lambda: ran.append("b") or True, False)
        turns.drop(b)
        turns.finish(a)
        self.assertEqual(ran, [])


class DnsRetryTest(unittest.TestCase):
    URL = "https://example.test/"

    def make(self, sight=True):
        clock = Clock()
        state = {"sight": sight, "failed": True, "loads": []}
        retry = dnsretry.Retry(clock.later, clock.cancel, lambda: state["sight"],
                               state["loads"].append, lambda url: state["failed"])
        return retry, clock, state

    def test_delays(self):
        self.assertEqual([dnsretry.delay_after(i) for i in range(4)], [1.0, 3.0, 8.0, None])

    def test_may_retry(self):
        self.assertTrue(dnsretry.may_retry("https://a.test/"))
        self.assertFalse(dnsretry.may_retry("https://intranet/"))
        self.assertFalse(dnsretry.may_retry("https://a.test/", method="POST"))
        self.assertFalse(dnsretry.may_retry("https://a.test/", form=True))
        self.assertFalse(dnsretry.may_retry("ftp://a.test/"))
        self.assertFalse(dnsretry.may_retry("https://gogle.cmo/", guessed=True, known=False))
        self.assertTrue(dnsretry.may_retry("https://gogle.cmo/", guessed=True, known=True))

    def test_three_tries_then_gives_up(self):
        retry, clock, state = self.make()
        self.assertEqual(retry.failed(self.URL), errorpage.DNS_TRYING)
        for seconds in (1.0, 3.0, 8.0):
            self.assertTrue(clock.fire(seconds))
            self.assertEqual(state["loads"][-1], self.URL)
            text = retry.failed(self.URL)
        self.assertEqual(len(state["loads"]), 3)
        self.assertEqual(text, errorpage.DNS_GAVE_UP)
        self.assertFalse(retry.pending)
        self.assertEqual(clock.items, {})

    def test_waits_for_sight(self):
        retry, clock, state = self.make(sight=False)
        retry.failed(self.URL)
        self.assertEqual(clock.items, {})
        self.assertTrue(retry.waiting_for_sight)
        state["sight"] = True
        retry.shown()
        self.assertEqual(state["loads"], [self.URL])

    def test_going_elsewhere_stops(self):
        retry, clock, state = self.make()
        retry.failed(self.URL)
        retry.going("https://other.test/")
        self.assertFalse(retry.pending)
        self.assertEqual(clock.items, {})
        self.assertEqual(state["loads"], [])

    def test_going_to_same_page_keeps_tries(self):
        retry, _clock, _state = self.make()
        retry.failed(self.URL)
        retry.going(self.URL)
        self.assertTrue(retry.pending)

    def test_post_is_not_retried(self):
        retry, clock, _state = self.make()
        retry.going(self.URL, "POST")
        self.assertEqual(retry.failed(self.URL), errorpage.DNS_GAVE_UP)
        self.assertEqual(clock.items, {})

    def test_page_that_arrived_stops_a_late_timer(self):
        retry, clock, state = self.make()
        retry.failed(self.URL)
        state["failed"] = False
        clock.fire(1.0)
        self.assertEqual(state["loads"], [])
        self.assertFalse(retry.pending)

    def test_network_back_goes_at_once(self):
        retry, _clock, state = self.make()
        retry.failed(self.URL)
        dnsretry.network_changed()
        self.assertEqual(state["loads"], [self.URL])

    def test_stop_cancels_timer(self):
        retry, clock, _state = self.make()
        retry.failed(self.URL)
        retry.stop()
        self.assertEqual(clock.items, {})


class LanTest(unittest.TestCase):
    def test_lan_names_stay_on_http(self):
        for host in ("nas.lan", "a.home", "printer.home.arpa", "home.arpa", "pc.localdomain",
                     "x.internal", "nas.local", "a.test"):
            self.assertTrue(privacy.local_host(host), host)
            self.assertIsNone(privacy.upgrade("http://%s/" % host), host)

    def test_other_names_upgrade(self):
        self.assertEqual(privacy.upgrade("http://lan.example.com/"), "https://lan.example.com/")
        self.assertEqual(privacy.upgrade("http://example.home.org/"), "https://example.home.org/")


class FileUrlTest(unittest.TestCase):
    def test_file_url(self):
        self.assertTrue(security.is_file_url("file:///home/a/b.html"))
        self.assertTrue(security.is_file_url("file://localhost/x"))
        self.assertFalse(security.is_file_url("file://evil.example/x"))
        self.assertFalse(security.is_file_url("https://a.test/file:///x"))
        self.assertFalse(security.is_file_url(None))

    def test_page_navigation_to_file_stays_blocked(self):
        self.assertEqual(security.scheme_decision("file:///etc/passwd", True), "block")
        self.assertFalse(security.loadable("file:///etc/passwd"))


if __name__ == "__main__":
    unittest.main()
