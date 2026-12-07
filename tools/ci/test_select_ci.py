#!/usr/bin/env python3
"""The decision selector is total, not a reconstruction of dependencies."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from select_ci import git_changed_paths, main, select


ROOT = Path(__file__).resolve().parents[2]
SELECTOR = ROOT / "tools/ci/select_ci.py"
FULL = {"runtime": "true", "webots": "true", "full": "true"}


class SelectCiTests(unittest.TestCase):
    def assert_full(self, outputs):
        self.assertEqual({key: outputs[key] for key in FULL}, FULL)

    def test_isolated_historical_refutations_and_unproved_exclusions(self):
        for path in (
            "plugins/robot_windows/blockly/webeeblocks/wwi_backend.js",
            "tools/ci/test_windows_classroom_release.ps1",
            "tools/ci/test_grand_prix_windows_host_capture.ps1",
            "tools/ci/test_grand_prix_u_pose.py",
            "tools/ci/test_grand_prix_route_admission_wait.js",
            "experiments/grand-prix-pupil-algorithm/Grand-Prix-sans-murs-algorithme-candidat.wbb",
            "docs/GRAND_PRIX_A1_A8_WINDOWS_ACCEPTANCE.md",
            "README.md",
            "docs/ROADMAP.md",
            "controllers/crazyflie_square/crazyflie_square.c",
            "tools/ci/test_runtime_v2_trace_land.py",
            "new root/opaque data.bin",
            ".github/actions/new/action.yml",
        ):
            with self.subTest(path=path):
                self.assert_full(select([path]).outputs())

    def test_every_tracked_path_selects_both_complete_suites(self):
        # This is a domain-wide regression check, not dependency discovery.
        # Neither the production selector nor its correctness depends on Git
        # enumerating the transitive inputs of any package or qualification.
        tracked = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, check=True,
            capture_output=True, text=True,
        ).stdout.split("\0")
        self.assertTrue(any(tracked))
        for path in filter(None, tracked):
            with self.subTest(path=path):
                self.assert_full(select([path]).outputs())

    def test_empty_unknown_mixed_and_explicit_full(self):
        for paths in ([], [""], ["future.data"],
                      ["README.md", "unknown/root/file with spaces"]):
            with self.subTest(paths=paths):
                self.assert_full(select(paths).outputs())
                self.assert_full(select(paths, force_full=True).outputs())

    def test_ready_cli_and_github_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = Path(directory) / "paths"
            output = Path(directory) / "github-output"
            for event, path in (
                ("pull_request", "README.md"),
                ("pull_request", "experiments/grand-prix-pupil-algorithm/Grand-Prix-sans-murs-algorithme-candidat.wbb"),
                ("pull_request", ""),
                ("schedule", "README.md"),
                ("workflow_dispatch", "README.md"),
            ):
                with self.subTest(event=event, path=path):
                    paths.write_text(path + "\n", encoding="utf-8")
                    output.write_text("", encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, str(SELECTOR), "--event", event,
                         "--base-ref", "main", "--draft", "false",
                         "--paths-file", str(paths), "--github-output", str(output)],
                        check=True, capture_output=True, text=True,
                    )
                    self.assert_full(json.loads(result.stdout))
                    self.assert_full(dict(line.split("=", 1) for line in
                                          output.read_text(encoding="utf-8").splitlines()))

    def test_draft_remains_non_decision_and_existing_native_exceptions_remain(self):
        for paths, expected in (
            (["README.md"], ("false", "false", "false")),
            (["packaging/windows/progression_launcher.c"], ("true", "false", "true")),
            (["packaging/windows/progression_launcher.py"], ("true", "false", "true")),
            (["tools/ci/test_progression_native_launcher.py"], ("true", "false", "true")),
            (["tools/grand_prix/evaluator_publisher_v2.py"], ("true", "true", "false")),
        ):
            with self.subTest(paths=paths), \
                 mock.patch("select_ci.git_changed_paths", return_value=paths), \
                 mock.patch.object(sys, "argv", [str(SELECTOR), "--event", "pull_request",
                                                 "--base", "base", "--head", "head",
                                                 "--draft", "true"]), \
                 contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(), 0)
                data = json.loads(stdout.getvalue())
                self.assertEqual(tuple(data[key] for key in FULL), expected)

    @mock.patch("select_ci.subprocess.run")
    def test_git_diff_keeps_deletion_and_both_rename_sides(self, run):
        run.return_value.stdout = (
            "controllers/removed_controller.c\n"
            "plugins/robot_windows/blockly_v2/moved_controller.c\n"
        )
        paths = git_changed_paths("base-sha", "head-sha")
        self.assertEqual(paths, ["controllers/removed_controller.c",
                                 "plugins/robot_windows/blockly_v2/moved_controller.c"])
        self.assert_full(select(paths).outputs())
        run.assert_called_once_with(
            ["git", "diff", "--name-only", "--no-renames", "base-sha...head-sha"],
            check=True, capture_output=True, text=True,
        )


if __name__ == "__main__":
    unittest.main()
