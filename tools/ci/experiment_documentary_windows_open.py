"""Disposable ARCH-S02 contrast: Windows focus transition after Alt+N."""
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
BASE = "3296e24fa94874d9bfa148fe52ee47057c776107"
NEUTRAL = "ARCH-S02 neutral payload, not a student document.\n"
SAVE_BYTES = "ARCH-S02 neutral prior save.\n"

# Extract exact self-contained driver code; no Webots, controller, product changes,
# no mock or replacement of browser, native file API or native permission.
NAMES = {"_PickerKey", "_PickerMouse", "_PickerInputData", "_PickerInput",
         "_PickerThreadInfo", "picker_keys", "capture_windows_desktop", "native_chrome_picker"}
# The witness uses the integrated driver verbatim. Only the Open phase of
# the observed arm adds read-only timing measurements; its input guards,
# actual submission and file oracles are not replaced.
def driver(observe=False):
    source = DRIVER.read_text(encoding="utf-8")
    trace = []
    if observe:
        def replace_once(old, new):
            nonlocal source
            if source.count(old) != 1:
                raise RuntimeError("exact observation point changed")
            source = source.replace(old, new, 1)

        alt = "    send(dialog, picker_keys(ord('N'), modifier=0x12), dialog_authorized)\n"
        replace_once(alt,
            "    FOCUS_TRACE.append({'event':'alt-n-before', 'ns':time.monotonic_ns()})\n"
            + alt +
            "    FOCUS_TRACE.append({'event':'alt-n-queued', 'ns':time.monotonic_ns()})\n")
        anchor = "    def observe_edit(edit):\n"
        replace_once(anchor, '''    # Observation only: keep the exact original guard and its return value.
    u.GetParent.argtypes = [wintypes.HWND]
    u.GetParent.restype = wintypes.HWND
    exact_filename_edit = filename_edit
    focus_period = 'passive'
    def filename_edit(hwnd):
        started = time.monotonic_ns()
        selected = exact_filename_edit(hwnd)
        ended = time.monotonic_ns()
        check = dict(last_filename)
        # An HWND may disappear between snapshots; no parent observation
        # can authorize a different control or change the guard result.
        parent = None
        if check.get('focus_pid') == dialog_pid and check.get('is_child') and check.get('focus'):
            parent = u.GetParent(check['focus'])
        FOCUS_TRACE.append({'event':'focus-check', 'period':focus_period,
                            'start_ns':started, 'end_ns':ended, 'check':check,
                            'selected_edit':selected, 'focus_parent':parent})
        return selected

''' + anchor)
        anchor = ("    deadline = time.monotonic() + 2\n"
                  "    while time.monotonic() < deadline:\n"
                  "        edit = filename_edit(dialog)\n")
        replace_once(anchor, '''    # Fixed observation window, not a readiness test or a product delay.
    # No key/mouse input, WM_GETTEXT, or attempt to change the focus here.
    FOCUS_TRACE.append({'event':'passive-start', 'ns':time.monotonic_ns()})
    passive_deadline = time.monotonic_ns() + 500_000_000
    while time.monotonic_ns() < passive_deadline:
        filename_edit(dialog)
        time.sleep(.005)
    FOCUS_TRACE.append({'event':'passive-end', 'ns':time.monotonic_ns()})
    focus_period = 'original'
''' + anchor)

    tree = ast.parse(source, filename=str(DRIVER))
    selected = [node for node in tree.body if getattr(node, "name", None) in NAMES]
    if {node.name for node in selected} != NAMES:
        raise RuntimeError("baseline definitions changed")
    symbols = dict(globals(), FOCUS_TRACE=trace)
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(DRIVER), "exec"), symbols)
    picker = symbols["native_chrome_picker"]
    if not observe:
        return picker

    def observed_picker(pid, phase, path, journal):
        if phase != "open":
            raise RuntimeError("focus observation restricted to Open")
        try:
            return picker(pid, phase, path, journal)
        finally:
            # Buffer in memory during the measurement, then publish the trace.
            with journal.with_name("focus-open.jsonl").open("w", encoding="utf-8") as file:
                for row in trace:
                    file.write(json.dumps(row)+"\n")
    return observed_picker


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
                driver(observe=arm=="observe" and phase=="open")(proc.pid, phase, path, journal)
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
    provenance={"base":BASE, "experiment":"focus-after-alt-n", "passive_window_ms":500, "driver_sha256":sha(DRIVER), "transport_sha256":sha(TRANSPORT),
                "runner":os.environ.get("ImageOS"), "image_version":os.environ.get("ImageVersion"),
                "subject":os.environ.get("GITHUB_SHA"), "chrome":str(chrome)}
    (OUT/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n",encoding="utf-8")
    results=[]
    for arm in ("exact","observe"):  # one pair, exact Save in both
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
