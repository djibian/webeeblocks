#!/usr/bin/env python3
"""Falsify private-core routing, restoration and post-mortem boundaries."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import tools.ci.run_grand_prix_u_core_capture as capture


class CoreCaptureTests(unittest.TestCase):
    def backtrace(self, core, binary, output):
        with tempfile.TemporaryDirectory(prefix='gp-u-sysroot-', dir='/tmp') as tmp:
            with patch.object(capture, 'debugger_image', return_value='pinned-test-image'):
                return capture.container_backtrace(core, binary, output, Path(tmp))

    def test_no_capture_preserves_original_docker_arguments(self):
        self.assertEqual(capture.core_mount(None), [])
        self.assertEqual(capture.core_mount(''), [])

    def test_private_mount_and_symlink_rejection(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            options = capture.core_mount(tmp)
            self.assertEqual(options, ['--ulimit', 'core=1073741824', '-v', tmp+':'+tmp])
            Path(tmp, 'alias').symlink_to(tmp, target_is_directory=True)
            with self.assertRaises(ValueError):
                capture.core_mount(str(Path(tmp, 'alias')))
            os.chmod(tmp, 0o755)
            with self.assertRaises(ValueError):
                capture.core_mount(tmp)

    @contextmanager
    def fake_kernel(self, directory):
        pattern = Path(directory) / 'pattern'
        pattern.write_text('|original-handler')
        with (patch.object(capture, 'PATTERN_FILE', pattern),
              patch.object(capture, 'set_pattern', side_effect=pattern.write_text),
              patch.dict(os.environ, GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted')):
            yield pattern

    def test_restore_on_exception_and_interruption(self):
        for error in (RuntimeError('subject failed'), InterruptedError('TERM')):
            with self.subTest(error=error), tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
                record = {}
                with self.fake_kernel(tmp) as pattern:
                    with self.assertRaises(type(error)):
                        with capture.kernel_capture(Path(tmp), record):
                            self.assertIn('core.%e.%p.%t', pattern.read_text())
                            raise error
                    self.assertEqual(pattern.read_text(), '|original-handler')
                    self.assertTrue(record['restored'])

    def test_unknown_pattern_is_not_overwritten(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            record = {}
            with self.fake_kernel(tmp) as pattern:
                with self.assertRaisesRegex(RuntimeError, 'changed externally'):
                    with capture.kernel_capture(Path(tmp), record):
                        pattern.write_text('|external-handler')
                self.assertEqual(pattern.read_text(), '|external-handler')
                self.assertFalse(record['restored'])

    def test_ambiguous_setting_failure_still_restores_observed_write(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            record = {}
            with self.fake_kernel(tmp) as pattern:
                def ambiguous(value):
                    pattern.write_text(value)
                    if value != '|original-handler':
                        raise subprocess.TimeoutExpired('sysctl', 10)
                with patch.object(capture, 'set_pattern', side_effect=ambiguous):
                    with self.assertRaises(subprocess.TimeoutExpired):
                        with capture.kernel_capture(Path(tmp), record):
                            self.fail('unestablished route was used')
                self.assertEqual(pattern.read_text(), '|original-handler')

    def test_refuses_self_hosted_runner_before_sysctl(self):
        with patch.dict(os.environ, GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='self-hosted'), \
                patch.object(capture, 'set_pattern') as setter:
            with self.assertRaisesRegex(RuntimeError, 'disposable'):
                with capture.kernel_capture(Path('/tmp/unused'), {}):
                    self.fail('self-hosted route was used')
            setter.assert_not_called()

    def test_core_inventory_refuses_symlinks_and_foreign_executables(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            path = Path(tmp)
            good = path / 'core.webots-bin.123.456'
            good.write_bytes(b'ELF fixture')
            (path/'core.other.123.456').write_bytes(b'other')
            (path/'core.webots-bin.124.456').symlink_to(good)
            self.assertEqual(capture.cores(path, 'webots-bin'), [good])
            good.write_bytes(b'')
            with self.assertRaisesRegex(RuntimeError, 'empty'):
                capture.cores(path, 'webots-bin')

    def test_inventory_records_empty_oversized_and_process_phase_without_waiver(self):
        # No kernel routing, Docker, debugger, native pilot or raw core reads.
        # Small fixtures stand in for a 1-GiB core by temporarily reducing
        # only the test's limit; production CORE_LIMIT stays unchanged.
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            root = Path(tmp)
            good = root / 'core.webots-bin.10.100'
            empty = root / 'core.webots-bin.11.101'
            oversized = root / 'core.webots-bin.12.102'
            linked = root / 'core.webots-bin.13.103'
            good.write_bytes(b'fixture')
            empty.write_bytes(b'')
            oversized.write_bytes(b'oversized!')
            linked.symlink_to(good)
            (root / 'core.unrelated.10.100').write_bytes(b'ignored')
            with (patch.object(capture, 'CORE_LIMIT', 8),
                  patch.object(capture, 'attribute',
                               return_value={'phase': 'AFTER_READY',
                                             'trial': 'test-only'})):
                inventory = capture.inventory_native_cores(root, 'webots-bin')
                self.assertEqual(
                    [(item['pid'], item['size_bytes'], item['size_policy'])
                     for item in inventory],
                    [(10, 7, 'IN_BOUNDS'), (11, 0, 'EMPTY'),
                     (12, 10, 'OVERSIZED'), (13, None, 'UNTRUSTED')])
                self.assertEqual(inventory[0]['attribution']['phase'],
                                 'AFTER_READY')
                self.assertEqual(inventory[1]['attribution']['phase'],
                                 'AFTER_READY')
                self.assertEqual(inventory[2]['attribution']['phase'],
                                 'AFTER_READY')
                # The instrumentation must not make the previous strict
                # rejection of a zero/oversize real core disappear.
                with self.assertRaisesRegex(RuntimeError, 'empty or oversized'):
                    capture.cores(root, 'webots-bin')

    def test_host_records_native_inventory_before_strict_core_validation(self):
        source = (Path(__file__).resolve().parent /
                  'run_grand_prix_u_core_capture.py').read_text()
        a = source.index("record['native_core_inventory'] = inventory_native_cores(")
        b = source.index("found = cores(directory, 'webots-bin')", a)
        self.assertLess(a, b)
        self.assertIn('raw_core_uploaded=False', source)

    def test_debugger_refuses_mutated_original_sysroot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            binary, core, output = path/'binary', path/'core', path/'out'
            binary.write_bytes(b'exact binary'); core.write_bytes(b'fake core')
            original_snapshot = capture.snapshot_inputs
            def snapshot(root):
                manifest = original_snapshot(binary, root)
                (root / binary.relative_to('/')).write_bytes(b'corrupted')
                return manifest
            with (patch.object(capture, 'LIBRARY_ROOTS', ()),
                  patch.object(capture, 'load_snapshot', side_effect=snapshot),
                  patch.object(capture, 'debugger_identity', return_value=('gdb', {})),
                  patch.object(capture.subprocess, 'run') as called):
                self.assertEqual(self.backtrace(core, binary, output), 1)
            called.assert_not_called()  # corrupt export must never reach GDB
            self.assertFalse(output.with_suffix('.txt').exists())
            self.assertEqual(json.loads(output.with_suffix('.json').read_text())['status'], 'UNPROVEN')

    def test_stack_has_no_frame_arguments_or_auto_loaded_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            binary, core, output = path/'binary', path/'core', path/'out'
            binary.write_bytes(b'exact binary'); core.write_bytes(b'fake core')
            def run(command, **kwargs):
                if command[0] == 'gdb':
                    self.assertIn('set print frame-arguments none', command)
                    self.assertIn('set auto-load off', command)
                    self.assertIn('set auto-load libthread-db on', command)
                    self.assertLess(command.index('set auto-load off'),
                                    command.index('set auto-load libthread-db on'))
                    path_setting = next(x for x in command if x.startswith('set auto-load safe-path '))
                    self.assertTrue(path_setting.startswith('set auto-load safe-path /tmp/gp-u-sysroot-'))
                    self.assertEqual(path_setting.count(':'), 1)
                    self.assertNotIn('*', path_setting)
                    self.assertEqual(command[command.index('set auto-load libthread-db on')-1], '-iex')
                    self.assertIn('set debuginfod enabled off', command)
                    self.assertEqual(command[command.index('set print frame-arguments none')-1], '-iex')
                    self.assertEqual(command[command.index('set print entry-values no')-1], '-iex')
                    self.assertTrue(any(x.startswith('set libthread-db-search-path /tmp/gp-u-sysroot-') for x in command))
                    self.assertLess(command.index('bt 24'), command.index('thread apply all bt 24'))
                    self.assertNotIn('full', command)
                    self.assertIn('set sysroot ', ' '.join(command))
                    self.assertIn('set debug-file-directory ', ' '.join(command))
                    self.assertNotEqual(Path(command[-2]), binary)
                    self.assertEqual(Path(command[-2]).read_bytes(), b'exact binary')
                    kwargs['stdout'].write(b'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash ()\nWBB_PRIMARY_END\n' + b'x'*70000)
                else:
                    self.fail('unexpected command: ' + repr(command))
                return subprocess.CompletedProcess(command, 0)
            def snapshot(root):
                manifest = capture.snapshot_inputs(binary, root)
                binary.write_bytes(b'changed original after export')
                return manifest
            with (patch.object(capture, 'LIBRARY_ROOTS', ()),
                  patch.object(capture, 'load_snapshot', side_effect=snapshot),
                  patch.object(capture, 'debugger_identity', return_value=('gdb', {})),
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(self.backtrace(core, binary, output), 0)
            self.assertEqual(output.with_suffix('.txt').stat().st_size, capture.TEXT_LIMIT)
            self.assertTrue(json.loads(output.with_suffix('.json').read_text())['text_truncated'])

    def test_thread_helper_warning_refuses_a_seemingly_complete_primary_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            binary, core, output = path/'binary', path/'core', path/'out'
            binary.write_bytes(b'fixture'); core.write_bytes(b'fixture')
            def run(command, **kwargs):
                if command[0] == 'gdb':
                    kwargs['stdout'].write(
                        b'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash ()\nWBB_PRIMARY_END\n'
                        b'warning: Unable to find libthread_db matching inferior'
                        b"'s thread library, thread debugging will not be available\n")
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture, 'LIBRARY_ROOTS', ()),
                  patch.object(capture, 'load_snapshot',
                               side_effect=lambda root: capture.snapshot_inputs(binary, root)),
                  patch.object(capture, 'debugger_identity', return_value=('gdb', {})),
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(self.backtrace(core, binary, output), 1)
            result = json.loads(output.with_suffix('.json').read_text())
            self.assertTrue(result['primary_stack_complete'])
            self.assertTrue(result['stack_incomplete'])
            self.assertEqual(result['status'], 'UNPROVEN')

    def test_worker_frame_cannot_qualify_missing_primary_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            binary, core, output = path/'binary', path/'core', path/'out'
            binary.write_bytes(b'fixture'); core.write_bytes(b'fixture')
            def run(command, **kwargs):
                if command[0] == 'gdb':
                    kwargs['stdout'].write(b'#0 worker ()\n' + b'x'*70000 +
                        b'WBB_PRIMARY_BEGIN\n#0 actual_fault ()\nWBB_PRIMARY_END\n')
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture, 'LIBRARY_ROOTS', ()),
                  patch.object(capture, 'load_snapshot',
                               side_effect=lambda root: capture.snapshot_inputs(binary, root)),
                  patch.object(capture, 'debugger_identity', return_value=('gdb', {})),
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(self.backtrace(core, binary, output), 1)
            result = json.loads(output.with_suffix('.json').read_text())
            self.assertEqual(result['status'], 'UNPROVEN')
            self.assertFalse(result['primary_stack_complete'])

    def test_export_runs_offline_in_exact_image_and_retires(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            directory = Path(tmp)
            core, binary, root = directory/'core', directory/'binary', directory/'sysroot'
            root.mkdir()
            manifest = {'binary': 'a'*64}
            def run(command, **kwargs):
                self.assertEqual(command[:3], ['docker', 'run', '--rm'])
                self.assertIn('--network', command)
                self.assertEqual(command[command.index('--network')+1], 'none')
                self.assertIn(capture.IMAGE, command)
                self.assertIn(f'{directory}:{directory}:ro', command)
                self.assertIn(f'{root}:{root}', command)
                self.assertEqual(command[-3:], ['--container-snapshot', str(binary), str(root)])
                self.assertEqual(kwargs['timeout'], 180)
                capture.write_json(root/'manifest.json', manifest)
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture.subprocess, 'run', side_effect=run) as called,
                  patch.object(capture, 'retire_container') as retired):
                self.assertEqual(capture.export_snapshot(core, binary, root), manifest)
            called.assert_called_once()
            retired.assert_called_once()

    def test_debugger_image_must_be_distinct_immutable_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp)/'image.txt'
            with patch.object(capture, 'DEBUGGER_REF', ref):
                for invalid in ('ghcr.io/djibian/webeeblocks-qt665-r2025a:latest',
                                capture.IMAGE, 'ghcr.io/other/debugger@sha256:'+'a'*64):
                    ref.write_text(invalid)
                    with self.assertRaisesRegex(RuntimeError, 'exact distinct'):
                        capture.debugger_image()
                value = 'ghcr.io/djibian/webeeblocks-qt665-r2025a@sha256:'+'a'*64
                ref.write_text(value + '\n')
                self.assertEqual(capture.debugger_image(), value)

    def test_analysis_uses_read_only_original_sysroot_and_offline_debugger(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            directory = Path(tmp)
            core, binary = directory/'core', directory/'binary'
            commands = []
            def run(command, **kwargs):
                commands.append(command)
                if command[1] == 'run':
                    self.assertEqual(command[command.index('--network')+1], 'none')
                    self.assertEqual(command[command.index('--pull')+1], 'never')
                    self.assertIn(f'{directory}:{directory}:ro', command)
                    root = command[-1]
                    self.assertIn(f'{root}:{root}:ro', command)
                    self.assertIn('--container-backtrace', command)
                    self.assertIn('pinned-test-image', command)
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture, 'debugger_image', return_value='pinned-test-image'),
                  patch.object(capture, 'export_snapshot') as exported,
                  patch.object(capture, 'retire_container') as retired,
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(capture.analyse(core, binary, 'core-capture-preflight'), 0)
            self.assertEqual(commands[0], ['docker', 'pull', 'pinned-test-image'])
            self.assertEqual(len(commands), 2)
            exported.assert_called_once()
            retired.assert_called_once()

    def test_runner_helper_fallback_is_not_a_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            binary, core, output = path/'binary', path/'core', path/'out'
            binary.write_bytes(b'fixture'); core.write_bytes(b'fixture')
            def run(command, **kwargs):
                kwargs['stdout'].write(
                    b'[Thread debugging using libthread_db enabled]\n'
                    b'Using host libthread_db library "/lib/x86_64-linux-gnu/libthread_db.so.1".\n'
                    b'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash ()\nWBB_PRIMARY_END\n')
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture, 'LIBRARY_ROOTS', ()),
                  patch.object(capture, 'load_snapshot',
                               side_effect=lambda root: capture.snapshot_inputs(binary, root)),
                  patch.object(capture, 'debugger_identity', return_value=('gdb', {})),
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(self.backtrace(core, binary, output), 1)
            result = json.loads(output.with_suffix('.json').read_text())
            self.assertFalse(result['thread_helper_verified'])
            self.assertTrue(result['stack_incomplete'])

    def test_absolute_library_symlink_becomes_verified_original_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            libs, saved = directory/'libraries', directory/'saved'
            libs.mkdir(); saved.mkdir()
            original, link = libs/'libfixture.so.1', libs/'libfixture.so'
            original.write_bytes(b'\x7fELF original library')
            link.symlink_to(original)
            binary = directory/'binary'
            binary.write_bytes(b'original binary')
            with patch.object(capture, 'LIBRARY_ROOTS', (libs,)):
                manifest = capture.snapshot_inputs(binary, saved)
            copied = saved/link.relative_to('/')
            self.assertFalse(copied.is_symlink())
            original.write_bytes(b'changed library')
            capture.verify_snapshot(saved, manifest)
            self.assertEqual(copied.read_bytes(), b'\x7fELF original library')
            copied.write_bytes(b'changed snapshot')
            with self.assertRaisesRegex(RuntimeError, 'sysroot changed'):
                capture.verify_snapshot(saved, manifest)

    def test_thread_stack_proof_requires_distinct_real_thread_frames(self):
        diagnostic = ('[Thread debugging using libthread_db enabled]\n'
                      'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash\n'
                      'WBB_PRIMARY_END\n'
                      'Thread 2 (LWP 2):\n#0 wbb_worker_wait\n'
                      'Thread 1 (LWP 1):\n#0 wbb_expected_crash\n')
        self.assertTrue(capture.control_threads_verified(diagnostic))
        negatives = (
            diagnostic.replace('#0 wbb_worker_wait',
                               'warning: wbb_worker_wait symbol unavailable'),
            diagnostic.replace('Thread 2 (LWP 2):\n#0 wbb_worker_wait',
                               'Thread 2 (LWP 2):\n#0 something_else\n'
                               'Thread 1 (LWP 1):\n#1 wbb_worker_wait'),
            diagnostic.replace('Thread 1 (LWP 1):\n#0 wbb_expected_crash',
                               'Thread 1 (LWP 1):\n#0 something_else'),
            diagnostic.replace('[Thread debugging using libthread_db enabled]', ''),
            diagnostic.replace('WBB_PRIMARY_BEGIN', 'WBB_UNKNOWN_BEGIN'),
        )
        for broken in negatives:
            with self.subTest(broken=broken):
                self.assertFalse(capture.control_threads_verified(broken))

    def test_threaded_control_preflight_builds_one_synchronized_pthread_probe(self):
        with tempfile.TemporaryDirectory(prefix='gp-u-core-', dir='/tmp') as tmp:
            directory = Path(tmp)
            commands = []
            def run(command, **kwargs):
                commands.append(command)
                if command[0] == 'docker':
                    (directory/'core.gp-core-probe.123.456').write_bytes(b'core fixture')
                    return subprocess.CompletedProcess(command, 139)
                return subprocess.CompletedProcess(command, 0)
            with (patch.object(capture.subprocess, 'run', side_effect=run),
                  patch.object(capture, 'retire_container')):
                core, binary = capture.preflight(directory)
            self.assertEqual(core.name, 'core.gp-core-probe.123.456')
            self.assertEqual(binary, directory/'gp-core-probe')
            self.assertEqual(len(commands), 2)
            self.assertIn('-pthread', commands[0])
            self.assertEqual(commands[1][0:3], ['docker', 'run', '--rm'])
            self.assertEqual(commands[1].count('--cidfile'), 1)
            code = (directory/'probe.c').read_text()
            self.assertIn('pthread_create', code)
            self.assertIn('while (!worker_ready) pthread_cond_wait', code)
            self.assertIn('for (;;) pthread_cond_wait', code)
            self.assertIn('wbb_expected_crash();', code)

    def test_missing_secondary_stack_or_thread_helper_blocks_subject(self):
        positive = ('[Thread debugging using libthread_db enabled]\n'
                    '#0 wbb_expected_crash\nThread 2 (LWP 2):\n'
                    '#0 wbb_worker_wait\n')
        cases = (positive.replace('wbb_worker_wait', 'worker_unavailable'),
                 positive.replace('[Thread debugging using libthread_db enabled]', ''))
        for diagnostic in cases:
            with self.subTest(diagnostic=diagnostic), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)/'evidence'
                @contextmanager
                def route(directory, record):
                    yield
                def fake_probe(directory):
                    core = directory/'core.gp-core-probe.1.1'
                    core.write_bytes(b'core')
                    return core, directory/'gp-core-probe'
                def analyse(core, binary, label):
                    (out/(label+'.txt')).write_text(diagnostic)
                    return 0
                subject_invocations = []
                def run(command, **kwargs):
                    if command[0] == sys.executable:
                        subject_invocations.append(command)
                    return subprocess.CompletedProcess(command, 0)
                with (patch.object(capture, 'OUT', out),
                      patch.object(capture, 'kernel_capture', side_effect=route),
                      patch.object(capture, 'preflight', side_effect=fake_probe),
                      patch.object(capture, 'analyse', side_effect=analyse),
                      patch.object(capture.subprocess, 'run', side_effect=run)):
                    self.assertEqual(capture.host_main(), 1)
                self.assertEqual(subject_invocations, [])
                result = json.loads((out/'core-capture-host.json').read_text())
                self.assertEqual(result['status'], 'UNPROVEN')
                self.assertIn('multi-thread core', result['reason'])

    def test_native_failure_is_preserved_without_retry_even_with_a_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'evidence'
            @contextmanager
            def route(directory, record):
                record['restored'] = False
                try:
                    yield
                finally:
                    record['restored'] = True
            def preflight(directory):
                core, binary = directory/'core.gp-core-probe.1.1', directory/'gp-core-probe'
                core.write_bytes(b'core'); binary.write_bytes(b'binary')
                return core, binary
            subjects = []
            def run(command, **kwargs):
                if command[0] == sys.executable:
                    subjects.append(command)
                    directory = Path(kwargs['env']['WEBEEBLOCKS_GP_CORE_DIR'])
                    (directory/'core.webots-bin.2.2').write_bytes(b'native core')
                    return subprocess.CompletedProcess(command, 17)
                return subprocess.CompletedProcess(command, 0)
            def analyse(core, binary, label):
                if label == 'core-capture-preflight':
                    (out/(label+'.txt')).write_text(
                        '[Thread debugging using libthread_db enabled]\n'
                        'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash\nWBB_PRIMARY_END\n'
                        'Thread 2 (LWP 2):\n#0 wbb_worker_wait\n'
                        'Thread 1 (LWP 1):\n#0 wbb_expected_crash\n')
                return 0
            with (patch.object(capture, 'OUT', out),
                  patch.object(capture, 'kernel_capture', side_effect=route),
                  patch.object(capture, 'preflight', side_effect=preflight),
                  patch.object(capture, 'analyse', side_effect=analyse),
                  patch.object(capture.subprocess, 'run', side_effect=run)):
                self.assertEqual(capture.host_main(), 17)
            self.assertEqual(subjects, [[sys.executable, str(capture.ROOT/
                'tools/ci/run_grand_prix_u_prototype.py')]])
            record = json.loads((out/'core-capture-host.json').read_text())
            self.assertEqual(record['subject_returncode'], 17)
            self.assertEqual(record['native_core_count'], 1)
            self.assertTrue(record['restored'])
            self.assertFalse(record['raw_core_uploaded'])

    def test_native_core_inventory_vetoes_successful_subject_exit(self):
        # Real temporary inventory entries; no native crash or GDB is simulated
        # as actual evidence. The synthetic acquisition isolates host admission.
        cases = (
            ('none', 0, 0, 0, 0),
            ('foreign', 0, 0, 0, 0),
            ('regular', 0, 0, 1, 1),
            ('regular', 0, 1, 1, 1),
            ('empty', 0, 0, 1, 0),
            ('oversized', 0, 0, 1, 0),
            ('symlink', 0, 0, 1, 0),
            ('directory', 0, 0, 1, 0),
            ('regular', 17, 0, 17, 1),
            ('none', 17, 0, 17, 0),
        )
        for kind, subject_rc, gdb_rc, expected, backtraces in cases:
            with self.subTest(kind=kind, subject_rc=subject_rc, gdb_rc=gdb_rc), \
                    tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'evidence'
                @contextmanager
                def route(directory, record):
                    record['restored'] = False
                    try:
                        yield
                    finally:
                        record['restored'] = True
                def preflight(directory):
                    core = directory/'core.gp-core-probe.1.1'
                    core.write_bytes(b'core')
                    return core, directory/'gp-core-probe'
                subjects, analyses = [], []
                def run(command, **kwargs):
                    if command[0] == sys.executable:
                        subjects.append(command)
                        root = Path(kwargs['env']['WEBEEBLOCKS_GP_CORE_DIR'])
                        core = root/'core.webots-bin.2.2'
                        if kind == 'regular':
                            core.write_bytes(b'core')
                        elif kind == 'empty':
                            core.touch()
                        elif kind == 'oversized':
                            core.write_bytes(b'123456789')
                        elif kind == 'symlink':
                            target = root/'other'
                            target.write_bytes(b'core')
                            core.symlink_to(target)
                        elif kind == 'directory':
                            core.mkdir()
                        elif kind == 'foreign':
                            (root/'core.other.2.2').write_bytes(b'core')
                        return subprocess.CompletedProcess(command, subject_rc)
                    return subprocess.CompletedProcess(command, 0)
                def analyse(core, binary, label):
                    if label == 'core-capture-preflight':
                        (out/(label+'.txt')).write_text(
                            '[Thread debugging using libthread_db enabled]\n'
                            'WBB_PRIMARY_BEGIN\n#0 wbb_expected_crash\nWBB_PRIMARY_END\n'
                            'Thread 2 (LWP 2):\n#0 wbb_worker_wait\n'
                            'Thread 1 (LWP 1):\n#0 wbb_expected_crash\n')
                        return 0
                    analyses.append(label)
                    return gdb_rc
                with (patch.object(capture, 'OUT', out),
                      patch.object(capture, 'CORE_LIMIT', 8),
                      patch.object(capture, 'kernel_capture', side_effect=route),
                      patch.object(capture, 'preflight', side_effect=preflight),
                      patch.object(capture, 'analyse', side_effect=analyse),
                      patch.object(capture.subprocess, 'run', side_effect=run),
                      patch.object(capture, 'retire_container')):
                    self.assertEqual(capture.host_main(), expected)
                record = json.loads((out/'core-capture-host.json').read_text())
                self.assertEqual(len(subjects), 1)
                self.assertEqual(len(analyses), backtraces)
                self.assertEqual(record['subject_returncode'], subject_rc)
                self.assertEqual(bool(record['native_core_inventory']),
                                 kind not in ('none', 'foreign'))
                self.assertTrue(record['restored'])
                self.assertFalse(record['raw_core_uploaded'])
                if backtraces:
                    self.assertEqual(record['backtrace_returncode'], gdb_rc)

    def test_unknown_container_retirement_is_not_blindly_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            cid = Path(tmp)/'container.cid'
            cid.write_text('a'*64)
            observed = subprocess.CompletedProcess([], 1, '', 'Cannot connect to Docker')
            with patch.object(capture.subprocess, 'run', return_value=observed) as run:
                with self.assertRaisesRegex(RuntimeError, 'unproven'):
                    capture.retire_container(cid)
            self.assertEqual(run.call_count, 1)

    def test_native_runners_share_owned_container_retirement(self):
        from tools.ci import run_grand_prix_u_geometry as geometry
        from tools.ci import run_grand_prix_u_prototype as prototype
        self.assertIs(capture.retire_container, geometry.retire_container)
        self.assertIs(prototype.retire_container, geometry.retire_container)

    def test_owned_container_retirement_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            cid = Path(tmp)/'container.cid'
            identity = 'a'*64
            with patch.object(capture.subprocess, 'run') as run:
                capture.retire_container(cid)
                run.assert_not_called()
                cid.write_text('invalid')
                with self.assertRaisesRegex(RuntimeError, 'identity'):
                    capture.retire_container(cid)
                run.assert_not_called()
            cid.write_text(identity)
            for code, stdout, stderr, refused in (
                (0, 'false\n', '', False),
                (1, '', 'Error: No such object: ' + identity, False),
                (1, '', 'Error: No such container: ' + identity, False),
                (0, 'unknown\n', '', True),
                (1, '', 'Cannot connect to Docker', True),
            ):
                with self.subTest(code=code, stdout=stdout, stderr=stderr), \
                        patch.object(capture.subprocess, 'run', return_value=
                            subprocess.CompletedProcess([], code, stdout, stderr)) as run:
                    if refused:
                        with self.assertRaises(RuntimeError):
                            capture.retire_container(cid)
                    else:
                        capture.retire_container(cid)
                    run.assert_called_once_with(
                        ['docker', 'inspect', '--format', '{{.State.Running}}', identity],
                        capture_output=True, text=True, timeout=10, check=False)
            running = subprocess.CompletedProcess([], 0, 'true\n', '')
            for stop_result in (subprocess.CompletedProcess([], 0),
                                subprocess.CalledProcessError(1, ['docker', 'stop'])):
                with self.subTest(stop_result=stop_result), \
                        patch.object(capture.subprocess, 'run',
                            side_effect=[running, stop_result]) as run:
                    if isinstance(stop_result, Exception):
                        with self.assertRaises(subprocess.CalledProcessError):
                            capture.retire_container(cid)
                    else:
                        capture.retire_container(cid)
                    self.assertEqual(run.call_count, 2)
                    run.assert_called_with(['docker', 'stop', '--time', '5', identity],
                                           stdout=subprocess.DEVNULL, check=True, timeout=20)

    def test_post_ready_core_is_not_attributed_to_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            trial = out/'witness'
            trial.mkdir()
            capture.write_json(trial/'startup-ready.json', dict(sequence_index=14,
                process_samples=[dict(processes=[dict(pid=811, comm='webots-bin')])]))
            core = Path('/tmp/core.webots-bin.811.12345')
            with patch.object(capture, 'OUT', out):
                self.assertEqual(capture.attribute(core)['phase'], 'AFTER_READY')
                capture.write_json(trial/'startup-failure.json', dict(sequence_index=14,
                    core=dict(native_sigsegv_pids_in_log=[811])))
                self.assertEqual(capture.attribute(core)['phase'], 'BEFORE_READY')


    def test_startup_abort_attribution_and_ambiguous_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            trial = out/'timeout'
            trial.mkdir()
            core = Path('/tmp/core.webots-bin.330.1795864183')
            evidence = dict(sequence_index=2,
                core=dict(native_sigsegv_pids_in_log=[],
                          native_sigabrt_pids_in_log=[330]))
            capture.write_json(trial/'startup-failure.json', evidence)
            with patch.object(capture, 'OUT', out):
                self.assertEqual(capture.attribute(core),
                    dict(trial='timeout', phase='BEFORE_READY', sequence_index=2))
                self.assertEqual(capture.attribute(Path('/tmp/core.webots-bin.331.1795864183')),
                    dict(phase='UNPROVEN', matches=0))
                other = out/'another'
                other.mkdir()
                capture.write_json(other/'startup-failure.json', evidence)
                self.assertEqual(capture.attribute(core), dict(phase='UNPROVEN', matches=2))


if __name__ == '__main__':
    unittest.main()
