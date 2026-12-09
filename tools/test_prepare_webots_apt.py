#!/usr/bin/env python3
"""Host-only adversarial contracts for the software-rendering APT isolation."""
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from prepare_webots_apt import main, prepare, refresh_index


class AptSourceIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'sources.list.d').mkdir()
        self.main = self.root / 'sources.list'
        self.main.write_text('deb http://archive.ubuntu.com/ubuntu jammy main\n')
        self.cuda = self.root / 'sources.list.d/cuda.list'
        self.cuda.write_text('deb [signed-by=/etc/apt/keyrings/cuda.gpg] https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/ /\n')

    def test_exact_cuda_removed_and_other_sources_byte_identical(self):
        before = self.main.read_bytes()
        changes = prepare(self.root, software_rendering=True)
        self.assertEqual(len(changes), 1)
        self.assertEqual(self.main.read_bytes(), before)
        self.assertTrue(self.cuda.read_text().startswith('# WEBEEBLOCKS_SOFTWARE_RENDERING_ONLY deb '))
        self.assertEqual(prepare(self.root, software_rendering=True), [])

    def test_no_gpu_flag_refuses_without_modification(self):
        before = self.cuda.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'software rendering'):
            prepare(self.root, software_rendering=False)
        self.assertEqual(self.cuda.read_bytes(), before)

    def test_unrecognized_cuda_entry_refuses_atomically(self):
        unrelated = self.root / 'sources.list.d/z-ambiguous.list'
        unrelated.write_text('deb https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/ /\n')
        before = self.cuda.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'unexpected NVIDIA'):
            prepare(self.root, software_rendering=True)
        self.assertEqual(self.cuda.read_bytes(), before)

    def test_deb822_refuses_without_modification(self):
        deb822 = self.root / 'sources.list.d/cuda.sources'
        deb822.write_text('Types: deb\nURIs: https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/\nSuites: /\n')
        before = self.cuda.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'Deb822'):
            prepare(self.root, software_rendering=True)
        self.assertEqual(self.cuda.read_bytes(), before)

    def test_preserves_mixed_list_entries(self):
        self.cuda.write_text('deb http://archive.ubuntu.com/ubuntu jammy main\n'
            'deb https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/ /\n'
            'deb https://deb.debian.org/debian stable main\n')
        prepare(self.root, software_rendering=True)
        text = self.cuda.read_text()
        self.assertIn('deb http://archive.ubuntu.com/ubuntu jammy main\n', text)
        self.assertIn('deb https://deb.debian.org/debian stable main\n', text)

    def test_commented_source_is_noop(self):
        self.cuda.write_text('# deb https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/ /\n')
        self.assertEqual(prepare(self.root, software_rendering=True), [])


    def test_rejects_symlink_sources_root_without_modification(self):
        alias = self.root / 'apt-alias'
        alias.symlink_to(self.root, target_is_directory=True)
        before = self.cuda.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'unsafe APT configuration directory'):
            prepare(alias, software_rendering=True)
        self.assertEqual(self.cuda.read_bytes(), before)

    def test_rejects_symlink_sources_directory_without_external_write(self):
        external = self.root / 'outside-apt'
        external.mkdir()
        external_cuda = external / 'cuda.list'
        external_cuda.write_bytes(self.cuda.read_bytes())
        self.cuda.unlink()
        (self.root / 'sources.list.d').rmdir()
        (self.root / 'sources.list.d').symlink_to(external, target_is_directory=True)
        before = external_cuda.read_bytes()
        main_before = self.main.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'invalid APT sourceparts directory'):
            prepare(self.root, software_rendering=True)
        self.assertEqual(external_cuda.read_bytes(), before)
        self.assertEqual(self.main.read_bytes(), main_before)

    def test_rejects_dangling_source_symlink_before_exists_guard(self):
        (self.root / 'sources.list.d' / 'dangling.list').symlink_to(
            self.root / 'outside-missing.list')
        before = self.cuda.read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'unsafe APT configuration file'):
            prepare(self.root, software_rendering=True)
        self.assertEqual(self.cuda.read_bytes(), before)


class AptStrictRefreshTests(unittest.TestCase):
    def test_strict_authenticated_update_precedes_candidate_observation(self):
        with mock.patch('prepare_webots_apt.subprocess.run') as run:
            refresh_index()
        self.assertEqual(run.call_args_list, [
            mock.call(['apt-get', '--error-on=any',
                       '-o', 'Acquire::http::No-Cache=true',
                       '-o', 'Acquire::https::No-Cache=true',
                       'update'], check=True),
            mock.call(['apt-cache', 'policy', 'dbus', 'libdbus-1-3',
                       'dbus-user-session'], check=True),
        ])

    def test_failed_index_does_not_observe_stale_candidates_or_retry(self):
        with mock.patch('prepare_webots_apt.subprocess.run',
                        side_effect=subprocess.CalledProcessError(100, 'apt-get')) as run:
            with self.assertRaises(subprocess.CalledProcessError) as failed:
                refresh_index()
        self.assertEqual(failed.exception.returncode, 100)
        self.assertEqual(run.call_count, 1)


    def test_refresh_mode_isolates_only_existing_cuda_source_first(self):
        calls = mock.Mock()
        with (mock.patch('prepare_webots_apt.sys.argv', ['prepare_webots_apt.py', '--refresh-index']),
              mock.patch.dict('os.environ', {'LIBGL_ALWAYS_SOFTWARE': 'true'}),
              mock.patch('prepare_webots_apt.prepare', return_value=[]) as isolate,
              mock.patch('prepare_webots_apt.refresh_index') as refresh):
            calls.attach_mock(isolate, 'isolate')
            calls.attach_mock(refresh, 'refresh')
            main()
        self.assertEqual(calls.mock_calls, [
            mock.call.isolate(Path('/etc/apt'), software_rendering=True),
            mock.call.refresh(),
        ])

    def test_refresh_mode_refuses_without_software_rendering(self):
        with (mock.patch('prepare_webots_apt.sys.argv', ['prepare_webots_apt.py', '--refresh-index']),
              mock.patch.dict('os.environ', {'LIBGL_ALWAYS_SOFTWARE': 'false'}),
              mock.patch('prepare_webots_apt.refresh_index') as refresh):
            with self.assertRaisesRegex(RuntimeError, 'software rendering'):
                main()
            refresh.assert_not_called()


if __name__ == '__main__':
    unittest.main()
