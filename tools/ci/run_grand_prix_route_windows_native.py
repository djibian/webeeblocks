"""Real Windows R2025a extracted-product probe, never a GUI claim.

Checks three original canonical worlds through the *installed* native
flight and static-attestation evaluator plus real WWI protocol. This test
does not build or edit the distributed package.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci.test_grand_prix_route_windows_package import verify
from tools.ci.run_grand_prix_windows_native import captured_engine, engine_environment, read


def probe_windows_entropy(home, output):
    """CI-only readout of the installed exact MinGW C++ random_device.

    Never changes the flight binary, oracle, READY or native admission.
    A zero entropy estimate is diagnostic, not proof of deterministic output.
    """
    code = r"""#include <random>
#include <cstdio>
#include <exception>
int main() {
  try {
    std::random_device random;
    std::printf("MIN_GW_RANDOM_DEVICE_ENTROPY %.6f\n", random.entropy());
    volatile unsigned value = random(); (void)value;
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "MIN_GW_RANDOM_DEVICE_ERROR %s\n", e.what());
    return 2;
  }
}
"""
    source = output / "mingw_entropy_probe.cpp"
    binary = output / "mingw_entropy_probe.exe"
    source.write_text(code, encoding="utf-8")
    env = engine_environment(home, os.environ)
    compiler = home / "msys64/mingw64/bin/g++.exe"
    observations = {"compiler": str(compiler), "native": True}
    try:
        built = subprocess.run([str(compiler), "-std=c++17", str(source),
                                "-o", str(binary)], cwd=output, env=env,
                               capture_output=True, text=True, timeout=45)
        observations["build_return_code"] = built.returncode
        observations["build_output"] = built.stdout + built.stderr
        if built.returncode == 0:
            tested = subprocess.run([str(binary)], cwd=output, env=env,
                                    capture_output=True, text=True, timeout=15)
            observations["run_return_code"] = tested.returncode
            observations["run_output"] = tested.stdout + tested.stderr
    except Exception as exc:
        observations["diagnostic_error"] = type(exc).__name__ + ": " + str(exc)
    (output / "mingw_entropy_probe.json").write_text(
        json.dumps(observations, indent=2) + "\n", encoding="utf-8")
    print("MIN_GW_RANDOM_DEVICE_DIAGNOSTIC", json.dumps(observations), flush=True)


def installed_controller_processes(process, package, output, required=True,
                                   *, wrapper_home=None, blocked_flight=False):
    """Observe actual native child executable paths, not just launch messages."""
    engine_pid = process.pid
    if wrapper_home is not None:
        query = (
            "$ErrorActionPreference='Stop'; "
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
            f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={process.pid}' | "
            "Where-Object { $_.Name -ieq 'webots-bin.exe' } | "
            "Select-Object Name,ProcessId,ParentProcessId,ExecutablePath | ConvertTo-Json -Compress")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
            capture_output=True, check=True, timeout=15)
        engines = json.loads(result.stdout.decode("utf-8-sig").strip() or "[]")
        if isinstance(engines, dict):
            engines = [engines]
        output.with_name("wrapper-engine.json").write_text(json.dumps(engines, indent=2)+"\n")
        if (len(engines) != 1 or engines[0]["ParentProcessId"] != process.pid or
                not engines[0]["ExecutablePath"] or
                not Path(engines[0]["ExecutablePath"]).samefile(
                    wrapper_home / "msys64/mingw64/bin/webots-bin.exe")):
            raise RuntimeError("Official console wrapper's exact engine not observed")
        engine_pid = engines[0]["ProcessId"]
    command = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
        f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={engine_pid}' | "
        "Where-Object { $_.Name -in @('grand_prix_route_flight.exe', "
        "'webeeblocks-gp-python.exe') } | "
        "Select-Object Name,ProcessId,ParentProcessId,ExecutablePath,CommandLine | "
        "ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, check=True, timeout=15)
    rows = json.loads(result.stdout.decode("utf-8-sig").strip() or "[]")
    if isinstance(rows, dict):
        rows = [rows]
    output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    if process.poll() is not None:
        raise RuntimeError("Engine exited during controller identity observation")
    expected = {
        "grand_prix_route_flight.exe":
            package / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe",
        "webeeblocks-gp-python.exe":
            package / "runtime/python/webeeblocks-gp-python.exe",
    }
    if not required:
        if rows:
            raise RuntimeError("Unexpected product controller without extra project path")
        return
    if blocked_flight:
        del expected["grand_prix_route_flight.exe"]
    if len(rows) != len(expected) or {row["Name"] for row in rows} != set(expected):
        raise RuntimeError("Unexpected native controller census for this treatment")
    for row in rows:
        if (row["ParentProcessId"] != engine_pid or not row["ExecutablePath"] or
                not Path(row["ExecutablePath"]).samefile(expected[row["Name"]])):
            raise RuntimeError("Native controller did not execute from permanent package")
        if (row["Name"] == "webeeblocks-gp-python.exe" and
                "grand_prix_route_evaluator.py" not in (row["CommandLine"] or "")):
            raise RuntimeError("Native evaluator bootstrap command not observed")


def stage_native_session(package, case, index):
    """Use the product's data-only topology, never auto-open the browser.

    Copy the exact WBT and native assets; remove only the same perspective
    entry as the public launcher. Retain visible before/after perspective
    witnesses because Actions omits dotfiles by default.
    """
    project = case / "Writable project with spaces"
    (project / "worlds").mkdir(parents=True)
    stem = f"grand_prix_route_v2_{index:02d}_fps20"
    shutil.copyfile(package / "worlds" / (stem + ".wbt"),
                    project / "worlds" / (stem + ".wbt"))
    perspective = "." + stem + ".wbproj"
    view = (package / "worlds" / perspective).read_text(encoding="utf-8")
    clean, count = re.subn(r"(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*\r?\n?", "", view)
    if count != 1 or re.search(r"(?m)^robotWindow:", clean):
        raise RuntimeError("Canonical perspective isolation anchor changed")
    (project / "worlds" / perspective).write_text(clean, encoding="utf-8")
    shutil.copytree(package / "protos", project / "protos")
    window = Path("plugins/robot_windows/grand_prix_route_v2")
    (project / window).mkdir(parents=True)
    html = window / "grand_prix_route_v2.html"
    shutil.copyfile(package / html, project / html)
    (case / "perspective-original.txt").write_text(view, encoding="utf-8")
    (case / "perspective-staged.txt").write_text(clean, encoding="utf-8")
    if (package / "worlds" / (stem + ".wbt")).read_bytes() != (project / "worlds" / (stem + ".wbt")).read_bytes():
        raise RuntimeError("Staged world is not the exact extracted world")
    return project


def run_one(package, home, root, index, *, split_project=None, missing_extra=False,
            use_wrapper=False, blocked_flight=False):
    folder = root / f"route-{index:02d}"
    folder.mkdir()
    if missing_extra and split_project is None:
        raise ValueError("Missing-path control requires an isolated world project")
    if missing_extra and blocked_flight:
        raise ValueError("Independent lookup and execution negatives must not be mixed")
    # Positive route and unified progression smokes must exercise the same
    # installed-controller/data-session topology as the released launcher.
    # Opening the original perspective in a headless probe starts the default
    # browser (observed Edge descendants in run 47153716472).
    if split_project is None:
        split_project = stage_native_session(package, folder, index)
    project = split_project
    file = project / f"worlds/grand_prix_route_v2_{index:02d}_fps20.wbt"
    engine = home / "msys64/mingw64/bin" / ("webots.exe" if use_wrapper else "webots-bin.exe")
    wrapper_home = home if use_wrapper else None
    node = shutil.which("node")
    if not engine.is_file() or not node:
        raise RuntimeError("Native Windows R2025a engine and Node >=22 required")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = engine_environment(home, os.environ)
    env.update(
        WEBOTS_HOME=str(home),
        WBB_GP_PRODUCT_TRACE="1",
        WEBEEBLOCKS_GP_STARTUP_CLOCK="1",
        WEBEEBLOCKS_GP_PYTHON_DIR=str(package / "runtime/python"),
        WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE="true",
        PYTHONHOME=str(folder / "nonexistent"),
        PYTHONPATH=str(folder / "nonexistent"),
    )
    if split_project is not None:
        # Change only the additional project lookup between the two treatments.
        # The evaluator interpreter is permanent in both, as in the actual launcher.
        env.pop("WEBOTS_EXTRA_PROJECT_PATH", None)
        if not missing_extra:
            env["WEBOTS_EXTRA_PROJECT_PATH"] = str(package)
        if (project / "controllers").exists() or (project / "runtime").exists():
            raise RuntimeError("Split session unexpectedly contains executable closure")
    cmd = [str(engine), "--stdout", "--stderr", "--batch", "--mode=fast",
           "--no-rendering", f"--port={port}", str(file)]
    metadata = {"course":index,"world_sha256":hashlib.sha256(file.read_bytes()).hexdigest(),
                "source_sha": (package/"SOURCE_SHA").read_text().strip(),
                "command":cmd,"native":True,"gui":False,
                "console_wrapper":use_wrapper,"blocked_flight":blocked_flight}
    if split_project is not None:
        metadata.update(split_project=str(project), permanent_package=str(package),
                        extra_project_path=env.get("WEBOTS_EXTRA_PROJECT_PATH"))
    (folder/"launch.json").write_text(json.dumps(metadata,indent=2)+"\n")
    with captured_engine(cmd, project, env, folder/"webots.stdout.log",
                         folder/"webots.stderr.log") as process:
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            logs = read(folder/"webots.stdout.log")+"\n"+read(folder/"webots.stderr.log")
            if "WEBEEBLOCKS_RUNTIME_V2 READY" in logs:
                if missing_extra or blocked_flight:
                    raise RuntimeError("Runtime unexpectedly emitted READY in a negative startup control")
                break
            if process.poll() is not None:
                raise RuntimeError(f"Webots terminated before Runtime READY: {process.returncode}")
            time.sleep(.1)
        else:
            if not missing_extra and not blocked_flight:
                raise RuntimeError("Real native runtime READY missing")
            if missing_extra:
                if ("controller directory has not been found" not in logs.lower() or
                        any(name not in logs for name in
                            ("grand_prix_route_flight", "grand_prix_route_evaluator"))):
                    raise RuntimeError("No explicit native missing-controller lookup evidence")
            else:
                if not re.search(
                        r"(?:grand_prix_route_flight[^\r\n]*failed to start:|"
                        r"failed to start:[^\r\n]*grand_prix_route_flight)", logs, re.I):
                    raise RuntimeError("No explicit native controller execution refusal")
            installed_controller_processes(
                process, package, folder/"controller-processes.json",
                required=blocked_flight, wrapper_home=wrapper_home,
                blocked_flight=blocked_flight)
            # Apply the exact shipped classification to the native refusal,
            # never an invented test message. Historical route fixtures keep
            # their historical classifier; the unified product uses Python.
            launcher_source = package / "progression_launcher.py"
            if launcher_source.is_file():
                from importlib.util import spec_from_file_location, module_from_spec
                if launcher_source.read_bytes() != (ROOT / "packaging/windows/progression_launcher.py").read_bytes():
                    raise RuntimeError("Shipped native launcher classification source differs")
                spec = spec_from_file_location("progression_launcher", ROOT / "packaging/windows/progression_launcher.py")
                module = module_from_spec(spec)
                previous = sys.dont_write_bytecode
                try:
                    sys.dont_write_bytecode = True
                    spec.loader.exec_module(module)
                finally:
                    sys.dont_write_bytecode = previous
                diagnostic = module.classify(logs, "grand_prix_route_flight", "not-observed")
            else:
                # Apply the exact shipped launcher classification to the native
                # log, not to an invented refusal string. The helper is injected
                # verbatim into the package at composition.
                def ps_literal(path):
                    return "'" + str(path).replace("'", "''") + "'"
                helper = ROOT / "packaging/windows/route_startup_diagnostics.ps1"
                command = (
                    "$ErrorActionPreference='Stop'; . " + ps_literal(helper) + "; "
                    "$native = (Get-Content -LiteralPath " +
                    ps_literal(folder/"webots.stdout.log") + " -Raw) + [Environment]::NewLine + "
                    "(Get-Content -LiteralPath " + ps_literal(folder/"webots.stderr.log") +
                    " -Raw); Get-WebeeBlocksStartupClassification $native 'grand_prix_route_flight' 'not-observed'")
                classified = subprocess.run(
                    ["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                    capture_output=True, check=True, timeout=20)
                diagnostic = classified.stdout.decode("utf-8-sig").strip()
            expected_diagnostic = "lookup-failed" if missing_extra else "failed-to-start"
            if diagnostic != expected_diagnostic:
                raise RuntimeError("Native startup failure classification mismatch: "+diagnostic)
            result = {"route": index, "missing_extra_refused": missing_extra,
                      "blocked_flight_refused": blocked_flight,
                      "diagnostic": diagnostic, "ready": False, "native": True}
            (folder/"result.json").write_text(json.dumps(result, indent=2)+"\n")
            return result
        if split_project is not None:
            installed_controller_processes(
                process, package, folder/"controller-processes.json", wrapper_home=wrapper_home)
        script=ROOT/"tools/ci/grand_prix_route_windows_node_probe.js"
        with (folder/"node.log").open("w",encoding="utf-8") as log:
            result=subprocess.run([node,str(script),str(port),
                                   str(folder/"events.jsonl"),str(package)],
                                  cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,
                                  timeout=510)
        if result.returncode:
            raise RuntimeError(f"Real native Grand Prix route trial failed: {index} / {result.returncode}")
        evidence=[json.loads(line) for line in read(folder/"events.jsonl").splitlines()]
        classes=[item["event"] for item in evidence]
        expected=("runtime-ready","fps-initial","fps-ground-applied",
                  "first-takeoff","fps-inflight-refused","first-land",
                  "reset-complete","fps-restored","second-ready","second-takeoff",
                  "native-sequence-completed")
        if any(classes.count(label)!=1 for label in expected):
            raise RuntimeError(f"Missing exactly-once native route events: {index}, {classes!r}")
        if classes.count("dynamic-refusal-confirmed") != 1:
            raise RuntimeError("No distinct native dynamic-oracle refusal")
        logs=read(folder/"webots.stdout.log")+"\n"+read(folder/"webots.stderr.log")
        samples = [(int(a), int(b)) for a, b in re.findall(
            r"\bGP_ROUTE_STARTUP_CLOCK_V1 sample=([0-2]) time_ms=(0|[1-9][0-9]*)\s*$",
            logs, re.MULTILINE)]
        if (len(samples) != 3 or [a for a, _ in samples] != [0, 1, 2] or
                not samples[0][1] < samples[1][1] < samples[2][1] or
                samples[2][1] - samples[0][1] < 1000 or
                any(ms % 8 for _, ms in samples)):
            raise RuntimeError("Bounded native startup clock evidence missing or invalid")
        (folder/"startup-clock.json").write_text(json.dumps(samples)+"\n")
        if "Traceback (most recent call last)" in logs or any(
                line.startswith("ERROR:") for line in logs.splitlines()):
            raise RuntimeError("Webots reported a native engine/controller error")
    result={"route":index,"checks":list(expected),"dynamic_rejection":True,
            "webots":"R2025a", "gui_pass":False}
    (folder/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    return result


def probe_split_resolution(package, home, output, index, *, use_wrapper=False):
    """Causal A/B on actual extracted package, not protected-ACL or GUI PASS.

    The writable project contains the same world, perspective, PROTO assets
    and Robot Window HTML only, but no controller directory, Python or tools.
    Missing-path and extra-path treatments use disjoint fresh projects.
    Existing positive native protocol checks remain unchanged.
    """
    folder = output / "split-native-resolution"
    folder.mkdir()
    def inventory():
        return {p.relative_to(package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in package.rglob("*") if p.is_file()}
    before = inventory()
    (folder/"install-before.json").write_text(json.dumps(before, sort_keys=True))
    results = []
    try:
        for missing in (True, False):
            case = folder / ("without-extra" if missing else "with-extra")
            case.mkdir()
            project = stage_native_session(package, case, index)
            results.append(run_one(package, home, case, index,
                                   split_project=project, missing_extra=missing,
                                   use_wrapper=use_wrapper))
            (folder/"results.json").write_text(json.dumps(results, indent=2)+"\n")
    finally:
        after = inventory()
        changed = sorted(name for name in before.keys() | after.keys()
                         if before.get(name) != after.get(name))
        (folder/"install-after.json").write_text(json.dumps(after, sort_keys=True))
        (folder/"install-changed.json").write_text(json.dumps(changed, indent=2)+"\n")
        if changed:
            raise RuntimeError("Permanent package changed during split experiment: " +
                               ", ".join(changed))
    print("GP_SPLIT_NATIVE_RESOLUTION_PASS (not ACL/GUI acceptance)", flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--package",type=Path,required=True)
    p.add_argument("--webots-home",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if sys.platform!="win32":
        raise RuntimeError("Windows native validation only")
    package,home,output=[x.resolve() for x in (a.package,a.webots_home,a.output)]
    if (home/"resources/version.txt").read_text().strip()!="R2025a":
        raise ValueError("Native engine is not Webots R2025a")
    verified=verify(package)
    output.mkdir(parents=True,exist_ok=False)
    probe_windows_entropy(home, output)
    results=[]
    try:
        probe_split_resolution(package, home, output, 5)
        for index in (5,0,11):
            results.append(run_one(package,home,output,index))
            (output/"campaign.json").write_text(json.dumps({
               "package":verified,"results":results,"gui_status":"UNPROVEN"
            },indent=2)+"\n")
        print("GP_ROUTE_WINDOWS_NATIVE_EXTRACTED_PASS routes=5,0,11; GUI=UNPROVEN")
    finally:
        hashes={p.relative_to(output).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                for p in output.rglob("*") if p.is_file() and p.name!="sha256.json"}
        (output/"sha256.json").write_text(json.dumps(hashes,sort_keys=True,indent=2)+"\n")

if __name__=="__main__":
    main()
