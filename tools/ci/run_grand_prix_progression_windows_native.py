"""Real Windows R2025a smoke for extracted A1–A7, not a GUI or teacher PASS.

Reuse the existing independent WWI/native backend probe without changing its
flight, RESET, negative-oracle expectations or Webots clock. A red outcome is
evidence to diagnose, never a reason to skip a physical/safety assertion.
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci.test_grand_prix_progression_windows_package import verify
from types import SimpleNamespace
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
        finally:
            # Restore just the three preferences affected by this experiment;
            # never reset the registry tree or modify machine policy.
            for name, value in original.items():
                if value is None:
                    if read(name) is not None:
                        winreg.DeleteValue(key, name)
                else:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])


def _restricted_public_case(package, home, folder, *, expect_welcome=False):
    """Real public launcher and real Webots, with a CI-only browser witness.

    Only the browser is substituted: the fixture records the real URL passed
    by the launcher. No production flag or fallback changes engine startup.
    Restricted is process-scoped to the test parent; the owned CI Job cleans
    up the test processes. Neither this nor a native READY is a school PASS.
    """
    folder.mkdir()
    with tempfile.TemporaryDirectory(prefix="WBB public start ") as temp:
        fixture = Path(temp)
        program_files = fixture / "Program Files"
        browser = program_files / "Mozilla Firefox/firefox.exe"
        browser.parent.mkdir(parents=True)
        local = fixture / "Local AppData"
        local.mkdir()
        witness = browser.parent / "browser-url.txt"
        source = fixture / "browser-witness.c"
        source.write_text(r"""#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
/* CI-only executable. Derive the observation path from our own image,
   not from the CRT environment or the caller's current directory. */
static int fail(const wchar_t *stage, int code) {
    fwprintf(stderr, L"WBB_CI_BROWSER_FAIL %ls error=%lu argc/status=%d\n",
             stage, (unsigned long)GetLastError(), code);
    return code;
}
int wmain(int argc, wchar_t **argv) {
    wchar_t path[32768], temp[32768];
    char url[4096];
    if (argc != 3 || wcscmp(argv[1], L"-new-window"))
        return fail(L"arguments", 2);
    DWORD length = GetModuleFileNameW(NULL, path, 32768);
    if (!length || length >= 32768) return fail(L"image", 3);
    wchar_t *slash = wcsrchr(path, L'\\');
    if (!slash) return fail(L"directory", 4);
    *slash = L'\0';
    int n = swprintf(temp, 32768, L"%ls\\browser-url.tmp", path);
    if (n < 0 || n >= 32768) return fail(L"temp path", 5);
    n = swprintf(slash, 32768 - (slash - path), L"\\browser-url.txt");
    if (n < 0 || n >= 32768 - (slash - path)) return fail(L"output path", 6);
    length = 0;
    for (const wchar_t *p = argv[2]; *p; ++p) {
        if (*p > 127 || *p < 32 || length >= sizeof(url) - 1)
            return fail(L"URL encoding", 7);
        url[length++] = (char)*p;
    }
    url[length++] = '\n';
    HANDLE out = CreateFileW(temp, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (out == INVALID_HANDLE_VALUE) return fail(L"create", 8);
    DWORD written = 0;
    BOOL ok = WriteFile(out, url, length, &written, NULL);
    BOOL closed = CloseHandle(out);
    if (!ok || written != length || !closed) return fail(L"write", 9);
    if (!MoveFileExW(temp, path, MOVEFILE_WRITE_THROUGH)) return fail(L"publish", 10);
    puts("WBB_CI_BROWSER_URL_OBSERVED");
    return 0;
}
""", encoding="utf-8")
        native_env = engine_environment(home, os.environ)
        subprocess.run([str(home / "msys64/mingw64/bin/gcc.exe"), "-municode", "-static",
                        str(source), "-o", str(browser)], check=True, env=native_env, timeout=60)
        # Discriminate a broken test double from a product browser failure.
        # Its direct self-test is a different URL and is removed before the
        # actual launch; it can never satisfy the real page/token oracle.
        probe_url = "http://127.0.0.1:1/fixture-self-test"
        probe = subprocess.run([str(browser), "-new-window", probe_url], cwd=package,
                               env=native_env, capture_output=True, timeout=15)
        (folder/"browser-self-test.stdout.log").write_bytes(probe.stdout)
        (folder/"browser-self-test.stderr.log").write_bytes(probe.stderr)
        if (probe.returncode or not witness.is_file() or
                witness.read_text(encoding="ascii").strip() != probe_url):
            raise RuntimeError("Browser witness cannot observe its own direct invocation")
        witness.unlink()
        # Run 47379001078 failed before the launcher: PS5.1 could discover
        # Microsoft.PowerShell.Security but could not autoload it. Do not
        # start the policy witness in the fake ProgramFiles/LocalAppData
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
                   WBB_CI_PROGRAMFILES=str(program_files), WBB_CI_LOCALAPPDATA=str(local),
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
                   "$env:ProgramFiles=$env:WBB_CI_PROGRAMFILES; "
                   "$env:LOCALAPPDATA=$env:WBB_CI_LOCALAPPDATA; "
                   "$env:PATH=$env:WBB_CI_NATIVE_PATH; "
                   "if (-not (Test-Path -LiteralPath $env:WBB_CI_BROWSER_EXE -PathType Leaf)) "
                   "{ throw 'Browser witness absent in Restricted parent' }; "
                   "Write-Output 'PUBLIC_ENTRY_INVOKING'; "
                   "& $env:WBB_CI_ENTRY -Activite 1 -Variante 1 -Navigateur Firefox "
                   "-WebotsHome $env:WBB_CI_WEBOTS_HOME; exit $LASTEXITCODE")
        args = [str(ps51),
                "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Restricted", "-Command", command]
        source_sha = (package / "SOURCE_SHA").read_text().strip()
        opener = build_opener(ProxyHandler({}))
        try:
            with captured_engine(args, package, env, folder/"launcher.stdout.log",
                                 folder/"launcher.stderr.log") as process:
                deadline = time.monotonic() + 100
                next_windows = 0.0
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("Restricted public launch exited before native startup observation")
                    if time.monotonic() >= next_windows:
                        observation = engine_windows(process.pid)
                        (folder/"engine-windows.json").write_text(json.dumps(observation, indent=2)+"\n")
                        next_windows = time.monotonic() + 2
                        if expect_welcome and any(
                                row["title"].startswith("Welcome to Webots R2025a")
                                for row in observation["windows"]):
                            names = {row["name"].lower() for row in observation["process_tree"]["owned"]}
                            if witness.exists() or "grand_prix_route_flight.exe" in names or names.issuperset(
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
                            if not witness.is_file():
                                raise RuntimeError("Native READY observed but browser URL witness absent: " +
                                                   repr(sample))
                            uri = witness.read_text(encoding="ascii").strip()
                            parsed = urlsplit(uri)
                            if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
                                    or parsed.path != "/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html"
                                    or parsed.query != "name=Crazyflie%20WebeeBlocks"):
                                raise RuntimeError("Unexpected ordinary browser handoff URL")
                            with opener.open(uri, timeout=5) as response:
                                html = response.read().decode("utf-8")
                            token = journals[0].stem.removeprefix("startup-")
                            if (re.findall(r'data-progression-activity="([^"]+)"', html) != ["1"]
                                    or html.count(f'<meta name="webeeblocks-session" content="{token}">') != 1):
                                raise RuntimeError("Actual Robot Window profile/session not observed")
                            # Independent observation of the actual public chain,
                            # not merely the launcher's own journal. PS5.1 is
                            # the fixture parent only; no shell below that parent.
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
                            stdout = (folder/"launcher.stdout.log").read_bytes()
                            if (b"EFFECTIVE_RESTRICTED" not in stdout or b"PUBLIC_ENTRY_INVOKING" not in stdout):
                                raise RuntimeError("Effective Restricted/entry invocation witness absent")
                            (folder/"startup.json").write_text(json.dumps(journal, indent=2)+"\n")
                            (folder/"browser-url.txt").write_text(uri+"\n")
                            (folder/"result.json").write_text(json.dumps({
                                "source_sha": source_sha, "restricted": True, "native_startup": True,
                                "browser": "CI URL witness only", "teacher_windows": "UNPROVEN",
                                "cleanup": "owned CI Job, not normal GUI closure"
                            }, indent=2)+"\n")
                            break
                    time.sleep(.1)
                else:
                    raise RuntimeError("No exact Restricted first-run dialog evidence" if expect_welcome else
                                       "No exact Restricted ordinary launch evidence")
        finally:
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
            if witness.is_file():
                shutil.copyfile(witness, observations / "browser-url.txt")
    print("GP_RESTRICTED_FIRST_RUN_DIALOG_OBSERVED" if expect_welcome else
          "GP_RESTRICTED_PUBLIC_NATIVE_STARTUP_PASS (not browser/teacher PASS)", flush=True)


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
        if executable.suffix.lower() == ".exe":
            restricted_public_startup(protected, home, folder / "restricted-public-startup")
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
        print(f"GP_PROGRESSION_WINDOWS_NATIVE_SMOKE_PASS {smoke}; GUI=UNPROVEN")
    finally:
        (output / "status.json").write_text(json.dumps({
            "tested": len(runs), "required": len(indices), "gui": "UNPROVEN",
            "teacher_windows": "UNPROVEN"
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
