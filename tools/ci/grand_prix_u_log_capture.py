"""Bounded single-writer Webots log capture for native trial evidence.

Webots and its descendants inherit only a pipe, not the durable log file.
After cleanup, pipe EOF proves those process handles are closed before seal.
This is not a generic descendant-lifetime or other-file guarantee (#656).
"""
from contextlib import contextmanager
import os
import json
import sys
from pathlib import Path
import re
import signal
import subprocess
import threading
import time


class NativeLogCapture:
    def __init__(self, path):
        self.path = Path(path)
        self._target = self.path.open('xb')
        try:
            read_fd, write_fd = os.pipe()
        except BaseException:
            self._target.close()
            raise
        self._read_fd = read_fd
        self._write = os.fdopen(write_fd, 'wb', buffering=0)
        self._thread = None
        self._error = None

    def fileno(self):
        return self._write.fileno()

    def __enter__(self):
        if self._thread is not None:
            raise RuntimeError('native stdout capture already started')
        self._thread = threading.Thread(target=self._collect, name='webots-stdout', daemon=True)
        self._thread.start()
        return self

    def __exit__(self, _type, _value, _traceback):
        self._write.close()  # Parent relinquishes its pipe; descendants may still hold it.

    def _collect(self):
        try:
            while True:
                block = os.read(self._read_fd, 65536)
                if not block:
                    break
                self._target.write(block)
                self._target.flush()  # READY/result readers see incremental bytes.
        except Exception as error:
            self._error = error
        finally:
            os.close(self._read_fd)
            self._target.close()

    def finish(self, timeout=8):
        if self._thread is None or not self._write.closed:
            raise RuntimeError('native stdout capture not closed; refuse seal')
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise RuntimeError('native stdout descendants still hold pipe; refuse seal')
        if self._error is not None:
            raise RuntimeError('native stdout capture failed; refuse seal') from self._error


# A native test may have emitted its required result *before* teardown.
# Recognize allocator/abort diagnostics too; a result alone is not a healthy exit.
# Do not classify Webots' ambiguous "controller crashed" warning as fatal: an
# intentionally SIGTERM'd internal evaluator can produce that message (#665).
_FATAL_OUTPUT = (
    'Segmentation fault',
    'Traceback (most recent call last)',
    'Aborted (core dumped)',
    'double free or corruption',
    'corrupted size vs. prev_size',
    'corrupted double-linked list',
    'stack smashing detected',
    'AddressSanitizer:DEADLYSIGNAL',
    'terminate called after throwing an instance',
    'Fatal Python error:',
    'Fatal glibc error:',
    'malloc():',
    'free():',
    'munmap_chunk():',
)
# R2025a's Bash launcher can emit a signal diagnostic without "(core dumped)".
# Anchor the additional diagnostics to its native executable, not arbitrary
# product text or the deliberately ambiguous "controller crashed" warning.
_LAUNCHER_FATAL_SIGNAL = re.compile(
    r'(?:Aborted|Bus error|Floating point exception|Illegal instruction)'
    r'(?: \(core dumped\))?[ \t]*"\$webots_home/bin/webots-bin"'
)
_FATAL_SIGNAL_NUMBERS = frozenset(
    int(getattr(signal, name)) for name in
    ('SIGABRT', 'SIGBUS', 'SIGFPE', 'SIGILL', 'SIGSEGV')
    if hasattr(signal, name)
)


def require_no_terminal_crash(path):
    """Refuse a native fatal marker even after the mission result was recorded."""
    text = Path(path).read_text(errors='replace')
    if any(marker in text for marker in _FATAL_OUTPUT) or _LAUNCHER_FATAL_SIGNAL.search(text):
        raise RuntimeError('native crash reported at stdout retirement; refuse seal')


@contextmanager
def sealed_native_log(path):
    """For finite native commands, admit only after inherited stdout reaches EOF.

    This does not establish process-group retirement or close unrelated files.
    The caller retains its existing process status, timeout and cleanup rules.
    On an unsuccessful command no admission is attempted.
    """
    capture = NativeLogCapture(path)
    with capture:
        yield capture
    capture.finish()
    require_no_terminal_crash(path)


def require_no_controller_exit_statuses(text, controller_names):
    """Refuse explicit unexpected internal controller exits in a sealed log.

    Webots launcher status does not establish internal controller status.
    Callers that intentionally require a nonzero controller exit must use
    their own exact expected-status predicate instead.
    """
    for name in controller_names:
        if "WARNING: '" + name + "' controller exited with status: " in text:
            raise RuntimeError("unexpected native controller exit: " + name)


def require_no_fatal_exit_statuses(children):
    """Refuse fatal direct-child exits, including 128+signal from shell wrappers.

    SIGTERM/SIGKILL may be requested by stop_groups and are NOT proof of
    spontaneous native failure. Internal Webots controller exits still need
    separate evidence; a clean direct-child status does not prove their health.
    """
    for index, child in enumerate(children):
        code = child.returncode
        if code is None:
            raise RuntimeError('native child retirement status missing: ' + str(index))
        if any(code == -number or code == 128 + number
               for number in _FATAL_SIGNAL_NUMBERS):
            raise RuntimeError(
                'fatal native direct-child exit at retirement: index=' +
                str(index) + ' code=' + str(code))


def _experiment_snapshot(child, stage, started):
    """Diagnostic only: /proc is not retirement authority."""
    rows = []
    errors = 0
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / 'stat').read_text()
            end = raw.rfind(')')
            fields = raw[end + 2:].split()
            if int(fields[2]) != child.pid:
                continue
            row = dict(pid=int(entry.name), comm=raw[raw.index('(')+1:end],
                       state=fields[0], ppid=int(fields[1]), pgid=int(fields[2]),
                       sid=int(fields[3]), start_ticks=int(fields[19]))
            try:
                row['wchan'] = (entry / 'wchan').read_text().strip()
            except OSError:
                row['wchan'] = None
            rows.append(row)
        except (OSError, ValueError, IndexError):
            errors += 1
    print('A8_RETIREMENT_OBSERVATION ' + json.dumps(dict(
        stage=stage, elapsed_s=time.monotonic()-started,
        leader=child.pid, returncode=child.returncode,
        members=sorted(rows,key=lambda x:x['pid']), scan_errors=errors),
        sort_keys=True), file=sys.stderr, flush=True)


def stop_groups(children, *, term_timeout=5, via_launcher=False):
    """Retire the entire owned group, not just the direct xvfb-run launcher.

    A direct wrapper can exit on SIGTERM while Webots stays alive in its PGID,
    preserving inherited stdout indefinitely. Re-probe the owned group after
    wait(), escalate only if it survives, and refuse unknown/nonempty retirement.
    The independent EOF, crash and startup seals remain mandatory.
    """
    for child in reversed(children):
        # R2025a's Linux webots script forwards TERM to webots-bin. Sending
        # TERM to its whole group also hits the engine directly and races
        # its internal controllers. xvfb-run is not that launcher.
        escalated = False
        started = time.monotonic()
        if via_launcher:
            _experiment_snapshot(child, 'before_launcher_term', started)
            child.terminate()
            # Popen checks again and skips TERM if it observes an exit.
            # Still contain the group before refusing this early exit.
            exited_before_term = child.returncode is not None
        else:
            try:os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError:pass
        try:child.wait(timeout=term_timeout)
        except subprocess.TimeoutExpired:
            if via_launcher:
                _experiment_snapshot(child, 'leader_wait_timeout_before_kill', started)
            escalated = True
            try:os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            child.wait(timeout=5)
        group=owned_process_group_state(child.pid)
        if via_launcher:
            _experiment_snapshot(child, 'after_leader_wait_' + group['status'], started)
        if group['status']=='unknown':
            raise RuntimeError('owned native process group status unproven after wrapper exit')
        if group['status']=='nonempty':
            if via_launcher:
                _experiment_snapshot(child, 'residual_group_before_kill', started)
            escalated = True
            # The leader's return code is not the descendants' exit evidence.
            try:os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            deadline=time.monotonic()+5
            while True:
                group=owned_process_group_state(child.pid)
                if group['status']=='empty':break
                if group['status']!='nonempty':
                    raise RuntimeError('owned native process group status unproven after SIGKILL')
                if time.monotonic()>=deadline:
                    raise RuntimeError('owned native process group survived SIGKILL')
                time.sleep(.05)
        if via_launcher:
            _experiment_snapshot(child, 'final', started)
        if via_launcher and escalated:
            raise RuntimeError('Webots launcher required group escalation; refuse seal')
        if via_launcher and exited_before_term:
            raise RuntimeError(f'Webots launcher exited before TERM: {child.returncode}')

def owned_process_group_state(pgid):
    """Kernel-only existence probe of the runner-owned process group.

    The authoritative result does not depend on /proc: unrelated processes may
    exit during enumeration. ESRCH proves the PGID absent at this instant,
    not that detached descendants are dead or that PID reuse is impossible.
    """
    if not isinstance(pgid, int) or pgid <= 1:
        return {'status': 'unknown', 'reason': 'invalid-owned-pgid'}
    try:
        os.killpg(pgid, 0)  # Non-terminating group existence check.
    except ProcessLookupError:
        return {'status': 'empty', 'members': [], 'evidence': 'kernel-pgid-esrch'}
    except OSError as error:
        return {'status': 'unknown', 'reason': 'kernel-probe:' + type(error).__name__}
    return {'status': 'nonempty', 'members': [], 'evidence': 'kernel-pgid-present'}
