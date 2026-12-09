#!/usr/bin/env python3
"""Build a local R2025a browser profile with locked inputs and no network at install."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PROFILES = ("chrome", "chrome-qt", "chrome-websocket")
INPUTS = Path(__file__).with_name("webots_browser")
IMAGE_DIGEST = re.compile(r"[a-z0-9.-]+(?:/[a-z0-9_.-]+)+@sha256:[0-9a-f]{64}")
GOOGLE_ARCHIVE = "https://dl.google.com/linux/chrome/deb/"


def verify_chrome(path: Path, size: int, digest: str) -> None:
    with path.open("rb") as package:
        if os.fstat(package.fileno()).st_size != size:
            raise ValueError(f"Unexpected Chrome package size: {path}")
        actual = hashlib.sha256()
        for block in iter(lambda: package.read(1024 * 1024), b""):
            actual.update(block)
    if actual.hexdigest() != digest:
        raise ValueError(f"Unexpected Chrome package SHA-256: {path}")


def prepare(profile: str, *, chrome_deb: Path | None = None, offline: bool = False) -> str:
    if profile not in PROFILES:
        raise ValueError(f"Unknown browser profile: {profile!r}")
    lock = json.loads((INPUTS / "inputs.json").read_text(encoding="utf-8"))
    base, closure = lock["webots_image"], lock["closure_image"]
    for image in (base, closure):
        if not IMAGE_DIGEST.fullmatch(image):
            raise ValueError(f"Unpinned input image: {image!r}")
    chrome = lock["chrome"]
    if not re.fullmatch(r"pool/main/g/google-chrome-stable/google-chrome-stable_[0-9.]+-[0-9]+_amd64\.deb",
                       chrome["path"]):
        raise ValueError("Invalid locked Chrome archive path")

    for image in (base, closure):
        present = subprocess.run(["docker", "image", "inspect", image],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if present.returncode:
            if offline:
                raise ValueError(f"Exact image is unavailable locally: {image}")
            subprocess.run(["docker", "pull", "--platform", "linux/amd64", image],
                           stdout=sys.stderr, check=True)

    print(f"Webots browser inputs: {profile} {base} {closure} Chrome sha256:{chrome['sha256']}",
          file=sys.stderr)
    with tempfile.TemporaryDirectory(prefix="wbb-webots-browser-") as directory:
        context = Path(directory)
        package = context / "chrome.deb"
        runner_temp = os.environ.get("RUNNER_TEMP")
        cache = (Path(runner_temp) / f"wbb-chrome-{chrome['sha256']}.deb") if runner_temp else None
        if chrome_deb is None and cache is not None and cache.is_file():
            chrome_deb = cache
        if chrome_deb is not None:
            shutil.copyfile(chrome_deb, package)
        else:
            if offline:
                raise ValueError("An exact local Chrome package is required for offline mode")
            subprocess.run(["curl", "--fail", "--silent", "--show-error", "--proto", "=https",
                            "--output", str(package), GOOGLE_ARCHIVE + chrome["path"]], check=True)
        verify_chrome(package, chrome["size"], chrome["sha256"])
        if chrome_deb is None and cache is not None:
            with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as pending:
                try:
                    with package.open("rb") as source:
                        shutil.copyfileobj(source, pending)
                    pending.close()
                    os.replace(pending.name, cache)
                finally:
                    Path(pending.name).unlink(missing_ok=True)
        shutil.copyfile(INPUTS / "install.sh", context / "install.sh")
        shutil.copyfile(INPUTS.parent.parent / "prepare_webots_apt.py", context / "prepare_webots_apt.py")
        iidfile = context / "image-id"
        subprocess.run(["docker", "build", "--pull=false", "--platform", "linux/amd64", "--network", "none",
                        "--iidfile", str(iidfile), "--file", str(INPUTS / "Dockerfile"),
                        "--build-arg", f"WEBOTS_BASE_IMAGE={base}",
                        "--build-arg", f"WEBOTS_CLOSURE_IMAGE={closure}",
                        "--build-arg", f"WEBOTS_BROWSER_PROFILE={profile}", str(context)],
                       stdout=sys.stderr, check=True)
        result = iidfile.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", result):
            raise ValueError(f"Invalid offline-profile image ID: {result!r}")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--chrome-deb", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(prepare(args.profile, chrome_deb=args.chrome_deb, offline=args.offline))
