#!/usr/bin/env python3
"""Fail closed on any ambiguous or changed inert-robot seam."""

from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest

from isolate_historical_sensor_probe import LEGACY_UI, isolate


class SensorProbeIsolationTests(unittest.TestCase):
    def test_exact_reversible_projection(self):
        prefix = b'WorldInfo { coordinateSystem "NUE" }\n'
        suffix = b'DEF ROBOT Pioneer3dx {\n  controller "my_controller"\n}\n'
        original = prefix + LEGACY_UI + suffix
        with TemporaryDirectory() as directory:
            world = Path(directory) / 'probe.wbt'
            world.write_bytes(original)
            before, after = isolate(world)
            self.assertEqual(world.read_bytes(), prefix + suffix)
            self.assertEqual(before, hashlib.sha256(original).hexdigest())
            self.assertEqual(after, hashlib.sha256(prefix + suffix).hexdigest())
            self.assertEqual(world.read_bytes()[:len(prefix)] + LEGACY_UI +
                             world.read_bytes()[len(prefix):], original)
            for invalid in (
                prefix + suffix,
                original + LEGACY_UI,
                original.replace(b'supervisor TRUE', b'supervisor FALSE'),
                original.replace(b'window "blockly"', b'window "other"'),
                original.replace(b'  supervisor TRUE', b'  children [ Shape {} ]\n  supervisor TRUE'),
                original.replace(b'Pioneer3dx', b'Crazyflie'),
                original.replace(b'controller "my_controller"', b'controller "other"'),
                original + b'Robot { controller "supervisor" }\n',
                original + b'Robot { window "blockly" }\n',
                original + suffix,
            ):
                with self.subTest(invalid=invalid):
                    world.write_bytes(invalid)
                    with self.assertRaises(ValueError):
                        isolate(world)
                    self.assertEqual(world.read_bytes(), invalid)


if __name__ == '__main__':
    unittest.main()
