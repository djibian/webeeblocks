"""Disposable ARCH-S02 contrast: Windows filename focus without redundant Alt+N."""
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
# Structural observation is confined to Open in the disposable experiment.
# The same Save and the original Open guards/oracles are used in each arm.
def driver(arm=None, expected=None, observed=None):
    source = DRIVER.read_text(encoding="utf-8")
    if arm is not None:
        if arm not in ("alt", "omit") or observed is None or (arm == "omit" and not expected):
            raise RuntimeError("unproven experiment configuration")

        def replace_once(old, new):
            nonlocal source
            if source.count(old) != 1:
                raise RuntimeError("exact observation point changed")
            source = source.replace(old, new, 1)

        # Move the existing stimulus after the existing focus inspection
        # definitions so both arms can observe BEFORE it. No alternate input.
        alt = "    send(dialog, picker_keys(ord('N'), modifier=0x12), dialog_authorized)\n"
        replace_once(alt, "")
        anchor = ("    deadline = time.monotonic() + 2\n"
                  "    while time.monotonic() < deadline:\n"
                  "        edit = filename_edit(dialog)\n")
        replace_once(anchor, '''    if phase != 'open':
        raise RuntimeError('structural observation restricted to Open')
    u.GetParent.argtypes = [wintypes.HWND]
    u.GetParent.restype = wintypes.HWND
    u.GetDlgCtrlID.argtypes = [wintypes.HWND]
    u.GetDlgCtrlID.restype = ctypes.c_int
    u.EnumChildWindows.argtypes = [wintypes.HWND, cb, wintypes.LPARAM]
    u.EnumChildWindows.restype = wintypes.BOOL

    def snapshot(stage):
        selected = filename_edit(dialog)  # existing fail-closed focus guard
        check = dict(last_filename)
        focused = check.get('focus')
        chain = []
        cursor = focused
        # Measure ancestry in this exact owned dialog, never a global lookup.
        while cursor and cursor != dialog and len(chain) < 12:
            if (not u.IsChild(dialog, cursor) or owner(cursor) != (dialog_pid, dialog_thread)
                    or not u.IsWindowVisible(cursor)):
                break
            chain.append({'hwnd':cursor, 'class':title_or_class(cursor, u.GetClassNameW),
                          'id':u.GetDlgCtrlID(cursor)})
            cursor = u.GetParent(cursor)
        combos = [node for node in chain if node['class'] == 'ComboBoxEx32']
        combo_info = None
        identity = None
        if (cursor == dialog and len(combos) == 1 and selected
                and selected == focused and chain[0]['class'] == 'Edit'):
            combo = combos[0]['hwnd']
            matches = []
            @cb
            def visit(hwnd, _):
                if (title_or_class(hwnd, u.GetClassNameW) == 'ComboBoxEx32'
                        and u.GetDlgCtrlID(hwnd) == combos[0]['id']):
                    matches.append(hwnd)
                return True
            u.EnumChildWindows(dialog, visit, 0)
            # CBEM_GETEDITCONTROL: WM_USER + 7, read-only handle result.
            # No cross-process pointer parameter, no synthetic focus/input.
            edit_handle = ctypes.c_size_t()
            ctypes.set_last_error(0)
            ok = u.SendMessageTimeoutW(combo, 0x0407, 0, 0, 0x0002, 200,
                                       ctypes.byref(edit_handle))
            combo_info = {'combo_ex':combo, 'ok':bool(ok), 'edit':edit_handle.value,
                          'error':ctypes.get_last_error() if not ok else None,
                          'matching_combo_ex':matches}
            if (matches == [combo] and ok and edit_handle.value == selected
                    and u.IsChild(combo, selected)
                    and filename_edit(dialog) == selected):
                identity = [[node['class'], node['id']] for node in chain]
        record('focus-structure', stage=stage, check=check, chain=chain,
               combo_info=combo_info, identity=identity, selected_edit=selected)
        return selected, identity

    initial_edit, initial_identity = snapshot('before-alt-n')
    if EXPERIMENT_ARM == 'omit':
        if not initial_edit or initial_identity != EXPECTED_IDENTITY:
            raise RuntimeError('pre-existing exact filename Edit unproven; no Alt+N or path input')
        record('alt-n-omitted', hwnd=initial_edit, identity=initial_identity)
    else:
        send(dialog, picker_keys(ord('N'), modifier=0x12), dialog_authorized)
        record('alt-n-sent')
''' + anchor)
        anchor = "    def filename_authorized(hwnd):\n"
        replace_once(anchor, '''    observed_edit, identity = snapshot('after-selection')
    if EXPERIMENT_ARM == 'omit' and (edit != initial_edit or observed_edit != edit
                                      or identity != EXPECTED_IDENTITY):
        raise RuntimeError('pre-existing filename Edit changed; no path input')
    if observed_edit == edit:
        OBSERVED_IDENTITY['identity'] = identity
''' + anchor)

    tree = ast.parse(source, filename=str(DRIVER))
    selected = [node for node in tree.body if getattr(node, "name", None) in NAMES]
    if {node.name for node in selected} != NAMES:
        raise RuntimeError("baseline definitions changed")
    symbols = dict(globals(), EXPERIMENT_ARM=arm, EXPECTED_IDENTITY=expected,
                   OBSERVED_IDENTITY=observed)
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


def trial(arm, chrome, expected_identity=None):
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
    observed_identity = {}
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
                driver(arm if phase=="open" else None, expected_identity, observed_identity)(proc.pid, phase, path, journal)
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
        summary["filename_identity"]=observed_identity.get("identity")
        (folder/"summary.json").write_text(json.dumps(summary,indent=2)+"\n", encoding="utf-8")
        print(json.dumps(summary),flush=True)
    return summary


def main():
    OUT.mkdir(parents=True)
    chrome=installed_chrome()
    provenance={"base":BASE, "experiment":"conditional-alt-n-omission-only", "reference_runs":[52368469290,52381459297], "driver_sha256":sha(DRIVER), "transport_sha256":sha(TRANSPORT),
                "runner":os.environ.get("ImageOS"), "image_version":os.environ.get("ImageVersion"),
                "subject":os.environ.get("GITHUB_SHA"), "chrome":str(chrome)}
    (OUT/"provenance.json").write_text(json.dumps(provenance,indent=2)+"\n",encoding="utf-8")
    # Two real native observations, same driver/transport/image/Chrome:
    # 52368469290: successful Open via this exact focused Edit ancestry;
    # 52381459297: unique ComboBoxEx32 confirms the same structural identity,
    # then focus changes after Alt+N, before any path input.
    # No need to retry the already observed reference; omission alone is new.
    identity = [['Edit', 1148], ['ComboBox', 1148], ['ComboBoxEx32', 1148]]
    result = trial("omit", chrome, identity)
    if result["outcome"] != "OPEN_VERIFIED" or result.get("filename_identity") != identity:
        raise SystemExit(1)


if __name__=="__main__":
    main()
