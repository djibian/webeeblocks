"""Compatibility preflight for existing route build callers; never generate C or worlds."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

if __name__ == '__main__':
    for relative in (
        'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c',
        'controllers/grand_prix_route_flight/gp_route_takeoff_profile.h',
    ):
        if not (ROOT / relative).is_file():
            raise FileNotFoundError(relative)
