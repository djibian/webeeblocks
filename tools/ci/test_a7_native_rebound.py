"""Deterministic falsifiers of the trace oracle, separate from native execution."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.ci.a7_native_rebound import (
    AliveDisconnection, COURSE, FORCED_ID, ROOT, ReboundUnproven, build_project,
    instrument_deadline, instrument_pilot, prepare, verify,
)

EPOCH = 'a' * 32
READY_EPOCH = 'b' * 32
CYCLE = 'A7_V5_CYCLE 256 6 2147483646 1 1 1 1 224 96 160 0 0 0 0'
ALIVE = f'GP_ROUTE_ALIVE_V1 attempt=1 config={COURSE} epoch={EPOCH} time_ms='


def fixture(case):
    """Deliberately small parser fixture without any physical evidentiary claim."""
    records = [{'event': 'FIRST_CONTACT', 'ms': 96}, {'event': 'FIRST_SEPARATION', 'ms': 104}]
    journal = [f'A7_V5_RX 64 17 LAND 1 {EPOCH}']
    wwi = []
    if case == 'stop':
        records.append({'event': 'STOP_EMITTED', 'ms': 104, 'sender': {'observed_ms': 104, 'id': 18}})
        journal += [f'A7_V5_RX 128 18 STOP 1 {EPOCH}', 'A7_V5_STOP_APPLIED 128 18 17',
                    'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 18 OK']
        wwi += ['A7_V5_WWI > WEBEEBLOCKS_RUNTIME_V2 REQUEST 18 STOP',
                'A7_V5_WWI < WEBEEBLOCKS_RUNTIME_V2 RESPONSE 18 OK']
        transfer, interrupted, error = 160, -1, 'USER_STOPPED'
    else:
        records.append({'event': 'ALIVE_REVOKED', 'ms': 104, 'previous': ALIVE + '96'})
        journal += [f'A7_V5_ALIVE 96 1 {EPOCH} 56 88 {ALIVE}88',
                    f'A7_V5_ALIVE 128 1 {EPOCH} 88 -1 <empty>',
                    f'A7_V5_LIVENESS_GUARD 128 1 {EPOCH}']
        transfer, interrupted, error = 128, 17, 'TIME_LIMIT'
    journal += [
        f'GP_U_DEADLINE time_ms={transfer} command=LAND interrupted_id={interrupted}',
        f'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 17 ERR {error}',
        'GP_U_LAND_GROUND_READY t=0.736 window=0.512',
        f'WEBEEBLOCKS_RUNTIME_V2 RESPONSE {FORCED_ID} OK',
        f'A7_V5_RX 192 19 RESET 1 {EPOCH}', f'A7_V5_RX 768 20 RESET 1 {EPOCH}',
    ]
    wwi += ['A7_V5_WWI > WEBEEBLOCKS_RUNTIME_V2 REQUEST 19 RESET',
            'A7_V5_WWI < WEBEEBLOCKS_RUNTIME_V2 RESPONSE 19 ERR TIME_LIMIT',
            f'A7_V5_WWI < WEBEEBLOCKS_RUNTIME_V2 RESPONSE {FORCED_ID} OK',
            'A7_V5_WWI > WEBEEBLOCKS_RUNTIME_V2 REQUEST 20 RESET',
            'A7_V5_WWI < WEBEEBLOCKS_RUNTIME_V2 RESPONSE 20 OK']
    for ms in range(96, 737, 32):
        request = FORCED_ID if ms >= transfer else -1 if ms == 128 else 17
        contact = 224 if ms >= 224 else 96 if ms == 96 else -1000
        journal.append(
            f'A7_V5_CYCLE {ms} 6 {request} 1 {int(ms < 736)} 1 {int(contact >= 0)} '
            f'{contact} 96 {max(160, transfer)} 0 0 0 0')
    for ms in range(64, 801, 8):
        floor = ms == 96 or ms >= 200
        records.append(dict(event='ODE', ms=ms, floor=floor, stable=floor,
                            contacts=[{'point': [0, 0, 0]}] if floor else [],
                            velocity=[0, 0, .01],
                            attempt=1 if ms <= 768 else 2,
                            epoch=EPOCH if ms <= 768 else READY_EPOCH,
                            phase='active' if ms <= 768 else 'ready'))
    return ('\n'.join(journal) + '\n', '\n'.join(map(json.dumps, records)),
            '\n'.join(wwi) + '\n')


def fixture_8ms(case):
    # Synthetic parser-only witness, not a simulated flight.
    journal, ode, wwi = fixture(case)
    journal = '\n'.join(line for line in journal.splitlines()
                        if not line.startswith('A7_V5_CYCLE ')) + '\n'
    journal = 'GP_ROUTE_CONTROL_TIMING physics_ms=8 control_ms=8 range_ms=32\n' + journal
    if case == 'stop':
        journal = journal.replace('A7_V5_RX 128', 'A7_V5_RX 112').replace(
            'A7_V5_STOP_APPLIED 128', 'A7_V5_STOP_APPLIED 112').replace(
            'time_ms=160 command=LAND', 'time_ms=120 command=LAND')
        transfer = 120
    else:
        journal = journal.replace(f'A7_V5_ALIVE 96 1 {EPOCH} 56 88 {ALIVE}88',
                                  f'A7_V5_ALIVE 104 1 {EPOCH} 88 96 {ALIVE}96').replace(
            f'A7_V5_ALIVE 128 1 {EPOCH} 88 -1', f'A7_V5_ALIVE 112 1 {EPOCH} 96 -1').replace(
            'A7_V5_LIVENESS_GUARD 128', 'A7_V5_LIVENESS_GUARD 112').replace(
            'time_ms=128 command=LAND', 'time_ms=112 command=LAND')
        transfer = 112
    for ms in range(96, 737, 8):
        request = FORCED_ID if ms >= transfer else -1 if case == 'stop' and ms == 112 else 17
        contact = 224 if ms >= 224 else 96 if ms == 96 else -1000
        journal += (f'A7_V5_CYCLE {ms} 6 {request} 1 {int(ms < 736)} 1 '
                    f'{int(contact >= 0)} {contact} 96 160 0 0 0 0\n')
    return journal, ode, wwi


class ReboundTraceOracleTest(unittest.TestCase):
    def test_8ms_requires_every_motor_cycle(self):
        for case in ('stop', 'liveness'):
            journal, ode, wwi = fixture_8ms(case)
            self.assertEqual(verify(case, journal, ode, wwi, control_ms=8)['control_ms'], 8)
            with self.assertRaisesRegex(RuntimeError, 'period does not match'):
                verify(case, journal, ode, wwi, control_ms=32)
            missing = '\n'.join(line for line in journal.splitlines()
                                if not line.startswith('A7_V5_CYCLE 136 ')) + '\n'
            with self.assertRaisesRegex(RuntimeError, 'missing 8-ms motor sample'):
                verify(case, missing, ode, wwi, control_ms=8)
            pulse = journal.replace(
                f'A7_V5_CYCLE 136 6 {FORCED_ID} 1 1 1 0 -1000 96 160 0 0 0 0',
                f'A7_V5_CYCLE 136 6 {FORCED_ID} 1 1 1 0 -1000 96 160 0 0 0 .1')
            self.assertNotEqual(pulse, journal)
            with self.assertRaisesRegex(RuntimeError, 'motor cutoff'):
                verify(case, pulse, ode, wwi, control_ms=8)

    def test_8ms_period_is_bound_to_compiled_source_not_trace_density(self):
        import hashlib
        from tools.ci.a7_native_rebound import archived_control_period
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            source = b'  const int step = 8; /* experimental */\n'
            (out / 'runtime_u.c').write_bytes(source)
            (out / 'identity.json').write_text(json.dumps(
                {'sha256': {'runtime_u.c': hashlib.sha256(source).hexdigest()}}))
            journal, _, _ = fixture_8ms('stop')
            self.assertEqual(archived_control_period(out, journal), 8)
            with self.assertRaisesRegex(RuntimeError, 'startup timing'):
                archived_control_period(out, journal.replace('control_ms=8', 'control_ms=32'))
            (out / 'runtime_u.c').write_bytes(source.replace(b'8;', b'32;'))
            with self.assertRaisesRegex(RuntimeError, 'digest mismatch'):
                archived_control_period(out, journal)

    def test_archive_period_projects_only_the_exact_route_profile(self):
        import hashlib
        from tools.ci.a7_native_rebound import archived_control_period
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            prepare(out, legacy_worlds=False, route_observations=True)
            generated = (out / 'runtime_u.c').read_text()
            source = instrument_pilot(generated).encode('utf-8')
            journal, _, _ = fixture_8ms('stop')

            def save(content):
                (out / 'runtime_u.c').write_bytes(content)
                (out / 'identity.json').write_text(json.dumps(
                    {'sha256': {'runtime_u.c': hashlib.sha256(content).hexdigest()}}))

            save(source)
            self.assertEqual(archived_control_period(out, journal), 8)
            for bad_journal in ('', journal.replace('control_ms=8', 'control_ms=32'),
                                journal + 'GP_ROUTE_CONTROL_TIMING physics_ms=8 control_ms=8 range_ms=32\n'):
                with self.subTest(journal=bad_journal), self.assertRaisesRegex(RuntimeError, 'startup timing'):
                    archived_control_period(out, bad_journal)

            prefix = (b'#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n'
                      b'#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n')
            middle = b'#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)'
            self.assertTrue(source.startswith(prefix))
            # Each expected chain must be unique; a further valid chain is
            # not a duplicate #elif within another chain.
            anchors = (
                b'  const int range_step = 32; /* Preserve range acquisition. */\n' + middle,
                b'      wb_gyro_get_sampling_period(gyro) == step &&\n' + middle,
                b'          printf("GP_U_A7_RETREAT t=%.9f x=%.9f y=%.9f target_x=%.9f target_y=%.9f\\n",\n                 now, x, y, target_x, target_y);\n          fflush(stdout);\n        }\n      }\n' + middle,
                b'      gp_land_contact_since = -1.0;\n' + middle,
                b'            land_touchdown && gp_land_contact_since >= 0.0 && now - gp_land_contact_since >= STOP_WINDOW && gp_ground_since >= 0.0 && now - gp_ground_since >= STOP_WINDOW) {\n' + middle,
            )
            self.assertEqual(source.count(middle), len(anchors))
            guard_mutations = []
            for anchor in anchors:
                self.assertEqual(source.count(anchor), 1)
                for invalid in (b'#elif defined(UNKNOWN)', middle + b'\n' + middle,
                                b'#else\n' + middle):
                    guard_mutations.append(source.replace(
                        anchor, anchor.replace(middle, invalid, 1), 1))
            self.assertEqual(len(set(guard_mutations)), 3 * len(anchors))
            for changed in (
                source[len(prefix):],
                source.replace(prefix, prefix.replace(b'ROUTE_COMPOSITION 1', b'ROUTE_COMPOSITION 0'), 1),
                source.replace(prefix, b'#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n', 1),
                source.replace(prefix, prefix + b'#undef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n', 1),
                *guard_mutations,
                source.replace(b'  const int step = 8;', b'  const int step = 8;\n  const int step = 32;', 1),
                source.replace(b'  const int step = 8;', b'  const int step = 8;\n  const int step = 16;', 1),
                source.replace(b'  const int step = 8;', b'  const int step = 16;', 1),
            ):
                self.assertNotEqual(changed, source)
                save(changed)
                with self.subTest(changed=changed[:100]), self.assertRaisesRegex(RuntimeError, 'control (profile|period)'):
                    archived_control_period(out, journal)

            # Previous native format had the same prefix but a single 8-ms
            # declaration in the U branch. Older composed archives had no guards.
            old_native = prefix + (b'#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n'
                                   b'  const int step = 8;\n#else\n'
                                   b'  const int step = (int)wb_robot_get_basic_time_step();\n#endif\n')
            for historical in (old_native, b'  const int step = 8;\n'):
                save(historical)
                self.assertEqual(archived_control_period(out, journal), 8)
            save(b'  const int step = 32;\n')
            self.assertEqual(archived_control_period(out, ''), 32)
            with self.assertRaisesRegex(RuntimeError, 'startup timing'):
                archived_control_period(out, journal)
            save(b'#ifdef UNKNOWN\n  const int step = 8;\n#endif\n')
            with self.assertRaisesRegex(RuntimeError, 'control profile'):
                archived_control_period(out, journal)

    def test_isolated_internal_pilot_keeps_webots_qt_loader_config(self):
        def link_controller(command, **kwargs):
            self.assertIn('C_SOURCES=build/runtime_u.c ../crazyflie_square/pid_controller.c', command)
            self.assertIn('GP_DEADLINE_SOURCE=build/rebound_deadline.cpp', command)
            flight = Path(command[2])
            self.assertIn('A7_V5_CYCLE', (flight / 'build/runtime_u.c').read_text())
            binary = flight / flight.name
            binary.touch()
            binary.chmod(0o755)

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            out = folder / 'archive'
            out.mkdir()
            with patch('tools.ci.a7_native_rebound.subprocess.run', side_effect=link_controller):
                paths = build_project(folder, out, folder, {})
            flight = paths['grand_prix_route_flight'].parent
            expected = ROOT / 'controllers/grand_prix_route_flight/runtime.ini'
            self.assertEqual((flight / 'runtime.ini').read_bytes(), expected.read_bytes())

    def test_composes_only_in_the_experiment_build(self):
        with tempfile.TemporaryDirectory() as directory:
            prepare(directory, legacy_worlds=False, route_observations=True)
            runtime = (Path(directory) / 'runtime_u.c').read_text()
        self.assertNotIn('A7_V5_CYCLE', runtime)
        self.assertEqual(instrument_pilot(runtime).count('A7_V5_CYCLE'), 2)
        deadline = Path('controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp').read_text()
        self.assertIn('A7_V5_LIVENESS_GUARD', instrument_deadline(deadline))

    def test_both_causal_chains_are_required(self):
        self.assertEqual(verify('stop', *fixture('stop'))['transfer_ms'], 160)
        self.assertEqual(verify('liveness', *fixture('liveness'))['transfer_ms'], 128)
        journal, ode, wwi = fixture('stop')
        with self.assertRaisesRegex(ReboundUnproven, 'escaped the first'):
            verify('stop', journal.replace('A7_V5_STOP_APPLIED 128', 'A7_V5_STOP_APPLIED 200'),
                   ode, wwi)
        with self.assertRaisesRegex(ReboundUnproven, 'transfer did not occur'):
            verify('stop', journal.replace('time_ms=160 command=LAND', 'time_ms=224 command=LAND'),
                   ode, wwi)
        journal, ode, wwi = fixture('liveness')
        with self.assertRaisesRegex(ReboundUnproven, 'native read of withdrawn ALIVE'):
            verify('liveness', journal.replace('<empty>', ALIVE + '120'), ode, wwi)
        with self.assertRaisesRegex(RuntimeError, 'received STOP'):
            verify('liveness', journal + f'A7_V5_RX 128 18 STOP 1 {EPOCH}\n', ode, wwi)

    def test_no_pass_on_motor_contact_or_reset_regressions(self):
        journal, ode, wwi = fixture('stop')
        with self.assertRaisesRegex(RuntimeError, 'motor cutoff'):
            verify('stop', journal.replace(CYCLE, CYCLE[:-1] + '.1'), ode, wwi)
        with self.assertRaisesRegex(RuntimeError, 'motor cutoff or latch'):
            verify('stop', journal.replace(CYCLE, CYCLE.replace(' 1 1 1 1 ', ' 0 1 1 1 ')), ode, wwi)
        with self.assertRaisesRegex(ReboundUnproven, 'continuous 8-ms physics'):
            verify('stop', journal, '\n'.join(line for line in ode.splitlines()
                                               if '"ms": 504' not in line), wwi)
        with self.assertRaisesRegex(RuntimeError, 'stability'):
            verify('stop', journal.replace(' 224 96 160 ', ' 224 96 320 '), ode, wwi)
        with self.assertRaisesRegex(RuntimeError, 'RESET requests do not straddle'):
            verify('stop', journal.replace('192 19 RESET', '768 19 RESET'), ode, wwi)

    def test_disconnection_only_suppresses_alive(self):
        class TraceField:
            def __init__(self):
                self.writes = []

            def setSFString(self, value):
                self.writes.append(value)

        field = TraceField()
        events = []
        publication = AliveDisconnection(field, lambda *args, **data: events.append((args, data)))
        publication.setSFString('GP_ROUTE_READY_V1')
        publication.setSFString(ALIVE + '96')
        publication.cut_at = 104
        publication.setSFString(ALIVE + '104')
        publication.setSFString(ALIVE + '112')
        publication.setSFString('GP_ROUTE_TERMINAL_V1')
        self.assertEqual(field.writes, ['GP_ROUTE_READY_V1', ALIVE + '96', '', 'GP_ROUTE_TERMINAL_V1'])
        self.assertEqual(events, [(('ALIVE_REVOKED', 104),
                                   {'previous': ALIVE + '96', 'withheld': ALIVE + '104'})])
