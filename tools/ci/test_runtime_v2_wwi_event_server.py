#!/usr/bin/env python3
"""HTTP-level adversarial regression for the shared native CI event collector."""
from __future__ import annotations

import concurrent.futures
import contextlib
import http.client
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

SERVER = pathlib.Path(__file__).with_name('runtime_wwi_event_server.py')


@contextlib.contextmanager
def event_server(*, drain=False, hold_append=False):
    with tempfile.TemporaryDirectory(prefix='webeeblocks-wwi-events-') as directory:
        root = pathlib.Path(directory)
        events, done = root / 'events.jsonl', root / 'finished'
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        entered, release = root / 'entered', root / 'release'
        command = [sys.executable, str(SERVER)]
        if hold_append:
            # Real child/HTTP server; stop after decode, before the second append.
            code = """
import pathlib, runpy, sys, time
path, events, entered, release = map(pathlib.Path, sys.argv[1:5])
original = pathlib.Path.open
def gated(self, *args, **kwargs):
    if self == events and args and args[0] == 'a' and events.exists():
        entered.touch()
        deadline = time.monotonic() + 6
        while not release.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('test release missing')
            time.sleep(.01)
    return original(self, *args, **kwargs)
pathlib.Path.open = gated
sys.argv = [str(path), *sys.argv[5:]]
runpy.run_path(str(path), run_name='__main__')
"""
            command = [sys.executable, '-c', code, str(SERVER), str(events),
                       str(entered), str(release)]
        command += ['--host', '127.0.0.1', '--port', str(port),
                    '--output', str(events), '--completion-sentinel', str(done)]
        if drain:
            command.append('--drain-on-term')
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise AssertionError('event collector exited unexpectedly')
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=0.2) as result:
                        if result.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.02)
            else:
                raise AssertionError('event collector never became ready')
            yield port, events, done, process, entered, release
        finally:
            release.touch()
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            process.stderr.close()


def post(port: int, data: bytes, *, length: str | None = None) -> int:
    request = urllib.request.Request(
        f'http://127.0.0.1:{port}/event', data=data,
        headers={'Content-Type': 'application/json'}, method='POST',
    )
    if length is not None:
        request.add_header('Content-Length', length)
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status
    except urllib.error.HTTPError as error:
        error.close()
        return error.code


class EventCollectorTests(unittest.TestCase):
    def test_invalid_events_do_not_corrupt_evidence_or_fake_completion(self):
        with event_server() as (port, events, done, _, _, _):
            invalid = [b'[]', b'null', b'"hello"', b'1', b'{bad', b'\xff', b'']
            # RFC 8259 excludes non-finite numbers; Python's JSON parser is
            # permissive by default, including finite-looking exponent overflow.
            # None may poison JSONL or create an early completion sentinel.
            invalid += [
                b'{"event":"VALID","sensor":NaN}',
                b'{"event":"CHALLENGE_TEST_COMPLETE","sensor":Infinity}',
                b'{"event":"CHALLENGE_TEST_COMPLETE","sensor":-Infinity}',
                b'{"event":"CHALLENGE_TEST_COMPLETE","data":{"values":[1e999]}}',
                b'{"event":"VALID","sensor":1e999}',
            ]
            for body in invalid:
                with self.subTest(body=body):
                    self.assertEqual(post(port, body), 400)
                    self.assertFalse(events.exists(), 'invalid event entered the evidence archive')
                    self.assertFalse(done.exists(), 'invalid event set completion sentinel')
            # Excess nesting is within the byte bound but previously raised
            # RecursionError in the HTTP thread, closing without an HTTP reply.
            nested = b'{"event":"CHALLENGE_TEST_COMPLETE","nested":' + b'[' * 20000 + b'0' + b']' * 20000 + b'}'
            self.assertEqual(post(port, nested), 400)
            self.assertFalse(events.exists())
            self.assertFalse(done.exists())
            for length in ('invalid', '-1', '0'):
                with self.subTest(content_length=length):
                    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                    conn.putrequest('POST', '/event')
                    conn.putheader('Content-Length', length)
                    conn.endheaders()
                    self.assertEqual(conn.getresponse().status, 400)
                    conn.close()
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
            conn.putrequest('POST', '/event')
            conn.putheader('Content-Length', str(4 * 1024 * 1024 + 1))
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, 413)
            conn.close()
            # Reject a declared payload longer than the transmitted bytes.
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
            conn.putrequest('POST', '/event')
            conn.putheader('Content-Length', '50')
            conn.endheaders(b'{}')
            conn.sock.shutdown(socket.SHUT_WR)
            self.assertEqual(conn.getresponse().status, 400)
            conn.close()
            self.assertFalse(events.exists())
            self.assertFalse(done.exists())
            self.assertEqual(post(port, b'{"event":"VALID","value":2}'), 204)
            self.assertEqual(json.loads(events.read_text()), {'event': 'VALID', 'value': 2})
            self.assertFalse(done.exists())
            self.assertEqual(post(port, b'{"event":"CHALLENGE_TEST_COMPLETE"}'), 204)
            self.assertEqual(done.read_text(), 'CHALLENGE_TEST_COMPLETE\n')
            self.assertEqual(len(events.read_text().splitlines()), 2)

    def test_concurrent_valid_events_remain_complete_rows(self):
        with event_server() as (port, events, done, _, _, _):
            values = list(range(32))
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                statuses = list(pool.map(lambda i: post(port, json.dumps({'event':'OBS','i':i}).encode()), values))
            self.assertEqual(statuses, [204] * len(values))
            rows = [json.loads(line) for line in events.read_text().splitlines()]
            self.assertEqual(len(rows), len(values))
            self.assertEqual(sorted(row['i'] for row in rows), values)
            self.assertTrue(all(row['event'] == 'OBS' for row in rows))
            self.assertFalse(done.exists())


    def test_strict_shutdown_drains_a_decoded_late_event(self):
        with event_server(drain=True, hold_append=True) as (port, events, done, process, entered, release):
            self.assertEqual(post(port, b'{"event":"CHALLENGE_TEST_COMPLETE"}'), 204)
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                late = pool.submit(post, port, b'{"event":"ERROR"}')
                try:
                    deadline = time.monotonic() + 3
                    while not entered.exists() and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertTrue(entered.exists(), 'late event not decoded')
                    process.terminate()
                    time.sleep(.25)
                    self.assertIsNone(process.poll(), 'accepted handler abandoned')
                    self.assertEqual(len(events.read_text().splitlines()), 1)
                finally:
                    release.touch()
                self.assertEqual(late.result(timeout=3), 204)
            self.assertEqual(process.wait(timeout=3), 0)
            self.assertEqual([json.loads(line)['event'] for line in events.read_text().splitlines()],
                             ['CHALLENGE_TEST_COMPLETE', 'ERROR'])

    def test_strict_shutdown_nominal_and_incomplete_body(self):
        for incomplete in (False, True):
            with self.subTest(incomplete=incomplete), event_server(drain=True) as (port, events, done, process, _, _):
                self.assertEqual(post(port, b'{"event":"CHALLENGE_TEST_COMPLETE"}'), 204)
                if incomplete:
                    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                    try:
                        conn.putrequest('POST', '/event')
                        conn.putheader('Content-Length', '50')
                        conn.endheaders(b'{}')
                        conn.sock.shutdown(socket.SHUT_WR)
                        self.assertEqual(conn.getresponse().status, 400)
                    finally:
                        conn.close()
                process.terminate()
                self.assertEqual(process.wait(timeout=3), int(incomplete))
                self.assertEqual(len(events.read_text().splitlines()), 1)


if __name__ == '__main__':
    unittest.main()
