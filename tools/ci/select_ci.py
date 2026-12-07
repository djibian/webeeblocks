#!/usr/bin/env python3
"""Select full decision CI; keep bounded Draft observations separate."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

@dataclass(frozen=True)
class Selection:
    runtime: bool
    webots: bool
    full: bool
    reason: str
    paths: tuple[str, ...]

    def outputs(self) -> dict[str, str]:
        return {
            "runtime": str(self.runtime).lower(),
            "webots": str(self.webots).lower(),
            "full": str(self.full).lower(),
            "reason": self.reason,
        }

def select(paths: Iterable[str], *, force_full: bool = False) -> Selection:
    changed = tuple(sorted({path.strip() for path in paths if path.strip()}))
    # Decision candidates run both complete suites. There is no certified
    # non-interference boundary in this repository: even documentation and
    # experiment data can be package or qualification inputs. Never infer
    # independence from an unrecognized reference or a path classification.
    # Draft selection below is non-decision evidence and remains separate.
    reason = ("scheduled or manual full verification" if force_full
              else "conservative full verification")
    return Selection(True, True, True, reason, changed)


def git_changed_paths(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.splitlines()

def write_github_output(path: Path, selection: Selection) -> None:
    with path.open("a", encoding="utf-8") as stream:
        for key, value in selection.outputs().items():
            stream.write(f"{key}={value}\n")

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--base-ref", default="")
    parser.add_argument("--draft", default="false")
    parser.add_argument("--paths-file", type=Path)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()

    if args.draft.lower() == "true":
        # V5 Draft stays non-decision: run the *existing* native suites when
        # the new Grand Prix evaluator implementation is changed, without
        # creating an experimental workflow or advertising the Ready CI Gate.
        # Other Drafts keep their current cheap host-only selection.
        draft_paths = (git_changed_paths(args.base, args.head)
                       if args.event == "pull_request" and args.base and args.head
                       else [])
        if any(path in draft_paths for path in (
                "packaging/windows/progression_launcher.c",
                "packaging/windows/progression_launcher.py",
                "tools/ci/test_progression_native_launcher.py")):
            # Owner #1165 requires Windows native evidence before Ready.
            # Reuse the full Runtime owner without publishing a decision Gate.
            selection = Selection(True, False, True,
                "draft native Windows launcher qualification", tuple(sorted(set(draft_paths))))
        elif "tools/grand_prix/evaluator_publisher_v2.py" in draft_paths:
            selection = Selection(True, True, False,
                "draft Grand Prix native evaluator qualification", tuple(sorted(set(draft_paths))))
        else:
            selection = Selection(False, False, False, "draft PR", ())
    else:
        force_full = args.event != "pull_request"
        if args.paths_file:
            paths = args.paths_file.read_text(encoding="utf-8").splitlines()
        elif force_full:
            paths = ()
        elif args.base and args.head:
            paths = git_changed_paths(args.base, args.head)
        else:
            paths = ()
        selection = select(paths, force_full=force_full)

    if args.github_output:
        write_github_output(args.github_output, selection)
    print(json.dumps({**selection.outputs(), "paths": selection.paths}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
