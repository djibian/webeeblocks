#!/usr/bin/env python3
"""Compile and falsify the real pure-C Activity 1 oracle, without Webots mocks."""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
NATIVE = ROOT / "controllers/progression_sequence_3d"
CORE = NATIVE / "sequence_core.h"
SCENE = ROOT / "worlds/scenes/sequence-v1.wbo"

DRIVER = r"""
#include "sequence_core.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static wb_seq_verdict step_contact(wb_seq_mission *m, double time,
                                   double x, double y, double z,
                                   double vx, double vy, double vz,
                                   int completed, int floor_contact) {
  wb_seq_sample s = {time, x, y, z, vx, vy, vz, completed, floor_contact};
  return wb_seq_sample_mission(m, &s);
}
/* Test fixtures below provide real contact for normal resting positions;
 * dedicated negatives keep contact absent even at low altitude. */
static wb_seq_verdict step(wb_seq_mission *m, double time,
                           double x, double y, double z,
                           double vx, double vy, double vz, int completed) {
  return step_contact(m,time,x,y,z,vx,vy,vz,completed,z<=.035?1:0);
}

static void airborne(wb_seq_mission *m, unsigned long long attempt) {
  wb_seq_reset(m, attempt, 0.0);
  assert(step(m, 1, 0, 0, 0.50, 0, 0, 0, 0) == WB_SEQ_WAIT);
  assert(m->airborne);
}
int main(void) {
  /* Exercise the actual supervisor wire parser, not a second implementation. */
  unsigned long long id = 0;
  assert(wb_seq_parse_attempt("WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 9", &id) && id == 9);
  const char *invalid_attempt[] = {
    NULL, "", "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 0",
    "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 -1", "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 01",
    "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 +9", "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1  9",
    "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 4 trailing",
    "WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=2 oracle=" WB_SEQ_ORACLE
  };
  for (size_t i = 0; i < sizeof(invalid_attempt) / sizeof(invalid_attempt[0]); ++i) {
    assert(!wb_seq_parse_attempt(invalid_attempt[i], &id));
    assert(id == 9);
  }
  assert(!wb_seq_parse_attempt("WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 9", NULL));
  const char *complete = "WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=9 oracle=" WB_SEQ_ORACLE;
  assert(wb_seq_parse_completion(complete, 9));
  assert(!wb_seq_parse_completion(complete, 8));
  assert(!wb_seq_parse_completion(NULL, 9));
  assert(!wb_seq_parse_completion("WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=9 oracle=" WB_SEQ_ORACLE " trailing", 9));
  assert(!wb_seq_parse_completion("WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=9 oracle=progression-sequence-v1", 9));
  assert(!wb_seq_parse_completion("WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=09 oracle=" WB_SEQ_ORACLE, 9));

  wb_seq_mission m;
  /* The historical wrong-axis and just-outside-pad contrasts remain tests
   * of the authoritative native core. */
  const double misses[][2] = {{.35,0}, {0,.28}, {.45,.28}, {.35,.41}};
  for (size_t i = 0; i < sizeof(misses) / sizeof(misses[0]); ++i) {
    airborne(&m, 100+i);
    assert(step(&m, 2, misses[i][0], misses[i][1], .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
    assert(step(&m, 3.6, misses[i][0], misses[i][1], .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);
    assert(m.reason == WB_SEQ_REASON_WRONG_PAD);
  }
  /* A fresh attempt cannot inherit success or a terminal failure. */
  wb_seq_reset(&m, 105, 0);
  assert(m.result == WB_SEQ_WAIT && !m.airborne && !m.completion_seen);
  airborne(&m, 1);
  assert(step(&m, 2, .35, .28, .02, 0, 0, 0, 0) == WB_SEQ_WAIT);
  assert(step(&m, 3, .35, .28, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
  for (int tick=1;tick<=7;++tick)
    assert(step(&m,3.0+.032*tick,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(step(&m,3.256,.35,.28,.02,0,0,0,0)==WB_SEQ_ACHIEVED);
  assert(m.reason == WB_SEQ_REASON_NONE);
  assert(wb_seq_reason_for_channel(&m, 1) == NULL);
  assert(wb_seq_reason_for_channel(&m, 0) == NULL);
  assert(step(&m, 9, 5, 5, 5, 9, 9, 9, 0) == WB_SEQ_ACHIEVED);

  /* A complete flight at low altitude without a ground contact is not
   * a landing, even if stationary for longer than the dwell. */
  wb_seq_reset(&m,25,.035);
  assert(step(&m,1,0,0,.45,0,0,0,0)==WB_SEQ_WAIT);
  for (int tick=0;tick<=8;++tick)
    assert(step_contact(&m,2+.032*tick,.35,.28,.060,0,0,0,
                        tick==0,0)==WB_SEQ_WAIT);
  assert(!m.stable_since_valid);
  assert(step_contact(&m,3.504,.35,.28,.060,0,0,0,0,0)==WB_SEQ_NOT_ACHIEVED);
  /* Even a 2 cm hover cannot pass if the floor contact is absent. */
  wb_seq_reset(&m,26,0);
  assert(step(&m,1,0,0,.50,0,0,0,0)==WB_SEQ_WAIT);
  for (int tick=0;tick<=8;++tick)
    assert(step_contact(&m,2+.032*tick,.35,.28,.020,0,0,0,
                        tick==0,0)==WB_SEQ_WAIT);
  /* A single contact sample is insufficient; interrupted contact restarts
   * the 250-ms dwell, while sustained contact permits a real landing. */
  assert(step_contact(&m,2.288,.35,.28,.020,0,0,0,0,1)==WB_SEQ_WAIT);
  assert(step_contact(&m,2.320,.35,.28,.020,0,0,0,0,0)==WB_SEQ_WAIT);
  for (int tick=0;tick<=8;++tick) {
    const wb_seq_verdict v = step_contact(&m,2.352+.032*tick,
                                         .35,.28,.020,0,0,0,0,1);
    assert(v==(tick==8?WB_SEQ_ACHIEVED:WB_SEQ_WAIT));
  }
  /* Invalid or missing native contact evidence fails closed. */
  wb_seq_reset(&m,27,0);
  assert(step(&m,1,0,0,.50,0,0,0,0)==WB_SEQ_WAIT);
  assert(step_contact(&m,2,.35,.28,.020,0,0,0,1,-1)==WB_SEQ_NOT_ACHIEVED);

  /* Even two true floor contacts separated by 256 ms cannot prove
   * continuous stability. A missing 32-ms physics frame resets the dwell. */
  airborne(&m,28);
  assert(step(&m,2.000,.35,.28,.02,0,0,0,1)==WB_SEQ_WAIT);
  assert(step(&m,2.256,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(m.stable_since_valid && fabs(m.stable_since-2.256)<1e-8);
  for (int tick=1;tick<=7;++tick)
    assert(step(&m,2.256+.032*tick,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(step(&m,2.512,.35,.28,.02,0,0,0,0)==WB_SEQ_ACHIEVED);

  airborne(&m,29);
  assert(step(&m,2.000,.35,.28,.02,0,0,0,1)==WB_SEQ_WAIT);
  assert(step(&m,2.032,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(step(&m,2.096,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(m.stable_since_valid && fabs(m.stable_since-2.096)<1e-8);
  for (int tick=1;tick<=7;++tick)
    assert(step(&m,2.096+.032*tick,.35,.28,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(step(&m,2.352,.35,.28,.02,0,0,0,0)==WB_SEQ_ACHIEVED);

  airborne(&m,30);
  assert(step(&m,2.000,.35,.28,.02,0,0,0,1)==WB_SEQ_WAIT);
  assert(step(&m,1.999,.35,.28,.02,0,0,0,0)==WB_SEQ_NOT_ACHIEVED);

  /* A new native attempt never inherits the previous victory. */
  wb_seq_reset(&m, 2, 0);
  assert(!m.airborne && !m.completion_seen && m.result == WB_SEQ_WAIT);
  assert(step(&m, 4, .35, .28, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
  assert(step(&m, 5.6, .35, .28, .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);
  assert(m.reason == WB_SEQ_REASON_NO_FLIGHT);
  assert(!strcmp(wb_seq_reason_token(m.reason), "flight-not-observed"));
  assert(!strcmp(wb_seq_reason_for_channel(&m, 1), "flight-not-observed"));
  assert(wb_seq_reason_for_channel(&m, 0) == NULL);
  assert(wb_seq_reason_for_channel(NULL, 1) == NULL);

  /* Old center-only logic accepted positions that overhang the pad. */
  for (unsigned int kind = 0; kind < 2; ++kind) {
    airborne(&m, (unsigned long long)kind + 3);
    const double x = kind ? .35 : .43;
    const double y = kind ? .38 : .28;
    assert(step(&m, 2, x, y, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
    assert(step(&m, 3.6, x, y, .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);
    assert(m.reason == WB_SEQ_REASON_WRONG_PAD);
    assert(!strcmp(wb_seq_reason_for_channel(&m, 1), "wrong-pad"));
    assert(wb_seq_reason_for_channel(&m, 0) == NULL);
  }

  /* Nonzero X and Y displacement well inside full-pad margins still pass. */
  airborne(&m, 5);
  assert(step(&m, 2, .39, .34, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
  for (int tick=1;tick<=7;++tick)
    assert(step(&m,2.0+.032*tick,.39,.34,.02,0,0,0,0)==WB_SEQ_WAIT);
  assert(step(&m,2.256,.39,.34,.02,0,0,0,0)==WB_SEQ_ACHIEVED);

  /* Independent dwell invalidation contrasts. Consecutive 32-ms samples
   * are below the 48-ms gap guard; contact and altitude remain valid.
   * Change only velocity (case 0) or pad containment (case 1) at tick 6. */
  for (unsigned int kind=0;kind<2;++kind) {
    airborne(&m,11+kind);
    for (int tick=0;tick<=5;++tick) {
      assert(step_contact(&m,2.0+.032*tick,.35,.28,.02,0,0,0,
                          tick==0,1)==WB_SEQ_WAIT);
      assert(m.stable_since_valid && fabs(m.stable_since-2.0)<1e-8);
    }
    assert(step_contact(&m,2.192,kind ? .43 : .35,.28,.02,
                        kind ? 0 : .30,0,0,0,1)==WB_SEQ_WAIT);
    assert(!m.stable_since_valid);
    for (int tick=7;tick<=15;++tick) {
      const wb_seq_verdict v = step_contact(&m,2.0+.032*tick,
                                          .35,.28,.02,0,0,0,0,1);
      assert(v==(tick==15?WB_SEQ_ACHIEVED:WB_SEQ_WAIT));
      assert(m.stable_since_valid && fabs(m.stable_since-2.224)<1e-8);
    }
  }

  /* Adversarial 8-ms boundary: landing dwell completes 4 ms too late. */
  airborne(&m, 24);
  assert(step(&m, 2.000, .43, .28, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
  for (int tick = 1; tick <= 188; ++tick) {
    const double t = 2.000 + 0.008 * tick;
    const double x = tick < 156 ? .43 : .35;
    const wb_seq_verdict verdict = step(&m, t, x, .28, .02, 0, 0, 0, 0);
    if (tick < 188) assert(verdict == WB_SEQ_WAIT);
    else assert(verdict == WB_SEQ_NOT_ACHIEVED);
  }
  assert(step(&m, 3.512, .35, .28, .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);

  /* One valid sample followed by an invalid pose at deadline must fail. */
  airborne(&m, 13);
  assert(step(&m, 2, .35, .28, .02, 0, 0, 0, 1) == WB_SEQ_WAIT);
  assert(step(&m, 3.6, .43, .28, .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);

  /* Persistent motion must not admit a dwell, even after 250 ms and
   * before the deadline. The 47th 32-ms interval crosses 1.5 s. */
  airborne(&m, 6);
  for (int tick=0;tick<=47;++tick) {
    const wb_seq_verdict v = step_contact(&m,2.0+.032*tick,
                                        .35,.28,.02,.30,0,0,tick==0,1);
    assert(v==(tick==47?WB_SEQ_NOT_ACHIEVED:WB_SEQ_WAIT));
    assert(!m.stable_since_valid);
  }
  assert(m.reason == WB_SEQ_REASON_LANDING_TIMEOUT);

  /* Never landed; terminal negative cannot turn into positive later. */
  airborne(&m, 7);
  assert(step(&m, 2, .35, .28, .4, 0, 0, 0, 1) == WB_SEQ_WAIT);
  assert(step(&m, 3.6, .35, .28, .4, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);
  assert(m.reason == WB_SEQ_REASON_LANDING_TIMEOUT);
  assert(!strcmp(wb_seq_reason_for_channel(&m, 1), "landing-timeout"));
  assert(wb_seq_reason_for_channel(&m, 0) == NULL);
  assert(step(&m, 4, .35, .28, .02, 0, 0, 0, 0) == WB_SEQ_NOT_ACHIEVED);

  /* An unknown postcompletion physical state is never a success. */
  airborne(&m, 8);
  assert(step(&m, 2, .35, .28, .4, 0, 0, 0, 1) == WB_SEQ_WAIT);
  wb_seq_sample bad = {3, NAN, .28, .02, 0, 0, 0, 0, 0};
  assert(wb_seq_sample_mission(&m, &bad) == WB_SEQ_NOT_ACHIEVED);

  wb_seq_reset(&m, 9, 0);
  assert(m.reason == WB_SEQ_REASON_NONE);
  assert(wb_seq_reason_for_channel(&m, 1) == NULL);
  assert(wb_seq_sample_mission(&m, NULL) == WB_SEQ_WAIT);
  wb_seq_sample completed_bad = {2, NAN, .28, .02, 0, 0, 0, 1, 0};
  assert(wb_seq_sample_mission(&m, &completed_bad) == WB_SEQ_NOT_ACHIEVED);
  assert(m.reason == WB_SEQ_REASON_NONE);
  assert(wb_seq_reason_for_channel(&m, 1) == NULL);
  assert(wb_seq_sample_mission(NULL, &bad) == WB_SEQ_NOT_ACHIEVED);

  puts("PASS pure C Activity 1: fresh flight, complete, footprint, negative, settle");
  return 0;
}
"""


class NativeSequence3D(unittest.TestCase):
    def test_compile_and_run_real_c_behavior(self):
        cc = shutil.which("cc")
        self.assertIsNotNone(cc, "a real C compiler is mandatory")
        with tempfile.TemporaryDirectory(prefix="wb-sequence-native-") as tmp:
            source = Path(tmp) / "test.c"
            binary = Path(tmp) / "test"
            source.write_text(DRIVER, encoding="utf8")
            compiled = subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-I", str(NATIVE), str(source), "-lm", "-o", str(binary)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            result = subprocess.run([str(binary)], capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS pure C Activity 1", result.stdout)

    def test_native_supervisor_is_observer_only_and_build_cannot_switch_active_oracle(self):
        source = (NATIVE / "progression_sequence_3d.c").read_text(encoding="utf8")
        makefile = (NATIVE / "Makefile").read_text(encoding="utf8")
        runner = (ROOT / "tools/ci/run_progression_sequence_mission.py").read_text(
            encoding="utf8")
        self.assertIn('#include "sequence_core.h"', source)
        self.assertIn("WEBEEBLOCKS_SEQUENCE_3D_NATIVE_C_READY", source)
        # School-only generated broker supports A1 diagnoses; the shared
        # hash-locked physical broker and Grand Prix allowlist are untouched.
        # Observe the actual selected C++ profile rather than the location
        # of its Python composition literals.
        from tools.classroom.compose_a4_outcome_broker import compose_classroom_outcome_broker
        from tools.grand_prix.route_broker_outcome_v2 import compose_route_outcome_broker
        physical = (ROOT / "controllers/crazyflie_runtime_v2/file_broker_runtime.cpp").read_text(
            encoding="utf8")
        school = compose_classroom_outcome_broker(physical)
        route = compose_route_outcome_broker(physical)
        oracle = 'oracle == "progression-sequence-3d-v1"'
        self.assertIn(oracle, school)
        sequence = re.search(r"const bool sequence\s*=([^;]+);", school)
        self.assertIsNotNone(sequence, "missing school A1 reason branch")
        self.assertIn(oracle, sequence.group(1))
        for reason in ("flight-not-observed", "wrong-pad", "landing-timeout"):
            token = 'reason == "' + reason + '"'
            self.assertIn(token, sequence.group(1))
            self.assertNotIn(token, physical)
            self.assertNotIn(token, route)
        self.assertNotIn(oracle, physical)
        self.assertNotIn(oracle, route)
        # The weaker Python compatibility implementation is historical only.
        self.assertFalse((NATIVE / "progression_sequence_3d.py").exists())
        self.assertFalse((ROOT / "tools/ci/test_progression_sequence_3d_oracle.py").exists())
        self.assertNotIn("test_progression_sequence_3d_oracle.py", runner)
        self.assertIn("wb_seq_parse_attempt(data, &identity) && identity > last_attempt", source)
        self.assertIn("wb_seq_parse_completion(data, mission.attempt)", source)
        self.assertIn("wb_supervisor_node_get_position(craft)", source)
        self.assertIn("wb_supervisor_node_get_velocity(craft)", source)
        self.assertIn("wb_supervisor_node_enable_contact_points_tracking", source)
        self.assertIn("wb_supervisor_node_get_contact_points", source)
        # Only the native school launch WorldInfo AND actual school pilot may
        # transmit reason tokens; legacy runtime_v2 stays status-only.
        self.assertIn('wb_supervisor_node_get_from_def("WEBEEBLOCKS_CLASSROOM_START_WORLD")', source)
        self.assertIn('wb_supervisor_node_get_field(craft, "controller")', source)
        self.assertIn('strcmp(controller_name, "crazyflie_classroom_v2") == 0', source)
        self.assertIn("wb_seq_reason_for_channel(m, school_channel)", source)
        self.assertIn("publish(channel, &mission, school_channel)", source)
        self.assertIn("wb_seq_reason_for_channel(&m, 0) == NULL", DRIVER)
        self.assertIn("if NEUTRAL_START else", runner)
        self.assertIn('expected_reason = "wrong-pad" if NEUTRAL_START else "none"', runner)
        self.assertIn('"PRECISE_UNDERSHOOT_NOT_ACHIEVED"', runner)
        self.assertIn("if (step != 32 || !verify_scene())", source)
        self.assertIn("#define WB_SEQ_MAX_LAND_SAMPLE_GAP 0.048", CORE.read_text(encoding="utf8"))
        self.assertIn("sample.floor_contact = observe_floor_contact(craft)", source)
        self.assertIn("s->floor_contact == 1", CORE.read_text(encoding="utf8"))
        self.assertIn("wb_supervisor_field_set_sf_string(channel, result)", source)
        for forbidden in ("wb_motor_set_velocity", "wb_motor_set_position",
                          "wb_supervisor_node_set_velocity", "wb_supervisor_node_set_position",
                          "parse_ast", "controllerArgs", "crazyflie_runtime_v2.c"):
            self.assertNotIn(forbidden, source)
        self.assertIn("C_SOURCES = progression_sequence_3d.c", makefile)
        self.assertIn("mktemp -d /tmp/wb-a1-native-", runner)
        # Webots R2025a Makefile.include computes BUILD_TYPE from the parent
        # folder name. A random /tmp basename would build lib*.so instead of
        # the expected executable, even with all the right source files.
        self.assertIn('proof_root=$(mktemp -d /tmp/wb-a1-native-', runner)
        self.assertIn('proof_dir=\\"$proof_root/controllers/progression_sequence_3d\\"', runner)
        self.assertIn('mkdir -p \\"$proof_dir\\"', runner)
        self.assertNotIn('proof_dir=$(mktemp -d /tmp/wb-a1-native-', runner)
        self.assertIn("cp Makefile progression_sequence_3d.c sequence_core.h", runner)
        self.assertIn('make -C \\"$proof_dir\\"', runner)
        self.assertIn('test -s \\"$proof_dir/progression_sequence_3d\\"', runner)
        self.assertNotIn('"make clean && make && test -s progression_sequence_3d"', runner)
        self.assertIn("test_progression_sequence_3d_native.py", runner)
        self.assertIn("make -C ../progression_sequence_3d", runner)
        self.assertIn("test -s ../progression_sequence_3d/progression_sequence_3d", runner)
        self.assertIn("WEBEEBLOCKS_SEQUENCE_3D_NATIVE_C_READY", runner)
        self.assertIn("prepare_progression_world(source_world, neutral=NEUTRAL_START)", runner)
        self.assertIn('crazyflie_classroom_v2', runner)

    def test_windows_release_builds_native_observer_without_python_dependency(self):
        builder = (ROOT / "tools/build_windows_classroom_release.ps1").read_text(
            encoding="utf8")
        validator = (ROOT / "tools/ci/test_windows_classroom_release.ps1").read_text(
            encoding="utf8")
        self.assertIn("$sequenceObserverDir = Join-Path $repoRoot", builder)
        self.assertIn("& $make -C $sequenceObserverDir clean", builder)
        self.assertIn("& $make -C $sequenceObserverDir", builder)
        self.assertIn("progression_sequence_3d.exe", builder)
        self.assertIn("Copy-RequiredFile $observerBinary", builder)
        # The school-only scene adapter, not the historic physical evaluator
        # controller, must fly the pupil Crazyflie in the packaged world.
        self.assertIn("$schoolControllerDir = Join-Path $repoRoot", builder)
        self.assertIn("& $make -C $schoolControllerDir clean", builder)
        self.assertIn("& $make -C $schoolControllerDir", builder)
        self.assertIn("Copy-RequiredFile $schoolControllerBinary", builder)
        self.assertIn('crazyflie_classroom_v2.exe', builder)
        self.assertIn("$craftPattern =", builder)
        self.assertIn("[regex]::Replace($worldText, $craftPattern", builder)
        self.assertIn("School flight and legacy evaluator controller identities must be distinct.", builder)
        self.assertIn("controllers\\crazyflie_classroom_v2\\crazyflie_classroom_v2.exe", validator)
        self.assertIn("Packaged pupil Crazyflie does not run the strict school scene selector.", validator)
        self.assertIn("Packaged legacy evaluator no longer runs its original controller.", validator)
        self.assertIn("foreach ($candidate in $nativePilots)", validator)
        self.assertIn("Label = 'school'", validator)
        self.assertIn("Label = 'historical'", validator)
        self.assertNotIn("Copy-RequiredFile `\n  (Join-Path $repoRoot 'controllers\\progression_sequence_3d\\progression_sequence_3d.py')", builder)
        self.assertIn("controllers\\progression_sequence_3d\\progression_sequence_3d.exe", validator)
        self.assertIn("$observerBytes[0] -eq 0x4d", validator)
        self.assertIn("$observerBytes[1] -eq 0x5a", validator)
        self.assertIn("Cannot connect to Webots instance", validator)
        self.assertIn("Windows release still depends on an Activity 1 Python observer.", validator)

    def test_oracle_constants_match_real_pad(self):
        header = CORE.read_text(encoding="utf8")
        scene = SCENE.read_text(encoding="utf8")
        self.assertIn("geometry Box { size 0.28 0.34 0.004 }", scene)
        self.assertIn("Pose { translation 0.35 0.28 0.002", scene)
        for name, expected in {
            "WB_SEQ_CHILDREN": "18",
            "WB_SEQ_X": "0.35", "WB_SEQ_Y": "0.28",
            "WB_SEQ_X_TOL": "0.05", "WB_SEQ_Y_TOL": "0.08",
            "WB_SEQ_AIRBORNE": "0.20", "WB_SEQ_LAND_HEIGHT": "0.07",
            "WB_SEQ_MAX_SPEED": "0.12", "WB_SEQ_SETTLE": "1.5",
            "WB_SEQ_LAND_DWELL": "0.25"
        }.items():
            self.assertRegex(header, rf"(?m)^#define {re.escape(name)} {re.escape(expected)}$")
        self.assertIn('WB_SEQ_ORACLE "progression-sequence-3d-v1"', header)
        self.assertAlmostEqual(0.05 + 0.09, 0.28 / 2)
        self.assertAlmostEqual(0.08 + 0.09, 0.34 / 2)


if __name__ == "__main__":
    unittest.main()
