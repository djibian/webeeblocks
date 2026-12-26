"""Verify the extracted Windows progression and its native admission inputs.

Check all exact scenes, blank starters, launch bindings and offline resources
from the repository and the archive. Static evidence cannot establish GUI or
teacher acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci.test_grand_prix_route_windows_package import verify_route_payload, verify_world_contract
from tools.grand_prix.package_windows_u import verified_files, digest
from tools.grand_prix.package_windows_route import PR970_SHA, exact_sha, route_world, windows_free_flight_world
from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
from tools.grand_prix.classroom_context import FREE_INDEX
from tools.grand_prix.package_windows_progression import (
    ACCEPTANCE, ACCEPTANCE_ALL, COUNTS, COURSE_IDS, ALL_COUNTS, ALL_COURSE_IDS, FRONTEND, PROFILES,
    progression_world,
    require_approved_geometry, require_native_admission,
)


def verify_direct_support(root, meta):
    """Bind the extracted unified UI to the actual exact-checkout source bytes."""
    ui = Path("plugins/robot_windows")
    runtime = ROOT / ui / "blockly_v2"
    expected = {ui / "blockly_v2" / name for name in (
        "execution_observer.css", "main.css", "main.js", "project_files.css",
        "project_ui.js", "classroom_fixes.css", "classroom_fixes.js",
        "led_observability.js", "physical_preflight_runtime.js")}
    for directory in ("vendor", "webots"):
        expected.update(p.relative_to(ROOT) for p in (runtime / directory).rglob("*") if p.is_file())
    expected.update(p.relative_to(ROOT) for p in (ROOT / ui / "blockly/webeeblocks").glob("*.js"))
    expected.update(ui / "grand_prix_route_v2" / name for name in
                    ("grand_prix_route_v2.html", "setup.js", "fps_settings.js", "fps_settings.css"))
    actual = {p.relative_to(root) for p in (root / ui).rglob("*") if p.is_file()}
    if expected != actual:
        raise ValueError("Direct source UI inventory differs")
    for relative in expected:
        if (root / relative).read_bytes() != (ROOT / relative).read_bytes():
            raise ValueError("Direct source UI bytes differ: " + relative.as_posix())
    direct = actual | {p.relative_to(root) for p in (root / "protos").rglob("*") if p.is_file()}
    direct.update(Path(name) for name in (
        "THIRD_PARTY_NOTICES.md", "controllers/grand_prix_route_flight/runtime.ini",
        "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"))
    if (root / "THIRD_PARTY_NOTICES.md").read_bytes() != (ROOT / "packaging/windows/THIRD_PARTY_NOTICES.md").read_bytes():
        raise ValueError("Direct source notice differs")
    import hashlib
    seal = hashlib.sha256("".join(
        f"{digest(root / p)}  {p.as_posix()}\n" for p in sorted(direct, key=lambda p:p.as_posix())
    ).encode("utf-8")).hexdigest()
    if ("windows_support_manifest" in meta or "classroom" in meta.get("inputs", {}) or
            meta.get("direct_support_sha256") != seal or
            meta.get("inputs", {}).get("direct_support", {}).get("files") != len(direct)):
        raise ValueError("Direct support provenance differs")


def verify_pinned_python(root, meta):
    """Independent retained-runtime identity derived from the exact raw pin.

    runtime_sha256 seals sorted flat filenames and their SHA256, after only
    the official archive's executable rename and isolation file replacement.
    No untrusted package-provided manifest can substitute for this pin.
    """
    import hashlib
    source = ROOT / "packaging/windows/grand_prix_python_lock.json"
    lock = json.loads(source.read_text(encoding="utf-8"))
    runtime = root / "runtime/python"
    entries = sorted(runtime.iterdir(), key=lambda p: p.name)
    if any(not p.is_file() or p.is_symlink() for p in entries):
        raise ValueError("Pinned Python runtime inventory differs")
    actual = hashlib.sha256("".join(
        f"{digest(p)}  {p.name}\n" for p in entries
    ).encode("utf-8")).hexdigest()
    if (actual != lock["runtime_sha256"] or
            (root / "PYTHON-SOURCE.json").read_bytes() != source.read_bytes() or
            meta.get("python_archive_sha256") != lock["sha256"] or
            "python_support_manifest" in meta or "python_support" in meta.get("inputs", {}) or
            meta.get("inputs", {}).get("python_runtime", {}).get("files") != len(entries)):
        raise ValueError("Pinned Python runtime identity differs")


def verify(root, include_a8=False):
    require_approved_geometry()  # reject stale source even when ZIP/manifest agree
    require_native_admission()  # reject unadmitted A5–A7 sources, even if checksums match
    root = Path(root).resolve(strict=True)
    files = verified_files(root)
    source = (root / "SOURCE_SHA").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise ValueError("Missing exact source SHA")
    if (root / "PR970_SHA").read_text(encoding="utf-8").strip() != PR970_SHA:
        raise ValueError("Source policy ancestry marker not pinned to merged #970")
    counts = ALL_COUNTS if include_a8 else COUNTS
    ids = ALL_COURSE_IDS if include_a8 else COURSE_IDS
    delivery = "progression-a1-a8" if include_a8 else "progression-a1-a7"
    if include_a8 and (source != exact_sha() or len(set(ids)) != 35):
        raise ValueError("Unified archive must be checked from its exact source checkout")
    meta = json.loads((root / "COMPOSITION.json").read_text(encoding="utf-8"))
    if (meta.get("source_sha") != source or
            meta.get("dependency_sha") != PR970_SHA or
            meta.get("delivery") != delivery or
            meta.get("scene_policy") != "classroom-static-v1" or
            meta.get("webots") != "R2025a" or
            meta.get("webots_source_sha") != "c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b" or
            meta.get("blockly") != "13.2.1" or
            "DRAFT" not in meta.get("qualification", "")):
        raise ValueError("Progression package source, Webots or policy mismatch")
    catalogue = json.loads((root / "COURSES.json").read_text(encoding="utf-8"))
    if (catalogue.get("profile") != ("progression-grand-prix-a1-a8-v1" if include_a8 else "progression-grand-prix-a1-a7-v1") or
            catalogue.get("course_ids") != list(ids) or
            catalogue.get("variant_counts") != list(counts) or
            catalogue.get("physics_step_ms") != 8 or
            catalogue.get("fps_default") != 20 or
            catalogue.get("gui_pass") != "UNPROVEN" or
            (catalogue.get("free_flight_id") != FREE_FLIGHT_IDENTIFIER if include_a8 else "free_flight_id" in catalogue)):
        raise ValueError("Grand Prix A1–A7 admission inventory mismatch")
    worlds = root / "worlds"
    stems = [f"grand_prix_route_v2_{index:02d}_fps20"
             for index in range(len(ids) + int(include_a8))]
    if {path.name for path in worlds.iterdir()} != {
            name for stem in stems for name in (stem + ".wbt", "." + stem + ".wbproj")}:
        raise ValueError("Incorrect exact world/perspective inventory")
    index = 0
    for activity, count in enumerate(COUNTS, 1):
        for variant in range(1, count + 1):
            stem = stems[index]
            actual = (worlds / (stem + ".wbt")).read_text(encoding="utf-8")
            expected = progression_world(activity, variant)
            if actual != expected or COURSE_IDS[index] not in actual:
                raise ValueError(f"Native A{activity} variant {variant} changed")
            verify_world_contract(actual, stem, COURSE_IDS[index], 20)
            perspective = (worlds / ("." + stem + ".wbproj")).read_text(encoding="utf-8")
            if "Webots Project File version R2025a" not in perspective:
                raise ValueError("Windows native perspective absent")
            index += 1

    if include_a8:
        for native_index in range(12):
            stem = stems[index]
            expected, identifier = route_world(native_index, 20)
            actual = (worlds / (stem + ".wbt")).read_text(encoding="utf-8")
            if (actual != expected or
                    identifier != ids[index] or
                    "Webots Project File version R2025a" not in
                    (worlds / ("." + stem + ".wbproj")).read_text(encoding="utf-8")):
                raise ValueError(f"Canonical A8 variant {native_index + 1} changed")
            verify_world_contract(actual, stem, identifier, 20)
            index += 1
        if index != FREE_INDEX:
            raise ValueError("Free-flight position changed")
        stem = stems[FREE_INDEX]
        actual = (worlds / (stem + ".wbt")).read_text(encoding="utf-8")
        if actual != windows_free_flight_world(20) or "Webots Project File version R2025a" not in (
                worlds / ("." + stem + ".wbproj")).read_text(encoding="utf-8"):
            raise ValueError("Canonical free-flight world/perspective changed")
        verify_world_contract(actual, stem, FREE_FLIGHT_IDENTIFIER, 20)
        pilot = root / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"
        if (not pilot.is_file() or not pilot.stat().st_size or
                digest(pilot) != meta.get("pilot_binary_sha256") or
                not (root / "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py").is_file()):
            raise ValueError("Native compiled pilot/evaluator provenance absent")
    activities = root / "Activites"
    starter_names = {f"{activity:02d}-activite.wbb" for activity in range(1, 8)}
    if include_a8:
        starter_names.add("08-grand-prix-variable.wbb")
    if {p.name for p in activities.iterdir()} != starter_names:
        raise ValueError("Incorrect blank student project inventory")
    for activity in range(1, 8):
        starter = json.loads((activities / f"{activity:02d}-activite.wbb").read_text(encoding="utf-8"))
        if (starter.get("format") != "webeeblocks-project" or starter.get("version") != 1 or
                starter.get("activity", {}).get("id") != f"progression-grand-prix-a{activity}-v1" or
                starter.get("activity", {}).get("semantics") != "webeeblocks-ast-v1" or
                starter.get("workspace", {}).get("blocks", {}).get("blocks") != []):
            raise ValueError("Invalid A1–A7 blank .wbb starter")
    if include_a8:
        starter = json.loads((activities / "08-grand-prix-variable.wbb").read_text(encoding="utf-8"))
        if (starter.get("format") != "webeeblocks-project" or starter.get("version") != 1 or
                starter.get("activity", {}).get("id") != "progression-grand-prix-route-v2" or
                starter.get("activity", {}).get("semantics") != "webeeblocks-ast-v1" or
                starter.get("workspace", {}).get("blocks", {}).get("blocks") != []):
            raise ValueError("Invalid canonical A8 blank .wbb starter")
    window = root / "plugins/robot_windows/grand_prix_route_v2"
    if ((window.parent / "blockly/webeeblocks/grand_prix_progression.js").read_bytes()
            != PROFILES.read_bytes() or (window / "progression_profile.js").exists()):
        raise ValueError("Wrong or duplicate pinned cumulative Blockly profile")
    acceptance = ACCEPTANCE_ALL if include_a8 else ACCEPTANCE
    if (root / "ACCEPTATION-WINDOWS.md").read_bytes() != acceptance.read_bytes():
        raise ValueError("Windows teacher acceptance guide missing or incorrect")
    html = (window / "grand_prix_route_v2.html").read_text(encoding="utf-8")
    profile_tag = '<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>'
    revision = hashlib.sha256((window / "setup.js").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if not include_a8:
        for legacy in ("20261224-context-recovery", "20261126-portable-open"):
            if f'<script src="setup.js?rev={legacy}"></script>' in html:
                revision = legacy
                break
    setup_tag = f'<script src="setup.js?rev={revision}"></script>'
    if (re.findall(r'<script\b[^>]*\ssrc="setup\.js(?:\?[^"]*)?"[^>]*></script>', html) != [setup_tag] or
            html.count(profile_tag) != 1 or
            html.index(profile_tag) > html.index(setup_tag) or
            'data-progression-activity' in html):
        raise ValueError("Host profile must be injected per Windows session, not global")
    if include_a8:
        launcher = root / "Lancer-Progression.exe"
        script = root / "progression_launcher.py"
        if (not launcher.is_file() or launcher.read_bytes()[:2] != b"MZ" or
                script.read_bytes() != (ROOT / "packaging/windows/progression_launcher.py").read_bytes()):
            raise ValueError("Exact native progression entry point/source absent")
        if any((root / name).exists() for name in (
                "Lancer-Progression.cmd", "Lancer-Progression.ps1", "Launch-WebeeBlocks.ps1",
                "Lancer-Grand-Prix.cmd", "Lancer-Grand-Prix.ps1", "Launch-WebeeBlocks.cmd")):
            raise ValueError("Legacy launcher leaked into the unified product")
        if any(p.suffix.lower() in (".ps1", ".cmd", ".bat", ".vbs") for p in root.iterdir()):
            raise ValueError("Unexpected root script entry point")
        from importlib.util import spec_from_file_location, module_from_spec
        spec = spec_from_file_location("progression_launcher", ROOT / "packaging/windows/progression_launcher.py")
        module = module_from_spec(spec)
        # Import reviewable source only; never execute arbitrary extracted code.
        previous = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            spec.loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = previous
        if module.COUNTS != ALL_COUNTS:
            raise ValueError("Unified launcher selection inventory mismatch")
        if module.verify_package(root)[0] != source:
            raise ValueError("Unified launcher manifest/provenance check mismatch")
        for activity, count in enumerate(ALL_COUNTS, 1):
            for variant in range(1, count + 1):
                selected = module.selection(activity, variant)
                module.canonical_world(root, selected, ids[selected])
    else:
        script = (root / "Launch-WebeeBlocks.ps1").read_text(encoding="utf-8-sig")
        for contract in (
                "^(?:[0-9]|1[0-9]|2[0-2])$", "data-progression-activity",
                f'setup.js?rev={revision}', "grand_prix_progression.js", "Association activité/parcours incohérente.",
                "WEBEEBLOCKS_GP_ACTIVITY", "GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK",
                "RequestedFps -lt 1", "RequestedFps -gt 60"):
            if contract not in script:
                raise ValueError("Session launcher lost a required preflight: " + contract)
        if 'src="progression_profile.js"' in script:
            raise ValueError("Session launcher must not reload the shared catalogue")
        front = (root / "Lancer-Progression.ps1").read_text(encoding="utf-8-sig")
        cmd = (b'@echo off\r\npowershell.exe -STA -NoProfile -File "%~dp0Lancer-Progression.ps1" %*\r\n'
               b'set "WBB_EXIT=%ERRORLEVEL%"\r\n'
               b'if not "%WBB_EXIT%"=="0" if "%~1"=="" (\r\n'
               b'  echo Demarrage refuse ou interrompu. Consultez le message ci-dessus et votre enseignant.\r\n'
               b'  pause\r\n)\r\n'
               b'exit /b %WBB_EXIT%\r\n')
        if front != FRONTEND or (root / "Lancer-Progression.cmd").read_bytes() != cmd:
            raise ValueError("Incorrect student Windows course chooser")
        if any((root / name).exists() for name in ("Lancer-Grand-Prix.cmd", "Lancer-Grand-Prix.ps1", "Launch-WebeeBlocks.cmd")):
            raise ValueError("A8-only entry point leaked into progression selector")
    verify_route_payload(root)
    if include_a8:
        verify_direct_support(root, meta)
        verify_pinned_python(root, meta)
    return {"source_sha": source, "courses": index, "profiles": len(counts),
            "sha256_manifest": digest(root / "MANIFEST.sha256"),
            "native": "UNPROVEN", "teacher_windows": "UNPROVEN",
            "files": len(files)}


def verify_zip(archive, output, include_a8=False):
    archive = Path(archive).resolve(strict=True)
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Extract only into a fresh directory")
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
        if (not names or len(set(names)) != len(names) or
                any(name.startswith("/") or "\\" in name or
                    ".." in Path(name).parts or name.endswith("/")
                    for name in names)):
            raise ValueError("Unsafe ZIP entry name")
        zf.extractall(output)
    return verify(output, include_a8)


def verify_fps_behavior(root):
    """Run the existing UI oracle against the actual files in the extracted ZIP."""
    oracle = ROOT / "tools/ci/test_grand_prix_route_fps_ui.js"
    result = subprocess.run(
        ["node", str(oracle)], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode or "GP_ROUTE_FPS_WEB_UI_STATE_AND_NONCE_PASS" not in result.stdout.splitlines():
        raise ValueError(f"Extracted FPS UI behavioral verification failed: {result.stdout}{result.stderr}")


def falsify_resealed_progression(extracted):
    """Test both final oracles on coherently re-sealed corrupt copies."""
    fps_path = "plugins/robot_windows/grand_prix_route_v2/fps_settings.js"
    cases = (
        ("protos/Parquetry.proto", "PROTO absent", ()),
        ("tools/grand_prix/step_wall_probe.py", "Native evaluator Python closure differs", ()),
        ("plugins/robot_windows/blockly_v2/main.js", "Direct source UI bytes differ", ()),
        ("runtime/python/python312.dll", "Pinned Python runtime identity differs", ()),
        (fps_path, "unlocked after verified native READY & GET", (
            (b"window.runtimeRunning === true ||", b"window.runtimeRunning !== true ||"),
        )),
        (fps_path, "disabled throughout flight", (
            (b"    return state !== ", b"    return !window.runtimeRunning && (state !== "),
            (b"!!pending || uncertain;", b"!!pending || uncertain);"),
        )),
    )
    for relative, expected, replacements in cases:
        with TemporaryDirectory(prefix="wbb-r3-") as directory:
            altered = Path(directory) / "package"
            shutil.copytree(extracted, altered)
            target = altered / relative
            if relative == "plugins/robot_windows/blockly_v2/main.js":
                target.write_bytes(target.read_bytes() + b"\n// mixed-source UI\n")
            elif relative == "runtime/python/python312.dll":
                content = target.read_bytes()
                target.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
            elif replacements:
                content = target.read_bytes()
                for anchor, replacement in replacements:
                    if content.count(anchor) != 1:
                        raise ValueError("FPS guard mutation was not uniquely exercised")
                    content = content.replace(anchor, replacement)
                target.write_bytes(content)
            else:
                target.unlink()
            manifest = altered / "MANIFEST.sha256"
            manifest.write_text("".join(
                f"{digest(path)}  {path.relative_to(altered).as_posix()}\n"
                for path in sorted(altered.rglob("*")) if path.is_file() and path != manifest
            ), encoding="utf-8")
            verified_files(altered)
            try:
                if replacements:
                    verify_fps_behavior(altered)
                else:
                    verify(altered, include_a8=True)
            except ValueError as error:
                if expected not in str(error):
                    raise
            else:
                raise ValueError(f"Unified verifier accepted re-sealed mutation: {relative} ({expected})")
    return len(cases)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--archive", required=True, type=Path)
    p.add_argument("--extract-to", required=True, type=Path)
    p.add_argument("--include-a8", action="store_true")
    args = p.parse_args()
    result = verify_zip(args.archive, args.extract_to, args.include_a8)
    if args.include_a8:
        verify_fps_behavior(args.extract_to)
        result["fps_ui_behavior"] = "passed"
        result["resealed_negatives"] = falsify_resealed_progression(args.extract_to)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
