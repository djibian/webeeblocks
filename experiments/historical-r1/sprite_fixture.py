#!/usr/bin/env python3
"""#1176 R1b: host-only filesystem fixtures, not a Blockly or Webots qualification."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'plugins/robot_windows/blockly_v2/prepare_blockly_vendor.js'
EXPECTED_BLOB = '9d6eb62dd5e57eda4b6acc6bc9c4d7d566f0904a'


def main():
    actual = subprocess.check_output(['git', 'hash-object', str(SOURCE)], text=True).strip()
    if actual != EXPECTED_BLOB:
        raise RuntimeError(f'unexpected preparer blob: {actual}')
    svg = b'<svg>fixture</svg>\n'
    png = b'fixture raster bytes\x00'
    results = []
    failures = {'missing-svg', 'mismatched-svg', 'missing-png', 'wrong-reference-count'}
    cases = ['baseline', 'legacy-other-files-absent', 'missing-svg', 'mismatched-svg',
             'missing-png', 'changed-png', 'crlf-svg', 'wrong-reference-count']
    for case in cases:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plugin = root / 'blockly_v2'
            npm = plugin / 'node_modules/blockly'
            hist = root / 'blockly/google-blockly-31ee4ea/media'
            (npm / 'media').mkdir(parents=True)
            (npm / 'msg').mkdir()
            hist.mkdir(parents=True)
            shutil.copyfile(SOURCE, plugin / SOURCE.name)
            (npm / 'package.json').write_text('{"version":"13.2.1"}')
            (npm / 'blockly_compressed.js').write_text('"sprites.svg"; ' *
                                                       (2 if case == 'wrong-reference-count' else 3))
            (npm / 'blocks_compressed.js').write_text('// fake')
            (npm / 'msg/fr.js').write_text('// fake')
            (npm / 'media/sprites.svg').write_bytes(svg)
            if case != 'missing-svg':
                (hist / 'sprites.svg').write_bytes(
                    b'<svg>different</svg>\n' if case == 'mismatched-svg'
                    else svg.replace(b'\n', b'\r\n') if case == 'crlf-svg' else svg)
            if case != 'missing-png':
                (hist / 'sprites.png').write_bytes(png + b'changed' if case == 'changed-png' else png)
            if case != 'legacy-other-files-absent':
                (hist.parent / 'other.js').write_text('// other old file')
            run = subprocess.run(['node', str(plugin / SOURCE.name)], capture_output=True,
                                 text=True, timeout=10)
            if (run.returncode == 0) != (case not in failures):
                raise AssertionError((case, run.stderr))
            digest = None
            if run.returncode == 0:
                output = plugin / 'vendor/media/sprites.png'
                if output.read_bytes() != (hist / 'sprites.png').read_bytes():
                    raise AssertionError('raster bytes changed')
                if (plugin / 'vendor/blockly_compressed.js').read_text().count('sprites.png') != 3:
                    raise AssertionError('rewrite differs')
                digest = hashlib.sha256(output.read_bytes()).hexdigest()
            error = next((line for line in run.stderr.splitlines() if line.startswith('Error:')), None)
            results.append({'case': case, 'exit': run.returncode,
                            'output_png_sha256': digest, 'error': error})
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
