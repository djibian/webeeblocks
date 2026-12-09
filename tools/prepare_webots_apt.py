#!/usr/bin/env python3
"""Prepare authenticated APT indexes for software-rendered Webots CI.

APT's ordinary verification remains mandatory. This modifies an ephemeral CI
container's source list, not the pinned Webots image or installed packages.
Unknown formats are refused rather than disabling other package repositories.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

CUDA_HOST = 'developer.download.nvidia.com'
CUDA_REPO = 'https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64'
CUDA_LINE = re.compile(
    r'^\s*deb(?:-src)?\s+(?:\[[^\]\r\n]+\]\s+)?'
    + re.escape(CUDA_REPO) + r'/?\s+/\s*(?:#.*)?$'
)


def prepare(sources_root: Path, *, software_rendering: bool) -> list[tuple[str, str, str]]:
    """Return path/before/after hashes; reject ambiguity before any write."""
    if not software_rendering:
        raise RuntimeError('NVIDIA source may only be disabled with software rendering')
    if not sources_root.is_dir():
        raise RuntimeError('APT configuration directory unavailable')
    if sources_root.is_symlink():
        raise RuntimeError('unsafe APT configuration directory: ' + str(sources_root))
    paths = [sources_root / 'sources.list']
    parts = sources_root / 'sources.list.d'
    if parts.exists() or parts.is_symlink():
        if parts.is_symlink() or not parts.is_dir():
            raise RuntimeError('invalid APT sourceparts directory')
        paths.extend(sorted(p for p in parts.iterdir() if p.suffix in ('.list', '.sources')))
    edits = []
    for path in paths:
        if path.is_symlink():
            raise RuntimeError('unsafe APT configuration file: ' + str(path))
        if not path.exists():
            continue
        if not path.is_file():
            raise RuntimeError('unsafe APT configuration file: ' + str(path))
        original = path.read_bytes()
        text = original.decode('utf-8')
        if CUDA_HOST not in text:
            continue
        if path.suffix == '.sources':
            raise RuntimeError('unsupported NVIDIA Deb822 source: ' + str(path))
        changed = []
        for line in text.splitlines(keepends=True):
            if CUDA_HOST in line and not line.lstrip().startswith('#'):
                if not CUDA_LINE.fullmatch(line.rstrip('\r\n')):
                    raise RuntimeError('unexpected NVIDIA repository declaration: ' + str(path))
                changed.append('# WEBEEBLOCKS_SOFTWARE_RENDERING_ONLY ' + line)
            else:
                changed.append(line)
        replacement = ''.join(changed).encode('utf-8')
        if replacement != original:
            edits.append((path, original, replacement))
    # No partial disabling if a later entry is unrecognizable.
    for path, original, replacement in edits:
        if path.read_bytes() != original:
            raise RuntimeError('APT source changed during validation: ' + str(path))
    result = []
    for path, original, replacement in edits:
        path.write_bytes(replacement)
        digest = lambda value: hashlib.sha256(value).hexdigest()
        result.append((str(path), digest(original), digest(replacement)))
    return result


def refresh_index() -> None:
    """Refresh authenticated indexes strictly, and retain evidence for #965.

    No source is disabled here. In particular, retain Ubuntu security and
    APT signature/expiry checks. No-Cache is a request to compliant proxies,
    not proof that a mirror has a coherent current package inventory.
    """
    print('WEBEEBLOCKS_APT_STRICT_REFRESH_BEGIN', flush=True)
    subprocess.run([
        'apt-get', '--error-on=any',
        '-o', 'Acquire::http::No-Cache=true',
        '-o', 'Acquire::https::No-Cache=true',
        'update',
    ], check=True)
    # #965: all five observed 404s selected the same dbus package versions.
    # Record the effective candidates and their origin before installation.
    subprocess.run([
        'apt-cache', 'policy', 'dbus', 'libdbus-1-3', 'dbus-user-session',
    ], check=True)
    print('WEBEEBLOCKS_APT_STRICT_REFRESH_COMPLETE', flush=True)


def main() -> None:
    refresh = sys.argv[1:] == ['--refresh-index']
    if sys.argv[1:] and not refresh:
        raise SystemExit('usage: prepare_webots_apt.py [--refresh-index]')
    # All callers of strict refresh explicitly use software rendering. Apply
    # the existing exact CUDA-only isolation before requiring every index.
    # Otherwise an irrelevant CUDA mirror could block a native witness.
    edits = prepare(Path('/etc/apt'), software_rendering=os.environ.get('LIBGL_ALWAYS_SOFTWARE') == 'true')
    for path, before, after in edits:
        print(f'WEBEEBLOCKS_APT_NVIDIA_DISABLED path={path} sha256_before={before} sha256_after={after}')
    if not edits:
        print('WEBEEBLOCKS_APT_NVIDIA_NOT_PRESENT_OR_ALREADY_DISABLED')
    if refresh:
        try:
            refresh_index()
        except subprocess.CalledProcessError as error:
            raise SystemExit(error.returncode) from error


if __name__ == '__main__':
    main()
