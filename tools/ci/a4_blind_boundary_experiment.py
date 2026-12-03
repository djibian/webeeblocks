#!/usr/bin/env python3
"""CI-only A4 blind pilot/observer seam experiment, never a product change.

Temporarily instrument the checkout's source while building only the school
controller, then restore the source byte for byte. This is neither a product
controller change nor a flight, WWI, safety or acceptance oracle.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import sys
import subprocess
import time
from tools.ci.runtime_v2_supervisor_scope import _project

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'
OBSERVER = ROOT / 'controllers/progression_decision_h_v1/progression_decision_h_v1.c'
ARTIFACT = ROOT / 'ci-artifacts/progression-decision-h-blind'
MANIFEST = ARTIFACT / 'pilot-observer-boundaries.json'
INPUT_MANIFEST = ARTIFACT / 'diagnostic-inputs.json'
INPUTS = (SOURCE, OBSERVER)
MARKER = 'A4_CI_PILOT_STEP_ENTER'

PROBE = r'''
/* CI diagnostic only, inserted into the temporary A4 school build.
 * Monotonic wall time is read without an additional Webots/Supervisor call.
 * No response is generated and no watchdog or PID state is modified.
 */
#include <time.h>
#include <stdint.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
static double a4_ci_wall_time(void) {
  struct timespec ts;
  if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0)
    return -1.0;
  return (double)ts.tv_sec + (double)ts.tv_nsec / 1000000000.0;
}

/* Diagnostic circular flight recorder: no per-step stdio or Webots calls.
 * A dedicated file per process preserves the first-class last-entered seam.
 * Phase: 1 step enter, 2 step return, 3 receive enter, 4 receive return,
 * 5 parsed request, 6 activate, 7 send enter, 8 send return, 9 PID state.
 * This is evidence only, never an oracle or a watchdog.
 */
#define A4_CI_RING_CAP 16384u
typedef struct {
  uint64_t seq;
  double wall, sim, z, target_z, vz, stable_since;
  int phase, id, command;
} a4_ci_event_t;
typedef struct {
  uint64_t next;
  uint32_t version, capacity;
  a4_ci_event_t events[A4_CI_RING_CAP];
} a4_ci_ring_t;
static a4_ci_ring_t *a4_ci_ring = NULL;
static int a4_ci_ring_attempted = 0;
static double a4_ci_current_sim = -1.0;
static void a4_ci_record(int phase, int id, int command,
                         double sim, double z, double target_z,
                         double vz, double stable_since) {
  if (!a4_ci_ring_attempted) {
    a4_ci_ring_attempted = 1;
    char path[256];
    snprintf(path, sizeof(path),
             "/workspace/ci-artifacts/progression-decision-h-blind/pilot-seams-%ld.bin",
             (long)getpid());
    const int fd = open(path, O_RDWR | O_CREAT | O_EXCL, 0644);
    if (fd >= 0) {
      if (ftruncate(fd, (off_t)sizeof(a4_ci_ring_t)) == 0) {
        void *mapped = mmap(NULL, sizeof(a4_ci_ring_t),
                            PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (mapped != MAP_FAILED) {
          a4_ci_ring = (a4_ci_ring_t *)mapped;
          a4_ci_ring->version = 1;
          a4_ci_ring->capacity = A4_CI_RING_CAP;
        }
      }
      close(fd);
    }
    if (!a4_ci_ring)
      fprintf(stderr, "A4_CI_PILOT_RING_UNAVAILABLE pid=%ld\n", (long)getpid());
  }
  if (!a4_ci_ring)
    return;
  const uint64_t seq = a4_ci_ring->next;
  a4_ci_event_t *e = &a4_ci_ring->events[seq % A4_CI_RING_CAP];
  e->seq = seq;
  e->wall = a4_ci_wall_time();
  e->sim = sim;
  e->z = z;
  e->target_z = target_z;
  e->vz = vz;
  e->stable_since = stable_since;
  e->phase = phase;
  e->id = id;
  e->command = command;
  __sync_synchronize();
  a4_ci_ring->next = seq + 1;
}
static const char *a4_ci_receive_text(int id, int command) {
  a4_ci_record(3, id, command, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
  const char *result = wb_robot_wwi_receive_text();
  a4_ci_record(4, id, command, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
  return result;
}
static void a4_ci_send_text(const char *text) {
  int id = -1;
  (void)sscanf(text, "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d", &id);
  a4_ci_record(7, id, -1, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
  wb_robot_wwi_send_text(text);
  a4_ci_record(8, id, -1, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
}

static int a4_ci_pilot_step(int step, int id, int command, double prior_sim) {
  static double last_wall = -1.0;
  static int last_id = -999;
  static int last_command = -999;
  static unsigned samples = 0;
  const double wall = a4_ci_wall_time();
  const int record = samples < 600 &&
    (samples == 0 || id != last_id || command != last_command ||
     (wall >= 0.0 && wall - last_wall >= 1.0));
  if (record) {
    ++samples;
    last_wall = wall;
    last_id = id;
    last_command = command;
    fprintf(stderr, "A4_CI_PILOT_STEP_ENTER wall=%.3f sim_last=%.3f id=%d cmd=%d\n",
            wall, prior_sim, id, command);
    fflush(stderr);
  }
  a4_ci_record(1, id, command, prior_sim, NAN, NAN, NAN, -1.0);
  const int result = wb_robot_step(step);
  a4_ci_record(2, id, command, prior_sim, NAN, NAN, NAN, -1.0);
  if (record) {
    fprintf(stderr, "A4_CI_PILOT_STEP_RETURN wall=%.3f sim_last=%.3f id=%d result=%d\n",
            a4_ci_wall_time(), prior_sim, id, result);
    fflush(stderr);
  }
  return result;
}
static void a4_ci_mark(const char *phase, int id, int kind,
                       double sim, double z, double target_z) {
  a4_ci_record(strcmp(phase, "receive") == 0 ? 5 : 6,
               id, kind, sim, z, target_z, NAN, -1.0);
  static unsigned samples = 0;
  if (samples++ >= 160)
    return;
  fprintf(stderr,
          "A4_CI_PILOT_BOUNDARY phase=%s wall=%.3f sim=%.3f id=%d kind=%d z=%.6f target_z=%.6f\n",
          phase, a4_ci_wall_time(), sim, id, kind, z, target_z);
  fflush(stderr);
}
'''

REPLACEMENTS = (
    ('#include "activity_scene.h"\n',
     '#include "activity_scene.h"\n' + PROBE),
    ('  while (wb_robot_step(step) != -1) {',
     '  while (a4_ci_pilot_step(step, active_id, (int)command, previous_time) != -1) {'),
    ('static void send_text(const char *text) {\n  wb_robot_wwi_send_text(text);\n',
     'static void send_text(const char *text) {\n  a4_ci_send_text(text);\n'),
    ('      (message = wb_robot_wwi_receive_text()) != NULL) {',
     '      (message = a4_ci_receive_text(active_id, (int)command)) != NULL) {'),
    ('    const double now = wb_robot_get_time();\n',
     '    const double now = wb_robot_get_time();\n'
     '    a4_ci_current_sim = now;\n'),
    ('    previous_time = now;\n    previous_x = x;\n    previous_y = y;\n    previous_z = z;\n  }\n\n  stop_motors',
     '    a4_ci_record(9, active_id, (int)command, now, z, target_z, vz, stable_since);\n'
     '    previous_time = now;\n    previous_x = x;\n    previous_y = y;\n    previous_z = z;\n  }\n\n  stop_motors'),
    ('      request_t request = parse_request(message);\n',
     '      request_t request = parse_request(message);\n'
     '      a4_ci_mark("receive", request.id, (int)request.kind, now, z, target_z);\n'),
    ('        command = CMD_TAKEOFF;\n        stable_since = -1.0;',
     '        command = CMD_TAKEOFF;\n'
     '        a4_ci_mark("activate", active_id, (int)command, now, z, target_z);\n'
     '        stable_since = -1.0;'),
    ('        command = CMD_MOVE;\n        stable_since = -1.0;',
     '        command = CMD_MOVE;\n'
     '        a4_ci_mark("activate", active_id, (int)command, now, z, target_z);\n'
     '        stable_since = -1.0;'),
    ('        command = CMD_VERTICAL;\n        stable_since = -1.0;',
     '        command = CMD_VERTICAL;\n'
     '        a4_ci_mark("activate", active_id, (int)command, now, z, target_z);\n'
     '        stable_since = -1.0;'),
)


def instrument(text: str) -> str:
    if MARKER in text:
        raise ValueError('CI probe already present: refuse duplicate instrumentation')
    for old, new in REPLACEMENTS:
        if text.count(old) != 1:
            raise ValueError('CI probe source anchor missing or ambiguous: ' + old[:65])
        text = text.replace(old, new, 1)
    for required in ('#define ACTION_TIMEOUT 25.0',
                     '#define RESET_TIMEOUT 5.0', 'response_ok(active_id)',
                     'response_error(active_id, "UNSAFE_OR_TIMEOUT")'):
        if required not in text:
            raise ValueError('CI probe cannot prove native safety source invariant: ' + required)
    return text



def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('observer anchor missing or ambiguous: ' + old[:65])
    return text.replace(old, new, 1)


def instrument_observer(text):
    recorder = PROBE.split('static const char *a4_ci_receive_text', 1)[0]
    recorder = once(recorder, 'pilot-seams-%ld.bin', 'observer-seams-%ld.bin')
    wrapper = r'''
static int a4_ci_observer_step(int step, int attempt, int verdict) {
  a4_ci_record(1, attempt, verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
  const int result = wb_robot_step(step);
  a4_ci_record(2, attempt, verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);
  return result;
}
'''
    text = once(text, '#include <webots/supervisor.h>\n',
                '#include <webots/supervisor.h>\n' + recorder + wrapper)
    text = once(text, '  while (wb_robot_step(step) != -1) {',
                '  while (a4_ci_observer_step(step, (int)last_attempt, (int)mission.verdict) != -1) {')
    text = once(text, '    const char *data = wb_supervisor_field_get_sf_string(channel);',
                '    a4_ci_record(3, (int)last_attempt, (int)mission.verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);\n'
                '    const char *data = wb_supervisor_field_get_sf_string(channel);\n'
                '    a4_ci_record(4, (int)last_attempt, (int)mission.verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);')
    text = once(text, '    sample.time = wb_robot_get_time();',
                '    sample.time = wb_robot_get_time();\n'
                '    a4_ci_current_sim = sample.time;')
    text = once(text, '  wb_supervisor_field_set_sf_string(channel, data);',
                '  a4_ci_record(7, (int)m->attempt, (int)m->verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);\n'
                '  wb_supervisor_field_set_sf_string(channel, data);\n'
                '  a4_ci_record(8, (int)m->attempt, (int)m->verdict, a4_ci_current_sim, NAN, NAN, NAN, -1.0);')
    return text


def digest(data):
    return hashlib.sha256(data).hexdigest()


def expected_head():
    head = os.environ.get('WBB_A4_DIAGNOSTIC_HEAD', '')
    if not re.fullmatch(r'[0-9a-f]{40}', head):
        raise RuntimeError('exact diagnostic HEAD required')
    return head


def prepare_manifest():
    # Only the checkout host needs git. The pinned Webots image lacks it.
    head = expected_head()
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                     cwd=ROOT, text=True).strip()
    if actual != head:
        raise RuntimeError('diagnostic checkout HEAD mismatch')
    sources = {}
    for p in INPUTS:
        rel = str(p.relative_to(ROOT))
        committed = subprocess.check_output(['git', 'show', head + ':' + rel], cwd=ROOT)
        if p.read_bytes() != committed:
            raise RuntimeError('refusing modified checkout input: ' + rel)
        sources[rel] = digest(committed)
    # Validate the exact instrumentation anchors before invoking Webots.
    instrument(_project(SOURCE.read_text(encoding='utf-8'), False))
    instrument_observer(OBSERVER.read_text(encoding='utf-8'))
    # No host-side writes into directories owned by earlier root containers.
    print(json.dumps(dict(schema='a4-blind-diagnostic-inputs-v1',
                          head=head, sources=sources), sort_keys=True))


def attest_inputs(originals, evidence, head):
    expected = dict(schema='a4-blind-diagnostic-inputs-v1', head=head,
                    sources={str(p.relative_to(ROOT)): digest(data)
                             for p, data in originals.items()})
    if evidence != expected:
        raise RuntimeError('diagnostic input identity mismatch')


def build():
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    originals = {p: p.read_bytes() for p in INPUTS}
    head = expected_head()
    evidence = json.loads(os.environ['WBB_A4_DIAGNOSTIC_INPUTS'])
    attest_inputs(originals, evidence, head)
    INPUT_MANIFEST.write_text(json.dumps(evidence, sort_keys=True, indent=2) + '\n',
                              encoding='utf-8')
    legacy = _project(originals[SOURCE].decode('utf-8'), False)
    patched = {
        SOURCE: (instrument(legacy) + '\n').encode('utf-8'),
        OBSERVER: instrument_observer(originals[OBSERVER].decode('utf-8')).encode('utf-8'),
    }
    manifest = dict(schema='a4-blind-pilot-observer-seams-v1',
                    head=head,
                    input_manifest_sha256=digest(INPUT_MANIFEST.read_bytes()),
                    legacy_sha256=digest(legacy.encode('utf-8')),
                    sources={str(p.relative_to(ROOT)): dict(original=digest(originals[p]),
                                                             instrumented=digest(patched[p]))
                             for p in originals},
                    ring=dict(capacity=16384, version=1, header_bytes=16, record_bytes=72,
                              phases={'1':'step-enter','2':'step-return','3':'receive/read-enter',
                                      '4':'receive/read-return','5':'parsed-request','6':'activate',
                                      '7':'send/publish-enter','8':'send/publish-return','9':'post-pid'}))
    try:
        for p, data in patched.items():
            p.write_bytes(data)
        for directory in ('controllers/crazyflie_classroom_v2',
                          'controllers/progression_decision_h_v1'):
            folder = ROOT / directory
            subprocess.run(['make', 'clean'], cwd=folder, check=True)
            subprocess.run(['make'], cwd=folder, check=True)
            binary = folder / folder.name
            if not binary.is_file() or binary.stat().st_size == 0:
                raise RuntimeError('missing instrumented binary: ' + str(binary))
            manifest.setdefault('binaries', {})[directory] = digest(binary.read_bytes())
        manifest['built'] = True
    finally:
        for p, original in originals.items():
            current = p.read_bytes()
            if current not in (original, patched[p]):
                raise RuntimeError('refusing to overwrite modified source: ' + str(p))
            if current != original:
                p.write_bytes(original)
        manifest['source_restored'] = all(p.read_bytes() == data for p, data in originals.items())
        MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        if not manifest['source_restored']:
            raise RuntimeError('source restoration failed')
    print('A4_BLIND_DIAGNOSTIC_BUILD ' + json.dumps(manifest, sort_keys=True), flush=True)


def snapshot(directory):
    # The live ring may change while being copied; retain both headers and
    # final files, never pretend a changing snapshot is atomic.
    import struct
    details = dict(wall_monotonic=time.monotonic(), rings=[])
    for p in sorted(directory.glob('*-seams-*.bin')):
        item = {'file': p.name}
        try:
            with p.open('rb') as f:
                before = f.read(16)
                f.seek(0)
                data = f.read(16 + 16384 * 72 + 1)
                f.seek(0)
                after = f.read(16)
            if len(data) != 16 + 16384 * 72:
                raise ValueError('unexpected ring size')
            item.update(before=list(struct.unpack('<QII', before)),
                        after=list(struct.unpack('<QII', after)),
                        stable_header=before == data[:16] == after,
                        sha256=digest(data))
            (directory / ('before-cleanup-' + p.name)).write_bytes(data)
        except (OSError, ValueError, struct.error) as error:
            item['error'] = str(error)
        details['rings'].append(item)
    try:
        ps = subprocess.run(['ps', '-eo', 'pid,ppid,stat,time,wchan:32,comm'],
                            capture_output=True, text=True, timeout=3, check=True)
        details['processes'] = ps.stdout
    except (OSError, subprocess.SubprocessError) as error:
        details['process_error'] = str(error)
    (directory / 'before-cleanup.json').write_text(
        json.dumps(details, indent=2, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    if sys.argv[1:] == ['prepare-manifest']:
        prepare_manifest()
    elif sys.argv[1:] == ['build']:
        build()
    else:
        raise SystemExit('usage: python3 -m tools.ci.a4_blind_boundary_experiment prepare-manifest|build')
