#!/usr/bin/env python3
"""Bounded ordinary IPC intake; caller loss can only revoke, never authorize.

One reader keeps observing EOF while the host executes a blocking physical
operation. A non-authoritative response must not hold that host indefinitely.
No physical API, approval or program semantics exist in this helper.
"""
from math import isfinite
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic


_POLL_SECONDS = 0.05
_RESPONSE_DELIVERY_TIMEOUT_SECONDS = 1.0  # IPC delivery only, not a compute budget.


class CallerLifetime:
    def __init__(self, reader, *, max_message_bytes: int, clock=monotonic):
        self._reader = reader
        self._max_bytes = max_message_bytes
        self._closed = Event()
        self._lock = Lock()
        self._reason = None
        self._clock = clock
        self._deadline = None
        self._last_clock = None
        self._lines = Queue(maxsize=1)
        self._thread = Thread(target=self._receive, daemon=True)
        self._thread.start()

    def _close_locked(self, reason):
        if not self._closed.is_set():
            self._reason = reason
            self._closed.set()

    def _close(self, reason):
        with self._lock:
            self._close_locked(reason)

    def _receive(self):
        reason = "host stopped"
        try:
            while not self._closed.is_set():
                line = self._reader.readline(self._max_bytes + 1)
                if not line:
                    reason = "caller EOF"
                    break
                if not line.endswith("\n") or len(line.encode("utf-8")) > self._max_bytes:
                    reason = "incomplete or oversized caller message"
                    break
                try:
                    self._lines.put_nowait(line)
                except Full:
                    reason = "overlapping caller requests"
                    break  # ordinary requests must be serialized, never queued for replay
        except Exception as exc:
            reason = type(exc).__name__ + ": " + str(exc)[:300]
        finally:
            self._close(reason)

    def _now_locked(self):
        try:
            now = self._clock()
            if (type(now) not in (int, float) or not isfinite(now)
                    or (self._last_clock is not None and now < self._last_clock)):
                raise ValueError("invalid or regressing monotonic clock")
        except Exception as exc:
            self._close_locked("mission clock unavailable")
            raise RuntimeError("mission clock unavailable") from exc
        self._last_clock = now
        return now

    def begin_mission(self, seconds):
        """One irreversible deadline, set by the trusted host before takeoff.

        The clock measures the whole ordinary attempt, not worker activity.
        No duration here is evidence of physical endurance.
        """
        with self._lock:
            if self._closed.is_set() or self._deadline is not None:
                raise RuntimeError("ordinary mission lifetime cannot be restarted")
            if type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0:
                self._close_locked("invalid mission duration")
                raise RuntimeError("invalid mission duration")
            deadline = self._now_locked() + seconds
            if not isfinite(deadline) or deadline <= self._last_clock:
                self._close_locked("invalid mission deadline")
                raise RuntimeError("invalid mission deadline")
            self._deadline = deadline

    @property
    def close_reason(self):
        with self._lock:
            if not self._closed.is_set() and self._deadline is not None:
                try:
                    now = self._now_locked()
                except RuntimeError:
                    pass  # _now_locked already revoked ordinary execution
                else:
                    if now >= self._deadline:
                        self._close_locked("mission deadline reached")
            return self._reason

    def assert_open(self):
        reason = self.close_reason
        if reason is not None:
            prefix = ("ordinary run closed" if reason.startswith(("mission ", "invalid mission"))
                      else "ordinary caller channel lost")
            raise RuntimeError(prefix + "; program execution revoked: " + reason)

    def assert_mission_open(self):
        """Require the already armed, irreversible ordinary mission deadline."""
        with self._lock:
            if self._deadline is None:
                raise RuntimeError("mission deadline is not armed")
        self.assert_open()

    def __iter__(self):
        while self.close_reason is None:
            try:
                line = self._lines.get(timeout=_POLL_SECONDS)
            except Empty:
                continue
            if self.close_reason is not None:
                break
            yield line

    def deliver_response(self, sock, payload):
        """One best-effort reply; failure revokes, never delays recovery indefinitely.

        Only the serial host request loop calls this. The daemon owns raw socket
        writes, not physical authority; no buffered writer lock or join may
        retain the recovery path. On failure the host must exit its loop and
        shut down the socket *after* physical recovery. Never retry a partial
        frame. Even after revocation, allow one polling slice for a readable
        terminal diagnostic.
        """
        completed = Event()
        delivered = False

        def send():
            nonlocal delivered
            try:
                sock.sendall(payload)
                delivered = True
            except OSError:
                pass
            finally:
                completed.set()

        deadline = monotonic() + _RESPONSE_DELIVERY_TIMEOUT_SECONDS
        try:
            Thread(target=send, daemon=True, name="caller-response").start()
        except RuntimeError:
            self._close("caller response writer unavailable")
            return False

        while True:
            remaining = max(0.0, deadline - monotonic())
            if completed.wait(min(_POLL_SECONDS, remaining)):
                if delivered:
                    return True
                self._close("caller response delivery failed")
                return False
            if self.close_reason is not None or monotonic() >= deadline:
                self._close("caller response delivery timed out")
                return False

    def stop(self):
        self._close("host stopped")
