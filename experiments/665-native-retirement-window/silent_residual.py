"""Local process-lifecycle counterexample; no native simulator or product run."""
import ctypes
import importlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time

assert ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) == 0
LEADER = """
import os, resource, signal, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
r, w = os.pipe()
if os.fork() == 0:
    os.close(w)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    Path(sys.argv[1]).write_text(str(os.getpid()))
    os.read(r, 1)
    time.sleep(.20)
    if sys.argv[2] == 'abort':
        signal.signal(signal.SIGABRT, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGABRT)
    os._exit(int(sys.argv[2]))
os.close(r)
print('COMPLETE', flush=True)
while True:
    time.sleep(.02)
"""

for module in ('old', 'diagnostic', 'natural'):
    helper = importlib.import_module(module)
    for result in ('0', '7', 'abort'):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = helper.NativeLogCapture(root / 'native.log')
            status = []
            error = None
            started = time.monotonic()
            with capture:
                p = subprocess.Popen([sys.executable, '-I', '-c', LEADER, str(root / 'child'), result],
                                     stdout=capture, stderr=subprocess.STDOUT, start_new_session=True)
                descendant = None
                reaper = None
                try:
                    deadline = time.monotonic() + 3
                    while not ((root / 'child').exists() and (root / 'native.log').read_text() == 'COMPLETE\n'):
                        assert time.monotonic() < deadline
                        time.sleep(.005)
                    descendant = int((root / 'child').read_text())
                    def reap():
                        limit = time.monotonic() + 8
                        while time.monotonic() < limit:
                            try:
                                pid, raw = os.waitpid(descendant, os.WNOHANG)
                                if pid:
                                    status.append(os.waitstatus_to_exitcode(raw))
                                    return
                            except ChildProcessError:
                                pass
                            time.sleep(.002)
                    reaper = threading.Thread(target=reap)
                    reaper.start()
                    started = time.monotonic()
                    try:
                        helper.stop_groups([p], term_timeout=.8, via_launcher=True)
                    except RuntimeError as exc:
                        error = str(exc)
                    elapsed = time.monotonic() - started
                    assert helper.owned_process_group_state(p.pid)['status'] == 'empty'
                finally:
                    if p.poll() is None:
                        p.kill()
                    p.wait(timeout=3)
                    if reaper:
                        reaper.join(9)
                    assert not reaper or not reaper.is_alive()
            capture.finish()
            helper.require_no_terminal_crash(root / 'native.log')
            helper.require_no_fatal_exit_statuses([p])
            helper.require_no_controller_exit_statuses((root/'native.log').read_text(), ['controller'])
            assert p.returncode == 0 and (root/'native.log').read_text() == 'COMPLETE\n'
            assert len(status) == 1
            if module == 'natural':
                assert error is None and status[0] == ({'0': 0, '7': 7, 'abort': -signal.SIGABRT}[result])
            else:
                assert error and status[0] == -signal.SIGKILL
            print(module, 'planned residual exit', result, 'observed residual status', status[0],
                  'leader', p.returncode, 'EOF true, PGID empty, native marker clean,',
                  'accepted' if error is None else 'refused', 'elapsed', round(elapsed, 3))
