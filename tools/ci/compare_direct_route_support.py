"""Temporary P2 experiment: construct retained route assets without a classroom package.

The old extracted route archive is an independent comparison subject, never a
direct-stage input. This is not a new packaging pipeline or native PASS.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.grand_prix.package_windows_route import (
    exact_sha, stage_native_webots_protos, WEBOTS_SOURCE_SHA,
)
from tools.grand_prix.package_windows_u import verified_files, digest

WINDOWS = Path("plugins/robot_windows")
PILOT_INI = Path("controllers/grand_prix_route_flight/runtime.ini")
NOTICE = Path("THIRD_PARTY_NOTICES.md")
RUNTIME_INI = (
    "[environment variables with paths]\n"
    "WEBOTS_LIBRARY_PATH = $(WEBOTS_HOME)/lib/controller:$(WEBOTS_HOME)/msys64/mingw64/bin\n"
    "QT_PLUGIN_PATH = $(WEBOTS_HOME)/msys64/mingw64/share/qt6/plugins\n"
)


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def direct_support(output, webots_source, scratch):
    # Reuse actual prepared Blockly 13.2.1 vendor (npm lock + existing sprite
    # compatibility preparer) and pinned R2025a project files, never old ZIP bytes.
    ui = ROOT / WINDOWS
    runtime = ui / "blockly_v2"
    for name in ("execution_observer.css", "main.css", "main.js",
                 "project_files.css", "project_ui.js", "classroom_fixes.css",
                 "classroom_fixes.js", "led_observability.js",
                 "physical_preflight_runtime.js"):
        copy(runtime / name, output / WINDOWS / "blockly_v2" / name)
    for name in ("vendor", "webots"):
        shutil.copytree(runtime / name, output / WINDOWS / "blockly_v2" / name)
    for source in (ui / "blockly/webeeblocks").glob("*.js"):
        copy(source, output / WINDOWS / "blockly/webeeblocks" / source.name)
    for name in ("grand_prix_route_v2.html", "setup.js", "fps_settings.js", "fps_settings.css"):
        copy(ui / "grand_prix_route_v2" / name, output / WINDOWS / "grand_prix_route_v2" / name)
    copy(ROOT / "packaging/windows" / NOTICE, output / NOTICE)
    (output / PILOT_INI).parent.mkdir(parents=True)
    (output / PILOT_INI).write_bytes(RUNTIME_INI.encode("utf-8"))

    projects = webots_source / "projects"
    crazyflie = projects / "robots/bitcraze/crazyflie/protos"
    proto = (crazyflie / "Crazyflie.proto").read_bytes()
    remote = b"webots://projects/default/protos/textures/fast_helix.png"
    if proto.count(remote) != 1:
        raise ValueError("Crazyflie pinned texture anchor changed")
    proto = proto.replace(remote, b"textures/fast_helix.png")
    if b'"webots://' in proto or b'"https://' in proto or b'"http://' in proto:
        raise ValueError("Direct Crazyflie PROTO still has remote asset")
    (output / "protos").mkdir()
    (output / "protos/Crazyflie.proto").write_bytes(proto)
    for name in ("ccw_prop.dae", "cf2_assembly.dae"):
        copy(crazyflie / "meshes" / name, output / "protos/meshes" / name)
    copy(projects / "default/protos/textures/fast_helix.png",
         output / "protos/textures/fast_helix.png")
    # Temporary adapter solely to reuse the existing PROTO staging function.
    # It contains four original pinned textures, not a classroom build.
    for kind in ("base_color", "roughness", "normal", "occlusion"):
        name = f"chequered_parquetry_{kind}.jpg"
        copy(projects / "appearances/protos/textures/parquetry" / name,
             scratch / "worlds/textures/parquetry" / name)
    stage_native_webots_protos(output, scratch, webots_source)


def retained(name):
    return (name.startswith(WINDOWS.as_posix() + "/") or
            name.startswith("protos/") or name in (NOTICE.as_posix(), PILOT_INI.as_posix()))


def compare(direct, legacy):
    old = {name for name in verified_files(legacy) if retained(name)}
    new = {p.relative_to(direct).as_posix() for p in direct.rglob("*") if p.is_file()}
    if new != old:
        raise ValueError(f"Retained inventory differs: direct-only={sorted(new-old)}, legacy-only={sorted(old-new)}")
    exact, text_only = {}, {}
    for name in sorted(new):
        a, b = direct / name, legacy / name
        if digest(a) == digest(b):
            exact[name] = digest(a)
        elif name == PILOT_INI.as_posix() and a.read_text() == b.read_text() == RUNTIME_INI:
            text_only[name] = {"direct": digest(a), "legacy": digest(b), "reason": "CRLF/LF only"}
        else:
            raise ValueError("Retained bytes differ: " + name)
    return {"exact": exact, "normalized_text_only": text_only}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy", type=Path, required=True)
    parser.add_argument("--webots-source", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    sha = exact_sha()
    legacy = args.legacy.resolve(strict=True)
    if (legacy / "SOURCE_SHA").read_text().strip() != sha:
        raise ValueError("Comparison must use the exact same checkout")
    with TemporaryDirectory(prefix="direct-route-support-") as work:
        root = Path(work)
        direct = root / "direct"
        direct_support(direct, args.webots_source.resolve(strict=True), root / "textures")
        result = compare(direct, legacy)
        # Discriminate manifest integrity from source binding. Re-seal a
        # deliberately changed inherited main.js: old manifest verification
        # alone accepts it; comparison against direct sources must refuse.
        altered = root / "resealed"
        shutil.copytree(legacy, altered)
        target = altered / WINDOWS / "blockly_v2/main.js"
        target.write_bytes(target.read_bytes() + b"\n// P2 negative: mixed-source runtime\n")
        manifest = altered / "MANIFEST.sha256"
        manifest.write_text("".join(
            f"{digest(p)}  {p.relative_to(altered).as_posix()}\n"
            for p in sorted(altered.rglob("*")) if p.is_file() and p != manifest
        ), encoding="utf-8")
        verified_files(altered)
        try:
            compare(direct, altered)
        except ValueError as error:
            if str(error) != "Retained bytes differ: plugins/robot_windows/blockly_v2/main.js":
                raise
        else:
            raise ValueError("Direct source comparison accepted re-sealed mixed runtime")
    result.update(source_sha=sha, webots_source_sha=WEBOTS_SOURCE_SHA,
                  legacy_manifest=digest(legacy / "MANIFEST.sha256"),
                  resealed_mixed_runtime_refused=True,
                  scope="retained assets only; no direct native or unified delivery claim")
    args.report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"P2_DIRECT_RETAINED_SUPPORT_PASS exact={len(result['exact'])} normalized={len(result['normalized_text_only'])}")


if __name__ == "__main__":
    main()
