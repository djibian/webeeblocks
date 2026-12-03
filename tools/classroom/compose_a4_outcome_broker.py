"""Deterministic A1/A2/A3/A4/A7 school-only broker composition; NEVER mutate physical broker."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.grand_prix.route_broker_outcome_v2 import compose_route_outcome_broker

SHARED = ROOT / "controllers/crazyflie_runtime_v2/file_broker_runtime.cpp"
OUTPUT = ROOT / "controllers/crazyflie_classroom_v2/build/file_broker_classroom.cpp"

def compose_classroom_outcome_broker(source: str) -> str:
    if type(source) is not str:
        raise TypeError("broker input must be source text")
    return compose_route_outcome_broker(source, classroom=True)

def main() -> None:
    text = compose_classroom_outcome_broker(SHARED.read_text(encoding="utf-8"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")

if __name__ == "__main__":
    main()
