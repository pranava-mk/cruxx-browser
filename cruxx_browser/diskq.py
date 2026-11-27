"""One background writer for the store files.

Upstream: Store.swift:258-318 (the serial queue "Disk"). A write is a path and
bytes. A newer write for the same path replaces an older one that waits in the
queue. A file is written to a temp file in the same directory, flushed to disk
and renamed, so a reader never sees half a file.

This module does not import Gtk or WebKit.
"""

import atexit
import logging
import os
import tempfile
import threading
import time

# A drain at exit waits this long at most. A hung disk must not hang the exit.
DRAIN_TIMEOUT_S = 5.0

log = logging.getLogger(__name__)


def write_atomic(path, data):
    """Write the bytes DATA to PATH with mode 0600. Use a temp file and a rename."""
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class DiskQueue:
    """A worker thread with a table of waiting writes (one per path)."""

    def __init__(self, writer=write_atomic):
        self._writer = writer
        self._cv = threading.Condition()
        # Held while a file is written. It keeps the order of writes per path.
        self._io = threading.Lock()
        self._pending = {}
        self._busy = False
        self._thread = None

    def put(self, path, data, on_error=None):
        """Queue DATA for PATH. Replace a waiting older write of PATH."""
        with self._cv:
            self._pending[path] = (data, on_error)
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="cruxx-disk", daemon=True)
                self._thread.start()
            self._cv.notify_all()

    def write_now(self, path, data):
        """Write on the calling thread. Drop a waiting older write of PATH.

        Raise OSError if the write fails.
        """
        with self._io:
            with self._cv:
                self._pending.pop(path, None)
            self._writer(path, data)

    def drain(self, timeout=DRAIN_TIMEOUT_S):
        """Wait until the queue is empty and the last write is done.

        Wait at most TIMEOUT seconds, so that a hung disk can not hang the exit.
        Return True if the queue is empty, False if the time ran out.
        """
        deadline = time.monotonic() + timeout
        with self._cv:
            while self._pending or self._busy:
                left = deadline - time.monotonic()
                if left <= 0:
                    log.warning("disk writes did not finish in %.0f s", timeout)
                    return False
                self._cv.wait(min(0.05, left))
        return True

    def waiting(self):
        """Return the number of writes that wait."""
        with self._cv:
            return len(self._pending)

    def _run(self):
        while True:
            with self._cv:
                while not self._pending:
                    self._cv.wait()
            with self._io:
                with self._cv:
                    if not self._pending:
                        continue
                    path = next(iter(self._pending))
                    data, on_error = self._pending.pop(path)
                    self._busy = True
                try:
                    self._writer(path, data)
                except Exception as exc:
                    # Never raise into the main loop. The caller may retry.
                    log.warning("background write failed: %s: %s",
                                os.path.basename(path), exc)
                    if on_error is not None:
                        try:
                            on_error(path)
                        except Exception:
                            log.exception("write error callback failed")
                finally:
                    with self._cv:
                        self._busy = False
                        self._cv.notify_all()


QUEUE = DiskQueue()


def put(path, data, on_error=None):
    QUEUE.put(path, data, on_error)


def write_now(path, data):
    QUEUE.write_now(path, data)


def drain(timeout=DRAIN_TIMEOUT_S):
    return QUEUE.drain(timeout)


# A normal exit must not lose a waiting write.
atexit.register(drain)
