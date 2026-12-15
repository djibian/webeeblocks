import hashlib
import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from pause_trace_journal import SCHEMA, read_events, require_terminal_event, trace_server


def packet(seq, stage):
    return json.dumps(dict(schema=SCHEMA, stage=stage, wall_ms=10,
                           seq=seq, value=None)).encode()


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.journal = Path(self.tmp.name) / 'events.jsonl'
        self.server, _ = trace_server(self.journal)
        self.sealed = False

    def tearDown(self):
        try:
            if not self.sealed:
                self.seal()
        finally:
            self.tmp.cleanup()

    def seal(self, budget=1):
        self.sealed = True
        self.server.seal(budget)

    def post(self, seq, stage):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=2)
        try:
            conn.request('POST', '/trace', packet(seq, stage))
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    def partial(self, body, declared=None):
        sock = socket.create_connection(('127.0.0.1', self.server.server_port), timeout=2)
        size = len(body) if declared is None else declared
        sock.sendall(f'POST /trace HTTP/1.0\r\nContent-Length: {size}\r\n\r\n'.encode() + body[:1])
        # Wait for the real handler thread to be reading the request body.
        deadline = time.monotonic() + 2
        import sys
        while time.monotonic() < deadline:
            for frame in sys._current_frames().values():
                while frame:
                    if frame.f_code.co_name == 'do_POST' and frame.f_locals.get('size') == size:
                        return sock
                    frame = frame.f_back
            time.sleep(.005)
        sock.close()
        self.fail('request handler not admitted')

    def test_nominal(self):
        self.assertEqual(self.post(0, 'REAL_UI_READY'), 204)
        self.assertEqual(self.post(1, 'PASS'), 204)
        self.seal()
        require_terminal_event(read_events(self.journal)[0], 'PASS')

    def test_missing_and_duplicate_sequence(self):
        self.assertEqual(self.post(0, 'REAL_UI_READY'), 204)
        self.assertEqual(self.post(2, 'PASS'), 204)
        self.seal()
        with self.assertRaises(RuntimeError):
            read_events(self.journal)[0]
        records = self.journal.read_text().splitlines()
        second = json.loads(records[1]); second['event']['seq'] = 0
        self.journal.write_text(records[0] + '\n' + json.dumps(second) + '\n')
        with self.assertRaises(RuntimeError):
            read_events(self.journal)[0]

    def test_delayed_fail_is_drained(self):
        self.assertEqual(self.post(0, 'PASS'), 204)
        body = packet(1, 'FAIL')
        with self.partial(body) as sock:
            finished = threading.Event()
            failures = []
            def close():
                try:
                    self.seal(2)
                except Exception as error:
                    failures.append(error)
                finally:
                    finished.set()
            thread = threading.Thread(target=close)
            thread.start()
            try:
                self.assertFalse(finished.wait(.7))
                sock.sendall(body[1:])
                self.assertIn(b'204', sock.recv(4096))
            finally:
                thread.join(3)
            self.assertTrue(finished.is_set())
            self.assertFalse(failures)
        self.assertEqual([x['stage'] for x in read_events(self.journal)[0]], ['PASS', 'FAIL'])
        with self.assertRaises(RuntimeError):
            require_terminal_event(read_events(self.journal)[0], 'PASS')

    def test_stalled_body_fails_closed(self):
        self.assertEqual(self.post(0, 'PASS'), 204)
        body = packet(1, 'FAIL')
        with self.partial(body) as sock:
            with self.assertRaises(RuntimeError):
                self.seal(.2)
            before = self.journal.read_bytes()
            sock.sendall(body[1:])
            self.assertIn(b'400', sock.recv(4096))
            self.assertEqual(self.journal.read_bytes(), before)

    def test_incomplete_body_fails_closed(self):
        self.assertEqual(self.post(0, 'PASS'), 204)
        body = packet(1, 'FAIL')
        with self.partial(body, declared=len(body)+1) as sock:
            sock.sendall(body[1:])
            sock.shutdown(socket.SHUT_WR)
            self.assertIn(b'400', sock.recv(4096))
        with self.assertRaises(RuntimeError):
            self.seal()

    def test_digest_binds_validated_bytes(self):
        self.assertEqual(self.post(0, 'PASS'), 204)
        self.seal()
        original = self.journal.read_bytes()
        items, digest = read_events(self.journal)
        self.assertEqual(digest, hashlib.sha256(original).hexdigest())
        # A later mutation cannot change the digest already bound to items.
        self.journal.write_bytes(original + original)
        self.assertNotEqual(digest, hashlib.sha256(self.journal.read_bytes()).hexdigest())
        require_terminal_event(items, 'PASS')
        with self.assertRaises(RuntimeError):
            read_events(self.journal)
        self.journal.write_bytes(original.rstrip(b'\n'))
        with self.assertRaises(RuntimeError):
            read_events(self.journal)

    def test_terminal_marker_must_be_unique_and_final(self):
        for stages in ([], ['PASS', 'PASS'], ['PASS', 'OTHER'], ['OTHER']):
            with self.subTest(stages=stages), self.assertRaises(RuntimeError):
                require_terminal_event([dict(stage=s) for s in stages], 'PASS')
        require_terminal_event([dict(stage='NATIVE_WINDOW_LOSS_READY')], 'NATIVE_WINDOW_LOSS_READY')


if __name__ == '__main__':
    unittest.main()
