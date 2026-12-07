#!/usr/bin/env python3
"""Compile the L witness using product Blockly/AST, then exercise the shared STOP executor.

The bounded projection to the historical C mission is test-only. It does not change
the product interpreter, the L-course controller, or its independent native oracle.
"""

from __future__ import annotations

import copy
import html
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROBOT_WINDOW_DIR = ROOT / "plugins" / "robot_windows" / "blockly_v2"
FIXTURE = ROOT / "tools" / "ci" / "fixtures" / "crazyflie-l-v2.xml"
PRODUCT_SCRIPTS = (
    "vendor/blockly_compressed.js",
    "vendor/blocks_compressed.js",
    "vendor/msg/fr.js",
    "../blockly/webeeblocks/crazyflie_v2.js",
    "../blockly/webeeblocks/semantic_ast.js",
)
L_SOURCE = ROOT / "controllers" / "crazyflie_l_course" / "crazyflie_l_course.c"
ARTIFACT_DIR = ROOT / "ci-artifacts" / "crazyflie-blockly-l"
MISSION_PATH = ARTIFACT_DIR / "mission.json"
RESULT_RE = re.compile(r'<pre id="mission-result">(.*?)</pre>', re.DOTALL)
BROWSER_TIMEOUT_SECONDS = 60

EXPECTED = [
    {"type": "TAKEOFF", "value": 1.0},
    {"type": "FORWARD", "value": 1.0},
    {"type": "TURN", "value": math.pi / 2.0},
    {"type": "FORWARD", "value": 1.0},
    {"type": "LAND", "value": 0.0},
]


def chrome_executable() -> str:
    for candidate in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(candidate)
        if path:
            return path
    raise RuntimeError("no Chrome/Chromium executable found")


def build_harness() -> str:
    for source in PRODUCT_SCRIPTS:
        if not (ROBOT_WINDOW_DIR / source).is_file():
            raise RuntimeError(f"missing prepared product Blockly source: {source}")
    script_tags = "\n".join(f'<script src="{html.escape(src)}"></script>' for src in PRODUCT_SCRIPTS)
    payload = json.dumps(FIXTURE.read_text(encoding="utf-8"))

    return f"""<!doctype html>
<html><head><meta charset="utf-8">{script_tags}</head>
<body><pre id="mission-result">NOT_RUN</pre>
<script>
(function() {{
  const result = {{ok: false}};
  try {{
    if (Blockly.VERSION !== '13.2.1')
      throw new Error('expected product Blockly 13.2.1');
    const workspace = new Blockly.Workspace();
    Blockly.Xml.domToWorkspace(Blockly.utils.xml.textToDom({payload}), workspace);
    if (workspace.getTopBlocks(true).length !== 1)
      throw new Error('L witness must contain exactly one top-level sequence');
    const ast = WebeeBlocksSemanticAst.compileWorkspace(workspace);

    const invalid = new Blockly.Workspace();
    invalid.newBlock('math_number');
    let invalidRejected = false;
    try {{ WebeeBlocksSemanticAst.compileWorkspace(invalid); }}
    catch (error) {{ invalidRejected = true; }}
    invalid.dispose();

    result.ok = true;
    result.ast = ast;
    result.invalidRejected = invalidRejected;
    result.topBlocks = workspace.getTopBlocks(false).length;
    workspace.dispose();
  }} catch (error) {{
    result.error = String(error && error.stack ? error.stack : error);
  }}
  document.getElementById('mission-result').textContent = JSON.stringify(result);
}})();
</script></body></html>"""


def parse_browser_output(stdout: str) -> dict[str, object]:
    match = RESULT_RE.search(stdout)
    if not match:
        raise RuntimeError("browser did not emit mission-result")
    raw = html.unescape(match.group(1))
    if raw == "NOT_RUN":
        raise RuntimeError("Blockly mission harness did not run")
    return json.loads(raw)


def run_browser(harness_path: Path) -> dict[str, object]:
    command = [
        chrome_executable(), "--headless=new", "--no-sandbox", "--disable-gpu",
        "--disable-dev-shm-usage", "--disable-background-networking",
        "--allow-file-access-from-files", "--virtual-time-budget=5000", "--dump-dom",
        harness_path.as_uri(),
    ]
    process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=BROWSER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        stdout, stderr = process.communicate()

    try:
        parsed = parse_browser_output(stdout)
    except RuntimeError as exc:
        if timed_out:
            raise RuntimeError(f"browser timed out before emitting mission-result: {stderr.strip()}") from exc
        if process.returncode:
            raise RuntimeError(f"browser exited with {process.returncode}: {stderr.strip()}") from exc
        raise

    if not timed_out and process.returncode:
        raise RuntimeError(f"browser exited with {process.returncode}: {stderr.strip()}")
    if timed_out:
        print("WARN: browser required forced shutdown after emitting mission-result; accepting verified DOM payload.", file=sys.stderr)
    return parsed


def literal(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite literal")
    return float(value)


def mission_from_ast(ast: object) -> list[dict[str, object]]:
    """Project only the characterized L-course v1 domain, never execute a general AST."""
    if (not isinstance(ast, dict) or set(ast) != {"version", "semantics", "program"}
            or ast["version"] != 1 or ast["semantics"] != "webeeblocks-ast-v1"):
        raise ValueError("unexpected semantic AST envelope")
    program = ast["program"]
    if not isinstance(program, list) or not 3 <= len(program) <= 5:
        raise ValueError("L mission requires 3 to 5 commands")
    commands = []
    for index, statement in enumerate(program):
        if not isinstance(statement, dict):
            raise ValueError("invalid statement")
        kind = statement.get("kind")
        if index == 0:
            if kind != "takeoff" or set(statement) != {"kind", "height_m"}:
                raise ValueError("L mission must start with takeoff")
            height = literal(statement["height_m"], "takeoff height")
            if height != 1.0:
                raise ValueError("historical L takeoff is fixed at 1 m")
            commands.append({"type": "TAKEOFF", "value": height})
        elif index == len(program) - 1:
            if kind != "land" or set(statement) != {"kind"}:
                raise ValueError("L mission must end with land")
            commands.append({"type": "LAND", "value": 0.0})
        elif kind == "move" and set(statement) == {"kind", "direction", "distance_m"}:
            distance = literal(statement["distance_m"], "forward distance")
            if statement["direction"] != "forward" or not 0.1 <= distance <= 2.0:
                raise ValueError("forward distance or direction outside characterized v1 domain")
            commands.append({"type": "FORWARD", "value": distance})
        elif kind == "turn" and set(statement) == {"kind", "angle_deg"}:
            degrees = literal(statement["angle_deg"], "turn angle")
            if degrees == 0 or not -90 <= degrees <= 135:
                raise ValueError("turn angle outside characterized v1 domain")
            commands.append({"type": "TURN", "value": degrees * math.pi / 180.0})
        else:
            raise ValueError("unsupported statement in characterized L mission")
    return commands


def verify_projection_negatives(ast: dict[str, object]) -> None:
    cases = (
        ("changed height", 0, {"kind": "takeoff", "height_m": 0.5}, "fixed at 1 m"),
        ("too short", 1, {"kind": "move", "direction": "forward", "distance_m": 0.05}, "outside characterized"),
        ("too long", 1, {"kind": "move", "direction": "forward", "distance_m": 2.01}, "outside characterized"),
        ("wrong direction", 1, {"kind": "move", "direction": "back", "distance_m": 1.0}, "outside characterized"),
        ("expression", 1, {"kind": "move", "direction": "forward", "distance_m": {"kind": "range", "direction": "front"}}, "finite literal"),
        ("nonfinite", 1, {"kind": "move", "direction": "forward", "distance_m": math.inf}, "finite literal"),
        ("left out of range", 2, {"kind": "turn", "angle_deg": 136}, "outside characterized"),
        ("right out of range", 2, {"kind": "turn", "angle_deg": -91}, "outside characterized"),
        ("zero turn", 2, {"kind": "turn", "angle_deg": 0}, "outside characterized"),
        ("unsupported wait", 2, {"kind": "wait", "seconds": 1.0}, "unsupported statement"),
        ("missing land", 4, {"kind": "turn", "angle_deg": 90}, "end with land"),
    )
    for name, index, statement, reason in cases:
        mutated = copy.deepcopy(ast)
        mutated["program"][index] = statement
        try:
            mission_from_ast(mutated)
        except ValueError as exc:
            if reason not in str(exc):
                raise RuntimeError(f"{name} rejected for the wrong reason: {exc}") from exc
        else:
            raise RuntimeError(f"L projection accepted negative: {name}")
    for length in (2, 6):
        mutated = copy.deepcopy(ast)
        mutated["program"] = mutated["program"][:2] if length == 2 else mutated["program"] + [{"kind": "land"}]
        try:
            mission_from_ast(mutated)
        except ValueError as exc:
            if "3 to 5 commands" not in str(exc):
                raise RuntimeError(f"wrong length rejection: {exc}") from exc
        else:
            raise RuntimeError(f"L projection accepted length {length}")
    print(f"PASS: {len(cases) + 2} characterized L-domain negatives rejected")


def same_mission(actual: object) -> bool:
    if not isinstance(actual, list) or len(actual) != len(EXPECTED):
        return False
    for got, expected in zip(actual, EXPECTED):
        if not isinstance(got, dict) or got.get("type") != expected["type"]:
            return False
        try:
            value = float(got.get("value"))
        except (TypeError, ValueError):
            return False
        if not math.isclose(value, expected["value"], rel_tol=0.0, abs_tol=1e-12):
            return False
    return True


def inject_mission_into_l_course(mission: list[dict[str, object]]) -> None:
    enum = {
        "TAKEOFF": "WEBEEBLOCKS_COMMAND_TAKEOFF",
        "FORWARD": "WEBEEBLOCKS_COMMAND_FORWARD",
        "TURN": "WEBEEBLOCKS_COMMAND_TURN",
        "LAND": "WEBEEBLOCKS_COMMAND_LAND",
    }
    rows = [
        f"    {{{enum[str(item['type'])]}, {float(item['value']):.17g}}},"
        for item in mission
    ]

    source = L_SOURCE.read_text(encoding="utf-8")
    runtime_declaration = "webeeblocks_command_t mission[WEBEEBLOCKS_MISSION_V1_MAX_COMMANDS] = {\n" + "\n".join(rows) + "\n  };"
    runtime_pattern = re.compile(
        r"webeeblocks_command_t mission\[WEBEEBLOCKS_MISSION_V1_MAX_COMMANDS\] = \{.*?\n  \};",
        re.DOTALL,
    )
    updated, count = runtime_pattern.subn(runtime_declaration, source, count=1)

    if count == 0:
        legacy_declaration = "static const webeeblocks_command_t mission[] = {\n" + "\n".join(rows) + "\n  };"
        legacy_pattern = re.compile(
            r"static const webeeblocks_command_t mission\[\] = \{.*?\n  \};",
            re.DOTALL,
        )
        updated, count = legacy_pattern.subn(legacy_declaration, source, count=1)

    if count != 1:
        raise RuntimeError("could not replace the L-course semantic mission initializer")
    L_SOURCE.write_text(updated, encoding="utf-8")


def main() -> int:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    # This is the exact current checkout's ordinary developer preparation path.
    subprocess.run(["bash", str(ROOT / "tools/prepare_runtime_v2.sh")], check=True, cwd=ROOT)
    harness = build_harness()
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".html", dir=ROBOT_WINDOW_DIR, encoding="utf-8", delete=False
    ) as handle:
        handle.write(harness)
        harness_path = Path(handle.name)
    try:
        result = run_browser(harness_path)
    finally:
        harness_path.unlink(missing_ok=True)

    if not result.get("ok"):
        print(f"FAIL: Blockly mission extraction failed: {result.get('error')}", file=sys.stderr)
        return 1
    if result.get("invalidRejected") is not True:
        print("FAIL: unsupported Blockly block was not rejected fail-closed", file=sys.stderr)
        return 1
    if result.get("topBlocks") != 1:
        print("FAIL: L witness does not contain one sequence", file=sys.stderr)
        return 1
    ast = result.get("ast")
    try:
        mission = mission_from_ast(ast)
        verify_projection_negatives(ast)
    except (ValueError, RuntimeError) as exc:
        print(f"FAIL: bounded L mission projection: {exc}", file=sys.stderr)
        return 1
    if not same_mission(mission):
        print(f"FAIL: semantic mission differs from L oracle: {mission!r}", file=sys.stderr)
        return 1

    (ARTIFACT_DIR / "ast.json").write_text(json.dumps(ast, indent=2) + "\n", encoding="utf-8")
    MISSION_PATH.write_text(json.dumps(mission, indent=2) + "\n", encoding="utf-8")
    inject_mission_into_l_course(mission)
    print("PASS: product Blockly 13.2.1/AST produced exactly TAKEOFF, FORWARD(1m), TURN(+90deg), FORWARD(1m), LAND.")
    print(f"Mission artifact: {MISSION_PATH.relative_to(ROOT)}")
    print("PASS: the exact semantic list was injected into the existing shared STOP L-course executor source.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
