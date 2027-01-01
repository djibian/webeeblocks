#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import subprocess
from types import SimpleNamespace
import sys

ROOT = Path(__file__).resolve().parents[2]
PHYSICAL = ROOT / "tools" / "physical"
if str(PHYSICAL) not in sys.path:
    sys.path.insert(0, str(PHYSICAL))

import dynamic_physical_run as subject  # noqa: E402


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class FakeBackend:
    ast_binding = "canonical-ast"
    safety_evidence = SimpleNamespace(ast_binding=ast_binding)

    def __init__(self) -> None:
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


class FakePrepared:
    safety_evidence = FakeBackend.safety_evidence

    def close(self):
        pass


def test_exact_backend_and_one_shot_execution() -> None:
    original_backend = subject.TrustedDynamicPhysicalBackend
    original_interpreter = subject.BoundSharedInterpreter
    original_prepared = subject.PreparedSharedProgram

    class ExactBackend(FakeBackend):
        pass

    class FakeInterpreter:
        calls: list[tuple[str, object, object]] = []

        def __init__(self, ast_binding: str, backend: object, *, safety_evidence) -> None:
            require(safety_evidence is backend.safety_evidence, "one exact preflight proof must be reused")
            self.ast_binding = ast_binding
            self.backend = backend

        def run(self, *, assert_run_open=None, prepared=None):
            require(type(prepared) is FakePrepared, "prepared worker was not passed through")
            self.calls.append((self.ast_binding, self.backend, assert_run_open))
            return SimpleNamespace(remaining_budget=7, variables={})

    subject.TrustedDynamicPhysicalBackend = ExactBackend
    subject.BoundSharedInterpreter = FakeInterpreter
    subject.PreparedSharedProgram = FakePrepared
    try:
        backend = ExactBackend()
        run = subject.BoundDynamicPhysicalRun(backend, prepared=FakePrepared())
        guard = lambda: None
        result = run.execute(assert_run_open=guard)
        require(result.accepted is True, "successful bound run must return non-authority acceptance data")
        require(
            FakeInterpreter.calls == [("canonical-ast", backend, guard)],
            "dynamic run must execute exactly the bound shared interpreter/backend pair and cancellation assertion",
        )
        try:
            run.execute()
        except subject.DynamicPhysicalRunError as exc:
            require("one-shot" in str(exc), "second execution failed for wrong reason")
        else:
            raise AssertionError("bound dynamic physical run was reusable")
        run.close()
        require(backend.closed == 1, "dynamic run must close backend-owned observers")
    finally:
        subject.TrustedDynamicPhysicalBackend = original_backend
        subject.BoundSharedInterpreter = original_interpreter
        subject.PreparedSharedProgram = original_prepared


def test_interpreter_failure_is_fail_closed_but_cleanup_remains_explicit() -> None:
    original_backend = subject.TrustedDynamicPhysicalBackend
    original_interpreter = subject.BoundSharedInterpreter
    original_prepared = subject.PreparedSharedProgram

    class ExactBackend(FakeBackend):
        pass

    class FailingInterpreter:
        def __init__(self, _ast_binding: str, _backend: object, *, safety_evidence) -> None:
            require(safety_evidence is _backend.safety_evidence, "proof was not reused")

        def run(self, *, assert_run_open=None, prepared=None):
            require(assert_run_open is None, "unexpected assertion for unbound unit test")
            raise RuntimeError("worker lost")

    subject.TrustedDynamicPhysicalBackend = ExactBackend
    subject.BoundSharedInterpreter = FailingInterpreter
    subject.PreparedSharedProgram = FakePrepared
    try:
        backend = ExactBackend()
        run = subject.BoundDynamicPhysicalRun(backend, prepared=FakePrepared())
        try:
            run.execute()
        except subject.DynamicPhysicalRunError as exc:
            require("failed closed" in str(exc), "interpreter failure escaped fail-closed boundary")
        else:
            raise AssertionError("interpreter failure was accepted")
        require(backend.closed == 0, "run wrapper must not hide teardown outcome during execution failure")
        run.close()
        require(backend.closed == 1, "trusted host can still perform explicit terminal cleanup")
    finally:
        subject.TrustedDynamicPhysicalBackend = original_backend
        subject.BoundSharedInterpreter = original_interpreter
        subject.PreparedSharedProgram = original_prepared


def run_production_regression(relative_path: str, label: str) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / relative_path)],
        text=True,
        capture_output=True,
    )
    if result.stdout.strip():
        print(result.stdout.strip())
    if result.returncode:
        if result.stderr.strip():
            print(result.stderr.strip(), file=sys.stderr)
        raise AssertionError(label)


def main() -> int:
    subprocess.run(["node", str(ROOT / "tools/ci/test_physical_hover_project.js")],
                   cwd=ROOT, check=True)
    run_production_regression(
        "tools/ci/test_physical_admission_observers.py",
        "causal PARAM, first LOG sample and confirmed deletion through production takeoff must pass",
    )
    run_production_regression(
        "tools/ci/test_physical_pre_takeoff_range_readiness.py",
        "pre-takeoff range veto through the real production transport must pass",
    )
    run_production_regression("tools/ci/test_physical_fail_554.py", "exact historical #554 regression must pass")
    test_exact_backend_and_one_shot_execution()
    test_interpreter_failure_is_fail_closed_but_cleanup_remains_explicit()
    # These production-host regressions install broad fake trusted-host surfaces.
    # Run each in a fresh interpreter so one oracle cannot leak monkeypatch state
    # into the next and manufacture a false product-path failure.
    run_production_regression(
        "tools/ci/test_dynamic_run_activation.py",
        "production dynamic activation/dispatch regression must pass",
    )
    run_production_regression(
        "tools/ci/test_physical_dynamic_run_activation.py",
        "production dynamic host range/recovery regression must pass",
    )
    print(
        "PASS dynamic physical run owner: exact bound shared interpreter, one-shot execution, "
        "production activation/dispatch, fresh range host path and terminal recovery"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
