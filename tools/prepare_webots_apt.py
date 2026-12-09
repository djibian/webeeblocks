#!/usr/bin/env python3
"""Prepare authenticated APT indexes for software-rendered Webots CI.

The explicit refresh mode keeps the original official Ubuntu index authorities,
requests by-hash indexes, and lets APT fetch the same authenticated package
bytes from a bounded HTTPS mirror list. No relaxation of Release, TLS or
package verification; no retry of a native stimulus.

APT's ordinary verification remains mandatory. This modifies an ephemeral CI
container's source list, not the pinned Webots image or installed packages.
Unknown formats are refused rather than disabling other package repositories.
"""
from __future__ import annotations

# WEBEEBLOCKS_AUTHENTICATED_APT_MIRRORS_V1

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


MIRROR_LISTS = {
    'archive.ubuntu.com': ('webeeblocks-archive-mirrors.txt',
                           b'https://archive.ubuntu.com/ubuntu/\tpriority:1\n'
                           b'https://azure.archive.ubuntu.com/ubuntu/\tpriority:2 type:deb\n'),
    'security.ubuntu.com': ('webeeblocks-security-mirrors.txt',
                            b'https://security.ubuntu.com/ubuntu/\tpriority:1\n'
                            b'https://archive.ubuntu.com/ubuntu/\tpriority:2 type:deb\n'
                            b'https://azure.archive.ubuntu.com/ubuntu/\tpriority:3 type:deb\n'),
}
UBUNTU_SUITES = frozenset({'jammy', 'jammy-updates', 'jammy-security', 'jammy-backports'})
UBUNTU_LINE = re.compile(
    r'^(?P<prefix>[ \t]*(?P<kind>deb(?:-src)?)[ \t]+'
    r'(?:\[(?P<options>[^\]\r\n]+)\][ \t]+)?)'
    r'(?P<uri>[^ \t\r\n]+)[ \t]+(?P<suite>[^ \t\r\n]+)'
    r'(?P<components>[ \t]+[^#\r\n]+(?:#[^\r\n]*)?)(?P<eol>\r?\n)?$'
)


def mirror_source(line: str, sources_root: Path) -> tuple[str, str | None]:
    """Rewrite only an understood Ubuntu Jammy binary/source declaration."""
    if not line.strip() or line.lstrip().startswith('#'):
        return line, None
    match = UBUNTU_LINE.fullmatch(line)
    if not match:
        raise RuntimeError('unsupported APT source in authenticated mirror mode')
    uri = match['uri'].rstrip('/')
    suite = match['suite']
    expected_host = 'security.ubuntu.com' if suite == 'jammy-security' else 'archive.ubuntu.com'
    mirror_uri = 'mirror+file:' + str(sources_root / MIRROR_LISTS[expected_host][0])
    allowed = {f'http://{expected_host}/ubuntu', f'https://{expected_host}/ubuntu',
               mirror_uri}
    if suite not in UBUNTU_SUITES or uri not in allowed:
        raise RuntimeError('unexpected Ubuntu APT source in authenticated mirror mode: ' + uri + ' ' + suite)
    # Preserve ordinary architecture/keyring restrictions; reject unfamiliar
    # options instead of potentially retaining a trust or acquisition override.
    for option in (match['options'] or '').split():
        if not re.fullmatch(r'(?:arch=[a-z0-9,-]+|signed-by=/[A-Za-z0-9_./-]+)', option):
            raise RuntimeError('unsupported APT source option: ' + option)
    rewritten = line[:match.start('uri')] + mirror_uri + line[match.end('uri'):]
    return rewritten, suite if match['kind'] == 'deb' else None


def prepare(sources_root: Path, *, software_rendering: bool,
            authenticated_mirrors: bool = False) -> list[tuple[str, str, str]]:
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
    # The mirrorlists live outside sources.list.d and are fixed local policy.
    # Refuse pre-existing unexpected bytes (including a dangling symlink).
    mirror_edits = []
    if authenticated_mirrors:
        if not sources_root.is_absolute() or re.search(r'\s', str(sources_root)):
            raise RuntimeError('invalid APT mirrorlist root')
        for filename, expected in MIRROR_LISTS.values():
            path = sources_root / filename
            if path.is_symlink() or (path.exists() and
                                     (not path.is_file() or path.read_bytes() != expected)):
                raise RuntimeError('unexpected APT mirrorlist: ' + str(path))
            if not path.exists():
                mirror_edits.append((path, expected))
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
        if not authenticated_mirrors and CUDA_HOST not in text:
            continue
        if path.suffix == '.sources':
            if CUDA_HOST in text:
                raise RuntimeError('unsupported NVIDIA Deb822 source: ' + str(path))
            if authenticated_mirrors and any(line.strip() and not line.lstrip().startswith('#')
                                               for line in text.splitlines()):
                raise RuntimeError('unsupported active Deb822 source in authenticated mirror mode: ' + str(path))
            continue
        changed = []
        for line in text.splitlines(keepends=True):
            if CUDA_HOST in line and not line.lstrip().startswith('#'):
                if not CUDA_LINE.fullmatch(line.rstrip('\r\n')):
                    raise RuntimeError('unexpected NVIDIA repository declaration: ' + str(path))
                changed.append('# WEBEEBLOCKS_SOFTWARE_RENDERING_ONLY ' + line)
            elif authenticated_mirrors:
                rewritten, suite = mirror_source(line, sources_root)
                changed.append(rewritten)
                if suite is not None:
                    suites.add(suite)
            else:
                changed.append(line)
        replacement = ''.join(changed).encode('utf-8')
        if replacement != original:
            edits.append((path, original, replacement))
    if authenticated_mirrors and suites != UBUNTU_SUITES:
        raise RuntimeError('incomplete Ubuntu Jammy mirror suite set: ' + repr(sorted(suites)))
    # No partial disabling if a later entry is unrecognizable.
    for path, original, replacement in edits:
        if path.read_bytes() != original:
            raise RuntimeError('APT source changed during validation: ' + str(path))
    result = []
    for path, expected in mirror_edits:
        # Exclusive creation: never replace an unexpected concurrent file.
        with path.open('xb') as stream:
            stream.write(expected)
        result.append((str(path), 'absent', hashlib.sha256(expected).hexdigest()))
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
        '-o', 'Acquire::By-Hash=force',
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
    # The no-argument historical mode still performs CUDA isolation only.
    edits = prepare(Path('/etc/apt'),
                    software_rendering=os.environ.get('LIBGL_ALWAYS_SOFTWARE') == 'true',
                    authenticated_mirrors=refresh)
    if refresh:
        print('WEBEEBLOCKS_APT_AUTHENTICATED_MIRRORS index=official-https package_fallback=bounded', flush=True)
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
