#!/usr/bin/env python3
"""Prepare authenticated APT indexes for software-rendered Webots CI.

The explicit refresh mode binds Ubuntu indexes AND package downloads to one
recent official archive snapshot in the ephemeral container. No live-mirror
fallback and no relaxation of Release, TLS or package verification.

APT's ordinary verification remains mandatory. This modifies an ephemeral CI
container's source list, not the pinned Webots image or installed packages.
Unknown formats are refused rather than disabling other package repositories.
"""
from __future__ import annotations

# WEBEEBLOCKS_COHERENT_APT_SNAPSHOT_V1

from datetime import datetime, timedelta, timezone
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


SNAPSHOT_ROOT = 'https://snapshot.ubuntu.com/ubuntu/'
UBUNTU_SUITES = frozenset({'jammy', 'jammy-updates', 'jammy-security', 'jammy-backports'})
UBUNTU_LINE = re.compile(
    r'^(?P<prefix>[ \t]*(?P<kind>deb(?:-src)?)[ \t]+'
    r'(?:\[(?P<options>[^\]\r\n]+)\][ \t]+)?)'
    r'(?P<uri>[^ \t\r\n]+)[ \t]+(?P<suite>[^ \t\r\n]+)'
    r'(?P<components>[ \t]+[^#\r\n]+(?:#[^\r\n]*)?)(?P<eol>\r?\n)?$'
)


def recent_snapshot_id(now: datetime) -> str:
    """Previous UTC day at noon: a completed archive state, 12–36h old.

    Selection is per preparation, not a forever pin. Record the ID; all Ubuntu
    sources in this transaction use it. APT still enforces metadata validity.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('snapshot clock must be timezone aware')
    previous = now.astimezone(timezone.utc).date() - timedelta(days=1)
    return previous.strftime('%Y%m%dT120000Z')


def snapshot_source(line: str, snapshot_id: str) -> tuple[str, str | None]:
    """Rewrite only an understood Ubuntu Jammy binary/source declaration."""
    if not line.strip() or line.lstrip().startswith('#'):
        return line, None
    match = UBUNTU_LINE.fullmatch(line)
    if not match:
        raise RuntimeError('unsupported APT source in coherent snapshot mode')
    uri = match['uri'].rstrip('/')
    suite = match['suite']
    snapshot_uri = SNAPSHOT_ROOT + snapshot_id
    expected_host = 'security.ubuntu.com' if suite == 'jammy-security' else 'archive.ubuntu.com'
    allowed = {f'http://{expected_host}/ubuntu', f'https://{expected_host}/ubuntu',
               snapshot_uri}
    if suite not in UBUNTU_SUITES or uri not in allowed:
        raise RuntimeError('unexpected Ubuntu APT source in coherent snapshot mode: ' + uri + ' ' + suite)
    # Preserve ordinary architecture/keyring restrictions; reject unfamiliar
    # options instead of potentially retaining a trust or snapshot override.
    for option in (match['options'] or '').split():
        if not re.fullmatch(r'(?:arch=[a-z0-9,-]+|signed-by=/[A-Za-z0-9_./-]+)', option):
            raise RuntimeError('unsupported APT source option: ' + option)
    rewritten = line[:match.start('uri')] + snapshot_uri + '/' + line[match.end('uri'):]
    return rewritten, suite if match['kind'] == 'deb' else None


def prepare(sources_root: Path, *, software_rendering: bool,
            snapshot_id: str | None = None) -> list[tuple[str, str, str]]:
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
    if snapshot_id is not None:
        if not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z', snapshot_id):
            raise ValueError('invalid Ubuntu snapshot identifier')
        datetime.strptime(snapshot_id, '%Y%m%dT%H%M%SZ')
    suites = set()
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
        if snapshot_id is None and CUDA_HOST not in text:
            continue
        if path.suffix == '.sources':
            if CUDA_HOST in text:
                raise RuntimeError('unsupported NVIDIA Deb822 source: ' + str(path))
            if snapshot_id is not None and any(line.strip() and not line.lstrip().startswith('#')
                                               for line in text.splitlines()):
                raise RuntimeError('unsupported active Deb822 source in coherent snapshot mode: ' + str(path))
            continue
        changed = []
        for line in text.splitlines(keepends=True):
            if CUDA_HOST in line and not line.lstrip().startswith('#'):
                if not CUDA_LINE.fullmatch(line.rstrip('\r\n')):
                    raise RuntimeError('unexpected NVIDIA repository declaration: ' + str(path))
                changed.append('# WEBEEBLOCKS_SOFTWARE_RENDERING_ONLY ' + line)
            elif snapshot_id is not None:
                rewritten, suite = snapshot_source(line, snapshot_id)
                changed.append(rewritten)
                if suite is not None:
                    suites.add(suite)
            else:
                changed.append(line)
        replacement = ''.join(changed).encode('utf-8')
        if replacement != original:
            edits.append((path, original, replacement))
    if snapshot_id is not None and suites != UBUNTU_SUITES:
        raise RuntimeError('incomplete Ubuntu Jammy snapshot suite set: ' + repr(sorted(suites)))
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
        '-o', 'Acquire::Check-Date=true',
        '-o', 'Acquire::Check-Valid-Until=true',
        'update',
    ], check=True)
    # #965: all five observed 404s selected the same dbus package versions.
    # Record the effective candidates and their origin before installation.
    subprocess.run([
        'apt-cache', 'policy', 'dbus', 'libdbus-1-3', 'dbus-user-session', 'libcups2',
    ], check=True)
    print('WEBEEBLOCKS_APT_STRICT_REFRESH_COMPLETE', flush=True)


def main() -> None:
    refresh = sys.argv[1:] == ['--refresh-index']
    if sys.argv[1:] and not refresh:
        raise SystemExit('usage: prepare_webots_apt.py [--refresh-index]')
    # All callers of strict refresh explicitly use software rendering. Apply
    # the existing exact CUDA-only isolation before requiring every index.
    # Otherwise an irrelevant CUDA mirror could block a native witness.
    snapshot_id = recent_snapshot_id(datetime.now(timezone.utc)) if refresh else None
    # The no-argument historical mode still performs CUDA isolation only.
    edits = prepare(Path('/etc/apt'),
                    software_rendering=os.environ.get('LIBGL_ALWAYS_SOFTWARE') == 'true',
                    snapshot_id=snapshot_id)
    if refresh:
        print(f'WEBEEBLOCKS_APT_UBUNTU_SNAPSHOT id={snapshot_id}', flush=True)
    label = 'WEBEEBLOCKS_APT_SOURCE_PREPARED' if refresh else 'WEBEEBLOCKS_APT_NVIDIA_DISABLED'
    for path, before, after in edits:
        print(f'{label} path={path} sha256_before={before} sha256_after={after}')
    if not edits:
        print('WEBEEBLOCKS_APT_SOURCES_ALREADY_PREPARED' if refresh
              else 'WEBEEBLOCKS_APT_NVIDIA_NOT_PRESENT_OR_ALREADY_DISABLED')
    if refresh:
        try:
            refresh_index()
        except subprocess.CalledProcessError as error:
            raise SystemExit(error.returncode) from error


if __name__ == '__main__':
    main()
