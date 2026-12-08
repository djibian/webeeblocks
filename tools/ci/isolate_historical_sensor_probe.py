#!/usr/bin/env python3
"""Remove only the inert legacy UI robot from the localized sensor witness."""

import argparse
import hashlib
from pathlib import Path


LEGACY_UI = b'Robot {\n  controller "supervisor"\n  supervisor TRUE\n  window "blockly"\n}\n'


def isolate(world: Path) -> tuple[str, str]:
    original = world.read_bytes()
    if (original.count(LEGACY_UI) != 1 or
            original.count(b'DEF ROBOT Pioneer3dx {') != 1 or
            original.count(b'controller "my_controller"') != 1 or
            original.count(b'controller "supervisor"') != 1 or
            original.count(b'window "blockly"') != 1):
        raise ValueError('unexpected historical sensor-probe world identity')
    offset = original.index(LEGACY_UI)
    isolated = original[:offset] + original[offset + len(LEGACY_UI):]
    if isolated[:offset] + LEGACY_UI + isolated[offset:] != original:
        raise ValueError('sensor-probe world rewrite changed unrelated bytes')
    if world.read_bytes() != original:
        raise ValueError('sensor-probe world changed during preparation')
    world.write_bytes(isolated)
    return hashlib.sha256(original).hexdigest(), hashlib.sha256(isolated).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('world', type=Path)
    args = parser.parse_args()
    before, after = isolate(args.world)
    print(f'PASS isolated historical sensor probe: sha256_before={before} sha256_after={after}')


if __name__ == '__main__':
    main()
