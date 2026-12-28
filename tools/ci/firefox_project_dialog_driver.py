#!/usr/bin/env python3
"""Drive the exact Qt project-file dialogs in the private CI Xvfb display."""

from __future__ import annotations

import argparse
import ctypes as C
import json
from pathlib import Path
import subprocess
import time


X_BAD_WINDOW = 3


class Attributes(C.Structure):
    _fields_ = [(name, kind) for name, kind in (
        ("x", C.c_int), ("y", C.c_int), ("width", C.c_int), ("height", C.c_int),
        ("border_width", C.c_int), ("depth", C.c_int), ("visual", C.c_void_p), ("root", C.c_ulong),
        ("window_class", C.c_int), ("bit_gravity", C.c_int), ("win_gravity", C.c_int),
        ("backing_store", C.c_int), ("backing_planes", C.c_ulong), ("backing_pixel", C.c_ulong),
        ("save_under", C.c_int), ("colormap", C.c_ulong), ("map_installed", C.c_int),
        ("map_state", C.c_int), ("all_event_masks", C.c_long), ("your_event_mask", C.c_long),
        ("do_not_propagate_mask", C.c_long), ("override_redirect", C.c_int), ("screen", C.c_void_p))]


class XErrorEvent(C.Structure):
    _fields_ = [
        ("type", C.c_int),
        ("display", C.c_void_p),
        ("resourceid", C.c_ulong),
        ("serial", C.c_ulong),
        ("error_code", C.c_ubyte),
        ("request_code", C.c_ubyte),
        ("minor_code", C.c_ubyte),
    ]


XErrorHandler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(XErrorEvent))


def classify_window_probe_error(error, window):
    """Return stale only for BadWindow on the exact volatile XID being probed."""
    if error is None:
        return False
    error_code, resourceid, request_code, minor_code = error
    if error_code == X_BAD_WINDOW and resourceid == window:
        return True
    raise RuntimeError(
        "unexpected X11 error while probing window "
        f"{window:#x}: code={error_code} resource={resourceid:#x} "
        f"request={request_code} minor={minor_code}"
    )


class XDriver:
    def __init__(self):
        self.x = C.CDLL("libX11.so.6")
        self.xt = C.CDLL("libXtst.so.6")
        pointer, window, integer = C.c_void_p, C.c_ulong, C.c_int
        self.bind(self.x, "XOpenDisplay", pointer, C.c_char_p)
        self.bind(self.x, "XDefaultRootWindow", window, pointer)
        self.bind(self.x, "XQueryTree", integer, pointer, window, C.POINTER(window), C.POINTER(window), C.POINTER(C.POINTER(window)), C.POINTER(C.c_uint))
        self.bind(self.x, "XGetWindowAttributes", integer, pointer, window, C.POINTER(Attributes))
        self.bind(self.x, "XFetchName", integer, pointer, window, C.POINTER(C.c_char_p))
        self.bind(self.x, "XInternAtom", window, pointer, C.c_char_p, integer)
        self.bind(self.x, "XGetWindowProperty", integer, pointer, window, window, C.c_long, C.c_long,
                  integer, window, C.POINTER(window), C.POINTER(integer), C.POINTER(window),
                  C.POINTER(window), C.POINTER(pointer))
        self.bind(self.x, "XFree", integer, pointer)
        self.bind(self.x, "XGetSelectionOwner", window, pointer, window)
        self.bind(self.x, "XSetSelectionOwner", integer, pointer, window, window, window)
        self.bind(self.x, "XSetInputFocus", integer, pointer, window, integer, window)
        self.bind(self.x, "XGetInputFocus", integer, pointer, C.POINTER(window), C.POINTER(integer))
        self.bind(self.x, "XSync", integer, pointer, integer)
        self.bind(self.x, "XKeysymToKeycode", C.c_ubyte, pointer, window)
        self.bind(self.x, "XCreateSimpleWindow", window, pointer, window, integer, integer, C.c_uint, C.c_uint, C.c_uint, C.c_ulong, C.c_ulong)
        self.bind(self.x, "XDestroyWindow", integer, pointer, window)
        self.bind(self.xt, "XTestFakeKeyEvent", integer, pointer, C.c_uint, integer, C.c_ulong)
        self.bind(self.xt, "XTestQueryExtension", integer, pointer, C.POINTER(integer), C.POINTER(integer), C.POINTER(integer), C.POINTER(integer))
        # XSetErrorHandler returns the previous process-global handler. Use a raw
        # pointer so the exact previous handler can be restored after each scoped
        # volatile-window query.
        self.x.XSetErrorHandler.restype = C.c_void_p
        self.x.XSetErrorHandler.argtypes = [C.c_void_p]
        self._probe_error = None
        self._probe_handler = XErrorHandler(self._capture_probe_error)
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Xvfb display unavailable")
        args = [integer() for _ in range(4)]
        if not self.xt.XTestQueryExtension(self.display, *(C.byref(a) for a in args)):
            raise RuntimeError("XTEST unavailable")
        self.root = self.x.XDefaultRootWindow(self.display)

    @staticmethod
    def bind(library, name, result, *arguments):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments

    def _capture_probe_error(self, _display, event):
        value = event.contents
        self._probe_error = (
            int(value.error_code),
            int(value.resourceid),
            int(value.request_code),
            int(value.minor_code),
        )
        return 0

    def _volatile_window_query(self, window, operation):
        # XQueryTree returns a snapshot. A child can disappear before its name or
        # attributes are queried. Scope error interception to this single query,
        # force asynchronous errors through XSync, then restore the prior handler.
        # Only BadWindow for this exact XID is treated as a stale snapshot entry.
        self._probe_error = None
        previous = self.x.XSetErrorHandler(C.cast(self._probe_handler, C.c_void_p))
        try:
            result = operation()
            self.x.XSync(self.display, 0)
        finally:
            self.x.XSetErrorHandler(previous)
        error = self._probe_error
        self._probe_error = None
        if classify_window_probe_error(error, window):
            return None
        return result

    def windows(self):
        root, parent, children, count = C.c_ulong(), C.c_ulong(), C.POINTER(C.c_ulong)(), C.c_uint()
        if not self.x.XQueryTree(self.display, self.root, C.byref(root), C.byref(parent), C.byref(children), C.byref(count)):
            raise RuntimeError("X11 window enumeration failed")
        try:
            return [children[i] for i in range(count.value)]
        finally:
            if children:
                self.x.XFree(children)

    def window_titles(self):
        titles = []
        for window in self.windows():
            actual = C.c_char_p()
            fetched = self._volatile_window_query(
                window,
                lambda: self.x.XFetchName(self.display, window, C.byref(actual)),
            )
            if fetched and actual:
                try:
                    titles.append(actual.value.decode('utf-8', errors='replace'))
                finally:
                    self.x.XFree(actual)
        return titles

    def mapped_window(self, title):
        wanted = title.encode()
        for window in self.windows():
            actual = C.c_char_p()
            fetched = self._volatile_window_query(
                window,
                lambda: self.x.XFetchName(self.display, window, C.byref(actual)),
            )
            if fetched is None:
                continue
            if not fetched or not actual:
                continue
            try:
                matches = actual.value == wanted
            finally:
                self.x.XFree(actual)
            if not matches:
                continue
            attributes = Attributes()
            got_attributes = self._volatile_window_query(
                window,
                lambda: self.x.XGetWindowAttributes(self.display, window, C.byref(attributes)),
            )
            if got_attributes is None:
                continue
            if got_attributes and attributes.map_state == 2:
                if attributes.width >= 200 and attributes.height >= 100:
                    return window
        return None

    def text_property(self, window, name):
        """Modern Chrome publishes UTF-8 titles via EWMH, not just WM_NAME."""
        atom = self.x.XInternAtom(self.display, name.encode('ascii'), 1)
        if not atom:
            return None
        actual_type, count, remaining = C.c_ulong(), C.c_ulong(), C.c_ulong()
        fmt, data = C.c_int(), C.c_void_p()
        try:
            status = self._volatile_window_query(window, lambda: self.x.XGetWindowProperty(
                self.display, window, atom, 0, 4096, 0, 0, C.byref(actual_type), C.byref(fmt),
                C.byref(count), C.byref(remaining), C.byref(data)))
            if status is None or status != 0 or fmt.value != 8 or remaining.value or not data:
                return None
            return C.string_at(data, count.value).decode('utf-8', errors='replace').rstrip('\0')
        finally:
            if data:
                self.x.XFree(data)

    def mapped_titles(self):
        records = []
        for window in self.windows():
            attributes = Attributes()
            got = self._volatile_window_query(window, lambda: self.x.XGetWindowAttributes(
                self.display, window, C.byref(attributes)))
            if not got or attributes.map_state != 2 or attributes.width < 200 or attributes.height < 100:
                continue
            titles = tuple(dict.fromkeys(t for name in ('_NET_WM_NAME', 'WM_NAME')
                if (t := self.text_property(window, name))))
            records.append((window, titles, self.text_property(window, 'WM_CLASS')))
        return records

    def key(self, keysym, down):
        code = self.x.XKeysymToKeycode(self.display, keysym)
        if not code or not self.xt.XTestFakeKeyEvent(self.display, code, 1 if down else 0, 0):
            raise RuntimeError(f"XTEST key event failed for keysym {keysym:#x}")

    def chord(self, modifier, key):
        self.key(modifier, True)
        self.key(key, True)
        self.key(key, False)
        self.key(modifier, False)

    def type_ascii(self, text):
        for char in text:
            value = ord(char)
            if value < 0x20 or value > 0x7e or char.isupper() or char == '_':
                raise RuntimeError(f"unsupported deterministic path character: {char!r}")
            self.key(value, True)
            self.key(value, False)

    def focus(self, window):
        self.x.XSetInputFocus(self.display, window, 2, 0)
        self.x.XSync(self.display, 0)

    def input_focus(self):
        focused, revert = C.c_ulong(), C.c_int()
        self.x.XGetInputFocus(self.display, C.byref(focused), C.byref(revert))
        return focused.value

    def accept_path(self, window, path):
        self.focus(window)
        self.chord(0xffe3, ord('a'))
        self.type_ascii(path)
        self.key(0xff0d, True)
        self.key(0xff0d, False)
        self.x.XSync(self.display, 0)

    def copy_location(self, window):
        """Read a fresh native Ctrl+C response, never paste into the chooser."""
        clipboard = self.x.XInternAtom(self.display, b'CLIPBOARD', 0)
        # This is the disposable CI display. Discard any prior fixture copy so
        # stale clipboard contents cannot attest receipt of today's input.
        self.x.XSetSelectionOwner(self.display, clipboard, 0, 0)
        self.x.XSync(self.display, 0)
        if self.x.XGetSelectionOwner(self.display, clipboard):
            raise RuntimeError('could not establish empty test clipboard')
        if self.input_focus() != window:
            raise RuntimeError('native Open focus changed before copy')
        self.chord(0xffe3, ord('a'))
        self.chord(0xffe3, ord('c'))
        self.x.XSync(self.display, 0)
        deadline = time.monotonic() + 2
        while not self.x.XGetSelectionOwner(self.display, clipboard):
            if self.input_focus() != window or time.monotonic() >= deadline:
                raise RuntimeError('native Open did not provide a fresh clipboard selection')
            time.sleep(.025)
        return qt_observation('clipboard')

    def accept_verified_open_path(self, window, path):
        if self.input_focus() != window:
            raise RuntimeError('native Open focus changed before path input')
        self.chord(0xffe3, ord('a'))
        self.type_ascii(path)
        self.x.XSync(self.display, 0)
        observed = self.copy_location(window)
        print('CHROME_OFFLINE_PATH_OBSERVED '+json.dumps({
            'dialog': window, 'focus': self.input_focus(), 'text': observed}), flush=True)
        if observed != path or self.input_focus() != window:
            raise RuntimeError('exact native Open location not confirmed; no Enter sent')
        self.key(0xff0d, True)
        self.key(0xff0d, False)
        self.x.XSync(self.display, 0)

    def cancel(self, window):
        self.focus(window)
        self.key(0xff1b, True)
        self.key(0xff1b, False)
        self.x.XSync(self.display, 0)


class ClientMessage(C.Structure):
    """XClientMessageEvent ABI; XEvent itself is padded to 24 longs."""
    _fields_ = [('type', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                ('display', C.c_void_p), ('window', C.c_ulong),
                ('message_type', C.c_ulong), ('format', C.c_int),
                ('data', C.c_long * 5)]


class XEvent(C.Union):
    _fields_ = [('client', ClientMessage), ('pad', C.c_long * 24)]


def request_webots_gui_close(pid, world_stem):
    """Request the normal Qt window close via ICCCM, not a process signal.

    Only the unique top-level window of the independently observed engine PID
    and current world may receive the event. Never select by title alone.
    """
    driver = XDriver()
    pointer, window, integer = C.c_void_p, C.c_ulong, C.c_int
    driver.bind(driver.x, 'XGetWMProtocols', integer, pointer, window,
                C.POINTER(C.POINTER(window)), C.POINTER(integer))
    driver.bind(driver.x, 'XSendEvent', integer, pointer, window, integer,
                C.c_long, C.POINTER(XEvent))
    driver.bind(driver.x, 'XCloseDisplay', integer, pointer)
    try:
        protocols = driver.x.XInternAtom(driver.display, b'WM_PROTOCOLS', 1)
        delete = driver.x.XInternAtom(driver.display, b'WM_DELETE_WINDOW', 1)
        pid_atom = driver.x.XInternAtom(driver.display, b'_NET_WM_PID', 1)
        cardinal = driver.x.XInternAtom(driver.display, b'CARDINAL', 1)
        if not all((protocols, delete, pid_atom, cardinal)):
            raise RuntimeError('native Webots window close atoms not available')
        candidates, observed = [], []
        for xid in driver.windows():
            actual, count, remaining = window(), window(), window()
            fmt, data = integer(), pointer()
            try:
                status = driver._volatile_window_query(xid, lambda: driver.x.XGetWindowProperty(
                    driver.display, xid, pid_atom, 0, 1, 0, cardinal,
                    C.byref(actual), C.byref(fmt), C.byref(count),
                    C.byref(remaining), C.byref(data)))
                if (status != 0 or actual.value != cardinal or fmt.value != 32 or
                        count.value != 1 or remaining.value or not data or
                        C.cast(data, C.POINTER(window))[0] != pid):
                    continue
            finally:
                if data:
                    driver.x.XFree(data)
            titles = [t for name in ('_NET_WM_NAME', 'WM_NAME')
                      if (t := driver.text_property(xid, name))]
            observed.append({'xid': xid, 'titles': titles})
            if not any('webots' in t.casefold() and world_stem in t.casefold() for t in titles):
                continue
            atoms, length = C.POINTER(window)(), integer()
            try:
                ok = driver._volatile_window_query(xid, lambda: driver.x.XGetWMProtocols(
                    driver.display, xid, C.byref(atoms), C.byref(length)))
                if ok and delete in [atoms[i] for i in range(length.value)]:
                    candidates.append({'xid': xid, 'titles': titles})
            finally:
                if atoms:
                    driver.x.XFree(atoms)
        if len(candidates) != 1:
            raise RuntimeError(f'unique owned Webots close window unproven: {observed}')
        chosen = candidates[0]
        event = XEvent()
        event.client.type = 33  # ClientMessage
        event.client.display = driver.display
        event.client.window = chosen['xid']
        event.client.message_type = protocols
        event.client.format = 32
        event.client.data[0] = delete
        event.client.data[1] = 0  # CurrentTime
        sent = driver._volatile_window_query(chosen['xid'], lambda: driver.x.XSendEvent(
            driver.display, chosen['xid'], 0, 0, C.byref(event)))
        if not sent:
            raise RuntimeError('WM_DELETE_WINDOW was not delivered to owned Webots window')
        return {'method': 'ICCCM WM_DELETE_WINDOW', 'pid': pid, **chosen}
    finally:
        driver.x.XCloseDisplay(driver.display)


def wait_window(driver, title, deadline):
    while time.monotonic() < deadline:
        window = driver.mapped_window(title)
        if window:
            return window
        time.sleep(0.05)
    raise RuntimeError(f"timed out waiting for dialog: {title}")


def wait_chrome_window(driver, matches_title, label, deadline):
    previous = None
    while time.monotonic() < deadline:
        records = driver.mapped_titles()
        if records != previous:
            print('CHROME_X11_WINDOWS '+json.dumps(records), flush=True)
            previous = records
        matches = [(window, titles) for window, titles, _ in records
                   if any(matches_title(title) for title in titles)]
        if len(matches) > 1:
            raise RuntimeError(f'ambiguous Chrome {label}: {matches}')
        if matches:
            return matches[0]
        time.sleep(0.05)
    raise RuntimeError(f'timed out waiting for Chrome {label}; observed={previous}')


def chrome_save_dialog_title(title):
    # Chrome's File System Access save picker can use the write-access warning
    # as its native chooser title instead of the generic toolkit Save title.
    # This title only selects the window: the actual external .wbb bytes and
    # granted FileSystemFileHandle are mandatory independent exit witnesses.
    return title.casefold() in ('save file', 'save as',
                                'warning: this site can see edits you make')


def chrome_open_dialog_title(title):
    # Actual Chrome X11 title recorded by the native offline probe.
    return title.casefold() in ('open file', 'open', 'warning: this site can see files you open',
                                'select a file this site can read')


def qt_observation(mode, destination=None):
    """Reuse the pinned chrome-qt image, with a bounded native X11 observer."""
    code = """
import os, sys
os.environ['QT_QPA_PLATFORM'] = 'xcb'
from PyQt5.QtGui import QGuiApplication
app = QGuiApplication([])
if sys.argv[1] == 'clipboard':
    sys.stdout.write(app.clipboard().text())
else:
    # Entire private Xvfb desktop: also captures secondary/popup windows.
    screen = app.primaryScreen()
    if not screen or not screen.grabWindow(0).save(sys.argv[2]):
        raise RuntimeError('private display capture failed')
"""
    args = ['/usr/bin/python3', '-c', code, mode]
    if destination is not None:
        args.append(str(destination))
    return subprocess.run(args, timeout=4, check=True, stdout=subprocess.PIPE,
                          text=True).stdout


def capture_offline_open(root):
    try:
        qt_observation('capture', root / 'chrome-offline-open-pending.png')
        print('CHROME_OFFLINE_CAPTURE_OK', flush=True)
    except (OSError, subprocess.SubprocessError) as exc:
        print('CHROME_OFFLINE_CAPTURE_FAILED '+str(exc), flush=True)


def activate_pending_open(driver, window):
    """Activate GTK's Open response, once, only on the same focused dialog.

    The real path was already observed via a fresh clipboard copy before
    Enter. GTK may resolve that location without accepting the chooser.
    Do not repeat Enter or retype the location. The external bytes and
    browser FileSystemFileHandle remain the independent acceptance oracle.
    """
    records = driver.mapped_titles()
    matches = [(xid, titles, wm_class) for xid, titles, wm_class in records
               if any(chrome_open_dialog_title(title) for title in titles)]
    if not any(xid == window for xid, _, _ in records):
        return False  # The first response already closed the observed dialog.
    if (len(matches) != 1 or matches[0][0] != window or
            'google-chrome' not in (matches[0][2] or '').casefold() or
            driver.input_focus() != window):
        raise RuntimeError('pending Chrome Open dialog identity/focus unproven')
    print('CHROME_OFFLINE_OPEN_RESPONSE '+json.dumps({
        'dialog': window, 'focus': driver.input_focus(), 'titles': matches[0][1],
        'gesture': 'Alt+O'}), flush=True)
    # GTK's default Open response mnemonic (English CI locale). No second
    # Return, no coordinate guess and no activation on another window.
    driver.chord(0xffe9, ord('o'))
    driver.x.XSync(driver.display, 0)
    return True


def chrome_offline_open(root, timeout):
    """Use a genuine graphical Open picker after Webots transport loss."""
    target = (root / 'chrome-initial.wbb').resolve()
    (root / 'chrome-offline-open-pending.png').unlink(missing_ok=True)
    if not target.is_file() or '_' in str(target) or any(c.isupper() for c in str(target)):
        raise RuntimeError('Chrome offline Open requires the exact original external file')
    driver = XDriver()
    deadline = time.monotonic() + timeout
    window, titles = wait_chrome_window(driver, lambda title: title.startswith('WebeeBlocks Offline Open Probe'),
        'offline prepared browser', min(deadline, time.monotonic()+12))
    driver.focus(window)
    driver.key(0xff0d, True); driver.key(0xff0d, False)
    driver.x.XSync(driver.display, 0)
    print('CHROME_OFFLINE_TRUSTED_INPUT '+json.dumps(titles), flush=True)
    window, titles = wait_chrome_window(driver, chrome_open_dialog_title,
        'native Open dialog', min(deadline, time.monotonic()+20))
    driver.focus(window)
    # GTK Open has no always-visible filename entry (unlike Save).
    driver.chord(0xffe3, ord('l'))
    driver.x.XSync(driver.display, 0)
    time.sleep(.15)
    # Do not reapply XSetInputFocus after Ctrl+L: preserve the GTK location
    # entry selected by that gesture. Observe the actual X11 focus before input.
    print('CHROME_OFFLINE_LOCATION_FOCUS '+json.dumps({'dialog': window,
          'focus': driver.input_focus()}), flush=True)
    try:
        driver.accept_verified_open_path(window, str(target))
    except (RuntimeError, OSError, subprocess.SubprocessError):
        capture_offline_open(root)
        raise
    print('CHROME_OFFLINE_PATH_SUBMITTED '+json.dumps({'dialog': window,
          'focus': driver.input_focus()}), flush=True)
    pending_at = time.monotonic() + 2
    previous = None
    captured = False
    while time.monotonic() < deadline:
        records = driver.mapped_titles()
        if all(record[0] != window for record in records):
            print('CHROME_OFFLINE_OPEN_PLAN_COMPLETE', flush=True)
            return 0
        if records != previous:
            print('CHROME_OFFLINE_PENDING_WINDOWS '+json.dumps(records), flush=True)
            previous = records
        if not captured and time.monotonic() >= pending_at:
            captured = True
            # The captured failure showed an exact location still selected
            # in the same GTK chooser. Observe the surviving native window
            # before sending its distinct Open response mnemonic, once.
            capture_offline_open(root)
            activate_pending_open(driver, window)
        time.sleep(.05)
    raise RuntimeError(f'actual Chrome Open dialog did not close: {titles}')


def chrome_session_target(root, timeout, *, reauthorize=False, first_admission=False):
    """One trusted keyboard activation and one genuine Chrome Save picker."""
    if reauthorize and first_admission:
        raise ValueError('conflicting Chrome picker witnesses')
    target = (root / ('chrome-first-admission.wbb' if first_admission else
                      'chrome-reauthorized.wbb' if reauthorize else 'chrome-reload.wbb')).resolve()
    initial = (root / 'chrome-initial.wbb').resolve()
    paths = (target,) if reauthorize or first_admission else (target, initial)
    if any('_' in str(path) or any(c.isupper() for c in str(path)) or path.exists()
           for path in paths):
        raise RuntimeError('Chrome test paths must be fresh lowercase ASCII without underscore')
    driver = XDriver()
    deadline = time.monotonic() + timeout
    probe_title = ('WebeeBlocks First Admission File Probe' if first_admission else
                   'WebeeBlocks Reauthorize File Probe' if reauthorize else 'WebeeBlocks Native File Probe')
    window, titles = wait_chrome_window(driver, lambda title: title.startswith(probe_title),
        'prepared browser', min(deadline, time.monotonic()+12))
    driver.focus(window)
    if reauthorize:
        print('CHROME_REAUTHORIZE_X11_FOCUS '+json.dumps({
            'browser': window, 'before': driver.input_focus()}), flush=True)
    driver.key(0xff0d, True)
    driver.key(0xff0d, False)
    driver.x.XSync(driver.display, 0)
    print('CHROME_TRUSTED_INPUT '+json.dumps(titles), flush=True)
    if reauthorize:
        print('CHROME_REAUTHORIZE_X11_AFTER '+json.dumps({
            'browser': window, 'after': driver.input_focus()}), flush=True)
    try:
        window, titles = wait_chrome_window(driver, chrome_save_dialog_title,
            'native Save dialog', min(deadline, time.monotonic()+20))
    except RuntimeError:
        if reauthorize:
            try:
                qt_observation('capture', root / 'chrome-reauthorize-pending.png')
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                print('CHROME_REAUTHORIZE_CAPTURE_FAILED '+str(exc), flush=True)
        raise
    driver.accept_path(window, str(target))
    while time.monotonic() < deadline:
        if all(record[0] != window for record in driver.mapped_titles()):
            break
        time.sleep(.05)
    else:
        raise RuntimeError(f'actual Chrome Save dialog did not close: {titles}')
    while time.monotonic() < deadline:
        try:
            data = target.read_bytes()
            json.loads(data)
        except (OSError, ValueError):
            time.sleep(.025)
            continue
        if not reauthorize and not first_admission:
            initial.write_bytes(data)
        print('CHROME_FIRST_ADMISSION_PLAN_COMPLETE' if first_admission else
              'CHROME_REAUTHORIZE_PLAN_COMPLETE' if reauthorize else
              'CHROME_CLASSROOM_DIALOG_PLAN_COMPLETE', flush=True)
        return 0
    raise RuntimeError('actual native Save As file was not observed')


def wait_closed(driver, title, window, deadline):
    while time.monotonic() < deadline:
        current = driver.mapped_window(title)
        if current != window:
            return
        time.sleep(0.05)
    raise RuntimeError(f"dialog did not close: {title}")


def prepare_invalid_projects(roundtrip: Path, malformed: Path, unsupported: Path, unknown: Path):
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if roundtrip.exists() and roundtrip.stat().st_size:
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("roundtrip.wbb was not written by Save As")
    payload = json.loads(roundtrip.read_text(encoding="utf-8"))
    malformed.write_text("{bad json", encoding="utf-8")
    bad_version = json.loads(json.dumps(payload))
    bad_version["version"] = 999
    unsupported.write_text(json.dumps(bad_version, separators=(",", ":")), encoding="utf-8")
    bad_activity = json.loads(json.dumps(payload))
    bad_activity["activity"]["id"] = "unknown-profile"
    unknown.write_text(json.dumps(bad_activity, separators=(",", ":")), encoding="utf-8")


def run_self_test():
    # Offline Open must preserve the location-entry focus, or fail before
    # sending any path. The default Qt/Save behavior is unchanged.
    class Probe:
        def __init__(self, focus):
            self.events = []
            self.focused = focus
            self.display = None
            self.x = self
        def input_focus(self): return self.focused
        def focus(self, window): self.events.append(('focus', window))
        def chord(self, *args): self.events.append(('chord', *args))
        def type_ascii(self, path): self.events.append(('path', path))
        def key(self, *args): self.events.append(('key', *args))
        def XSync(self, *_): pass
        def copy_location(self, window):
            self.events.append(('copy', window))
            return self.observed
    probe = Probe(18)
    XDriver.accept_path(probe, 17, '/tmp/original.wbb')
    assert probe.events[0] == ('focus', 17)
    path = '/tmp/original.wbb'
    probe = Probe(17)
    probe.observed = path
    XDriver.accept_verified_open_path(probe, 17, path)
    assert probe.events == [('chord', 0xffe3, ord('a')), ('path', path),
                            ('copy', 17), ('key', 0xff0d, True), ('key', 0xff0d, False)]
    for focus, observed in ((18, path), (17, ''), (17, '/tmp/other.wbb')):
        probe = Probe(focus)
        probe.observed = observed
        try:
            XDriver.accept_verified_open_path(probe, 17, path)
        except RuntimeError:
            assert not any(event[0] == 'key' for event in probe.events)
        else:
            raise AssertionError('Enter sent without verified path and focus')
    probe = Probe(17)
    def copy_then_lose_focus(window):
        probe.focused = 18
        return path
    probe.copy_location = copy_then_lose_focus
    try:
        XDriver.accept_verified_open_path(probe, 17, path)
    except RuntimeError:
        assert not any(event[0] == 'key' for event in probe.events)
    else:
        raise AssertionError('Enter sent after losing focus while reading clipboard')
    # The pending response is a distinct, bounded native action. Never
    # send it on a closed, unfocused, foreign or ambiguous dialog.
    class PendingProbe(Probe):
        def __init__(self, focus, rows):
            super().__init__(focus)
            self.rows = rows
        def mapped_titles(self): return self.rows
    row = (17, ('Select a file this site can read',), 'google-chrome\x00Google-chrome')
    probe = PendingProbe(17, [row])
    assert activate_pending_open(probe, 17)
    assert probe.events == [('chord', 0xffe9, ord('o'))]
    probe = PendingProbe(18, [])
    assert not activate_pending_open(probe, 17) and not probe.events
    for focus, rows in ((18, [row]), (17, [(17, row[1], 'foreign')]),
                        (17, [(17, ('Save File',), row[2])]),
                        (17, [row, (18, row[1], row[2])])):
        probe = PendingProbe(focus, rows)
        try:
            activate_pending_open(probe, 17)
        except RuntimeError:
            assert not probe.events
        else:
            raise AssertionError('Open response sent without exact focused chooser')
    assert chrome_open_dialog_title('Select a file this site can read')
    assert chrome_open_dialog_title('Warning: this site can see files you open')
    assert chrome_open_dialog_title('Open File')
    assert not chrome_open_dialog_title('Warning: this site can see edits you make')
    assert chrome_save_dialog_title('Warning: this site can see edits you make')
    assert chrome_save_dialog_title('Save File')
    assert chrome_save_dialog_title('Save As')
    assert not chrome_save_dialog_title('Warning')
    assert not chrome_save_dialog_title('Check for updates')
    window = 0x20001B
    assert classify_window_probe_error(None, window) is False
    assert classify_window_probe_error((X_BAD_WINDOW, window, 20, 0), window) is True
    for error in (
        (X_BAD_WINDOW, window + 1, 20, 0),
        (2, window, 20, 0),
    ):
        try:
            classify_window_probe_error(error, window)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"unexpected X11 error was suppressed: {error}")
    print("PASS: only exact-XID BadWindow is tolerated by volatile dialog discovery.")
    return 0


def call_with_sentinel_handler(driver, operation):
    """Run one probe while proving _volatile_window_query restores its caller handler."""
    leaked_errors = []

    def capture(_display, event):
        value = event.contents
        leaked_errors.append((int(value.error_code), int(value.resourceid)))
        return 0

    sentinel = XErrorHandler(capture)
    sentinel_pointer = C.cast(sentinel, C.c_void_p).value
    previous = driver.x.XSetErrorHandler(C.cast(sentinel, C.c_void_p))
    result = None
    caught = None
    try:
        result = operation()
    except Exception as error:  # re-raised after restoring the process-global handler
        caught = error
    current = driver.x.XSetErrorHandler(previous)
    if current != sentinel_pointer:
        raise AssertionError("scoped X11 probe did not restore the previous error handler")
    if leaked_errors:
        raise AssertionError(f"probe error escaped scoped handler: {leaked_errors}")
    if caught is not None:
        raise caught
    return result


def run_x11_self_test(driver):
    """Exercise the real Xlib handler boundary against deterministic X server errors."""
    stale = driver.x.XCreateSimpleWindow(
        driver.display, driver.root, 0, 0, 8, 8, 0, 0, 0,
    )
    if not stale:
        raise RuntimeError("failed to create deterministic stale-window fixture")
    driver.x.XDestroyWindow(driver.display, stale)
    driver.x.XSync(driver.display, 0)

    actual = C.c_char_p()
    result = call_with_sentinel_handler(
        driver,
        lambda: driver._volatile_window_query(
            stale,
            lambda: driver.x.XFetchName(driver.display, stale, C.byref(actual)),
        ),
    )
    if result is not None:
        if actual:
            driver.x.XFree(actual)
        raise AssertionError("destroyed XID was not classified as a stale window")

    try:
        call_with_sentinel_handler(
            driver,
            lambda: driver._volatile_window_query(
                driver.root,
                lambda: driver.x.XSetInputFocus(driver.display, driver.root, 99, 0),
            ),
        )
    except RuntimeError as error:
        if "code=3" in str(error):
            raise AssertionError(f"expected non-BadWindow X error, got: {error}") from error
    else:
        raise AssertionError("non-BadWindow X error was suppressed by scoped probe")

    # An EWMH-only title is a real observable X11 case. The legacy WM_NAME
    # probe must not silently stand in for the Chrome window discovery.
    pointer, window, integer = C.c_void_p, C.c_ulong, C.c_int
    driver.bind(driver.x, 'XChangeProperty', integer, pointer, window, window, window,
                integer, integer, C.c_char_p, integer)
    driver.bind(driver.x, 'XMapWindow', integer, pointer, window)
    modern = driver.x.XCreateSimpleWindow(driver.display, driver.root, 0, 0, 240, 160, 0, 0, 0)
    title = 'WebeeBlocks EWMH — témoin'
    try:
        atom = driver.x.XInternAtom(driver.display, b'_NET_WM_NAME', 0)
        utf8 = driver.x.XInternAtom(driver.display, b'UTF8_STRING', 0)
        data = title.encode('utf-8')
        driver.x.XChangeProperty(driver.display, modern, atom, utf8, 8, 0, data, len(data))
        driver.x.XMapWindow(driver.display, modern)
        driver.x.XSync(driver.display, 0)
        if driver.mapped_window(title) is not None or not any(
                record[0] == modern and title in record[1] for record in driver.mapped_titles()):
            raise AssertionError('EWMH-only mapped title not distinguished from WM_NAME')
    finally:
        driver.x.XDestroyWindow(driver.display, modern)
        driver.x.XSync(driver.display, 0)
    if driver.text_property(modern, '_NET_WM_NAME') is not None:
        raise AssertionError('destroyed EWMH window not classified as stale')

    print(
        "PASS: real scoped Xlib probe consumes exact stale BadWindow, restores handler, "
        "and surfaces other X errors; EWMH-only Unicode title discovered.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--timeout', type=float, default=75.0)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--classroom-context', action='store_true')
    parser.add_argument('--chrome-first-admission', action='store_true')
    parser.add_argument('--chrome-session-target', action='store_true')
    parser.add_argument('--chrome-reauthorize', action='store_true')
    parser.add_argument('--chrome-offline-open', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    if not args.root:
        parser.error('--root is required unless --self-test is used')
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    if args.chrome_first_admission:
        return chrome_session_target(root,args.timeout,first_admission=True)
    if args.chrome_session_target:
        return chrome_session_target(root,args.timeout)
    if args.chrome_reauthorize:
        return chrome_session_target(root,args.timeout,reauthorize=True)
    if args.chrome_offline_open:
        return chrome_offline_open(root,args.timeout)
    if args.classroom_context:
        targets = [(root / name).resolve() for name in ('first.wbb','second.wbb','reload.wbb')]
        if any('_' in str(path) or any(c.isupper() for c in str(path)) or path.exists() for path in targets):
            raise RuntimeError('classroom test paths must be fresh lowercase ASCII without underscore')
        driver = XDriver()
        run_x11_self_test(driver)
        overall = time.monotonic() + args.timeout
        for index, (title, path) in enumerate((('Enregistrer le projet WebeeBlocks', targets[0]),
                ('Enregistrer le projet WebeeBlocks', targets[1]),
                ('Ouvrir un projet WebeeBlocks', targets[1]),
                ('Enregistrer le projet WebeeBlocks', targets[2])), 1):
            try:
                window = wait_window(driver, title, overall)
            except RuntimeError:
                print('CLASSROOM_X11_TITLES '+json.dumps(driver.window_titles()), flush=True)
                raise
            driver.accept_path(window, str(path))
            wait_closed(driver, title, window, overall)
            print(f'CLASSROOM_DIALOG_STEP_OK {index} {title}', flush=True)
        print('FIREFOX_CLASSROOM_DIALOG_PLAN_COMPLETE', flush=True)
        return 0
    roundtrip_path = (root / 'roundtrip.wbb').resolve()
    malformed_path = (root / 'malformed.wbb').resolve()
    unsupported_path = (root / 'unsupported.wbb').resolve()
    unknown_path = (root / 'unknown-activity.wbb').resolve()
    roundtrip = str(roundtrip_path)
    malformed = str(malformed_path)
    unsupported = str(unsupported_path)
    unknown = str(unknown_path)
    for value in (roundtrip, malformed, unsupported, unknown):
        if '_' in value or any(c.isupper() for c in value):
            raise RuntimeError('test path must remain lowercase ASCII without underscore')

    plan = [
        ('Enregistrer le projet WebeeBlocks', 'accept', roundtrip),
        ('Enregistrer le projet WebeeBlocks', 'cancel', None),
        ('Ouvrir un projet WebeeBlocks', 'cancel', None),
        ('Ouvrir un projet WebeeBlocks', 'accept', roundtrip),
        ('Ouvrir un projet WebeeBlocks', 'accept', malformed),
        ('Ouvrir un projet WebeeBlocks', 'accept', unsupported),
        ('Ouvrir un projet WebeeBlocks', 'accept', unknown),
    ]
    driver = XDriver()
    run_x11_self_test(driver)
    overall = time.monotonic() + args.timeout
    for index, (title, action, path) in enumerate(plan, 1):
        window = wait_window(driver, title, overall)
        if action == 'accept':
            driver.accept_path(window, path)
        else:
            driver.cancel(window)
        wait_closed(driver, title, window, overall)
        print(f'DIALOG_STEP_OK {index} {action} {title}', flush=True)
        if index == 4:
            prepare_invalid_projects(roundtrip_path, malformed_path, unsupported_path, unknown_path)
            print('INVALID_PROJECT_FIXTURES_READY', flush=True)
    print('FIREFOX_DIALOG_PLAN_COMPLETE', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
