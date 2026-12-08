#!/usr/bin/env python3
"""Keep archived vendor material out while preserving legacy runtime assets."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
LEGACY_BLOCKLY = (
    ROOT / "plugins" / "robot_windows" / "blockly" / "google-blockly-31ee4ea"
)

ARCHIVED_UPSTREAM_DIRECTORIES = (
    ".github",
    "appengine",
    "demos",
    "externs",
    "tests",
    "typings",
)

REQUIRED_RUNTIME_ASSETS = (
    "blockly_uncompressed.js",
    "closure/goog/base.js",
    "core/blockly.js",
    "blocks/logic.js",
    "blocks/crazyflie.js",
    "media/sprites.png",
    "msg/js/en.js",
)


class RepositoryHygieneTests(unittest.TestCase):
    def test_upstream_development_directories_stay_archived(self) -> None:
        for relative in ARCHIVED_UPSTREAM_DIRECTORIES:
            with self.subTest(path=relative):
                self.assertFalse((LEGACY_BLOCKLY / relative).exists())

    def test_legacy_runtime_assets_stay_available(self) -> None:
        for relative in REQUIRED_RUNTIME_ASSETS:
            with self.subTest(path=relative):
                self.assertTrue((LEGACY_BLOCKLY / relative).is_file())

    def test_archived_python_generators_are_absent_and_recoverable(self) -> None:
        # Owner #1176 decision and #1212: the old V1 UI no longer loads
        # Python. The archived oracle must still be reproducible at its
        # original subject, not reimplemented against modern Blockly.
        snapshot = "5c8cbde3aa0573e35414369437c8b0b7afb35f83"
        archived = {
            "generators/python.js": "407f90139ea287fc69c9a9876ef160d74af39f09",
            "generators/python/camera.js": "cc1df8e81b3380a434e387c8985e832fa3f6683d",
            "generators/python/colour.js": "6be61d3a91b975418769f174a09788d8be666f22",
            "generators/python/lists.js": "e59ee725f8091291cde314e768adc6943fc2512f",
            "generators/python/logic.js": "67e06ac35075c093df33afd3ef81092f5087c12f",
            "generators/python/loops.js": "364efd22ce03eedc5e3fcf60be174d76271faefb",
            "generators/python/math.js": "464d13a53d22e08e982f1ab40f3aa2a9ef7c6fd0",
            "generators/python/motors.js": "f3c7ee1f2ddcf5e14e86e5cdb326bd4125da6747",
            "generators/python/other.js": "89dae4d82bfc265e7aa61889a84b56be2581ad46",
            "generators/python/procedures.js": "521b5e4cc7a95f8ef4b8dfe5eab82925e715a7c6",
            "generators/python/sensors.js": "d1103c23657fbdca8234904b2f9569728ac4715a",
            "generators/python/text.js": "420abc7ba958020819bdce2906b66ead1d7df449",
            "generators/python/time.js": "b537e454c2facf984deb52970d1a5512d578ed0d",
            "generators/python/variables.js": "f72f4c1373aa44cd67f960a934bd25171ad6cec5",
            "generators/python/variables_dynamic.js": "34fc1a47326f0558b47eed68532d82c308e4910d",
        }
        self.assertFalse((LEGACY_BLOCKLY / "generators").exists())
        for relative, expected in archived.items():
            with self.subTest(path=relative):
                path = (LEGACY_BLOCKLY / relative).relative_to(ROOT).as_posix()
                self.assertEqual(subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                    text=True,
                ).strip(), expected)
        html = (LEGACY_BLOCKLY.parent / "blockly.html").read_text(encoding="utf-8")
        bootstrap = (LEGACY_BLOCKLY / "blockly_uncompressed.js").read_text(encoding="utf-8")
        self.assertNotIn("generators/python", html)
        self.assertNotIn("generators/python", bootstrap)

    def test_modern_sprite_preparation_without_legacy_tree(self) -> None:
        """Exercise the real preparer in isolation, not a textual dependency check."""
        modern = ROOT / "plugins/robot_windows/blockly_v2"
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "blockly_v2"
            plugin.mkdir()
            shutil.copy2(modern / "prepare_blockly_vendor.js", plugin)
            shutil.copytree(modern / "sprite-compat", plugin / "sprite-compat")
            compat = plugin / "sprite-compat"
            npm = plugin / "node_modules/blockly"
            (npm / "media").mkdir(parents=True)
            (npm / "msg").mkdir()
            (npm / "msg/fr.js").write_text("fr", encoding="utf-8")
            (npm / "blocks_compressed.js").write_text("blocks", encoding="utf-8")
            bundle = npm / "blockly_compressed.js"
            bundle.write_text("sprites.svg sprites.svg sprites.svg", encoding="utf-8")
            version = npm / "package.json"
            version.write_text('{"version":"13.2.1"}', encoding="utf-8")
            svg = (compat / "sprites.svg").read_bytes()
            png = (compat / "sprites.png").read_bytes()
            source = npm / "media/sprites.svg"
            source.write_bytes(svg.replace(b"\r\n", b"\n"))
            self.assertFalse((plugin.parent / "blockly").exists())

            def prepare():
                return subprocess.run(
                    ["node", str(plugin / "prepare_blockly_vendor.js")],
                    cwd=plugin, capture_output=True, text=True,
                )

            def success():
                result = prepare()
                self.assertEqual(result.returncode, 0, result.stderr)
                vendor = plugin / "vendor"
                self.assertEqual((vendor / "media/sprites.png").read_bytes(), png)
                self.assertEqual((vendor / "blockly_compressed.js").read_text(),
                                 "sprites.png sprites.png sprites.png")
                self.assertEqual((vendor / "VERSION").read_text(), "13.2.1\n")

            success()
            source.write_bytes(svg.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            success()
            source.write_bytes(svg + b"mismatch")
            result = prepare()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("differs from the preserved raster source", result.stderr)
            source.write_bytes(svg)
            for name in ("sprites.svg", "sprites.png"):
                asset = compat / name
                original = asset.read_bytes()
                asset.unlink()
                result = prepare()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("required Blockly asset missing", result.stderr)
                asset.write_bytes(original)
            bundle.write_text("sprites.svg sprites.svg", encoding="utf-8")
            result = prepare()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("expected exactly three", result.stderr)
            bundle.write_text("sprites.svg sprites.svg sprites.svg", encoding="utf-8")
            version.write_text('{"version":"13.2.2"}', encoding="utf-8")
            result = prepare()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unexpected Blockly version", result.stderr)
            version.write_text('{"version":"13.2.1"}', encoding="utf-8")
            success()

    def test_product_blocks_live_outside_archived_upstream(self) -> None:
        product = ROOT / "plugins/robot_windows/blockly/webeeblocks/crazyflie_v2.js"
        self.assertTrue(product.is_file())
        self.assertFalse((LEGACY_BLOCKLY / "blocks/crazyflie_v2.js").exists())

    def test_historical_native_python_fixtures(self) -> None:
        subprocess.run(
            [sys.executable, "tools/ci/test_historical_python_fixtures.py"],
            cwd=ROOT,
            check=True,
        )

    def test_crazyflie_v1_ui_without_pioneer_sidecar(self) -> None:
        subprocess.run(
            ["node", "tools/ci/test_crazyflie_v1_ui_no_sidecar.js"],
            cwd=ROOT, check=True,
        )

    def test_python_cache_is_not_tracked(self) -> None:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        tracked_cache = []
        for relative in result.stdout.split("\0"):
            path = Path(relative)
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                tracked_cache.append(relative)
        self.assertEqual(tracked_cache, [])

    def test_x3_characterization_package_contract(self) -> None:
        """Keep the new machine-only firmware bundle on an always-run CI path."""
        subprocess.run(
            [sys.executable, "tools/ci/test_x3_characterization_package.py"],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
