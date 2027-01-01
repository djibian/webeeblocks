"""Differential proof-only contrast against the exact historical preflight.

Usage: python experiments/physical-mission-deadline/envelope_probe.py PATH
PATH is the parent physical_dynamic_preflight.py, hash verified separately.
No old evaluator is copied into production; the reference is the archived
real validator. No physical effects.
"""
import importlib.util
import random
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/physical"), str(ROOT / "tools/ci")]
import physical_dynamic_preflight as candidate
from test_physical_dynamic_preflight import canonical, number


def load_reference(path):
    spec = importlib.util.spec_from_file_location("reference_preflight", path)
    reference = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = reference
    spec.loader.exec_module(reference)
    return reference


def outcomes(module, ast):
    try:
        p = module.validate_bound_dynamic_program(ast)
        return (p.min_altitude_m, p.max_altitude_m,
                p.terminal_min_altitude_m, p.terminal_max_altitude_m)
    except module.DynamicPhysicalPreflightError as err:
        assert "nominal-altitude bounds" in str(err), err
        return None


def generated(seed, distances, heights, cases=1200):
    rng = random.Random(seed)

    def seq(depth):
        result = []
        for _ in range(rng.randint(0, 3)):
            choices = ["vertical", "wait"] + (["if", "repeat"] if depth else [])
            kind = rng.choice(choices)
            if kind == "vertical":
                result.append({"kind": kind, "direction": rng.choice(("up", "down")),
                               "distance_m": rng.choice(distances)})
            elif kind == "wait":
                result.append({"kind": kind, "seconds": 0.1})
            elif kind == "if":
                result.append({"kind": kind, "condition": number(1),
                               "then": seq(depth - 1), "else": seq(depth - 1)})
            else:
                result.append({"kind": kind, "count": rng.randint(1, 4), "body": seq(depth - 1)})
        return result

    for _ in range(cases):
        yield canonical([{"kind": "takeoff", "height_m": rng.choice(heights)},
                         *seq(3), {"kind": "land"}])


def contrast(reference, asts, *, exact):
    admitted = jointly_refused = conservative = 0
    example = None
    for ast in asts:
        old, new = outcomes(reference, ast), outcomes(candidate, ast)
        if old is None:
            assert new is None, ("unsafe reference refusal admitted", ast, new)
            jointly_refused += 1
        elif new is None:
            assert not exact, ("exact dyadic reference admission lost", ast, old)
            conservative += 1
            if example is None:
                example = (ast, old)
        else:
            assert new[0] <= old[0] and new[1] >= old[1], ("prefix under-enclosure", ast, old, new)
            assert new[2] <= old[2] and new[3] >= old[3], ("terminal under-enclosure", ast, old, new)
            if exact:
                assert old == new, ("dyadic extrema changed", ast, old, new)
            admitted += 1
    print(("dyadic" if exact else "decimal"), "jointly admitted", admitted,
          "jointly refused", jointly_refused, "candidate conservative refusal", conservative)
    if example is not None:
        print("first conservative refusal:", example)
    return conservative


def boundary_grid():
    # Exhaustively vary the literal repeat count and direction around the
    # actual finite range (both boundary-adjacent and interior). No effects.
    for height in (0.2, 0.26, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9,
                   1.0, 1.1, 1.2, 1.3, 1.4, 1.5):
        for distance in (0.1, 0.125, 0.15, 0.2, 0.25, 0.3, 0.31, 0.4, 0.5, 0.8):
            for direction in ("up", "down"):
                simple = {"kind": "vertical", "direction": direction, "distance_m": distance}
                opposite = {**simple, "direction": "down" if direction == "up" else "up"}
                for count in (1, 2, 3, 4, 7, 20):
                    for body in ([simple], [simple, opposite]):
                        yield canonical([{"kind": "takeoff", "height_m": height},
                                         {"kind": "repeat", "count": count, "body": body},
                                         {"kind": "land"}])


if __name__ == "__main__":
    from itertools import chain
    reference = load_reference(sys.argv[1])
    contrast(reference, generated(157, (0.125, 0.25, 0.5), (0.25, 0.5, 0.75, 1.0, 1.25)), exact=True)
    distances = (0.1, 0.125, 0.15, 0.2, 0.25, 0.31, 0.5)
    heights = (0.2, 0.26, 0.3, 0.5, 0.75, 0.8, 1.2, 1.5)
    assert contrast(reference, generated(157, distances, heights), exact=False) == 0
    assert contrast(reference, boundary_grid(), exact=False) == 0
    if "--extended" in sys.argv[2:]:
        contrast(reference, chain.from_iterable(
            generated(seed, distances, heights) for seed in range(158, 168)), exact=False)
