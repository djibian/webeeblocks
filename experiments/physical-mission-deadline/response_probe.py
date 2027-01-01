"""Real socket contrasts for partial replies, nominal and terminal delivery."""
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import sys
from threading import enumerate as live_threads
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/physical"))
from caller_lifetime import CallerLifetime
from probe import Clock


@contextmanager
def channel():
    host, peer = socket.socketpair()
    reader = host.makefile("r", encoding="utf-8")
    clock = Clock()
    lifetime = CallerLifetime(reader, max_message_bytes=8192, clock=clock)
    try:
        yield host, peer, lifetime, clock
    finally:
        lifetime.stop()
        host.shutdown(socket.SHUT_RDWR)
        lifetime._thread.join(1)
        reader.close()
        host.close()
        peer.close()
        assert not lifetime._thread.is_alive()
        deadline = monotonic() + 1
        while any(t.name == "caller-response" for t in live_threads()) and monotonic() < deadline:
            sleep(.005)
        assert not any(t.name == "caller-response" for t in live_threads())


def test_nominal_and_terminal_reply():
    with channel() as (host, peer, life, clock):
        life.begin_mission(210)
        peer.settimeout(1)
        with peer.makefile("r", encoding="utf-8") as reader:
            for request_id in ("first", "second"):
                payload = (json.dumps({"requestId": request_id, "ok": True,
                                       "executionAuthority": False}) + "\n").encode()
                assert life.deliver_response(host, payload)
                assert reader.readline().encode() == payload
                life.assert_open()
            clock.now = 210
            assert life.close_reason == "mission deadline reached"
            payload = b'{"ok":false,"executionAuthority":false}\n'
            assert life.deliver_response(host, payload)
            assert reader.readline().encode() == payload
            assert life.close_reason == "mission deadline reached"
    print("PASS serial nominal replies and readable terminal diagnostic; no reopening")


def test_partial_frame_is_not_replayed():
    with channel() as (host, peer, life, clock):
        host.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        payload = b'{"ok":false,"diagnostic":"' + b"x" * 60_000 + b'"}\n'
        life.begin_mission(210)
        # A concurrent queued request must lose all ordinary authority as soon
        # as response delivery fails, even though the peer never sends EOF.
        peer.sendall(b'{"op":"execute-next-inflight"}\n')
        deadline = monotonic() + 1
        while life._lines.empty() and monotonic() < deadline:
            sleep(.005)
        assert not life._lines.empty()
        started = monotonic()
        assert not life.deliver_response(host, payload)
        elapsed = monotonic() - started
        assert elapsed < 3, elapsed  # test discriminator, not a physical bound
        assert life.close_reason == "caller response delivery timed out"
        assert list(life) == []
        # The owner may now recover before touching the socket. Only afterwards
        # close both directions; do not flush a buffered writer or resend.
        host.shutdown(socket.SHUT_RDWR)
        peer.settimeout(1)
        received = bytearray()
        while True:
            chunk = peer.recv(8192)
            if not chunk:
                break
            received.extend(chunk)
        assert 0 < len(received) < len(payload), len(received)
        assert payload.startswith(received) and b"\n" not in received
        assert life.close_reason == "caller response delivery timed out"
    print("PASS actual partial frame discarded, queued operation revoked;",
          len(received), "of", len(payload), "bytes accepted")


if __name__ == "__main__":
    test_nominal_and_terminal_reply()
    test_partial_frame_is_not_replayed()
