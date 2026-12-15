"""Test-only browser journal: contiguous events and bounded writer retirement."""
import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCHEMA = 'gp-route-native-pause-browser-v1'


def trace_server(journal):
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.unlink(missing_ok=True)
    condition = threading.Condition()
    active = 0
    invalid = False
    sealed = False

    class Server(ThreadingHTTPServer):
        def process_request(self, request, address):
            nonlocal active, invalid
            with condition:
                active += 1
            try:
                super().process_request(request, address)
            except BaseException:
                with condition:
                    active -= 1
                    invalid = True
                    condition.notify_all()
                raise

        def process_request_thread(self, request, address):
            nonlocal active
            try:
                super().process_request_thread(request, address)
            finally:
                with condition:
                    active -= 1
                    condition.notify_all()

        def snapshot(self):
            with condition:
                return read_events(journal)[0]

        def seal(self, budget=5):
            nonlocal sealed
            self.shutdown()
            self.server_close()
            with condition:
                drained = condition.wait_for(lambda: active == 0, timeout=budget)
                sealed = True
                if not drained or invalid:
                    raise RuntimeError('browser journal retirement unproven')

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            nonlocal invalid
            if self.path != '/trace':
                self.send_error(404)
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size < 8192:
                    raise ValueError('invalid event length')
                body = self.rfile.read(size)
                if len(body) != size:
                    raise ValueError('incomplete event body')
                event = json.loads(body)
                if (type(event) is not dict or event.get('schema') != SCHEMA or
                    type(event.get('stage')) is not str or
                    len(event['stage']) > 80 or
                    type(event.get('wall_ms')) is not int or
                    type(event.get('seq')) is not int or event['seq'] < 0):
                    raise ValueError('invalid browser event')
                packet = {'host_wall_s': time.monotonic(), 'event': event}
                with condition:
                    if sealed:
                        raise ValueError('journal already sealed')
                    with journal.open('a', encoding='utf-8') as output:
                        output.write(json.dumps(packet, sort_keys=True) + '\n')
                        output.flush()
                        os.fsync(output.fileno())
            except (OSError, ValueError, TypeError):
                with condition:
                    invalid = True
                self.send_error(400)
                return
            # A response failure after a complete durable append is not a lost event.
            self.send_response(204)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()

        def log_message(self, *args):
            return

    server = Server(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, journal


def read_events(journal):
    raw = journal.read_bytes() if journal.exists() else b''
    if raw and not raw.endswith(b'\n'):
        raise RuntimeError('browser journal incomplete final record')
    result = []
    for seq, line in enumerate(raw.decode('utf-8').splitlines()):
        event = json.loads(line)['event']
        if type(event.get('seq')) is not int or event['seq'] != seq:
            raise RuntimeError('browser journal sequence gap or duplicate')
        result.append(event)
    return result, hashlib.sha256(raw).hexdigest()


def require_terminal_event(items, terminal):
    stages = [event['stage'] for event in items]
    if not stages or stages[-1] != terminal or stages.count(terminal) != 1:
        raise RuntimeError('browser journal terminal event not unique and final')
