#!/usr/bin/env python3

import unittest
from unittest import mock

from select_s3_build import git_changed_paths, selected


class SelectS3BuildTests(unittest.TestCase):
    def test_x3_experiment_runs(self) -> None:
        self.assertTrue(
            selected(["experiments/crazyflie-ukf-surface-range/apply_surface_offset_s3.py"])
        )

    def test_s3_workflow_contract_change_runs(self) -> None:
        self.assertTrue(selected([".github/workflows/ci-webots.yml"]))

    def test_unrelated_webots_change_does_not_run(self) -> None:
        self.assertFalse(selected(["controllers/crazyflie_square/pid_controller.c"]))

    def test_unrelated_runtime_change_does_not_run(self) -> None:
        self.assertFalse(selected(["plugins/robot_windows/blockly_v2/main.js"]))

    def test_non_pr_full_verification_runs(self) -> None:
        self.assertTrue(selected([], non_pr=True))

    @mock.patch("select_s3_build.subprocess.run")
    def test_diff_is_exact_and_no_renames(self, run: mock.Mock) -> None:
        run.return_value.stdout = (
            b"controllers/crazyflie_square/pid_controller.c\0"
            b"experiments/crazyflie-ukf-surface-range/run_s3_build_oracle.sh\0"
        )
        paths = git_changed_paths("base-sha", "head-sha")
        self.assertTrue(selected(paths))
        run.assert_called_once_with(
            ["git", "diff", "--name-only", "--no-renames", "-z", "base-sha...head-sha"],
            check=True,
            capture_output=True,
        )

    @mock.patch("select_s3_build.subprocess.run")
    def test_lossless_git_path_selection(self, run: mock.Mock) -> None:
        for path, expected in (
            ("experiments/crazyflie-ukf-surface-range/élève.md", True),
            ("experiments/crazyflie-ukf-surface-range/line\nbreak.txt", True),
            ("docs/élève.md", False),
            ("docs/line\nexperiments/crazyflie-ukf-surface-range/pretend.txt", False),
        ):
            with self.subTest(path=path):
                run.return_value.stdout = path.encode("utf-8") + b"\0"
                paths = git_changed_paths("base-sha", "head-sha")
                self.assertEqual(paths, [path])
                self.assertEqual(selected(paths), expected)


if __name__ == "__main__":
    unittest.main()
