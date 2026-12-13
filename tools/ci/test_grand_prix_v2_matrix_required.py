"""Host-only routing checks for mandatory all-12 native route matrix.

These tests never claim any real Webots result: missing native raw files fail.
"""
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.ci import run_grand_prix_v2_matrix_native as geometry
from tools.ci import run_grand_prix_v2_contact_native as contact
from tools.ci import run_grand_prix_v2_h_native as h_probe
from tools.ci import run_grand_prix_v2_l_native as l_range
from tools.grand_prix.route_courses_v2 import reference_course


class FullNativeMatrixRequiredTests(unittest.TestCase):
    def _fake_producer(self, root, indices, *, omit_last=False, version_key='webots'):
        directory = root / 'invocation-host-mock'
        directory.mkdir(parents=True)
        records = []
        for order, index in enumerate(indices[:-1] if omit_last else indices):
            identifier = reference_course(index).identifier
            relative = f'{order:02d}-{identifier}/native.json'
            path = directory / relative
            path.parent.mkdir()
            path.write_bytes(b'host fixture: NOT real native evidence')
            records.append(dict(configuration=identifier,
                                evidence_file=relative,
                                evidence_sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        (directory / 'summary.json').write_text(json.dumps({
            version_key: 'R2025a', 'results': records}) + '\n')

    def _run(self, *, incomplete_h=False, incomplete_range=False,
             fail_l=False, fail_h=False):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            home = base / 'webots'
            (home / 'resources').mkdir(parents=True)
            (home / 'resources/version.txt').write_text('R2025a\n')
            out = base / 'geometry'
            lroot = out / 'route-contact-native'
            hroot = out / 'route-h-native'
            range_root = out / 'route-l-range-native'
            def fake_l(home_arg, indices):
                self.assertEqual(indices, tuple(range(12)))
                if fail_l:
                    raise RuntimeError('native L refusal')
                self._fake_producer(lroot, indices)
            def fake_h(home_arg, indices, *, output_root):
                self.assertEqual(indices, tuple(range(12)))
                self.assertEqual(output_root, hroot)
                if fail_h:
                    raise RuntimeError('native H ray missing')
                self._fake_producer(hroot, indices, omit_last=incomplete_h)
            def fake_range(home_arg, indices, *, output_root):
                self.assertEqual(indices, tuple(range(12)))
                self.assertEqual(output_root, range_root)
                self._fake_producer(range_root, indices, omit_last=incomplete_range,
                                    version_key='webots_version')
            with patch.object(geometry, 'OUT', out), \
                 patch.object(contact, 'OUT', lroot), \
                 patch.object(contact, 'native_run', side_effect=fake_l) as lcall, \
                 patch.object(h_probe, 'native_run', side_effect=fake_h) as hcall, \
                 patch.object(l_range, 'native_run', side_effect=fake_range) as range_call:
                if incomplete_h or incomplete_range:
                    with self.assertRaisesRegex(RuntimeError, 'incomplete full native matrix'):
                        geometry.run_full_route_matrix_native(home)
                    self.assertFalse((out / 'sha256.json').exists())
                elif fail_l:
                    with self.assertRaisesRegex(RuntimeError, 'native L refusal'):
                        geometry.run_full_route_matrix_native(home)
                    hcall.assert_not_called()
                    range_call.assert_not_called()
                    self.assertFalse((out / 'sha256.json').exists())
                elif fail_h:
                    with self.assertRaisesRegex(RuntimeError, 'native H ray missing'):
                        geometry.run_full_route_matrix_native(home)
                    range_call.assert_not_called()
                    self.assertFalse((out / 'sha256.json').exists())
                else:
                    geometry.run_full_route_matrix_native(home)
                    self.assertEqual(len(json.loads((out / 'sha256.json').read_text())), 39)
                lcall.assert_called_once_with(home, tuple(range(12)))
                if not fail_l:
                    hcall.assert_called_once_with(home, tuple(range(12)), output_root=hroot)
                    if not fail_h:
                        range_call.assert_called_once_with(home, tuple(range(12)),
                                                           output_root=range_root)

    def test_exact_git_projection_and_refusals(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / 'checkout'
            root.mkdir()
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
            git('init', '-q')
            for name in geometry.MATRIX_INPUTS:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(name.encode())
            (root / 'unrelated').write_text('must not be mounted')
            git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
            project = base / 'projection'
            manifest = geometry.materialize_matrix_project(root, project)
            self.assertEqual(manifest['source_sha'], git('rev-parse', 'HEAD'))
            self.assertEqual({p.relative_to(project).as_posix()
                              for p in project.rglob('*') if p.is_file()},
                             set(geometry.MATRIX_INPUTS))
            geometry.verify_matrix_project(project, manifest)
            target = root / geometry.MATRIX_INPUTS[0]
            before = target.read_bytes()
            target.write_bytes(b'dirty checkout')
            with self.assertRaisesRegex(RuntimeError, 'differs from exact Git blob'):
                geometry.materialize_matrix_project(root, base / 'dirty')
            target.write_bytes(before)
            target.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, 'regular non-executable'):
                geometry.materialize_matrix_project(root, base / 'mode')
            target.chmod(0o644)
            target.unlink()
            with self.assertRaisesRegex(RuntimeError, 'regular non-executable'):
                geometry.materialize_matrix_project(root, base / 'missing')
            target.symlink_to(root / 'unrelated')
            with self.assertRaisesRegex(RuntimeError, 'regular non-executable'):
                geometry.materialize_matrix_project(root, base / 'symlink')
            target.unlink()
            git('add', '-u')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                '-c', 'commit.gpgsign=false', 'commit', '-qm', 'missing tracked input')
            with self.assertRaisesRegex(RuntimeError, 'incomplete matrix Git input inventory'):
                geometry.materialize_matrix_project(root, base / 'missing-in-head')
            (project / geometry.MATRIX_INPUTS[0]).write_bytes(b'tampered after run')
            with self.assertRaisesRegex(RuntimeError, 'differs from exact Git blob'):
                geometry.verify_matrix_project(project, manifest)

    def test_exact_all_twelve_and_digest_manifest(self):
        self._run()

    def test_partial_h_evidence_refutes_whole_job(self):
        self._run(incomplete_h=True)

    def test_partial_l_range_evidence_refutes_whole_job(self):
        self._run(incomplete_range=True)

    def test_l_refutation_prevents_h_or_positive_digest(self):
        self.assertEqual(contact.OUT.parent, geometry.OUT)
        self._run(fail_l=True)

    def test_h_refutation_prevents_range_or_positive_digest(self):
        self._run(fail_h=True)

    def test_wrong_native_version_fails_closed(self):
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / 'webots'
            (home / 'resources').mkdir(parents=True)
            (home / 'resources/version.txt').write_text('R2024b\n')
            with self.assertRaisesRegex(RuntimeError, 'R2025a'):
                geometry.run_full_route_matrix_native(home)


if __name__ == '__main__':
    unittest.main()
