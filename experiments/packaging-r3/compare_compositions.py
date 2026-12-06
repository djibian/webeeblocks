"""Replay R3 against one authenticated Windows A1–A8 build on a POSIX host.

Use a separate b4aee9e checkout with core.autocrlf=true and the four
Actions artifacts documented in README.md. Reuse its exact PE binaries.
This exercises composition and extracted-verifier code, with Windows
text output/order adapted; it cannot execute the Windows launcher or Webots.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch
from zipfile import ZipFile

WINDOWS_HEAD = "b4aee9e1ecf949cdcac08886390034dd800da5f1"
ARTIFACTS = {
    "classroom": (16008399226, "7e0f6ae3575966123876a73d5bde30e341816a40378f32bcb3792ef9651068d9"),
    "evaluator": (16008548855, "1fc78ea96400aba6f1bc6ac6fd26e6b52d4c0225179f3f81c8ef5227e029dafd"),
    "distributed": (16008732497, "f16d84ad30b88e0c0bd245512423556ad5133e86b8ef6b484657446d3299b94b"),
    "native": (16008552987, "475435dfc4b43b315eec60ed20f1ea23ac15c0a82e5cc16515a2b18b8a0864e4"),
}
PILOT = Path("controllers/grand_prix_route_flight/grand_prix_route_flight.exe")
LAUNCHER = "Lancer-Progression.exe"
UI = "plugins/robot_windows/grand_prix_route_v2/"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(content):
    return sha256(content).hexdigest()


def read_archive(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and archive.testzip() is None,
                f"Corrupt or ambiguous archive: {path}")
        return {name: archive.read(name) for name in names if not name.endswith("/")}


def windows_sort(items):
    return sorted(items, key=lambda path: PureWindowsPath(path.as_posix()))


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def same_files(old, new):
    return sorted(path for path in old.keys() | new.keys()
                  if old.get(path) != new.get(path))


def reseal(root):
    manifest = root / "MANIFEST.sha256"
    files = windows_sort(p for p in root.rglob("*") if p.is_file() and p != manifest)
    content = "".join(f"{digest(p.read_bytes())}  {p.relative_to(root).as_posix()}\r\n" for p in files)
    manifest.write_bytes(content.encode())


def refusal(check, error):
    try:
        check()
    except (ValueError, FileNotFoundError) as exc:
        require(error in str(exc), f"Wrong refusal, expected {error!r}, got {str(exc)!r}")
        return
    raise AssertionError(f"Unexpected acceptance: {error}")


def replace_once(raw, old, new):
    before, after = old.encode(), new.encode()
    require(raw.count(before) == 1, f"Ambiguous mutation anchor: {old!r}")
    return raw.replace(before, after)


def contrast(shared, final, archived_launcher, verify_route, verify_final,
             verify_manifest, verify_original_final, js_test):
    offline = [f"protos/{name}.proto" for name in (
        "Crazyflie", "Floor", "Parquetry", "TexturedBackground", "TexturedBackgroundLight")]
    offline += [f"protos/textures/cubic/mountains_{face}.{ext}"
                for face in ("back", "bottom", "front", "left", "right", "top")
                for ext in ("jpg", "hdr")]
    offline += [f"protos/textures/parquetry/chequered_parquetry_{kind}.jpg"
                for kind in ("base_color", "roughness", "normal", "occlusion")]

    # Import the exact reviewable launcher, as the real extracted verifier does.
    launcher = ModuleType("r3_launcher")
    exec(compile(archived_launcher, "progression_launcher.py", "exec"), launcher.__dict__)
    require(launcher.selection(1, 1, 1) == 0 and launcher.selection(8, 12, 60) == 34,
            "The native launcher lost a supported FPS boundary")
    for fps in (0, 61):
        refusal(lambda: launcher.selection(1, 1, fps), "hors plage 1..60")
    verify_route(shared)
    verify_final(final)
    originals = {
        "route": (shared / "MANIFEST.sha256").read_bytes(),
        "final": (final / "MANIFEST.sha256").read_bytes(),
    }

    resealed = []

    def check_shared(path, mutation, error, *, legacy_rejects=True, js_error=None):
        for label, root in (("route", shared), ("final", final)):
            target = root / path
            original = target.read_bytes()
            try:
                if mutation is None:
                    target.unlink()
                else:
                    target.write_bytes(mutation(original))
                refusal(lambda: verify_manifest(root), "Invalid input file")
                if label == "final":
                    refusal(lambda: launcher.verify_package(root), "du paquet")
                reseal(root)
                verify_manifest(root)
                if label == "route":
                    if legacy_rejects:
                        refusal(lambda: verify_route(root), error)
                    else:
                        verify_route(root)
                else:
                    launcher.verify_package(root)
                    verify_original_final(root, True)
                    refusal(lambda: verify_final(root), error)
                    if js_error:
                        run_ui_test(js_test, root, js_error)
            finally:
                target.write_bytes(original)
                (root / "MANIFEST.sha256").write_bytes(originals[label])
        resealed.append({"path": path, "legacy_rejected": legacy_rejects})

    for path in offline:
        error = ("PROTO absent" if path.endswith(".proto") else
                 "skybox texture missing" if "/cubic/" in path else "Floor appearance texture missing")
        check_shared(path, None, error)

    for path, old, new, error in (
        (UI + "grand_prix_route_v2.html", 'max="60"', 'max="61"', "grounded-only FPS"),
        (UI + "fps_settings.css", "flex-wrap: wrap;\r\n    overflow: visible;",
         "flex-wrap: wrap;\r\n    overflow: hidden;", "Half-window FPS control"),
        (UI + "fps_settings.js", "state !== 'PRÊT'", "state === 'PRÊT'", "grounded-only FPS"),
    ):
        check_shared(path, lambda raw: replace_once(raw, old, new), error)
    check_shared(
        UI + "fps_settings.js",
        lambda raw: replace_once(raw, "window.runtimeRunning === true ||", "window.runtimeRunning !== true ||"),
        "grounded-only FPS", legacy_rejects=False, js_error="unlocked after verified native READY & GET",
    )
    marker = b"SCENE_POLICY_CLASSROOM_STATIC"
    check_shared("tools/grand_prix/evaluator_publisher_v2.py",
                 lambda raw: raw.replace(marker, b"SCENE_POLICY_OTHER"), "Static policy not shipped")

    previous = tree(final)
    for path, old, new, error in (
        (UI + "grand_prix_route_v2.html",
         '<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>',
         "", "Host profile"),
        ("worlds/grand_prix_route_v2_23_fps20.wbt", "basicTimeStep 8", "basicTimeStep 9",
         "Canonical A8 variant"),
        ("worlds/.grand_prix_route_v2_00_fps20.wbproj", "robotWindow:", "wrongWindow:",
         "Perspective native canonique"),
        ("Activites/08-grand-prix-variable.wbb", '"version": 1', '"version": 2',
         "Invalid canonical A8 blank"),
        ("COMPOSITION.json", '"scene_policy": "classroom-static-v1"',
         '"scene_policy": "bogus"', "policy mismatch"),
    ):
        target = final / path
        original = target.read_bytes()
        try:
            target.write_bytes(replace_once(original, old, new))
            reseal(final)
            refusal(lambda: verify_final(final), error)
        finally:
            target.write_bytes(original)
            (final / "MANIFEST.sha256").write_bytes(originals["final"])
    legacy = final / "Launch-WebeeBlocks.cmd"
    try:
        legacy.write_bytes(b"fixture launcher")
        reseal(final)
        refusal(lambda: verify_final(final), "Legacy launcher leaked")
    finally:
        legacy.unlink()
        (final / "MANIFEST.sha256").write_bytes(originals["final"])
    require(tree(final) == previous, "Mutation damaged final tree")
    verify_route(shared)
    verify_final(final)
    return resealed


def run_ui_test(script, root, expected_error=None):
    result = subprocess.run(["node", str(script)], cwd=root, capture_output=True, text=True)
    if expected_error is None:
        require(result.returncode == 0 and "GP_ROUTE_FPS_WEB_UI_STATE_AND_NONCE_PASS" in result.stdout,
                f"Shipped Robot Window JS failed: {result.stderr}")
    else:
        require(result.returncode != 0 and expected_error in result.stderr,
                f"JS oracle did not reject for {expected_error!r}: {result.stderr}")


def verify_native_reference(native, reference_tree, head):
    preflight = json.loads(native["windows-progression-preflight/result.json"].decode("utf-8-sig"))
    require(preflight["source_sha"] == head and preflight["preflights"] == 35 and
            preflight["refusals"] == 6 and preflight["restricted_native"] == 2 and
            preflight["fps_extremes"] == 2 and preflight["gui"] == "UNPROVEN",
            "Wrong archived preflight identity or coverage")
    campaign = json.loads(native["windows-progression-native/campaign.json"])
    require(campaign["package"]["source_sha"] == head and
            campaign["package"]["sha256_manifest"] == digest(reference_tree["MANIFEST.sha256"]) and
            campaign["native_smoke"] == "4/35" and campaign["teacher_windows"] == "UNPROVEN",
            "Native archive is not bound to the compared product")
    routes = [0, 15, 22, 34]
    require([result["route"] for result in campaign["results"]] == routes, "Wrong native routes")
    for result in campaign["results"]:
        index = result["route"]
        launch = json.loads(native[f"windows-progression-native/route-{index:02d}/launch.json"])
        world = reference_tree[f"worlds/grand_prix_route_v2_{index:02d}_fps20.wbt"]
        require(launch["source_sha"] == head and launch["native"] and
                launch["world_sha256"] == digest(world) and result["webots"] == "R2025a" and
                result["dynamic_rejection"] and "native-sequence-completed" in result["checks"],
                f"Native reference mismatch on route {index}")
    return {"preflights": 35, "preflight_refusals": 6, "restricted": 2, "fps_extremes": 2,
            "native_routes": routes, "native_archive_entries": len(native)}


def experiment(root, inputs, webots, output):
    sys.path.insert(0, str(root))
    sys.dont_write_bytecode = True
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    require(head == WINDOWS_HEAD, f"Need exact artifact HEAD, got {head}")
    subprocess.run(["git", "-C", str(root), "-c", "core.autocrlf=true", "diff",
                    "--quiet", "HEAD", "--"], check=True)
    subprocess.run(["git", "-C", str(webots), "diff", "--quiet", "HEAD", "--"], check=True)
    from tools.grand_prix import package_windows_progression as progression
    from tools.grand_prix import package_windows_route as route
    from tools.ci.test_grand_prix_route_windows_package import verify as verify_route
    from tools.ci.test_grand_prix_progression_windows_package import (
        verify as original_verify, verify_zip as original_verify_zip,
    )
    import direct_windows_progression as direct
    from verify_direct import verify as verify_final

    official = None
    native = None
    for kind, (identifier, expected) in ARTIFACTS.items():
        path = inputs / f"{identifier}.zip"
        require(digest(path.read_bytes()) == expected, f"Wrong Actions artifact: {identifier}")
        outer = read_archive(path)
        if kind == "native":
            require(len(outer) == 341, "Native artifact inventory changed")
            native = outer
            continue
        member, = [name for name in outer if name.endswith(".zip")]
        if kind == "distributed":
            official = outer[member]
            require(digest(official) == outer[member + ".sha256"].split()[0].decode(),
                    "Wrong inner release digest")
        (output / kind).mkdir()
        for name, content in read_archive(BytesIO(outer[member])).items():
            file = output / kind / Path(name)
            require(file.resolve().is_relative_to((output / kind).resolve()), "Archive path escapes extract")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)

    distributed = output / "distributed"
    require((distributed / PILOT).read_bytes()[:2] == b"MZ", "Missing archived PE pilot")
    require((distributed / LAUNCHER).read_bytes()[:2] == b"MZ", "Missing archived PE launcher")
    require(not (root / PILOT).exists(), "Use a clean detached artifact checkout")
    (root / PILOT).write_bytes((distributed / PILOT).read_bytes())
    # The compiler/version directory is not an input to byte composition in this replay.
    # No fake process is executed. Both arms receive the PE from the same Actions ZIP.
    home = output / "replay Webots version"
    (home / "resources").mkdir(parents=True)
    (home / "resources/version.txt").write_bytes(b"R2025a\r\n")

    def copy_archived_launcher(final, webots_home):
        require(home == webots_home, "Different launcher input")
        shutil.copyfile(distributed / LAUNCHER, final / LAUNCHER)
        shutil.copyfile(root / "packaging/windows/progression_launcher.py", final / "progression_launcher.py")

    original_write_text = Path.write_text

    def write_windows_text(file, content, encoding=None, errors=None, newline=None):
        return original_write_text(file, content, encoding=encoding, errors=errors,
                                   newline="\r\n" if newline is None else newline)

    route.sorted = windows_sort
    progression.install_native_launcher = copy_archived_launcher
    direct.install_native_launcher = copy_archived_launcher
    inputs_tuple = (output / "classroom", output / "evaluator", home, webots)
    support = output / "old A8 support"
    old = output / "staged A1-A8"
    new = output / "direct A1-A8"
    try:
        original_verify(distributed, True)
        with patch.object(Path, "write_text", write_windows_text):
            with patch.object(route, "route_world", wraps=route.route_world) as compile_route:
                route.compose(*inputs_tuple, support, tree_only=True)
                require(compile_route.call_count == 12, "Wrong reference support world count")
            with patch.object(progression, "route_world", wraps=progression.route_world) as check_route:
                reference_archive = progression.compose(support, old, True, home)
                require(check_route.call_count == 12, "Wrong reference repeated world count")
            with patch.object(direct, "route_world", wraps=direct.route_world) as direct_route:
                direct_archive = direct.compose(*inputs_tuple, new)
                require(direct_route.call_count == 12, "Direct arm generated A8 more than once")

        original_verify(old, True)
        verify_final(new)
        extracted = output / "EXTRACTED direct progression with spaces"
        original_verify_zip(direct_archive, extracted, include_a8=True)
        verify_final(extracted)
        expected = tree(distributed)
        reference_differences = same_files(expected, tree(old))
        direct_differences = same_files(expected, tree(new))
        require(not reference_differences, f"Reference differs from actual Windows: {reference_differences}")
        require(not direct_differences, f"Direct tree differs from actual Windows: {direct_differences}")
        require(read_archive(reference_archive) == expected, "Reference ZIP entries differ")
        require(read_archive(direct_archive) == expected, "Direct ZIP entries differ")
        require(reference_archive.read_bytes() == direct_archive.read_bytes(), "Local ZIP bytes differ")
        records = {
            "windows_head": head,
            "paths": len(expected),
            "files_without_manifest": len(expected) - 1,
            "windows_zip_sha256": digest(official),
            "local_zip_sha256": digest(direct_archive.read_bytes()),
            "windows_zip_container_byte_parity": direct_archive.read_bytes() == official,
            "manifest_sha256": digest(expected["MANIFEST.sha256"]),
            "historical_a8_support_paths": len(tree(support)),
            "a8_world_generations_reference": 24,
            "a8_world_generations_direct": 12,
            "windows_reference_coverage": verify_native_reference(native, expected, head),
        }

        ui_test = root / "tools/ci/test_grand_prix_route_fps_ui.js"
        run_ui_test(ui_test, extracted)
        resealed = contrast(support, extracted, expected["progression_launcher.py"],
                           verify_route, verify_final, route.verified_files,
                           original_verify, ui_test)
        records["shared_resealed_negatives"] = len(resealed)
        records["legacy_a8_rejections"] = sum(row["legacy_rejected"] for row in resealed)
        records["legacy_a8_false_accept_paths"] = sorted({
            row["path"] for row in resealed if not row["legacy_rejected"]})
        records["final_only_resealed_negatives"] = 6

        for target, new_sha, error in (
            (output / "evaluator/SOURCE_SHA", "0" * 40 + "\n", "different source SHA"),
            (home / "resources/version.txt", "R2024b\n", "Only installed Webots R2025a"),
        ):
            original = target.read_bytes()
            evaluator = output / "evaluator"
            manifest = evaluator / "MANIFEST.sha256"
            original_manifest = manifest.read_bytes()
            try:
                target.write_bytes(new_sha.encode())
                if target.is_relative_to(evaluator):
                    reseal(evaluator)
                refusal(lambda: direct.compose(*inputs_tuple, output / "rejected"), error)
                require(not (output / "rejected").exists(), "Rejected metadata wrote a package tree")
            finally:
                target.write_bytes(original)
                manifest.write_bytes(original_manifest)
        target = output / "classroom/README-WINDOWS.md"
        original = target.read_bytes()
        try:
            target.write_bytes(original + b"\ncorrupted input")
            refusal(lambda: direct.compose(*inputs_tuple, output / "corrupt classroom"), "Invalid input file")
            require(not (output / "corrupt classroom").exists(), "Corrupt input wrote a package tree")
        finally:
            target.write_bytes(original)
        refusal(lambda: direct.compose(*inputs_tuple[:3], root, output / "wrong PROTO checkout"),
                "not the pinned R2025a commit")
        require(not (output / "wrong PROTO checkout.zip").exists(), "Wrong pin wrote a ZIP")
        records["input_negatives"] = 4
        print(json.dumps(records, indent=2, sort_keys=True))
    finally:
        (root / PILOT).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--webots-source", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="webeeblocks R3 ") as directory:
        experiment(args.reference.resolve(), args.inputs.resolve(), args.webots_source.resolve(),
                   Path(directory))


if __name__ == "__main__":
    main()
