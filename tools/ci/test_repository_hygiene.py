#!/usr/bin/env python3
"""Keep the archived vendor out and preserve exact historical evidence."""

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

class RepositoryHygieneTests(unittest.TestCase):
    def test_legacy_vendor_absent_and_exact_snapshot_recoverable(self) -> None:
        snapshot = "5c8cbde3aa0573e35414369437c8b0b7afb35f83"
        relative = LEGACY_BLOCKLY.relative_to(ROOT).as_posix()
        self.assertFalse(LEGACY_BLOCKLY.exists())
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{relative}"],
            text=True,
        ).strip(), "3838adae31d397e0537ec205df86cbad3645e9d8")
        # The pinned Git tree preserves every archived path, blob and mode,
        # including all fifteen Python generator sources.
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse",
             f"{snapshot}:{relative}/blocks/crazyflie.js"],
            text=True,
        ).strip(), "8b81bfce700cf06f76a4fed2547a9405e7b9b637")
        compat = LEGACY_BLOCKLY.parent.parent / "blockly_v2" / "sprite-compat"
        for name, blob in (
            ("sprites.svg", "3f09ef3a4d6313f8f75070f2b1b2e75ef6abb57b"),
            ("sprites.png", "20aadb6c4c31f4a46f0a3316241788687c2fc444"),
            ("LICENSE", "d645695673349e3947e8e5ae42332d0ac3164cd7"),
        ):
            with self.subTest(asset=name):
                self.assertEqual(subprocess.check_output(
                    ["git", "-C", str(ROOT), "hash-object", str(compat / name)],
                    text=True,
                ).strip(), blob)
                old = "LICENSE" if name == "LICENSE" else f"media/{name}"
                self.assertEqual(subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{relative}/{old}"],
                    text=True,
                ).strip(), blob)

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

    def test_archived_v1_window_and_obstacle_world_are_recoverable(self) -> None:
        snapshot = "aaef690b9bbc71b2bb2a45e2b465d3699f677966"
        archived = {
            "plugins/robot_windows/blockly/blockly.html": "3834d95a7da331a2e5c655c51dbf4dae8157a603",
            "plugins/robot_windows/blockly/crazyflie_v1.js": "8b81bfce700cf06f76a4fed2547a9405e7b9b637",
            "plugins/robot_windows/blockly/main.css": "bf2e2dc9adda2c4913e4f66222ba9e6e5ac2af90",
            "plugins/robot_windows/blockly/main.js": "06fb1946b36c4fb82dfcea4bc293a5993999d6a5",
            "tools/ci/test_crazyflie_v1_ui_no_sidecar.js": "05b77011373bbab06c07a4c1f3cefcf18a205f60",
            "worlds/.crazyflie_runtime_obstacle.wbproj": "60635df16bb0d93d21d554af5684e95fb50a17ed",
            "worlds/crazyflie_runtime_obstacle.wbt": "1db4f94568b929aff4be6dea4e24f70ba1852a33",
        }
        for path, digest in archived.items():
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())
                self.assertEqual(subprocess.check_output(
                    ["git", "-C", str(ROOT), "rev-parse", f"{snapshot}:{path}"],
                    text=True,
                ).strip(), digest)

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
