#!/usr/bin/env python3
"""Share one locked browser image between Firefox and Chrome project-file tests."""

import os
from pathlib import Path
import runpy
import subprocess
import sys

from prepare_webots_browser import prepare

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    image = prepare("chrome")
    classroom_image = prepare("chrome-qt")
    subprocess.run(
        [sys.executable, str(ROOT / "tools/ci/run_runtime_v2_firefox_project_files.py"),
         "--browser-image", image, "--classroom-browser-image", classroom_image],
        check=True,
    )
    runpy.run_path(
        str(ROOT / "tools/ci/prepare_runtime_v2_project_files_chrome.py"),
        run_name="__main__",
    )
    # Publish only after Firefox's complete oracle and Chrome preparation passed.
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            print(f"browser_image={image}", file=stream)
            print(f"classroom_browser_image={classroom_image}", file=stream)


if __name__ == "__main__":
    main()
