"""Non-decision experiment: compare actual compiler projections and existing broker probe.
The candidate is not the production source. No qualification oracle is changed.
"""
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.ci import test_runtime_mission_broker as probe
from tools.grand_prix.prepare_u_runtime import prepare
from tools.grand_prix.route_broker_outcome_v2 import compose_route_outcome_broker

HERE = pathlib.Path(__file__).parent
CANDIDATE = (HERE / "file_broker_candidate.cpp").read_text()
EVIDENCE = ROOT / "experiment-broker-evidence"
EVIDENCE.mkdir(exist_ok=True)
original = probe.BROKER.read_text()
def digest(data):
    return hashlib.sha256(data).hexdigest()

with tempfile.TemporaryDirectory() as name:
    temp = pathlib.Path(name)
    include = temp / "include"
    (include / "webots/plugins/robot_window").mkdir(parents=True)
    (include / "webots/plugins/robot_window/default.h").write_text("#pragma once\n")
    (include / "webots/robot.h").write_text(textwrap.dedent(probe.ROBOT_H))
    (include / "webots/supervisor.h").write_text(textwrap.dedent(probe.SUPERVISOR_H))
    probe_src = temp / "probe.cpp"
    probe_src.write_text(probe.PROBE)
    prepare(temp / "u", legacy_worlds=False)
    prepare(temp / "route", legacy_worlds=False, route_observations=True)
    common = ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
              "-I", str(include), "-I", str(probe.CONTROLLER_DIR),
              "-I", str(ROOT / "controllers/grand_prix_u_flight")]
    path = temp / "broker.cpp"
    arms = [
        ("physical", original, [], []),
        ("u", (temp / "u/file_broker_u.cpp").read_text(), ["-DWBB_EXPERIMENT_U"], None),
        ("route", (temp / "route/file_broker_u.cpp").read_text(), ["-DWBB_EXPERIMENT_U", "-DWBB_EXPERIMENT_ROUTE"], None),
        ("classroom", compose_route_outcome_broker(original, classroom=True), ["-DWBB_EXPERIMENT_CLASSROOM"], ["-DWB_ROUTE_REASON_TEST", "-DWB_CLASSROOM_A4_REASON_TEST"]),
        ("route_probe", compose_route_outcome_broker(original), ["-DWBB_EXPERIMENT_ROUTE"], ["-DWB_ROUTE_REASON_TEST"]),
    ]
    failed = []
    for arm, before, flags, probe_flags in arms:
        projections = []
        for label, source, defines in [("before", before, []), ("after", CANDIDATE, flags)]:
            path.write_text(source)
            result = subprocess.check_output(common + defines + ["-E", "-P", str(path)])
            (EVIDENCE / (arm + "-" + label + ".ii")).write_bytes(result)
            projections.append(result)
            if probe_flags is not None:
                binary = temp / ("probe-" + arm + "-" + label)
                subprocess.run(common + defines + probe_flags + [str(path), str(probe_src), "-o", str(binary)], check=True)
                subprocess.run([str(binary)], check=True)
        equal = projections[0] == projections[1]
        print(arm, "CPP_EQUAL", equal, digest(projections[0]), digest(projections[1]), flush=True)
        if not equal:
            failed.append(arm)
    if failed:
        raise SystemExit("Unequal preprocessor output: " + repr(failed))
