"""Real Windows R2025a smoke for extracted A1–A7, not a GUI or teacher PASS.

Reuse the existing independent WWI/native backend probe without changing its
flight, RESET, negative-oracle expectations or Webots clock. A red outcome is
evidence to diagnose, never a reason to skip a physical/safety assertion.
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import html as html_lib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci.test_grand_prix_progression_windows_package import verify
from types import SimpleNamespace
from tools.ci.pause_trace_journal import trace_server
from tools.ci.classroom_context_evidence import verify_context_journal
from tools.grand_prix.classroom_context import FREE_INDEX, world_name
from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
from tools.ci.run_grand_prix_route_windows_native import (
    run_one, probe_windows_entropy, probe_split_resolution, installed_controller_processes,
)
from tools.ci.run_grand_prix_windows_native import (
    captured_engine, engine_environment, _windows_process_snapshot,
)


def engine_windows(root_pid):
    """CI-only observation of visible windows owned by the exact engine tree."""
    census = _windows_process_snapshot(root_pid)
    if not census.get("available") or not census.get("root_present"):
        raise RuntimeError("Cannot establish process tree for GUI observation")
    engines = {row["pid"] for row in census["owned"]
               if row["name"].lower() == "webots-bin.exe"}
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    windows = []
    @callback_type
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in engines and user32.IsWindowVisible(hwnd):
            title, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, len(title))
            user32.GetClassNameW(hwnd, cls, len(cls))
            windows.append({"pid": pid.value, "title": title.value, "class": cls.value})
        return True
    if not user32.EnumWindows(visit, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"process_tree": census, "windows": windows}


class _PickerKey(ctypes.Structure):
    _fields_ = [('vk', ctypes.c_uint16), ('scan', ctypes.c_uint16),
                ('flags', ctypes.c_uint32), ('time', ctypes.c_uint32),
                ('extra', ctypes.c_size_t)]


class _PickerMouse(ctypes.Structure):
    # Win32 INPUT's union must include the largest member even for keys.
    _fields_ = [('dx', ctypes.c_int32), ('dy', ctypes.c_int32),
                ('data', ctypes.c_uint32), ('flags', ctypes.c_uint32),
                ('time', ctypes.c_uint32), ('extra', ctypes.c_size_t)]


class _PickerInputData(ctypes.Union):
    _fields_ = [('key', _PickerKey), ('mouse', _PickerMouse)]


class _PickerInput(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint32), ('data', _PickerInputData)]


class _PickerThreadInfo(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('flags', ctypes.c_uint32)] + [
        (name, wintypes.HWND) for name in ('active', 'focus', 'capture',
        'menu_owner', 'move_size', 'caret')] + [('rect', wintypes.RECT)]


def picker_keys(vk=0, text=None, modifier=None):
    """Native UTF-16 SendInput records; no clipboard or DOM event injection."""
    events = []
    def add(key, scan=0, flags=0):
        events.append(_PickerInput(1, _PickerInputData(key=_PickerKey(key, scan, flags, 0, 0))))
    if text is not None:
        if vk or modifier or not text:
            raise ValueError('invalid picker text stimulus')
        data = text.encode('utf-16-le')
        for offset in range(0, len(data), 2):
            unit = int.from_bytes(data[offset:offset+2], 'little')
            add(0, unit, 4)
            add(0, unit, 4 | 2)
    else:
        if not vk:
            raise ValueError('missing virtual key')
        if modifier:
            add(modifier)
        add(vk)
        add(vk, flags=2)
        if modifier:
            add(modifier, flags=2)
    return events


def chrome_reload_surfaces(pid):
    """Enumerate real top-level HWNDs, independently of Chrome's UIA tree."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    for name, result, args in (
            ('EnumWindows', wintypes.BOOL, [cb, wintypes.LPARAM]),
            ('GetWindowThreadProcessId', wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
            ('IsWindowVisible', wintypes.BOOL, [wintypes.HWND]),
            ('GetWindowTextW', ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
            ('GetClassNameW', ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
            ('GetWindow', wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
            ('GetForegroundWindow', wintypes.HWND, [])):
        f = getattr(u, name)
        f.restype, f.argtypes = result, args
    rows = []
    foreground = u.GetForegroundWindow()

    @cb
    def visit(hwnd, _):
        actual = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(actual))
        if actual.value == pid and u.IsWindowVisible(hwnd):
            title, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, len(title))
            u.GetClassNameW(hwnd, cls, len(cls))
            rows.append(dict(hwnd=hwnd, owner=u.GetWindow(hwnd, 4),  # GW_OWNER
                             title=title.value, cls=cls.value, foreground=hwnd == foreground))
        return True

    if not u.EnumWindows(visit, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return rows


def reload_subject_surfaces(rows):
    # The browser frame and only its directly owned Chrome transient surfaces.
    # An unrelated window or a second probe frame must never authorize input.
    pages = [r for r in rows if r['cls'] == 'Chrome_WidgetWin_1' and
             r['title'].startswith('WebeeBlocks Dirty Reload Probe')]
    if len(pages) != 1:
        return []
    page = pages[0]['hwnd']
    return [page] + [r['hwnd'] for r in rows if r['owner'] == page and
                     r['cls'] == 'Chrome_WidgetWin_1']


def capture_windows_desktop(screenshot):
    """Passive evidence from the disposable hosted desktop, never input."""
    capture_env = {**os.environ, 'WBB_PICKER_CAPTURE': str(screenshot.resolve())}
    script = ("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
              "$r=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
              "$b=[System.Drawing.Bitmap]::new($r.Width,$r.Height); "
              "$g=[System.Drawing.Graphics]::FromImage($b); "
              "try {$g.CopyFromScreen($r.Location,[System.Drawing.Point]::Empty,$r.Size); "
              "$b.Save($env:WBB_PICKER_CAPTURE,[System.Drawing.Imaging.ImageFormat]::Png)} "
              "finally {$g.Dispose();$b.Dispose()}")
    try:
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                env=capture_env, capture_output=True, timeout=5, check=False)
        return dict(exit_code=result.returncode, exists=screenshot.is_file())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(error=str(exc), exists=screenshot.is_file())


def native_chrome_reload_consent(pid, journal_path):
    """Invoke only a uniquely identified native Chrome Reload dialog button.

    Find the actual HWND first (including an owned popup); search an exact
    prompt's container, not the entire browser frame with its toolbar Reload.
    No DOM mutation, blanket Enter, permission override or browser flags.
    """
    evidence = {'pid': pid, 'windows': [], 'decision': None}
    uia_journal = journal_path.with_name('native-reload-uia.json')
    script = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$all=[System.Windows.Automation.Condition]::TrueCondition
$walker=[System.Windows.Automation.TreeWalker]::RawViewWalker
$pidExpected=[int]$env:WBB_RELOAD_PID
$handles=@($env:WBB_RELOAD_HANDLES.Split(',') | ForEach-Object {[long]$_})
$deadline=[DateTime]::UtcNow.AddSeconds(12)
function IsPrompt($e) {
  $e.Current.ProcessId -eq $pidExpected -and -not $e.Current.IsOffscreen -and
    ($e.Current.Name -eq 'Reload site?' -or $e.Current.Name -eq 'Changes you made may not be saved.')
}
function IsButton($e,$name) {
  $e.Current.ProcessId -eq $pidExpected -and $e.Current.Name -eq $name -and
    $e.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button -and
    $e.Current.IsEnabled -and -not $e.Current.IsOffscreen
}
do {
  $candidates=@{}
  $observations=@()
  foreach($handle in $handles) {
    $row=[ordered]@{hwnd=$handle;controls=@()}
    try {
      $surface=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$handle)
      if($surface.Current.ProcessId -ne $pidExpected){throw 'Chrome HWND process changed'}
      $surfaceId=$surface.GetRuntimeId() -join ','
      $row['name']=$surface.Current.Name
      $row['class']=$surface.Current.ClassName
      $desc=@($surface.FindAll([System.Windows.Automation.TreeScope]::Subtree,$all))
      $row['controls']=@($desc | Where-Object {(IsPrompt $_) -or $_.Current.Name -in @('Reload','Cancel')})
      $row['controls']=@($row['controls'] + @($desc | Where-Object {$_.Current.Name} | Select-Object -First 50) | ForEach-Object {
        [pscustomobject]@{name=$_.Current.Name;type=$_.Current.ControlType.ProgrammaticName;
          class=$_.Current.ClassName;pid=$_.Current.ProcessId;offscreen=$_.Current.IsOffscreen;
          enabled=$_.Current.IsEnabled}
      })
      foreach($prompt in @($desc | Where-Object {IsPrompt $_})) {
        $container=$prompt
        for($level=0;$null -ne $container -and $level -lt 12;$level++) {
          $atSurface=($container.GetRuntimeId() -join ',') -eq $surfaceId
          # Never treat the whole main frame including its toolbar as a dialog.
          if($atSurface -and $handle -eq $handles[0]){break}
          if($container.Current.ProcessId -ne $pidExpected){break}
          $inside=$container.FindAll([System.Windows.Automation.TreeScope]::Descendants,$all)
          $reload=@($inside | Where-Object {IsButton $_ 'Reload'})
          $cancel=@($inside | Where-Object {IsButton $_ 'Cancel'})
          if($reload.Count -eq 1 -and $cancel.Count -eq 1){
            $key=$reload[0].GetRuntimeId() -join ','
            $candidates[$key]=@{button=$reload[0];cancel=$cancel[0];prompt=$prompt;hwnd=$handle;
              container=$container.Current.ControlType.ProgrammaticName}
            break
          }
          if($atSurface){break}
          $container=$walker.GetParent($container)
        }
      }
    } catch { $row['error']=$_.Exception.Message }
    $observations+=([pscustomobject]$row)
  }
  $observations | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $env:WBB_RELOAD_UIA -Encoding UTF8
  if($candidates.Count -gt 1){throw 'Ambiguous native dirty Reload dialog'}
  $errors=@($observations | Where-Object {$_.error})
  if($candidates.Count -eq 1 -and $errors.Count -eq 0){
    $candidate=@($candidates.Values)[0]
    if(-not (IsButton $candidate.button 'Reload') -or -not (IsButton $candidate.cancel 'Cancel') -or
       -not (IsPrompt $candidate.prompt)){throw 'Reload dialog changed'}
    $pattern=$candidate.button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $promptName=$candidate.prompt.Current.Name
    $pattern.Invoke()
    [pscustomobject]@{pid=$pidExpected;hwnd=$candidate.hwnd;prompt=$promptName;
      container=$candidate.container;decision='Reload'} | ConvertTo-Json -Compress
    exit 0
  }
  Start-Sleep -Milliseconds 100
} while([DateTime]::UtcNow -lt $deadline)
throw 'Exact native dirty Reload dialog unproven'
"""
    try:
        evidence['windows'] = chrome_reload_surfaces(pid)
        handles = reload_subject_surfaces(evidence['windows'])
        if not handles:
            raise RuntimeError('Unique native dirty reload frame unproven')
        env = {**os.environ, 'WBB_RELOAD_PID': str(pid),
               'WBB_RELOAD_HANDLES': ','.join(map(str, handles)),
               'WBB_RELOAD_UIA': str(uia_journal.resolve())}
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                env=env, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=20)
        evidence.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        if result.returncode != 0:
            raise RuntimeError('native Chrome dirty reload consent failed: '+result.stderr)
        decision = json.loads(result.stdout)
        if (decision.get('pid') != pid or decision.get('decision') != 'Reload' or
                decision.get('hwnd') not in handles):
            raise RuntimeError('native Chrome dirty reload consent unproven')
        evidence.update(decision)
    except Exception as exc:
        evidence['error'] = str(exc)
        evidence['desktop_capture'] = capture_windows_desktop(journal_path.with_name('native-reload-pending.png'))
        raise
    finally:
        journal_path.write_text(json.dumps(evidence, indent=2)+'\n', encoding='utf-8')


def native_chrome_picker(pid, phase, path, journal_path):
    """Drive one real Chrome picker on the disposable hosted Windows desktop.

    Only the independently observed Chrome root's window and its native
    common dialog may receive input. Actual browser handles and external
    bytes remain mandatory in the shared oracle.
    """
    if phase not in ('save', 'open') or phase == 'save' and path.exists() or phase == 'open' and not path.is_file():
        raise RuntimeError('invalid fresh Save / existing Open target')
    u = ctypes.WinDLL('user32', use_last_error=True)
    cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    for name, result, args in (
            ('EnumWindows', wintypes.BOOL, [cb, wintypes.LPARAM]),
            ('GetWindowThreadProcessId', wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
            ('IsWindowVisible', wintypes.BOOL, [wintypes.HWND]),
            ('IsChild', wintypes.BOOL, [wintypes.HWND, wintypes.HWND]),
            ('GetWindowTextW', ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
            ('GetClassNameW', ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
            ('SetForegroundWindow', wintypes.BOOL, [wintypes.HWND]),
            ('GetForegroundWindow', wintypes.HWND, []),
            ('GetWindow', wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
            ('PostMessageW', wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            ('GetGUIThreadInfo', wintypes.BOOL, [wintypes.DWORD, ctypes.POINTER(_PickerThreadInfo)]),
            ('SendMessageTimeoutW', ctypes.c_ssize_t,
             [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
              wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]),
            ('SendInput', ctypes.c_uint, [ctypes.c_uint, ctypes.POINTER(_PickerInput), ctypes.c_int])):
        f = getattr(u, name)
        f.restype, f.argtypes = result, args
    def record(label, **data):
        with journal_path.open('a', encoding='utf-8') as output:
            output.write(json.dumps({'phase': phase, 'event': label, **data})+'\n')
    def owner(hwnd):
        actual = wintypes.DWORD()
        thread = u.GetWindowThreadProcessId(hwnd, ctypes.byref(actual))
        return actual.value, thread
    def title_or_class(hwnd, function):
        value = ctypes.create_unicode_buffer(512)
        function(hwnd, value, len(value))
        return value.value
    def windows(*, diagnostic=False):
        rows = []
        foreground = u.GetForegroundWindow() if diagnostic else None
        @cb
        def visit(hwnd, _):
            process_id, _thread = owner(hwnd)
            if not u.IsWindowVisible(hwnd):
                return True
            if not diagnostic and process_id != pid:
                return True
            row = {'hwnd': hwnd, 'title': title_or_class(hwnd, u.GetWindowTextW),
                   'class': title_or_class(hwnd, u.GetClassNameW)}
            if diagnostic:
                # The native shell picker can be brokered in another PID.
                # Record its actual owner separately from process identity.
                parent = u.GetWindow(hwnd, 4)  # GW_OWNER
                parent_pid = owner(parent)[0] if parent else None
                if process_id != pid and hwnd != foreground and row['class'] != '#32770' and parent_pid != pid:
                    return True
                row.update(pid=process_id, owner=parent, owner_pid=parent_pid,
                           foreground=hwnd == foreground)
            rows.append(row)
            return True
        if not u.EnumWindows(visit, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return rows
    def capture_pending(reason):
        # Capture the disposable CI desktop only after failure:
        # a browser-internal prompt may have no independent HWND. No input.
        screenshot = journal_path.with_name(f'native-picker-{phase}-{reason}.png')
        capture = capture_windows_desktop(screenshot)
        record('passive-desktop-capture', reason=reason, **capture)
    def wait_window(matches, limit, *, observe_dialogs=False):
        deadline = time.monotonic() + limit
        previous = None
        previous_diagnostic = None
        while time.monotonic() < deadline:
            rows = windows()
            if rows != previous:
                record('owned-windows', rows=rows)
                previous = rows
            if observe_dialogs:
                diagnostic = windows(diagnostic=True)
                if diagnostic != previous_diagnostic:
                    record('passive-dialog-census', rows=diagnostic)
                    previous_diagnostic = diagnostic
            candidates = [row for row in (diagnostic if observe_dialogs else rows) if matches(row)]
            if len(candidates) > 1:
                raise RuntimeError('ambiguous owned Chrome picker window')
            if candidates:
                return candidates[0]['hwnd']
            time.sleep(.05)
        if observe_dialogs:
            capture_pending('pending')
        raise RuntimeError(f'owned Chrome {phase} picker window unavailable: {previous}')
    def focus(hwnd, authorized):
        if not authorized(hwnd):
            raise RuntimeError('Chrome picker window ownership changed')
        if u.GetForegroundWindow() != hwnd:
            u.SetForegroundWindow(hwnd)
        if u.GetForegroundWindow() != hwnd:
            raise RuntimeError('Chrome picker window not foreground; no blind input')
    last_filename = None
    def send(hwnd, events, authorized):
        allowed = bool(authorized(hwnd))
        foreground = u.GetForegroundWindow() if allowed else None
        if not allowed or foreground != hwnd:
            # Decision values first; the extra census/capture is strictly after
            # refusal and cannot authorize or retry any input.
            record('input-refused', hwnd=hwnd, guard=authorized.__name__,
                   allowed=allowed, foreground_at_send=foreground,
                   last_filename_check=last_filename, event_count=len(events),
                   first_input_type=events[0].type,
                   first_key=events[0].data.key.vk if events[0].type == 1 else None)
            record('refusal-dialog-census', rows=windows(diagnostic=True))
            capture_pending('input-refused')
            raise RuntimeError('owned Chrome foreground changed; no blind input')
        data = (_PickerInput * len(events))(*events)
        if u.SendInput(len(events), data, ctypes.sizeof(_PickerInput)) != len(events):
            raise RuntimeError('partial Windows native picker input; no retry')
    prefix = 'WebeeBlocks Native File Probe' if phase == 'save' else 'WebeeBlocks Offline Open Probe'
    titles = ('save file', 'save as', 'warning: this site can see edits you make') if phase == 'save' else (
        'open file', 'open', 'warning: this site can see files you open', 'select a file this site can read')
    page = wait_window(lambda row: row['class'] == 'Chrome_WidgetWin_1' and row['title'].startswith(prefix), 10)
    # A fresh Windows profile can display Chrome's own translation bubble.
    # The previous artifact showed this exact owned transient window while
    # Enter was sent to the browser. Dismiss only that known overlay, not
    # any permission/picker prompt, and require its actual disappearance.
    def translation_popup(row):
        return row['class'] == 'Chrome_WidgetWin_1' and row['title'] == 'Translate this page?'
    popups = [row for row in windows() if translation_popup(row)]
    if len(popups) > 1:
        raise RuntimeError('ambiguous Chrome translation overlay')
    if popups:
        popup = popups[0]['hwnd']
        if (popup == page or owner(popup)[0] != pid or
                title_or_class(popup, u.GetWindowTextW) != 'Translate this page?'):
            raise RuntimeError('translation overlay identity changed')
        if not u.PostMessageW(popup, 0x0010, 0, 0):  # WM_CLOSE, exact overlay only
            raise ctypes.WinError(ctypes.get_last_error())
        record('translation-overlay-close-request', hwnd=popup)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not any(translation_popup(row) for row in windows()):
                record('translation-overlay-closed', hwnd=popup)
                break
            time.sleep(.05)
        else:
            raise RuntimeError('Chrome translation overlay remained visible')
    def page_authorized(hwnd):
        return (hwnd == page and owner(hwnd)[0] == pid and u.IsWindowVisible(hwnd)
                and title_or_class(hwnd, u.GetClassNameW) == 'Chrome_WidgetWin_1'
                and title_or_class(hwnd, u.GetWindowTextW).startswith(prefix))

    focus(page, page_authorized)
    if any(translation_popup(row) for row in windows()):
        raise RuntimeError('Chrome translation overlay reappeared; no blind input')
    send(page, picker_keys(0x0d), page_authorized)
    record('trusted-key-enter', hwnd=page)
    # Chrome's Windows shell dialog is owned by the exact page HWND,
    # even when its process differs from Chrome's browser root (observed
    # in the native artifact). Do not admit unrelated foreground dialogs.
    dialog = wait_window(lambda row: row['class'] == '#32770' and row['title'].casefold() in titles
                         and row['owner'] == page and row['owner_pid'] == pid,
                         15, observe_dialogs=True)
    dialog_pid, dialog_thread = owner(dialog)

    def dialog_authorized(hwnd):
        return (hwnd == dialog and bool(dialog_pid and dialog_thread)
                and owner(hwnd) == (dialog_pid, dialog_thread)
                and u.IsWindowVisible(hwnd) and page_authorized(page)
                and u.GetWindow(hwnd, 4) == page
                and title_or_class(hwnd, u.GetClassNameW) == '#32770'
                and title_or_class(hwnd, u.GetWindowTextW).casefold() in titles)

    if not dialog_authorized(dialog):
        raise RuntimeError('native picker identity changed at discovery')
    record('dialog-identified', hwnd=dialog, pid=dialog_pid, owner=page, owner_pid=pid)
    focus(dialog, dialog_authorized)
    def filename_edit(hwnd):
        nonlocal last_filename
        info = _PickerThreadInfo()
        info.size = ctypes.sizeof(info)
        check = {'dialog': hwnd, 'dialog_authorized': bool(dialog_authorized(hwnd))}
        last_filename = check
        if not check['dialog_authorized']:
            return None
        check['foreground'] = u.GetForegroundWindow()
        if check['foreground'] != hwnd:
            return None
        check['thread_info'] = bool(u.GetGUIThreadInfo(dialog_thread, ctypes.byref(info)))
        if not check['thread_info']:
            return None
        check.update(active=info.active, focus=info.focus, menu_owner=info.menu_owner,
                     capture=info.capture, flags=info.flags)
        if not info.focus:
            return None
        check['is_child'] = bool(u.IsChild(hwnd, info.focus))
        if not check['is_child']:
            return None
        check['focus_pid'], check['focus_thread'] = owner(info.focus)
        if check['focus_pid'] != dialog_pid:
            return None
        check['focus_class'] = title_or_class(info.focus, u.GetClassNameW)
        if check['focus_class'] == 'Edit':
            return info.focus
        return None

    def observe_edit(edit):
        if filename_edit(dialog) != edit:
            return {'state': 'focus-changed', 'foreground': u.GetForegroundWindow()}
        # WM_GETTEXT, bounded and read-only; GetWindowTextW cannot obtain
        # an Edit control's content across processes.
        value = ctypes.create_unicode_buffer(32768)
        count = ctypes.c_size_t()
        ctypes.set_last_error(0)
        ok = u.SendMessageTimeoutW(edit, 0x000D, len(value), ctypes.addressof(value),
                                   0x0002, 200, ctypes.byref(count))
        if not ok:
            return {'state': 'read-unavailable', 'error': ctypes.get_last_error()}
        if filename_edit(dialog) != edit:
            return {'state': 'focus-changed', 'foreground': u.GetForegroundWindow()}
        return {'state': 'observed', 'text': value.value, 'chars': count.value}

    def observe_pending(reason):
        record('pending-dialog-census', reason=reason, rows=windows(diagnostic=True))
        capture_pending(reason)

    def preselected_filename():
        # Hosted English Open dialog: the uniquely identified filename
        # ComboBoxEx32 (control 1148) must itself attest the focused Edit.
        # CBEM_GETEDITCONTROL returns a handle, not a cross-process pointer.
        edit = filename_edit(dialog)
        if not edit or owner(edit) != (dialog_pid, dialog_thread) or not u.IsWindowVisible(edit):
            return None
        u.EnumChildWindows.argtypes = [wintypes.HWND, cb, wintypes.LPARAM]
        u.EnumChildWindows.restype = wintypes.BOOL
        u.GetDlgCtrlID.argtypes = [wintypes.HWND]
        u.GetDlgCtrlID.restype = ctypes.c_int
        matches = []
        @cb
        def visit(hwnd, _):
            if (title_or_class(hwnd, u.GetClassNameW) == 'ComboBoxEx32'
                    and u.GetDlgCtrlID(hwnd) == 1148):
                matches.append(hwnd)
            return True
        u.EnumChildWindows(dialog, visit, 0)
        if len(matches) != 1:
            return None
        combo = matches[0]
        if (owner(combo) != (dialog_pid, dialog_thread) or not u.IsWindowVisible(combo)
                or not u.IsChild(combo, edit)):
            return None
        handle = ctypes.c_size_t()
        if (u.SendMessageTimeoutW(combo, 0x0407, 0, 0, 0x0002, 200, ctypes.byref(handle))
                and handle.value == edit and filename_edit(dialog) == edit):
            return edit
        return None

    edit = preselected_filename() if phase == 'open' else None
    if edit:
        # Keep this exact HWND for every existing input/submit guard.
        record('filename-alt-n-omitted', hwnd=edit)
    else:
        # Original selection for Save or an unproven preselected Open.
        send(dialog, picker_keys(ord('N'), modifier=0x12), dialog_authorized)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            edit = filename_edit(dialog)
            if edit:
                break
            time.sleep(.05)
        else:
            observe_pending('filename-focus')
            raise RuntimeError('owned native filename Edit did not receive focus')

    def filename_authorized(hwnd):
        return filename_edit(hwnd) == edit

    target = str(path.resolve())
    initial = observe_edit(edit)
    skip_empty = phase == 'open' and initial.get('text') == ''
    record('filename-focus', hwnd=edit, before=initial, target=target,
           selection_mode='skip-empty' if skip_empty else 'ctrl-a')
    # A verified empty Open Edit needs no selection gesture. Recheck the
    # empty state at input authorization; otherwise refuse without fallback.
    if skip_empty:
        def empty_filename_authorized(hwnd):
            if not filename_authorized(hwnd):
                return False
            observed = observe_edit(edit)
            last_filename['empty_observation'] = observed
            return observed.get('text') == ''
        send(dialog, picker_keys(text=target), empty_filename_authorized)
    else:
        send(dialog, picker_keys(ord('A'), modifier=0x11), filename_authorized)
        send(dialog, picker_keys(text=target), filename_authorized)
    # SendInput reports queued keystrokes, not their processing by the
    # shell dialog. Wait for the intended name in the *same* Edit before
    # submitting once; no retries of input or acceptance of another field.
    deadline = time.monotonic() + 2
    previous = None
    while time.monotonic() < deadline:
        observed = observe_edit(edit)
        if observed != previous:
            record('filename-observed', hwnd=edit, **observed)
            previous = observed
        if observed.get('text') == target:
            break
        time.sleep(.05)
    else:
        observe_pending('filename-unconfirmed')
        raise RuntimeError('native picker did not receive exact filename; no submission')
    # Actuate the exact Save/Open button, rather than relying on the Edit
    # control to interpret Enter as native dialog submission.
    u.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetDlgItem.restype = wintypes.HWND
    u.IsWindowEnabled.argtypes = [wintypes.HWND]
    u.IsWindowEnabled.restype = wintypes.BOOL
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.restype = wintypes.BOOL
    u.WindowFromPoint.argtypes = [wintypes.POINT]
    u.WindowFromPoint.restype = wintypes.HWND
    u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    u.GetCursorPos.restype = wintypes.BOOL
    u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    u.SetCursorPos.restype = wintypes.BOOL
    button = u.GetDlgItem(dialog, 1)
    def identified():
        return (button and u.GetDlgItem(dialog, 1) == button
                and dialog_authorized(dialog) and u.IsChild(dialog, button)
                and owner(button) == (dialog_pid, dialog_thread)
                and u.IsWindowVisible(button) and u.IsWindowEnabled(button)
                and title_or_class(button, u.GetClassNameW) == 'Button'
                and title_or_class(button, u.GetWindowTextW).replace('&', '').casefold() == phase)
    rect = wintypes.RECT()
    if not identified() or not u.GetWindowRect(button, ctypes.byref(rect)):
        raise RuntimeError('exact visible enabled Save/Open IDOK unproven')
    point = wintypes.POINT((rect.left + rect.right)//2, (rect.top + rect.bottom)//2)
    if rect.right <= rect.left or rect.bottom <= rect.top or u.WindowFromPoint(point) != button:
        raise RuntimeError('Save/Open hit test failed')
    if not filename_authorized(dialog) or observe_edit(edit).get('text') != target:
        raise RuntimeError('exact filename changed before Save/Open pointer action')
    if not u.SetCursorPos(point.x, point.y):
        raise RuntimeError('cannot position pointer on exact Save/Open')
    def button_authorized(hwnd):
        actual = wintypes.POINT()
        return (hwnd == dialog and identified() and filename_authorized(hwnd)
                and observe_edit(edit).get('text') == target
                and u.GetCursorPos(ctypes.byref(actual))
                and actual.x == point.x and actual.y == point.y
                and u.WindowFromPoint(actual) == button)
    record('explicit-submit-button', hwnd=button, title=phase, x=point.x, y=point.y)
    send(dialog, [_PickerInput(0, _PickerInputData(mouse=_PickerMouse(0, 0, 0, flag, 0, 0)))
                  for flag in (0x0002, 0x0004)], button_authorized)
    record('filename-submitted', hwnd=edit)
    deadline = time.monotonic() + 10
    previous = None
    while time.monotonic() < deadline:
        if not u.IsWindowVisible(dialog):
            record('dialog-closed', hwnd=dialog)
            return
        observed = windows(diagnostic=True)
        if observed != previous:
            record('post-submit-census', rows=observed)
            previous = observed
        time.sleep(.05)
    record('post-submit-filename', hwnd=edit, **observe_edit(edit))
    observe_pending('submit-pending')
    raise RuntimeError('owned native picker remained open')


def restricted_public_startup(package, home, folder):
    """Use only the disposable hosted runner's preferences, never school policy.

    R2025a WbGuiApplication::setup runs WbNewVersionDialog before world load
    if the theme/telemetry preference is missing. Prior --batch tests don't
    exercise that dialog. Observe the missing-telemetry treatment when present;
    then exercise the exact public launch with a prepared non-telemetry profile.
    No production setting, Webots argument, oracle or deadline is changed.
    """
    import winreg
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("GUI preference fixture requires a disposable GitHub-hosted runner")
    folder.mkdir()
    path = r"Software\Cyberbotics\Webots-R2025a\General"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        def read(name):
            try:
                return winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                return None
        original = {name: read(name) for name in ("theme", "telemetry", "checkWebotsUpdateOnStartup")}
        (folder/"fixture-preferences-before.json").write_text(json.dumps({
            name: {"present": value is not None, "value": value[0] if value else None}
            for name, value in original.items()
        }, indent=2)+"\n")
        # No external update lookup during this isolated experiment. Same
        # setting in both treatments; do not touch any Windows/Chrome policy.
        try:
            winreg.SetValueEx(key, "checkWebotsUpdateOnStartup", 0, winreg.REG_SZ, "false")
            if original["telemetry"] is None:
                _restricted_public_case(package, home, folder/"first-run-dialog", expect_welcome=True)
            # Explicit prepared CI profile, never a choice on behalf of pupils.
            if read("theme") is None:
                winreg.SetValueEx(key, "theme", 0, winreg.REG_SZ, "webots_classic.qss")
            winreg.SetValueEx(key, "telemetry", 0, winreg.REG_SZ, "false")
            _restricted_public_case(package, home, folder/"prepared-profile")
            _restricted_public_case(package, home, folder/"integrated-classroom", classroom=True)
        finally:
            # Restore just the three preferences affected by this experiment;
            # never reset the registry tree or modify machine policy.
            for name, value in original.items():
                if value is None:
                    if read(name) is not None:
                        winreg.DeleteValue(key, name)
                else:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])


def observe_public_chrome(runtime_pid, browser, local, folder):
    """Independent live Win32/CIM evidence, not the launcher's intended argv."""
    query = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
        f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={runtime_pid}' | "
        "Where-Object { $_.Name -ieq 'chrome.exe' } | "
        "Select-Object Name,ProcessId,ParentProcessId,ExecutablePath,CommandLine | "
        "ConvertTo-Json -Compress")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                            capture_output=True, check=True, timeout=15)
    rows = json.loads(result.stdout.decode("utf-8-sig").strip() or "[]")
    if isinstance(rows, dict):
        rows = [rows]
    (folder/"public-browser-processes.json").write_text(json.dumps(rows, indent=2)+"\n", encoding="utf-8")
    if len(rows) != 1 or rows[0]["ParentProcessId"] != runtime_pid:
        raise RuntimeError("Unique live Chrome child of the public runtime not established")
    row = rows[0]
    if not row["ExecutablePath"] or not Path(row["ExecutablePath"]).samefile(browser) or not row["CommandLine"]:
        raise RuntimeError("Actual installed Chrome image/command line not established")
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel.LocalFree.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.restype = wintypes.HANDLE
    count = ctypes.c_int()
    pointer = shell.CommandLineToArgvW(row["CommandLine"], ctypes.byref(count))
    if not pointer:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        argv = [pointer[i] for i in range(count.value)]
    finally:
        kernel.LocalFree(ctypes.cast(pointer, wintypes.HANDLE))
    profile = local / "WebeeBlocks/Chrome-R2025a"
    if (len(argv) != 6 or not Path(argv[0]).samefile(browser)
            or not argv[1].startswith("--user-data-dir=")
            or not Path(argv[1].split("=", 1)[1]).samefile(profile)
            or argv[2:5] != ["--no-first-run", "--no-default-browser-check", "--new-window"]):
        raise RuntimeError("Actual Chrome invocation did not use the exact fresh local profile and ordinary flags")
    return argv[5]


def observe_public_session(process, package, home, folder, browser, local):
    census = _windows_process_snapshot(process.pid)
    (folder/"public-process-tree.json").write_text(json.dumps(census, indent=2)+"\n")
    if not census.get("available") or not census.get("root_present"):
        raise RuntimeError("Independent public process observation unavailable")
    rows = census["owned"]
    if any(row["pid"] != process.pid and row["name"].lower() in
           ("powershell.exe", "pwsh.exe", "cmd.exe", "wscript.exe", "cscript.exe")
           for row in rows):
        raise RuntimeError("Unexpected shell below the Restricted fixture parent")
    def unique_child(parent, name):
        found = [row for row in rows if row["parent"] == parent
                 and row["name"].lower() == name]
        if len(found) != 1:
            raise RuntimeError("Public launch process chain not established: " + name)
        return found[0]["pid"]
    entry_pid = unique_child(process.pid, "lancer-progression.exe")
    runtime_pid = unique_child(entry_pid, "webeeblocks-gp-python.exe")
    wrapper_pid = unique_child(runtime_pid, "webots.exe")
    # Existing independent oracle checks the official
    # engine and both permanent executable paths, including
    # the evaluator bootstrap command. The held test root
    # remains live during these observations.
    installed_controller_processes(
        SimpleNamespace(pid=wrapper_pid, poll=process.poll),
        package, folder/"public-controller-processes.json",
        wrapper_home=home)
    uri = observe_public_chrome(runtime_pid, browser, local, folder)
    parsed = urlsplit(uri)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.path != "/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html"
            or parsed.query != "name=Crazyflie%20WebeeBlocks"):
        raise RuntimeError("Unexpected ordinary browser handoff URL")
    return uri


# Observe only the disposable witness. Install before production scripts so
# an early resource or script error cannot disappear behind a generic timeout.
# No network activity, retry, replacement handler, or runtime state mutation.
CLASSROOM_STARTUP_OBSERVER = r"""(function(){
  'use strict';
  const errors=[];
  const bounded=value=>String(value??'').slice(0,200);
  function remember(row) { if(errors.length<10)errors.push(row); }
  window.addEventListener('error',event=>{
    const target=event.target;
    if(target&&target!==window&&(target.src||target.href))
      remember({kind:'resource-error',url:bounded(target.src||target.href)});
    else remember({kind:'script-error',message:bounded(event.message),url:bounded(event.filename),line:event.lineno||0});
  },true);
  window.addEventListener('unhandledrejection',event=>{
    remember({kind:'rejection',message:bounded(event.reason?.stack||event.reason)});
  });
  let loaded=false;
  window.addEventListener('load',()=>{loaded=true;},{once:true});
  window.__wbbProbeStartupEvidence=()=>({loaded,readyState:document.readyState,errors:errors.slice(),
    onload:typeof window.onload,blockly:typeof window.Blockly,activities:typeof window.WebeeBlocksActivities,
    backendModule:typeof window.WebeeBlocksWwiBackend,manager:!!window.WebeeBlocksProjectManager,
    contexts:!!window.WebeeBlocksClassroomContexts,boot:!!window.WebeeBlocksClassroomContexts?.bootPromise,
    identity:!!window.WebeeBlocksClassroomContexts?.identity,workspace:!!window.workspace,
    backendReady:!!window.runtimeBackend?.ready,state:document.body?.dataset.runtimeState??null,
    detail:bounded(document.getElementById('runtimeDetail')?.textContent),
    fileStatus:bounded(document.getElementById('projectFileState')?.textContent),
    resources:performance.getEntriesByType('resource').filter(r=>r.initiatorType==='script'||r.initiatorType==='link')
      .slice(0,40).map(r=>[bounded(new URL(r.name).pathname.split('/').pop()),r.responseStatus||0,Math.round(r.duration)])});
})();"""


class ClassroomPageProbe:
    """Instrument only the disposable *generated session*, never the package.

    The watcher is armed before launching the genuine public EXE. A complete
    catalogue and all 36 worlds must already exist before the test removes
    one staged copy and inserts the browser stimulus. An early browser fetch
    cannot produce a false PASS: the required real-page journal would be
    missing. The observed HTTP page is checked again after the last choice.
    """
    def __init__(self, local, folder, course_ids):
        self.local, self.folder, self.course_ids = local, folder, course_ids
        self.server, self.journal = trace_server(folder / "browser-events.jsonl")
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.error = None
        self.body = None
        self.token = None
        self.thread.start()

    def _watch(self):
        try:
            while not self.stop.is_set():
                sessions = list((self.local / "WebeeBlocks/Sessions-R2025a").glob("._gp_route_session_*"))
                if len(sessions) > 1:
                    raise RuntimeError("Multiple classroom sessions produced by one default launch")
                if sessions:
                    session = sessions[0]
                    page = session / "plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html"
                    try:
                        body = page.read_bytes().decode("utf-8")
                    except (FileNotFoundError, UnicodeDecodeError, PermissionError):
                        body = ""
                    if body.count("</body>") == 1:
                        self._inject(session, page, body)
                        return
                self.stop.wait(.025)
        except BaseException as error:
            self.error = error

    def _inject(self, session, page, body):
        token = session.name.rsplit("_", 1)[-1]
        if (not re.fullmatch(r"[0-9a-f]{12}", token) or
                body.count(f'<meta name="webeeblocks-session" content="{token}">') != 1 or
                'data-progression-activity=' in body):
            raise RuntimeError("Default launcher did not produce the free-flight session page")
        catalogue = re.findall(r'data-classroom-contexts="([^"]+)"', body)
        if len(catalogue) != 1:
            raise RuntimeError("Actual staged classroom catalogue absent")
        entries = json.loads(html_lib.unescape(catalogue[0]))
        if ([entry['index'] for entry in entries] != list(range(36)) or
                [entry['course'] for entry in entries] != self.course_ids + [FREE_FLIGHT_IDENTIFIER]):
            raise RuntimeError("Actual Windows staged catalogue differs from verified package")
        worlds = session / "worlds"
        if {p.name for p in worlds.glob("*.wbt")} != {world_name(i) for i in range(36)}:
            raise RuntimeError("Actual default Windows staging missing worlds")
        home = (worlds / world_name(FREE_INDEX)).read_text(encoding="utf-8")
        if home.count(f'controllerArgs [ "{FREE_FLIGHT_IDENTIFIER}" ]') != 2 or 'controller "grand_prix_route_flight"' not in home:
            raise RuntimeError("Default startup missing canonical free-flight context")
        missing = worlds / world_name(5)
        if self.course_ids[5] not in missing.read_text(encoding="utf-8"):
            raise RuntimeError("Wrong disposable resource for unavailable-choice stimulus")
        # Same stimulus as Linux: remove one staged resource, never its package
        # original, then inject only test JavaScript in the session HTML.
        fixture = (ROOT / 'tools/ci/fixtures/grand_prix_classroom_context_browser.js').read_text(encoding="utf-8")
        stimulus = (fixture.replace('__TRACE_PORT__', str(self.server.server_port))
                    .replace('__CHROME_FILES__', 'yes').replace('__QT_FILES__', 'no')
                    .replace('__FIRST_ADMISSION__', 'no'))
        if '</script>' in stimulus.lower():
            raise RuntimeError("Unexpected inline script boundary")
        if body.count('<head>') != 1 or '</script>' in CLASSROOM_STARTUP_OBSERVER.lower():
            raise RuntimeError('Unexpected startup observer boundary')
        body_with_probe = body.replace('<head>', '<head><script>'+CLASSROOM_STARTUP_OBSERVER+'</script>', 1)
        body_with_probe = body_with_probe.replace('</body>', '<script>'+stimulus+'</script></body>')
        missing.unlink()
        pending = page.with_suffix('.probe.tmp')
        pending.write_bytes(body_with_probe.encode('utf-8'))
        pending.replace(page)
        (self.folder / 'original-session.html').write_bytes(body.encode('utf-8'))
        (self.folder / 'instrumented-session.html').write_bytes(body_with_probe.encode('utf-8'))
        self.token, self.body = token, body_with_probe

    def snapshot(self):
        if self.error is not None:
            raise RuntimeError("Actual session instrumentation failed") from self.error
        return self.server.snapshot()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=5)
        try:
            if self.thread.is_alive():
                raise RuntimeError("Classroom session watcher not retired")
        finally:
            self.server.seal()


def observe_failed_classroom_assets(opener, body, package, folder, errors):
    """Post-failure host-side contrast only; no retry or browser substitution.

    A successful host GET does not prove Chrome had access at the earlier
    failure. Bind requests to the actual staged page and immutable package.
    """
    names = ['plugins/robot_windows/blockly_v2/vendor/blockly_compressed.js',
             'plugins/robot_windows/blockly/webeeblocks/activities.js']
    # Match the actual staged URLs, including revision queries and data
    # attributes, not arbitrary URLs reported by the browser.
    scripts = re.findall(r'<script src="(http://127\.0\.0\.1:[0-9]+/'
                         r'(plugins/robot_windows/[A-Za-z0-9_./-]+\.js)'
                         r'(?:\?rev=[A-Za-z0-9_-]+)?)"', body or '')
    scripts = [(url, name) for url, name in scripts
               if not any(part in ('', '.', '..') for part in name.split('/'))]
    for error in errors[:8]:
        for url, name in scripts:
            if (error.get('kind') == 'resource-error' and error.get('url') == url
                    and name not in names):
                names.append(name)
    rows = []
    for name in names:
        urls = [url for url, path in scripts if path == name]
        row = {'path': name, 'observed_urls': len(urls)}
        if len(urls) == 1:
            row['url'] = urls[0]
            try:
                expected = (package / name).read_bytes()
                with opener.open(urls[0], timeout=3) as response:
                    data = response.read(len(expected) + 1)
                    row.update(status=response.status, content_type=response.headers.get('Content-Type'),
                               exact_package_bytes=data == expected,
                               response_sha256=hashlib.sha256(data).hexdigest(),
                               package_sha256=hashlib.sha256(expected).hexdigest())
            except (OSError, ValueError) as error:
                row.update(error=type(error).__name__, detail=str(error)[:200])
        rows.append(row)
    (folder / 'failed-startup-host-assets.json').write_text(json.dumps(rows, indent=2)+'\n')


def _restricted_public_case(package, home, folder, *, expect_welcome=False, classroom=False):
    """Real public launcher, real Webots and installed Chrome.

    Do not replace ProgramFiles or the browser executable: the previous stub
    passed its self-test but was not observed on the real launch (47404140199).
    A fresh LOCALAPPDATA profile isolates Chrome without altering browser policy
    or adding test-only production flags. Observe the actual live process image,
    parent and URL, then independently retrieve the exact session page.
    This is not a GUI/Blockly readiness or school PASS. Restricted is scoped
    to the test parent; the owned CI Job cleans up the test processes.
    """
    folder.mkdir()
    with tempfile.TemporaryDirectory(prefix="WBB public start ") as temp:
        fixture = Path(temp)
        local = fixture / "Local AppData"
        local.mkdir()
        relative = Path("Google/Chrome/Application/chrome.exe")
        browser = next((Path(p) / relative for p in (os.environ.get("ProgramFiles"),
                        os.environ.get("ProgramFiles(x86)"))
                        if p and (Path(p) / relative).is_file()), None)
        if browser is None:
            raise RuntimeError("Installed Chrome unavailable on hosted Windows runner")
        (folder/"browser-expected.json").write_text(json.dumps({
            "installed_image": str(browser), "isolated_local_profile": str(local / "WebeeBlocks/Chrome-R2025a"),
            "source": "hosted runner installation, no executable substitution"
        }, indent=2)+"\n", encoding="utf-8")
        native_env = engine_environment(home, os.environ)
        # Run 47379001078 failed before the launcher: PS5.1 could discover
        # Microsoft.PowerShell.Security but could not autoload it. Do not
        # start the policy witness in the isolated LocalAppData
        # or inherit the PS7 module search path. Keep the system PS5.1
        # module closure, and apply the browser/native fixture only AFTER
        # independently establishing the effective Restricted policy.
        env = {key.upper(): value for key, value in os.environ.items()}
        ps51 = Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        modules = ps51.parent / "Modules"
        security = modules / "Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1"
        if not ps51.is_file() or not security.is_file():
            raise RuntimeError("System Windows PowerShell 5.1 policy witness unavailable")
        env.update(PSMODULEPATH=str(modules),
                   WBB_CI_SECURITY_MODULE=str(security),
                   WBB_CI_LOCALAPPDATA=str(local),
                   WBB_CI_NATIVE_PATH=native_env["PATH"],
                   WBB_CI_BROWSER_EXE=str(browser),
                   WBB_CI_ENTRY=str(package / "Lancer-Progression.exe"),
                   WBB_CI_WEBOTS_HOME=str(home))
        env.pop("WEBOTS_EXTRA_PROJECT_PATH", None)
        env.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
        env["QT_ENABLE_HIGHDPI_SCALING"] = native_env["QT_ENABLE_HIGHDPI_SCALING"]
        command = ("$ErrorActionPreference='Stop'; "
                   "Import-Module -Name $env:WBB_CI_SECURITY_MODULE -ErrorAction Stop; "
                   "if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1 "
                   "-or (Microsoft.PowerShell.Security\\Get-ExecutionPolicy) -ne 'Restricted') "
                   "{ throw 'Restricted PS5.1 not effective' }; "
                   "Write-Output 'EFFECTIVE_RESTRICTED'; "
                   "$env:LOCALAPPDATA=$env:WBB_CI_LOCALAPPDATA; "
                   "$env:PATH=$env:WBB_CI_NATIVE_PATH; "
                   "if (-not (Test-Path -LiteralPath $env:WBB_CI_BROWSER_EXE -PathType Leaf)) "
                   "{ throw 'Installed Chrome absent in Restricted parent' }; "
                   "Write-Output 'PUBLIC_ENTRY_INVOKING'; "
                   "& $env:WBB_CI_ENTRY " + ("" if classroom else "-Activite 1 -Variante 1 -Navigateur Chrome ") +
                   "-WebotsHome $env:WBB_CI_WEBOTS_HOME; exit $LASTEXITCODE")
        args = [str(ps51),
                "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Restricted", "-Command", command]
        source_sha = (package / "SOURCE_SHA").read_text().strip()
        opener = build_opener(ProxyHandler({}))
        probe = None
        if classroom:
            if expect_welcome:
                raise RuntimeError("Classroom witness requires the prepared disposable Webots profile")
            course_ids = json.loads((package / 'COURSES.json').read_text(encoding='utf-8'))['course_ids']
            probe = ClassroomPageProbe(local, folder, course_ids)
        try:
            with captured_engine(args, package, env, folder/"launcher.stdout.log",
                                 folder/"launcher.stderr.log") as process:
                deadline = time.monotonic() + (300 if classroom else 100)
                next_windows = 0.0
                picker_phases = set()
                reload_consented = False
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("Restricted public launch exited before native startup observation")
                    if classroom:
                        events = probe.snapshot()
                        if any(event['stage'] == 'FAIL' for event in events):
                            if events[-1].get('value', {}).get('startup', {}).get('errors'):
                                observe_failed_classroom_assets(opener, probe.body, package, folder,
                                                                events[-1]['value']['startup']['errors'])
                            raise RuntimeError('Windows classroom browser qualification failed: ' + str(events[-1]))
                        stages = {event['stage']: event['value'] for event in events}
                        for stage, phase, name in (('CHROME_PICKER_READY', 'save', 'chrome-reload.wbb'),
                                                   ('CHROME_OFFLINE_OPEN_READY', 'open', 'chrome-initial.wbb')):
                            if stage in stages and phase not in picker_phases:
                                # Independently identify the real installed Chrome root
                                # immediately before targeting its GUI.
                                observe_public_session(process, package, home, folder, browser, local)
                                chrome_rows = json.loads((folder/'public-browser-processes.json').read_text(encoding='utf-8'))
                                native_chrome_picker(chrome_rows[0]['ProcessId'], phase, folder/name,
                                                     folder/'native-picker.jsonl')
                                picker_phases.add(phase)
                        for stage, name in (('CHROME_FILE_INITIAL', 'chrome-initial.wbb'),
                                            ('RELOAD_RECOVERED', 'chrome-recovered.wbb')):
                            if stage in stages and not (folder/name).exists():
                                # Copy only independently observed, actual external
                                # file bytes. Never reconstruct from the browser log.
                                data = (folder/'chrome-reload.wbb').read_bytes()
                                if data != stages[stage]['bytes'].encode('utf-8'):
                                    raise RuntimeError('native Chrome intermediate Save missed: '+stage)
                                (folder/name).write_bytes(data)
                        if 'RELOAD_DIRTY' in stages and not reload_consented:
                            if stages['RELOAD_DIRTY'].get('stickyActivation') is not True:
                                raise RuntimeError('dirty Windows reload lacked real activation')
                            observe_public_session(process, package, home, folder, browser, local)
                            chrome_rows = json.loads((folder/'public-browser-processes.json').read_text(encoding='utf-8'))
                            native_chrome_reload_consent(chrome_rows[0]['ProcessId'], folder/'native-reload-consent.json')
                            reload_consented = True
                        if events and events[-1]['stage'] == 'PASS':
                            if picker_phases != {'save', 'open'} or not reload_consented:
                                raise RuntimeError('actual Windows graphical file pickers unproven')
                            if probe.body is None:
                                raise RuntimeError('Windows browser journal without actual staged session')
                            uri = observe_public_session(process, package, home, folder, browser, local)
                            with opener.open(uri, timeout=5) as response:
                                actual_page = response.read().decode('utf-8')
                            if actual_page != probe.body:
                                raise RuntimeError('Actual final Robot Window differs from instrumented session')
                            journals = list((local / "WebeeBlocks/Startup-R2025a").glob("startup-*.json"))
                            if len(journals) != 1 or journals[0].stem != 'startup-' + probe.token:
                                raise RuntimeError('Default public launcher session token not observed')
                            journal = json.loads(journals[0].read_text(encoding='utf-8'))
                            if (journal.get('source_sha') != source_sha or journal.get('course_index') is not None or
                                    journal.get('fps') != 20):
                                raise RuntimeError('Default public launcher imposed a native course')
                            stdout = (folder/'launcher.stdout.log').read_bytes()
                            if (b'EFFECTIVE_RESTRICTED' not in stdout or b'PUBLIC_ENTRY_INVOKING' not in stdout):
                                raise RuntimeError('Effective Restricted/entry invocation witness absent')
                            (folder/'startup.json').write_text(json.dumps(journal, indent=2)+'\n')
                            (folder/'browser-url.txt').write_text(uri+'\n')
                            break
                        time.sleep(.1)
                        continue
                    if time.monotonic() >= next_windows:
                        observation = engine_windows(process.pid)
                        (folder/"engine-windows.json").write_text(json.dumps(observation, indent=2)+"\n")
                        next_windows = time.monotonic() + 2
                        if expect_welcome and any(
                                row["title"].startswith("Welcome to Webots R2025a")
                                for row in observation["windows"]):
                            names = {row["name"].lower() for row in observation["process_tree"]["owned"]}
                            if "chrome.exe" in names or "grand_prix_route_flight.exe" in names or names.issuperset(
                                    {"webots-bin.exe", "webeeblocks-gp-python.exe"}) and sum(
                                    row["name"].lower() == "webeeblocks-gp-python.exe"
                                    for row in observation["process_tree"]["owned"]) > 1:
                                raise RuntimeError("First-run dialog did not precede native controller/browser startup")
                            stdout = (folder/"launcher.stdout.log").read_bytes()
                            if b"EFFECTIVE_RESTRICTED" not in stdout or b"PUBLIC_ENTRY_INVOKING" not in stdout:
                                raise RuntimeError("First-run dialog lacks Restricted public provenance")
                            (folder/"first-run-dialog.json").write_text(json.dumps({
                                "source_sha": source_sha, "observed": "Welcome to Webots R2025a",
                                "native_controllers": "not-observed", "browser": "not-invoked"
                            }, indent=2)+"\n")
                            break
                    journals = list((local / "WebeeBlocks/Startup-R2025a").glob("startup-*.json"))
                    if len(journals) > 1:
                        raise RuntimeError("Multiple startup journals from one public launch")
                    if len(journals) == 1:
                        try:
                            journal = json.loads(journals[0].read_text(encoding="utf-8"))
                        except (OSError, ValueError):
                            time.sleep(.1)
                            continue
                        if (journal.get("source_sha") != source_sha or journal.get("course_index") != 0
                                or journal.get("fps") != 20):
                            raise RuntimeError("Wrong launch provenance")
                        samples = journal.get("samples", [])
                        if any(s.get("phase") == "startup-observation" for s in samples):
                            if expect_welcome:
                                raise RuntimeError("First-run dialog expected but ordinary startup completed")
                            sample = next(s for s in samples if s.get("phase") == "startup-observation")
                            if (not sample.get("native_ready_observed")
                                    or sample.get("flight") != "permanent-process-observed"
                                    or sample.get("evaluator") != "permanent-process-observed"
                                    or sample.get("simulation_progress") != "native-clock-progress-observed"):
                                raise RuntimeError("Ordinary native startup not established: " + repr(sample))
                            # Independent observation of the actual public chain,
                            # not merely the launcher's own journal. PS5.1 is
                            # the fixture parent only; no shell below that parent.
                            if sample.get("browser_process_created") is not True:
                                raise RuntimeError("Browser launch not observed by product")
                            uri = observe_public_session(process, package, home, folder, browser, local)
                            with opener.open(uri, timeout=5) as response:
                                html = response.read().decode("utf-8")
                            token = journals[0].stem.removeprefix("startup-")
                            if (re.findall(r'data-progression-activity="([^"]+)"', html) != ["1"]
                                    or html.count(f'<meta name="webeeblocks-session" content="{token}">') != 1):
                                raise RuntimeError("Actual Robot Window profile/session not observed")
                            stdout = (folder/"launcher.stdout.log").read_bytes()
                            if (b"EFFECTIVE_RESTRICTED" not in stdout or b"PUBLIC_ENTRY_INVOKING" not in stdout):
                                raise RuntimeError("Effective Restricted/entry invocation witness absent")
                            (folder/"startup.json").write_text(json.dumps(journal, indent=2)+"\n")
                            (folder/"browser-url.txt").write_text(uri+"\n")
                            (folder/"result.json").write_text(json.dumps({
                                "source_sha": source_sha, "restricted": True, "native_startup": True,
                                "browser": "installed Chrome image, profile, actual command line and exact session page; GUI/Blockly READY UNPROVEN",
                                "teacher_windows": "UNPROVEN",
                                "cleanup": "owned CI Job, not normal GUI closure"
                            }, indent=2)+"\n")
                            break
                    time.sleep(.1)
                else:
                    raise RuntimeError("No exact Restricted first-run dialog evidence" if expect_welcome else
                                       "No exact Restricted ordinary launch evidence")
        finally:
            if probe is not None:
                probe.close()
            # Preserve the actual failing observation before the temporary
            # profile/session is deleted by fixture cleanup. No pupil data
            # exist in this isolated CI-only fixture.
            observations = folder / "fixture-observations"
            observations.mkdir()
            for journal in (local / "WebeeBlocks/Startup-R2025a").glob("startup-*.json"):
                shutil.copyfile(journal, observations / journal.name)
            for session in (local / "WebeeBlocks/Sessions-R2025a").glob("._gp_route_session_*"):
                for name in ("native-stdout.tmp", "native-stderr.tmp"):
                    log = session / name
                    if log.is_file():
                        shutil.copyfile(log, observations / (session.name.removeprefix(".") + "-" + name + ".log"))
    if classroom:
        evidence = verify_context_journal(probe.journal, a1=course_ids[0], a4v1=course_ids[3], a4v2=course_ids[4], chrome_files=folder)
        (folder/'result.json').write_text(json.dumps({
            'status': 'WINDOWS_NATIVE_CLASSROOM_CONTEXT_E2E_PASS_NOT_SCHOOL_ACCEPTANCE',
            'source_sha': source_sha, **evidence, 'restricted': True,
            'cleanup': 'owned CI Job, not normal GUI closure',
        }, indent=2)+'\n', encoding='utf-8')
        print('WINDOWS_NATIVE_CLASSROOM_CONTEXT_E2E_PASS_NOT_SCHOOL_ACCEPTANCE', flush=True)
    else:
        print("GP_RESTRICTED_FIRST_RUN_DIALOG_OBSERVED" if expect_welcome else
              "GP_RESTRICTED_PUBLIC_NATIVE_STARTUP_PASS (not browser GUI/teacher PASS)", flush=True)


def protected_install_probe(package, home, output, index):
    """ACL counterexample on a disposable copy, not a standard-user GUI PASS.

    The runner's actual SID is denied write/delete only on the test fixture.
    No machine policy, production installation or other ACL is modified.
    Prove the denial with actual open/create operations, not ACL labels.
    """
    folder = output / "protected-install"
    folder.mkdir()
    temp = Path(tempfile.mkdtemp(prefix="WBB protected fixture ", dir=output.parent))
    protected = temp / "Permanent package with spaces"
    shutil.copytree(package, protected)
    sid_output = subprocess.check_output(
        ["whoami.exe", "/user", "/fo", "csv", "/nh"])
    sid_matches = re.findall(rb"S-1-(?:\d+-)+\d+", sid_output)
    if len(sid_matches) != 1:
        raise RuntimeError("Cannot establish Windows test principal")
    sid = "*" + sid_matches[0].decode("ascii")

    def inventory():
        return {p.relative_to(protected).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in protected.rglob("*") if p.is_file()}

    def denied(path, flags):
        try:
            fd = os.open(path, flags)
        except PermissionError:
            return
        os.close(fd)
        if flags & os.O_CREAT:
            path.unlink()
        raise RuntimeError("Fixture ACL failed to deny a real write open")

    before = inventory()
    applied = False
    try:
        # Explicit recursive denial for this principal only. Keep read/execute,
        # READ_CONTROL and WRITE_DAC so the test can restore its own fixture.
        applied = True
        subprocess.run(["icacls.exe", str(protected), "/deny",
                        sid + ":(OI)(CI)(WD,AD,WEA,WA,DE,DC)", "/T", "/Q"],
                       check=True, capture_output=True, timeout=90)
        denied(protected / "unexpected-write.tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        denied(protected / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe",
               os.O_WRONLY)
        denied(protected / "worlds" / f"grand_prix_route_v2_{index:02d}_fps20.wbt",
               os.O_WRONLY)
        denied(protected / "runtime/python/webeeblocks-gp-python.exe", os.O_WRONLY)
        (folder / "acl-observation.json").write_text(json.dumps({
            "directory_creation_denied": True, "controller_write_open_denied": True,
            "world_write_open_denied": True, "python_write_open_denied": True,
            "standard_user": "UNPROVEN", "gui": "UNPROVEN"
        }, indent=2) + "\n")
        # Same public entry point and real native preparation. The historical
        # A1–A7 fixture retains its original entry point.
        executable = protected / ("Lancer-Progression.exe" if (protected / "Lancer-Progression.exe").is_file() else "Lancer-Progression.cmd")
        args = [str(executable), "-Activite", "1", "-Variante", "1",
                "-WebotsHome", str(home), "-ValidateOnly"]
        result = subprocess.run(args, cwd=protected, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=90)
        (folder / "public-preflight.log").write_bytes(result.stdout)
        if result.returncode or result.stdout.count(
                b"GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK") != 1:
            raise RuntimeError("Protected public launcher preparation failed")
        # Native controller paths, READY, RESET and distinct dynamic refusal
        # on the very same write-denied installation, not merely a hash check.
        # The protected case also exercises the exact console wrapper used
        # by the launcher (headless here), inherited output, and its real
        # webots-bin -> controllers ancestry.
        # Obtain independent split/execute-denial evidence before GUI handoff,
        # which has repeatedly blocked these otherwise reachable obligations.
        probe_split_resolution(protected, home, folder, index, use_wrapper=True)
        # Controlled negative: deny execute on the C executable only on the
        # disposable fixture. Keep all bytes and the lookup path identical.
        # Webots itself must report failed start, Python must be observed,
        # and READY must remain absent. Never launch the controller directly.
        flight = protected / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"
        subprocess.run(["icacls.exe", str(flight), "/deny", sid + ":(X)", "/Q"],
                       check=True, capture_output=True, timeout=30)
        blocked = folder / "execution-denied"
        blocked.mkdir()
        negative = run_one(protected, home, blocked, index,
                           use_wrapper=True, blocked_flight=True)
        if not negative.get("blocked_flight_refused") or negative.get("ready") is not False:
            raise RuntimeError("Controller execute-denial negative not established")
        # Re-establish the write-only denial on this one fixture file before
        # the ordinary public launch. No production ACL is changed. The actual
        # write refusal and subsequent native execution are both still required.
        if executable.suffix.lower() == ".exe":
            subprocess.run(["icacls.exe", str(flight), "/remove:d", sid, "/Q"],
                           check=True, capture_output=True, timeout=30)
            subprocess.run(["icacls.exe", str(flight), "/deny", sid + ":(WD,AD,WEA,WA,DE,DC)", "/Q"],
                           check=True, capture_output=True, timeout=30)
            denied(flight, os.O_WRONLY)
            (folder/"execution-denied"/"write-denial-restored.json").write_text(
                json.dumps({"controller_write_open_denied": True, "execute_restored": "requires actual public startup"})+"\n")
            restricted_public_startup(protected, home, folder / "restricted-public-startup")
        after = inventory()
        changed = sorted(name for name in before.keys() | after.keys()
                         if before.get(name) != after.get(name))
        (folder / "install-changed.json").write_text(json.dumps(changed) + "\n")
        if changed:
            raise RuntimeError("Protected fixture inventory changed")
        print("GP_PROGRESSION_PROTECTED_INSTALL_PASS (ACL fixture, not standard-user/GUI)", flush=True)
    finally:
        if applied:
            subprocess.run(["icacls.exe", str(protected), "/remove:d", sid, "/T", "/Q"],
                           check=True, capture_output=True, timeout=90)
        shutil.rmtree(temp)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--webots-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--include-a8", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise RuntimeError("Native Windows R2025a only")
    package, home, output = (p.resolve() for p in (
        args.package, args.webots_home, args.output))
    if (home / "resources/version.txt").read_text().strip() != "R2025a":
        raise ValueError("Official Webots R2025a required")
    package_evidence = verify(package, args.include_a8)
    indices = (0, 15, 22, 34) if args.include_a8 else (0, 15, 22)
    count = 35 if args.include_a8 else 23
    smoke = f"{len(indices)}/{count}"
    output.mkdir(parents=True, exist_ok=False)
    probe_windows_entropy(home, output)
    runs = []
    try:
        # A1/V1, A6/V5, A7/V7 and optionally A8/V12. Smoke only.
        for index in indices:
            runs.append(run_one(package, home, output, index))
            (output / "campaign.json").write_text(json.dumps({
                "package": package_evidence, "results": runs,
                "native_smoke": smoke if len(runs) == len(indices) else f"{len(runs)}/{count}",
                "teacher_windows": "UNPROVEN"
            }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        protected_install_probe(package, home, output, indices[0])
        print(f"GP_PROGRESSION_WINDOWS_NATIVE_SMOKE_PASS {smoke}; school GUI acceptance=UNPROVEN")
    finally:
        (output / "status.json").write_text(json.dumps({
            "tested": len(runs), "required": len(indices), "gui": "UNPROVEN",
            "classroom_context": "PASS_NOT_SCHOOL_ACCEPTANCE" if
                (output / "protected-install/restricted-public-startup/integrated-classroom/result.json").is_file()
                else "UNPROVEN",
            "teacher_windows": "UNPROVEN"
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
