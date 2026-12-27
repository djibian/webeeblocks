"""Canonical classroom free-flight context, independent of any pupil activity.

The finite, level floor is the existing 4 m square practice geometry; its
extent is a native support boundary, not a Grand Prix course or mission.
"""
from dataclasses import dataclass

FREE_FLIGHT_IDENTIFIER = "gp-free-flight-v1"
FREE_FLIGHT_HALF_EXTENT = 2.0


@dataclass(frozen=True)
class FreeFlight:
    identifier: str = FREE_FLIGHT_IDENTIFIER


FREE_FLIGHT = FreeFlight()
