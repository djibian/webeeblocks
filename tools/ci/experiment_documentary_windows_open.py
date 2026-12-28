"""Disposable ARCH-S02 contrast: Windows empty Edit preparation and guard decision."""
import ast
import ctypes
from ctypes import wintypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
DRIVER = ROOT / "tools/ci/run_grand_prix_progression_windows_native.py"
TRANSPORT = ROOT / "plugins/robot_windows/blockly/webeeblocks/project_files.js"
OUT = ROOT / "ci-artifacts/documentary-windows-open-submit"
BASE = "201bcfedbae59e46dd3059aa8fc4c012290fbb73"
NEUTRAL = "ARCH-S02 neutral payload, not a student document.\n"
SAVE_BYTES = "ARCH-S02 neutral prior save.\n"

# Extract exact self-contained driver code; no Webots, controller, product changes,
# no mock or replacement of browser, native file API or native permission.
NAMES = {"_PickerKey", "_PickerMouse", "_PickerInputData", "_PickerInput",
         "_PickerThreadInfo", "picker_keys", "capture_windows_desktop", "native_chrome_picker"}
NEEDLE = "    send(dialog, picker_keys(0x0d), filename_authorized)\n"
CLICK = '''    # Experimental stimulus: explicit Save/Open, once, only on the exact owned
    # dialog's visible/enabled IDOK button, physical pointer input.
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
'''


# All additional observation is confined to this disposable investigator.
DIAG_SEND = '''    last_filename = None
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
''' 
DIAG_EDIT = '''    def filename_edit(hwnd):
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

'''
EMPTY_CONTRAST = '''    initial = observe_edit(edit)
    record('filename-focus', hwnd=edit, before=initial, target=target,
           selection_mode='skip-empty' if phase == 'open' and SKIP_EMPTY else 'ctrl-a')
    if phase == 'open' and initial.get('text') != '':
        raise RuntimeError('Open empty Edit precondition unobserved')
    if phase == 'open' and SKIP_EMPTY:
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
'''

def driver(skip_empty=False):
    source = DRIVER.read_text(encoding="utf-8")
    if source.count(NEEDLE) != 1:
        raise RuntimeError("baseline submission point changed")
    source = source.replace(NEEDLE, CLICK, 1)
    # Exact #1339 stimulus; only decision observability and one empty-field
    # preparation contrast. Preserve short-circuit order, no retry/delay.
    def replace_section(start, end, replacement):
        nonlocal source
        if source.count(start) != 1 or source.count(end) != 1:
            raise RuntimeError("exact observation point changed")
        i = source.index(start)
        j = source.index(end, i)
        source = source[:i] + replacement + source[j:]
    replace_section("    def send(hwnd, events, authorized):\n", "    prefix = 'WebeeBlocks Native File Probe'", DIAG_SEND)
    replace_section("    def filename_edit(hwnd):\n", "    def observe_edit(edit):\n", DIAG_EDIT)
    replace_section("    record('filename-focus', hwnd=edit, before=observe_edit(edit), target=target)\n",
                    "    # SendInput reports queued keystrokes", EMPTY_CONTRAST)
    tree = ast.parse(source, filename=str(DRIVER))
    selected = [node for node in tree.body if getattr(node, "name", None) in NAMES]
    if {node.name for node in selected} != NAMES:
        raise RuntimeError("baseline definitions changed")
    symbols = dict(globals(), SKIP_EMPTY=skip_empty)
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(DRIVER), "exec"), symbols)
    return symbols["native_chrome_picker"]


PAGE = r"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>WebeeBlocks Native File Probe</title>
<button id="pick">Save neutral file</button><script src="/project_files.js"></script>
<script>
const transport = WebeeBlocksProjectFiles.createBrowserTransport(window, document);
const button = document.getElementById('pick');
let phase = 'save';
async function report(value) {
  const response = await fetch('/event', {method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify(value)});
  if (!response.ok) throw Error('local journal unavailable');
}
async function ready() {
  button.focus();
  await report({event:'ready', phase, focused:document.activeElement===button,
      secure:isSecureContext, native:transport.nativeFileSystemAccess, ua:navigator.userAgent});
}
button.addEventListener('click', async event => {
  const gesture={trusted:event.isTrusted, active:navigator.userActivation.isActive,
      focus:document.hasFocus()};
  document.title += ' — click trusted';
  if (!gesture.trusted || !gesture.active || !gesture.focus) {
    await report({event:'result',phase,gesture,error:'untrusted or inactive input'});return;
  }
  button.disabled = true;
  try {
    let result, permission, actual;
    if (phase === 'save') {
      result = await transport.saveAs('chrome-reload.wbb', 'ARCH-S02 neutral prior save.\n');
      permission = await result.handle.queryPermission({mode:'readwrite'});
      actual = await (await result.handle.getFile()).text();
    } else {
      result = await transport.open();
      permission = await result.handle.queryPermission({mode:'read'});
      actual = result.text;
    }
    await report({event:'result', phase, gesture, permission, name:result.name,
      mode:result.mode, nativeHandle:result.handle instanceof FileSystemFileHandle, actual});
    if (phase==='save') {
      phase='open';
      document.title='WebeeBlocks Offline Open Probe';
      button.textContent='Open neutral file';
      button.disabled=false;
      await ready();
    }
  } catch(e) {
    await report({event:'result',phase,gesture,errorName:e.name,error:e.message});
  }
});
ready().catch(e=>console.error(e));
</script></html>"""


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def installed_chrome():
    rel = Path("Google/Chrome/Application/chrome.exe")
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(key)
        if root and (Path(root)/rel).is_file():
            return Path(root)/rel
    raise RuntimeError("installed Chrome not found")


def trial(arm, chrome):
    folder = OUT / arm
    folder.mkdir()
    target_name = "chrome-initial.wbb"
    # Same path length as the failing integrated artifact; same directory
    # already visited by one independent successful Save As in each fresh profile.
    padding = 152 - len(str((folder / "x" / target_name).resolve())) + 1
    if padding < 1:
        raise RuntimeError("cannot reproduce original path length")
    files = folder / ("x" * padding)
    files.mkdir()
    target = files / target_name
    saved = files / "chrome-reload.wbb"
    target.write_bytes(NEUTRAL.encode())
    before = sha(target)
    events = queue.Queue()
    observations = []
    summary = {"arm": arm, "target": str(target.resolve()), "path_chars": len(str(target.resolve())),
               "before_sha256": before, "chrome": str(chrome), "driver": None}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                payload, mime = PAGE.encode(), "text/html; charset=utf-8"
            elif self.path == "/project_files.js":
                payload, mime = TRANSPORT.read_bytes(), "text/javascript; charset=utf-8"
            else:
                self.send_error(404); return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers(); self.wfile.write(payload)
        def do_POST(self):
            if self.path != "/event":
                self.send_error(404); return
            size = int(self.headers["Content-Length"])
            if not 0 < size < 32768:
                self.send_error(400); return
            row = json.loads(self.rfile.read(size))
            observations.append(row)
            with (folder/"browser-events.jsonl").open("a", encoding="utf-8") as file:
                file.write(json.dumps(row)+"\n")
            events.put(row)
            self.send_response(204); self.end_headers()
        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    proc = None
    def take(event, phase):
        row = events.get(timeout=25)
        if (row.get("event"), row.get("phase")) != (event, phase):
            raise RuntimeError(f"unexpected browser observation: {row}")
        return row
    def validate(row, name, actual):
        if not (row.get("gesture") == {"trusted": True, "active": True, "focus": True}
                and row.get("name") == name and row.get("mode") == "native"
                and row.get("nativeHandle") is True and row.get("permission") == "granted"
                and row.get("actual") == actual):
            raise RuntimeError(f"native result not proven: {row}")
    try:
        # Fresh profile, ordinary installed browser, no policy/security override.
        profile = folder / "chrome-profile"
        proc = subprocess.Popen([str(chrome), f"--user-data-dir={profile.resolve()}",
                                 "--no-first-run", "--no-default-browser-check",
                                 f"http://127.0.0.1:{server.server_port}/"])
        journal = folder/"native-picker.jsonl"
        summary["pid"] = proc.pid
        for phase, path, expected in (("save", saved, SAVE_BYTES), ("open", target, NEUTRAL)):
            summary["phase"] = phase
            row = take("ready", phase)
            summary["ua"] = row.get("ua")
            if not all(row.get(key) is True for key in ("focused", "secure", "native")):
                raise RuntimeError(f"native page not ready: {row}")
            try:
                driver(skip_empty=arm=="skip")(proc.pid, phase, path, journal)
                summary["driver"] = "closed"
            except Exception as exc:
                summary["driver"] = str(exc)
                raise
            row = take("result", phase)
            validate(row, path.name, expected)
            if path.read_bytes() != expected.encode():
                raise RuntimeError("independent disk bytes differ")
            summary[f"{phase}_verified_sha256"] = sha(path)
        summary["outcome"]="OPEN_VERIFIED"
    except Exception as exc:
        summary["outcome"]="UNOBSERVED_OR_RED"
        summary["error"]=f"{type(exc).__name__}: {exc}"
    finally:
        if proc is not None and proc.poll() is None:
            # Only the fresh browser root and its descendants. No other Chrome.
            try:
                cleanup = subprocess.run(["taskkill.exe","/PID",str(proc.pid),"/T","/F"],
                                         capture_output=True, text=True, timeout=20)
                summary["cleanup"]={"code":cleanup.returncode,"stdout":cleanup.stdout,"stderr":cleanup.stderr}
                proc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired) as exc:
                summary["cleanup_error"]=str(exc)
                summary["outcome"]="CLEANUP_UNPROVEN"
        if proc is not None:
            summary["browser_exit"]=proc.poll()
        server.shutdown(); server.server_close()
        summary["after_sha256"]=sha(target)
        if target.read_bytes() != NEUTRAL.encode():
            summary["outcome"]="SOURCE_CHANGED"
        summary["observations"]=observations
        (folder/"summary.json").write_text(json.dumps(summary,indent=2)+"\n", encoding="utf-8")
        print(json.dumps(summary),flush=True)
    return summary


def main():
    OUT.mkdir(parents=True)
    chrome=installed_chrome()
    provenance={"base":BASE, "driver_sha256":sha(DRIVER), "transport_sha256":sha(TRANSPORT),
                "runner":os.environ.get("ImageOS"), "image_version":os.environ.get("ImageVersion"),
                "subject":os.environ.get("GITHUB_SHA"), "chrome":str(chrome)}
    (OUT/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n",encoding="utf-8")
    results=[]
    for arm in ("ctrl","skip"):  # exactly one pair, prior submission results retained
        result=trial(arm,chrome)
        results.append(result)
        if result.get("outcome")=="CLEANUP_UNPROVEN":
            break
    # Observation success does not imply a product PASS. A RED or unobserved
    # arm stays explicit and a nonzero result prevents a misleading green.
    if len(results)!=2 or any(row["outcome"]!="OPEN_VERIFIED" for row in results):
        raise SystemExit(1)


if __name__=="__main__":
    main()
