"""Ask the search engine for suggestions. The rules are in suggest.py.

The request is asynchronous (Soup 3): it never blocks the main loop. It waits
PAUSE_MS after the last key, cancels the old request on each key, ends after
TIMEOUT_MS and reads at most MAX_REPLY bytes. No cookies, no cache, no referrer.
"""

import logging

import gi
gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup  # noqa: E402

from . import suggest  # noqa: E402

log = logging.getLogger(__name__)


class Fetcher:
    """One question at a time. Upstream: EngineSuggest.swift:176-215 (EngineSuggester).
    The engine may not send us elsewhere (NoRedirects, :148-160). DONE(asked, rows) runs on the main loop."""

    def __init__(self, done):
        self._done = done
        self._source = 0
        self._cancel = None
        self._session = None

    def ask(self, settings, text, private):
        """Cancel the old question. Ask for TEXT after a pause, if it may be asked."""
        self.cancel()
        url = suggest.should_ask(settings, text, private)
        if url is None:
            return
        self._source = GLib.timeout_add(suggest.PAUSE_MS, self._send, url, text.strip())

    def cancel(self):
        if self._source:
            GLib.source_remove(self._source)
            self._source = 0
        if self._cancel is not None:
            self._cancel.cancel()
            self._cancel = None

    def _send(self, url, asked):
        self._source = 0
        if self._session is None:
            self._session = Soup.Session()
            self._session.set_timeout(1)
            self._session.set_idle_timeout(1)
            self._session.set_user_agent("cruxx-browser")
        message = Soup.Message.new("GET", url)
        if message is None:
            return False
        message.add_flags(Soup.MessageFlags.NO_REDIRECT)
        message.get_request_headers().append("Accept", "application/json, text/javascript;q=0.9")
        cancel = self._cancel = Gio.Cancellable()
        self._session.send_async(message, GLib.PRIORITY_DEFAULT, cancel, self._sent, (message, asked, cancel))
        # A request that hangs is cancelled at the timeout, whatever the session does.
        GLib.timeout_add(suggest.TIMEOUT_MS, lambda: cancel.cancel() or False)
        return False

    def _sent(self, session, result, data):
        message, asked, cancel = data
        try:
            stream = session.send_finish(result)
        except GLib.Error:
            return
        if cancel.is_cancelled() or message.get_status() != Soup.Status.OK:
            stream.close_async(GLib.PRIORITY_DEFAULT, None, None, None)
            return
        stream.read_bytes_async(suggest.MAX_REPLY + 1, GLib.PRIORITY_DEFAULT, cancel,
                                self._read, (stream, asked, cancel))

    def _read(self, stream, result, data):
        _stream, asked, cancel = data
        try:
            body = stream.read_bytes_finish(result).get_data()
        except GLib.Error:
            body = b""
        stream.close_async(GLib.PRIORITY_DEFAULT, None, None, None)
        if cancel.is_cancelled():
            return
        if self._cancel is cancel:
            self._cancel = None
        self._done(asked, suggest.parse(body, asked))
