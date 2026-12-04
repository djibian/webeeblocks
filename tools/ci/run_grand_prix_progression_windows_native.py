"""Real Windows R2025a smoke for extracted A1–A7, not a GUI or teacher PASS.

Reuse the existing independent WWI/native backend probe without changing its
flight, RESET, negative-oracle expectations or Webots clock. A red outcome is
evidence to diagnose, never a reason to skip a physical/safety assertion.
"""
import argparse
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
from tools.ci.run_grand_prix_route_windows_native import run_one, probe_windows_entropy, probe_split_resolution
from tools.ci.run_grand_prix_windows_native import captured_engine, engine_environment


def restricted_public_startup(package, home, folder):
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
        witness = fixture / "browser-url.txt"
        source = fixture / "browser-witness.c"
        source.write_text(r"""#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
int wmain(int argc, wchar_t **argv) {
    const wchar_t *path = _wgetenv(L"WBB_CI_BROWSER_OBSERVATION");
    if (!path || argc != 3 || wcscmp(argv[1], L"-new-window")) return 2;
    FILE *f = _wfopen(path, L"w");
    if (!f) return 3;
    int count = fwprintf(f, L"%ls\n", argv[2]);
    return fclose(f) || count < 0;
}
""", encoding="utf-8")
        env = engine_environment(home, os.environ)
        subprocess.run([str(home / "msys64/mingw64/bin/gcc.exe"), "-municode", "-static",
                        str(source), "-o", str(browser)], check=True, env=env, timeout=60)
        env.update(PROGRAMFILES=str(program_files), LOCALAPPDATA=str(local),
                   WBB_CI_BROWSER_OBSERVATION=str(witness),
                   WBB_CI_ENTRY=str(package / "Lancer-Progression.exe"),
                   WBB_CI_WEBOTS_HOME=str(home))
        env.pop("WEBOTS_EXTRA_PROJECT_PATH", None)
        command = ("$ErrorActionPreference='Stop'; "
                   "if ((Get-ExecutionPolicy) -ne 'Restricted') { throw 'Restricted not effective' }; "
                   "Write-Output 'EFFECTIVE_RESTRICTED'; "
                   "& $env:WBB_CI_ENTRY -Activite 1 -Variante 1 -Navigateur Firefox "
                   "-WebotsHome $env:WBB_CI_WEBOTS_HOME; exit $LASTEXITCODE")
        args = [str(Path(env["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
                "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Restricted", "-Command", command]
        source_sha = (package / "SOURCE_SHA").read_text().strip()
        opener = build_opener(ProxyHandler({}))
        with captured_engine(args, package, env, folder/"launcher.stdout.log",
                             folder/"launcher.stderr.log") as process:
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Restricted public launch exited before native startup observation")
                journals = list((local / "WebeeBlocks/Startup-R2025a").glob("startup-*.json"))
                if len(journals) > 1:
                    raise RuntimeError("Multiple startup journals from one public launch")
                if witness.is_file() and len(journals) == 1:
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
                        sample = next(s for s in samples if s.get("phase") == "startup-observation")
                        if (not sample.get("native_ready_observed")
                                or sample.get("flight") != "permanent-process-observed"
                                or sample.get("evaluator") != "permanent-process-observed"
                                or sample.get("simulation_progress") != "native-clock-progress-observed"):
                            raise RuntimeError("Ordinary native startup not established: " + repr(sample))
                        uri = witness.read_text(encoding="ascii").strip()
                        parsed = urlsplit(uri)
                        if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
                                or parsed.path != "/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html"
                                or parsed.query != "name=Crazyflie%20WebeeBlocks"):
                            raise RuntimeError("Unexpected ordinary browser handoff URL")
                        with opener.open(uri, timeout=5) as response:
                            html = response.read().decode("utf-8")
                        if "data-progression-activity=" not in html:
                            raise RuntimeError("Actual Robot Window profile not observed")
                        if b"EFFECTIVE_RESTRICTED" not in (folder/"launcher.stdout.log").read_bytes():
                            raise RuntimeError("Effective Restricted witness absent")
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
                raise RuntimeError("No exact Restricted ordinary launch evidence")
    print("GP_RESTRICTED_PUBLIC_NATIVE_STARTUP_PASS (not browser/teacher PASS)", flush=True)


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
