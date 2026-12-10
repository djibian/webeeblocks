#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / "tools/ci"
PREPARER_PATH = CI / "prepare_historical_boost.py"
FETCHER_PATH = CI / "fetch_historical_boost_archive.py"
BUILDER_PATH = CI / "build_historical_blockly_sidecar.sh"
ACTION_PATH = ROOT / ".github/actions/historical-boost-support/action.yml"
CI_GATE_WORKFLOW = ROOT / ".github/workflows/ci.yml"
WEBOTS_WORKFLOW = ROOT / ".github/workflows/ci-webots.yml"
HUMAN_CHECKPOINT_WORKFLOW = ROOT / ".github/workflows/human-checkpoint.yml"

spec = importlib.util.spec_from_file_location("prepare_historical_boost", PREPARER_PATH)
assert spec is not None and spec.loader is not None
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)
sys.modules["prepare_historical_boost"] = subject

fetch_spec = importlib.util.spec_from_file_location(
    "fetch_historical_boost_archive", FETCHER_PATH
)
assert fetch_spec is not None and fetch_spec.loader is not None
fetcher = importlib.util.module_from_spec(fetch_spec)
fetch_spec.loader.exec_module(fetcher)

CACHE_KEY = (
    "historical-boost-jammy-amd64-1.74.0-14ubuntu3-"
    "4d9c90e43f0d25db6280d1ee326771cbb76462f73b9430f06bac1de8d05b7a78"
)


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self._sent = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size: int) -> bytes:
        del size
        if self._sent:
            return b""
        self._sent = True
        return self._payload


class HistoricalBoostSupportTests(unittest.TestCase):
    def test_exact_archive_identity_is_pinned(self) -> None:
        self.assertEqual(subject.PACKAGE_NAME, "libboost1.74-dev_1.74.0-14ubuntu3_amd64.deb")
        self.assertEqual(subject.PACKAGE_SIZE, 9_608_510)
        self.assertEqual(
            subject.PACKAGE_SHA256,
            "4d9c90e43f0d25db6280d1ee326771cbb76462f73b9430f06bac1de8d05b7a78",
        )
        self.assertEqual(subject.BOOST_VERSION, 107400)
        self.assertEqual(
            fetcher.PACKAGE_URL,
            "https://archive.ubuntu.com/ubuntu/pool/main/b/boost1.74/"
            "libboost1.74-dev_1.74.0-14ubuntu3_amd64.deb",
        )

    def test_missing_archive_fails_closed_without_network_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "boost-1.74"
            with self.assertRaisesRegex(subject.SupportError, "archive is missing"):
                subject.prepare(output)
        source = PREPARER_PATH.read_text(encoding="utf-8")
        for forbidden in (
            "urllib",
            "urlopen",
            "archive.ubuntu.com",
            "http://",
            "https://",
            "apt-get",
        ):
            self.assertNotIn(forbidden, source)

    def test_bad_archive_fails_closed_without_package_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / subject.PACKAGE_NAME
            archive.write_bytes(b"not the pinned package")
            with self.assertRaisesRegex(subject.SupportError, "size mismatch"):
                subject.verify_archive(archive)

    def test_extracted_tree_requires_exact_boost_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            header = root / "usr/include/boost/version.hpp"
            header.parent.mkdir(parents=True)
            header.write_text("#define BOOST_VERSION 107300\n", encoding="utf-8")
            with self.assertRaisesRegex(subject.SupportError, "not exactly 1.74.0"):
                subject.verify_tree(root)
            header.write_text("#define BOOST_VERSION 107400\n", encoding="utf-8")
            subject.verify_tree(root)

    def test_existing_tree_is_rebuilt_from_verified_archive(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / subject.PACKAGE_NAME
            archive.write_bytes(b"test archive")
            output = root / "boost-1.74"
            boost = output / "usr/include/boost"
            boost.mkdir(parents=True)
            (boost / "version.hpp").write_text(
                "#define BOOST_VERSION 107400\n", encoding="utf-8"
            )
            stale = boost / "asio/version.hpp"
            stale.parent.mkdir(parents=True)
            stale.write_text("stale-tree-bytes\n", encoding="utf-8")

            def fake_extract(command, *, check):
                self.assertTrue(check)
                self.assertEqual(command[:2], ["dpkg-deb", "-x"])
                prepared = Path(command[3])
                fresh = prepared / "usr/include/boost"
                fresh.mkdir(parents=True, exist_ok=True)
                (fresh / "version.hpp").write_text(
                    "#define BOOST_VERSION 107400\n", encoding="utf-8"
                )
                replacement = fresh / "asio/version.hpp"
                replacement.parent.mkdir(parents=True, exist_ok=True)
                replacement.write_text("fresh-verified-tree\n", encoding="utf-8")
                return mock.Mock(returncode=0)

            with mock.patch.object(subject, "verify_archive") as verify_archive, mock.patch.object(
                subject.subprocess, "run", side_effect=fake_extract
            ) as extract:
                result = subject.prepare(output, archive)

            verify_archive.assert_called_once_with(archive.resolve())
            extract.assert_called_once()
            self.assertEqual(result, output.resolve())
            self.assertEqual(
                (output / "usr/include/boost/asio/version.hpp").read_text(encoding="utf-8"),
                "fresh-verified-tree\n",
            )

    def test_seed_fetcher_avoids_network_when_exact_archive_exists(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / subject.PACKAGE_NAME
            output.write_bytes(b"already verified")
            with mock.patch.object(fetcher, "verify_archive") as verify, mock.patch.object(
                fetcher, "urlopen"
            ) as urlopen:
                result = fetcher.fetch(output)
            self.assertEqual(result, output.resolve())
            verify.assert_called_once_with(output.resolve())
            urlopen.assert_not_called()

    def test_seed_fetcher_verifies_before_atomic_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / subject.PACKAGE_NAME
            payload = b"candidate exact archive bytes"
            verified: list[Path] = []

            def verify(path: Path) -> None:
                verified.append(Path(path))
                self.assertEqual(Path(path).read_bytes(), payload)

            with mock.patch.object(fetcher, "verify_archive", side_effect=verify), mock.patch.object(
                fetcher, "urlopen", return_value=_FakeResponse(payload)
            ) as urlopen:
                result = fetcher.fetch(output)

            self.assertEqual(result, output.resolve())
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(len(verified), 2)
            self.assertNotEqual(verified[0], output.resolve())
            self.assertEqual(verified[1], output.resolve())
            urlopen.assert_called_once_with(fetcher.PACKAGE_URL, timeout=60)

    def test_failed_seed_fetch_never_exposes_unverified_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / subject.PACKAGE_NAME
            with mock.patch.object(
                fetcher,
                "verify_archive",
                side_effect=subject.SupportError("injected digest mismatch"),
            ), mock.patch.object(
                fetcher, "urlopen", return_value=_FakeResponse(b"bad archive")
            ):
                with self.assertRaisesRegex(subject.SupportError, "digest mismatch"):
                    fetcher.fetch(output)
            self.assertFalse(output.exists())
            self.assertEqual(list(Path(temp).glob(output.name + ".download.*")), [])

    def test_canonical_cache_action_is_strict_except_for_checkpoint_support(self) -> None:
        text = ACTION_PATH.read_text(encoding="utf-8")
        self.assertIn("id: boost-cache", text)
        self.assertIn("uses: actions/cache/restore@v4", text)
        self.assertIn(f"path: .ci-support/{subject.PACKAGE_NAME}", text)
        self.assertIn(f"key: {CACHE_KEY}", text)
        self.assertIn(
            "fail-on-cache-miss: ${{ github.event_name != 'issue_comment' }}", text
        )
        self.assertIn("- name: Acquire exact checkpoint historical Boost archive", text)
        self.assertIn(
            "if: github.event_name == 'issue_comment' && steps.boost-cache.outputs.cache-hit != 'true'",
            text,
        )
        self.assertIn("run: python3 tools/ci/fetch_historical_boost_archive.py", text)
        self.assertIn("from prepare_historical_boost import PACKAGE_NAME, verify_archive", text)
        self.assertNotIn("actions/cache/save", text)
        for forbidden in ("archive.ubuntu.com", "urlopen", "apt-get", "curl ", "wget "):
            self.assertNotIn(forbidden, text)

        restore = text.split("- name: Restore exact pre-provisioned historical Boost archive", 1)[1].split(
            "- name: Acquire exact checkpoint historical Boost archive", 1
        )[0]
        acquire = text.split("- name: Acquire exact checkpoint historical Boost archive", 1)[1].split(
            "- name: Verify exact historical Boost archive", 1
        )[0]
        self.assertIn("github.event_name != 'issue_comment'", restore)
        self.assertIn("github.event_name == 'issue_comment'", acquire)
        self.assertIn("cache-hit != 'true'", acquire)

    def test_archived_non_decision_paths_preprovision_cache_without_ready_fallback(self) -> None:
        # Owner #1176 disposition 7516280841: an old exact ref runs its own
        # canonical workflow. Keep its original cache-prime contract as a
        # preservation check, not a requirement on modern maintenance.
        snapshot = "5c8cbde3aa0573e35414369437c8b0b7afb35f83"
        path = ".github/workflows/ci.yml"
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
            text=True,
        ).strip(), "48092b3e7992a02c0e0a578905b8210788b2af3c")
        text = subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{snapshot}:{path}"],
            text=True,
        )
        self.assertIn("schedule:", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("uses: actions/cache/restore@v4", text)
        self.assertIn("id: historical-boost-cache", text)
        self.assertIn("python3 tools/ci/fetch_historical_boost_archive.py", text)
        self.assertIn("from prepare_historical_boost import PACKAGE_NAME, verify_archive", text)
        self.assertIn("uses: actions/cache/save@v4", text)
        self.assertIn(f"key: {CACHE_KEY}", text)

        eligible = (
            "github.event_name != 'pull_request' || "
            "(github.event.pull_request.draft == true && "
            "github.event.pull_request.head.repo.full_name == github.repository)"
        )
        restore = text.split(
            "- name: Restore exact historical Boost cache for maintenance runs", 1
        )[1].split(
            "- name: Acquire exact historical Boost archive for maintenance runs", 1
        )[0]
        acquire = text.split(
            "- name: Acquire exact historical Boost archive for maintenance runs", 1
        )[1].split(
            "- name: Verify exact historical Boost archive for maintenance runs", 1
        )[0]
        verify = text.split(
            "- name: Verify exact historical Boost archive for maintenance runs", 1
        )[1].split(
            "- name: Save exact historical Boost cache for maintenance runs", 1
        )[0]
        save = text.split(
            "- name: Save exact historical Boost cache for maintenance runs", 1
        )[1].split("- name: Verify selector and repository contracts", 1)[0]

        self.assertIn(f"if: {eligible}", restore)
        self.assertIn(f"if: {eligible}", verify)
        miss_condition = (
            f"if: ({eligible}) && "
            "steps.historical-boost-cache.outputs.cache-hit != 'true'"
        )
        self.assertIn(miss_condition, acquire)
        self.assertIn(miss_condition, save)
        self.assertNotIn("draft == false", acquire)
        self.assertNotIn("draft == false", save)

    def test_modern_canonical_ci_has_no_historical_boost_priming(self) -> None:
        current = CI_GATE_WORKFLOW.read_text(encoding="utf-8")
        for forbidden in (
            "historical-boost-cache", CACHE_KEY, subject.PACKAGE_NAME,
            "fetch_historical_boost_archive.py", "prepare_historical_boost",
            "historical-boost-support",
        ):
            self.assertNotIn(forbidden, current)
        # No arbitrary target override: scheduled/manual canonical runs
        # use their own workflow ref, PRs their exact head. Historical targets
        # of the current checkpoint caller remain a different support path.
        triggers = current.split("\non:\n", 1)[1].split("\nconcurrency:", 1)[0]
        self.assertIn("workflow_dispatch:\n", triggers)
        self.assertNotIn("inputs:", triggers)
        webots = current.split("\n  webots:\n", 1)[1].split("\n  gate:\n", 1)[0]
        self.assertIn("uses: ./.github/workflows/ci-webots.yml", webots)
        self.assertIn("target_sha: ${{ github.event.pull_request.head.sha || github.sha }}", webots)
        scope = WEBOTS_WORKFLOW.read_text(encoding="utf-8").split(
            "\n  pioneer-archive-scope:\n", 1)[1].split("\n  c-world-z-research:\n", 1)[0]
        self.assertIn('test "$(git rev-parse HEAD)" = "$TARGET_SHA"', scope)
        self.assertIn("grep -Fxq '# PIONEER_XML_ARCHIVE_ONLY_V1'", scope)
        self.assertIn('elif [ "$GITHUB_EVENT_NAME" = pull_request ]; then', scope)
        self.assertIn("exit 1", scope)
        self.assertIn('echo "mode=historical" >> "$GITHUB_OUTPUT"', scope)

    def test_human_checkpoint_preprovisions_exact_cache_before_webots(self) -> None:
        text = HUMAN_CHECKPOINT_WORKFLOW.read_text(encoding="utf-8")
        block = text.split("\n  historical-boost-support:\n", 1)[1].split(
            "\n  runtime:\n", 1
        )[0]
        self.assertIn("needs: validate", block)
        self.assertIn("uses: actions/cache/restore@v4", block)
        self.assertIn(f"path: .ci-support/{subject.PACKAGE_NAME}", block)
        self.assertIn(f"key: {CACHE_KEY}", block)
        self.assertIn("python3 tools/ci/fetch_historical_boost_archive.py", block)
        self.assertIn(
            "from prepare_historical_boost import PACKAGE_NAME, verify_archive", block
        )
        self.assertIn("uses: actions/cache/save@v4", block)
        self.assertEqual(
            block.count("if: steps.historical-boost-cache.outputs.cache-hit != 'true'"),
            2,
        )
        self.assertNotIn("fail-on-cache-miss: true", block)

        webots = text.split("\n  webots:\n", 1)[1].split("\n  physical:\n", 1)[0]
        self.assertIn("needs: [validate, historical-boost-support]", webots)
        self.assertIn("target_sha: ${{ needs.validate.outputs.target_sha }}", webots)

    def test_builder_is_offline_and_has_no_apt_fallback(self) -> None:
        text = BUILDER_PATH.read_text(encoding="utf-8")
        self.assertIn("cyberbotics/webots:R2025a-ubuntu22.04", text)
        self.assertIn("--network none", text)
        self.assertIn("/opt/webeeblocks-boost/include:ro", text)
        self.assertIn("CPLUS_INCLUDE_PATH=/opt/webeeblocks-boost/include", text)
        self.assertIn("--with-supervisor", text)
        self.assertIn("WEBEEBLOCKS_BUILD_SUPERVISOR", text)
        for forbidden in ("apt-get", "apt ", "curl ", "wget "):
            self.assertNotIn(forbidden, text)

    def test_support_contract_runs_in_canonical_selector_job(self) -> None:
        text = CI_GATE_WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("python3 tools/ci/test_historical_boost_support.py", text)

    def test_affected_historical_jobs_use_only_pinned_boost_builder(self) -> None:
        text = WEBOTS_WORKFLOW.read_text(encoding="utf-8")
        boundaries = (
            ("historical-blockly-ui", "encoders-historical", False),
            ("encoders-historical", "gyro-gps-historical", True),
            ("gyro-gps-historical", "light-sensor-historical", True),
            ("light-sensor-historical", "sensor-probing-historical", True),
            ("sensor-probing-historical", "robot-window-roundtrip", True),
        )
        for job, next_job, with_supervisor in boundaries:
            with self.subTest(job=job):
                block = text.split(f"\n  {job}:\n", 1)[1].split(
                    f"\n  {next_job}:\n", 1
                )[0]
                invocation = "bash tools/ci/build_historical_blockly_sidecar.sh"
                if with_supervisor:
                    invocation += " --with-supervisor"
                self.assertIn("uses: ./.github/actions/historical-boost-support", block)
                self.assertIn(invocation, block)
                self.assertNotIn("libboost-dev", block)
                self.assertNotIn("apt-get update", block)

    def test_archived_linux_sidecar_remains_header_only_boost(self) -> None:
        # The canonical selector checks out full history. The old exact
        # qualification still uses its own files; main must not reintroduce
        # an executable sidecar or treat missing historical inputs as PASS.
        snapshot = "5c8cbde3aa0573e35414369437c8b0b7afb35f83"
        path = "controllers/supervisor/blocklyServer/Makefile"
        makefile = subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{snapshot}:{path}"],
            text=True,
        )
        self.assertEqual(
            subprocess.check_output(
                ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                text=True,
            ).strip(),
            "07c3c78f3914bd78cf6e61d21765204d7dbb7999",
        )
        non_windows = makefile.split("else ifeq ($(detected_OS),Darwin)", 1)[1]
        self.assertEqual(non_windows.count("LIBRARIES=-lpthread"), 2)
        self.assertNotIn("-lboost", non_windows)

    def test_archived_pioneer_sources_do_not_return_to_main(self) -> None:
        snapshot = "5c8cbde3aa0573e35414369437c8b0b7afb35f83"
        archived = {
            "controllers/supervisor/Makefile": "973b1f943fe21c7a9ff2a72b3bc57403b029ff26",
            "controllers/supervisor/blocklyServer/Makefile": "07c3c78f3914bd78cf6e61d21765204d7dbb7999",
            "controllers/supervisor/blocklyServer/blocklyServer.cpp": "d3416a8ae32ef1290b74ae8f4dee5d0865d075f5",
            "controllers/supervisor/blocklyServer/execution_smoke.py": "c8ad44287592c69882a32ce1c790671fbab64fe3",
            "controllers/supervisor/blocklyServer/protocol_smoke.py": "04aa51e31e3f327c93ec079c6408691392794477",
            "controllers/supervisor/supervisor.cpp": "a76d7b3aa67427a9578bcfd73e34e64cd76d21ee",
            "controllers/Blockly_Programs/.tmp.txt": "c97626f999a0287cbbbd1ab472801c2431160b4a",
            "controllers/Blockly_Programs/BoxWithDistSensor.xml": "790a65387c1694e9751873da4b093ed1fa89808a",
            "controllers/Blockly_Programs/BoxWithEncoders.xml": "c1a7275701cd9cecb6f3e4364b45ece87c13e0cd",
            "controllers/Blockly_Programs/BoxWithGyroGPS.xml": "0e4cc6d9a09c957cab88f927d289e66c07ebf8b4",
            "controllers/Blockly_Programs/BoxWithLightSensor.xml": "da68a043b7f18883a8e02748e531a0e1ce1d2b73",
            "controllers/Blockly_Programs/myFile.xml": "cd87c89464700deba7b900aee0baf615881730d5",
            "controllers/Blockly_Programs/sensorProbing.xml": "e836921a2d81e7726375e2cedd98e9cf4a0b1816",
            "tools/ci/check_historical_blockly_programs.py": "50d3361f2385caa1bece8fe18d0ed92aab056768",
            "tools/ci/run_historical_blockly_oracle.py": "812c09710eedec59519dd1f2d3299f3152bc64a6",
            "tools/ci/run_blockly_ui_sidecar_diagnostic.py": "6b35f15b15eaad3f594e2c04635de1c67b62daa8",
            "tools/ci/run_blockly_ui_sidecar_test.py": "e66c3b42b3fae28396dea8ff9ccb024c31a7b6a2",
        }
        for path, digest in archived.items():
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())
                blob = subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                    text=True,
                ).strip()
                self.assertEqual(blob, digest)
        self.assertTrue((ROOT / "controllers/my_controller/my_controller.py").is_file())

    def test_archived_v1_strategy_and_runtime_wwi_sources(self) -> None:
        # #1218/#1221 retired these two exact historical obligations. Their
        # unchanged native jobs still run against older, unmarked checkouts.
        # Keep the original bytes reachable; no active fixture is replaced.
        snapshot = "aaef690b9bbc71b2bb2a45e2b465d3699f677966"
        archived = {
            "controllers/Blockly_Programs/CrazyflieShortcut85.xml": "50ac961844bf688980ea29f8de314d48e68f76f8",
            "tools/ci/prepare_crazyflie_runtime_wwi.py": "df4c5532ff252c0ea931466c637fbdfaf22f322e",
            "tools/ci/test_crazyflie_v1_modern_blockly.js": "6e6e890332cfa621d3883db701b70ac4f51b4865",
            "worlds/crazyflie_runtime_wwi.wbt": "f610f673b6d8eab242262b0746fb0a7818a85e0d",
            "worlds/.crazyflie_runtime_wwi.wbproj": "60635df16bb0d93d21d554af5684e95fb50a17ed",
        }
        for path, digest in archived.items():
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())
                blob = subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                    text=True,
                ).strip()
                self.assertEqual(blob, digest)


    def test_archived_v1_parametric_and_timed_ux_sources(self) -> None:
        # #1223/#1225 retired the remaining V1 XML/UX obligations.
        # Only the historical jobs use these fixtures, preparers and tracer.
        # The original checkout preserves the exact bytes for native replay.
        # Use the reachable main ancestor, not the off-main CI subject.
        snapshot = "aaef690b9bbc71b2bb2a45e2b465d3699f677966"
        archived = {
            "controllers/Blockly_Programs/CrazyflieDetourOffset.xml": "f9684ae0baea29d419a20c679226d79d493f06de",
            "controllers/Blockly_Programs/CrazyflieDirect.xml": "0d1b77e25cfce19a9d0166bee0d9e506f67ddbcc",
            "controllers/Blockly_Programs/CrazyflieGateMiss.xml": "e9e1f75efbbf7128580c1fee0ec42712c5c5ce8b",
            "controllers/Blockly_Programs/CrazyflieL.xml": "c5fa378140234f447d05177d2dfde6db8e90a2f6",
            "tools/ci/prepare_crazyflie_challenge_ux.py": "00ef7f1df6450a56ed0b7893b9a783f24a7c8084",
            "tools/ci/prepare_crazyflie_parametric_obstacle.py": "f97fea4a8b4a74de7c58cae6dea8e62d67b0435e",
            "tools/ci/instrument_runtime_done_ack.py": "6d291c4c75e6f5cc5c155893b92ff2cac0707524",
        }
        for path, digest in archived.items():
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())
                blob = subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                    text=True,
                ).strip()
                self.assertEqual(blob, digest)


if __name__ == "__main__":
    unittest.main()
