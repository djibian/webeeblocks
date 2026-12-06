#!/usr/bin/env python3
"""R3 audit, not a qualification or a product change.

Run from a checkout containing fef62fa1598318aaced4ce0993b840a06464cf2b. Verify exact source blobs,
execute only the relevant extracted verifier predicates against synthetic
file inventories and mutated actual UI texts. Never run Webots, mutate the
source tree, grant a gate, or infer native/GUI failure from these predicates.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

BASE = "fef62fa1598318aaced4ce0993b840a06464cf2b"
ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "tools/ci/test_grand_prix_route_windows_package.py": "032a98fe99d52065647199419fc076d7ef844b2e",
    "tools/ci/test_grand_prix_progression_windows_package.py": "d2cd5c207bb9603c9d9b235f02cc745d741f58e4",
    "packaging/windows/progression_launcher.py": "49b0c2e7d8dd46179046266f8ea8d1b7ec14ff2e",
    "tools/grand_prix/package_windows_u.py": "b25546c1d6ded4e4e6e19a52f99b7c6cae3a2bb5",
    "plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html": "6b69e8f610ce981c82f1de13c385d9b173b5bb68",
    "plugins/robot_windows/grand_prix_route_v2/fps_settings.css": "613a58c6d8dfe99519c482c0d0d1a88a8f0a1c8d",
    "plugins/robot_windows/grand_prix_route_v2/fps_settings.js": "ae17274a1e070d0fbbe87a76489e6b5152646802",
    "plugins/robot_windows/grand_prix_route_v2/setup.js": "22528be6beda6221c9c755b0282b20bba1f1fe06",
}


def exact_source(path):
    raw = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=ROOT)
    actual = subprocess.check_output(["git", "hash-object", "--stdin"], input=raw,
                                     cwd=ROOT, text=False).decode().strip()
    if actual != SOURCES[path]:
        raise ValueError(f"Unexpected source blob: {path} {actual}")
    return raw.decode("utf-8").replace("\r\n", "\n")


def section(source, start, end):
    lo = source.index(start)
    return source[lo:source.index(end, lo + len(start))]


route, progression, launcher, u, html, css, js, setup = (
    exact_source(path) for path in SOURCES
)
# Same extracted predicates, not an independently invented oracle.
offline = section(route, '    for name in ("Crazyflie", "Floor"', '    if {p.name for p in worlds}')
ui = section(route, '    if (html.count(\'id="gpFpsSlider"\')',
             '    if not (root / "plugins/robot_windows/blockly_v2/vendor/VERSION")')
html_contract = section(progression, "    profile_tag = '<script",
                        "    if include_a8:\n        launcher")
manifest = section(u, "def digest(", "\ndef replace_once(")
launcher_helpers = section(launcher, "def refuse(", "\ndef verify_package(")
launcher_verify = section(launcher, "def verify_package(", "\ndef ")
COUNTS = (1, 1, 1, 3, 5, 5, 7, 12)
namespace = dict(hashlib=hashlib, json=json, re=re, COUNTS=COUNTS)
exec(manifest + "\n" + launcher_helpers + "\n" + launcher_verify, namespace)
exec("def offline(root):\n" + offline, namespace)
exec("def ui(html, css, js, setup):\n" + ui, namespace)
exec("def progression_html(html):\n" + html_contract, namespace)


def rejected(fn, *args):
    try:
        fn(*args)
    except (ValueError, OSError):
        return True
    return False


def seal(root):
    digest = namespace["digest"]
    (root / "MANIFEST.sha256").write_text("".join(
        f"{digest(p)}  {p.relative_to(root).as_posix()}\n"
        for p in sorted(root.rglob("*")) if p.is_file() and p.name != "MANIFEST.sha256"),
        encoding="utf-8")


def missing_asset_contrast():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "SOURCE_SHA").write_text(BASE + "\n", encoding="utf-8")
        (root / "COMPOSITION.json").write_text(json.dumps(dict(
            source_sha=BASE, webots="R2025a", delivery="progression-a1-a8",
            scene_policy="classroom-static-v1")), encoding="utf-8")
        (root / "COURSES.json").write_text(json.dumps(dict(
            profile="progression-grand-prix-a1-a8-v1", variant_counts=COUNTS,
            physics_step_ms=8, fps_default=20, course_ids=[str(i) for i in range(35)])),
            encoding="utf-8")
        assets = [f"protos/{n}.proto" for n in
                  ("Crazyflie", "Floor", "Parquetry", "TexturedBackground", "TexturedBackgroundLight")]
        assets += [f"protos/textures/cubic/mountains_{d}.{e}" for d in
                   ("back", "bottom", "front", "left", "right", "top") for e in ("jpg", "hdr")]
        assets += [f"protos/textures/parquetry/chequered_parquetry_{k}.jpg" for k in
                   ("base_color", "roughness", "normal", "occlusion")]
        for asset in assets:
            path = root / asset
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic-not-real-Webots")
        seal(root)
        verified, launch, check = (namespace[name] for name in
                                    ("verified_files", "verify_package", "offline"))
        assert verified(root) and launch(root)[0] == BASE
        check(root)
        for asset in assets:
            path = root / asset
            original = path.read_bytes()
            path.unlink()
            assert rejected(verified, root) and rejected(launch, root), asset
            seal(root)
            assert verified(root) and launch(root)[0] == BASE, asset
            assert rejected(check, root), asset
            path.write_bytes(original)
            seal(root)
        return assets


def ui_contrast():
    a8, final = namespace["ui"], namespace["progression_html"]
    a8(html, css, js, setup)
    final(html)
    cases = (
        ("slider max 61", html.replace('min="1" max="60" step="1" value="20" disabled',
                                      'min="1" max="61" step="1" value="20" disabled'), css, js, setup),
        ("clipped FPS popover", html, css.replace("flex-wrap: wrap;\n    overflow: visible;",
                                                "flex-wrap: wrap;\n    overflow: hidden;"), js, setup),
        ("ready condition changed", html, css, js.replace("state !== 'PRÊT'", "state === 'PRÊT'"), setup),
        ("running condition changed", html, css, js.replace("window.runtimeRunning === true",
                                                           "window.runtimeRunning === false"), setup),
    )
    refs = lambda h: re.findall(r'(?:src|href)="([^"]+)"', h)
    for name, h, c, j, s in cases:
        assert (h, c, j, s) != (html, css, js, setup), name
        assert rejected(a8, h, c, j, s), name
        final(h)
        assert refs(h) == refs(html), name
    missing = html.replace('<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>', "")
    a8(missing, css, js, setup)
    assert rejected(final, missing)
    return [case[0] for case in cases]


if __name__ == "__main__":
    print(json.dumps({
        "base": BASE,
        "offline_omissions": missing_asset_contrast(),
        "a8_only_ui_predicate_mutations": ui_contrast(),
        "scope": "extracted predicates, not full package verifier or native qualification",
    }, ensure_ascii=False, indent=2))
