"""Host-only variable Grand Prix world composition, NOT a flight qualification.

This composes the already verified static CoursePlan scene with the *declared*
route flight, Robot Window, and non-colliding Supervisor identities. The active
evaluator publisher, fresh RESET/admission, real contacts and sensors, and the
Linux user journey are separate deliverables. This module NEVER runs Webots or
grants READY; without a live evaluator the native flight guard must refuse
TAKEOFF. Do not offer this scene from the user-facing launcher yet.
"""
from tools.grand_prix.course_static_world_v2 import static_course_world
from tools.grand_prix.route_solid_v2 import _static_aircraft_world
from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER, FREE_FLIGHT_HALF_EXTENT
from tools.grand_prix.route_courses_v2 import CoursePlan, active_course_from_identifier

FLIGHT_CONTROLLER = "grand_prix_route_flight"
ROBOT_WINDOW = "grand_prix_route_v2"
EVALUATOR_CONTROLLER = "grand_prix_route_evaluator"
EVALUATOR_DEF = "GP_ROUTE_EVALUATOR"
DEDICATED_WORLD_DEF = "WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD"

_INERT_FLIGHT = ('  controller "<none>"\n'
                 '  window "<none>"\n'
                 '  supervisor TRUE\n')


def active_course_world(course):
    """Serialize host-only WorldInfo, robot and evaluator for one CoursePlan.

    Physical L/H/final solids and course boundaries come exclusively from
    static_course_world, which rejects noncanonical or changed scene anchors.
    No hidden route/seed is included in Blockly or the pupil project.
    """
    if type(course) is not CoursePlan or active_course_from_identifier(course.identifier) != course:
        raise ValueError("canonical CoursePlan required")
    return _activate_static_aircraft(static_course_world(course), course.identifier,
        "Grand Prix STATIC " + course.identifier,
        "Grand Prix variable EXPERIMENTAL " + course.identifier)


def free_flight_world():
    half = FREE_FLIGHT_HALF_EXTENT
    return _activate_static_aircraft(
        _static_aircraft_world("Vol libre STATIC", (-half, -half, half, half), ()),
        FREE_FLIGHT_IDENTIFIER, "Vol libre STATIC", "Vol libre")


def _activate_static_aircraft(inert, identifier, title, active_title):
    if (inert.count(_INERT_FLIGHT) != 1 or
            inert.count('controller "<none>"') != 1 or
            inert.count('window "<none>"') != 1 or
            inert.count("controllerArgs") != 0 or
            inert.count(title) != 1 or
            inert.count('WorldInfo {') != 1 or
            DEDICATED_WORLD_DEF in inert or
            not inert.rstrip("\n").endswith("}") or
            EVALUATOR_DEF in inert or
            'controller "grand_prix_u_flight"' in inert or
            'window "grand_prix_u"' in inert):
        raise RuntimeError("noncanonical static robot/evaluator anchors; refusing composition")

    flight = (f'  controller "{FLIGHT_CONTROLLER}"\n'
              f'  window "{ROBOT_WINDOW}"\n'
              f'  controllerArgs [ "{identifier}" ]\n'
              '  supervisor TRUE\n')
    scene = inert.replace(_INERT_FLIGHT, flight, 1)
    # The shared Runtime rejects untyped empty scenes. Use its existing
    # dedicated-world contract; this does not supply evaluator READY.
    scene = scene.replace('WorldInfo {', f'DEF {DEDICATED_WORLD_DEF} WorldInfo {{', 1)
    scene = scene.replace(title, active_title, 1)
    # The evaluator is a non-physical Robot; the already-validated collider
    # inventory and floor remain byte-identical to the static scene.
    evaluator = (
        f'DEF {EVALUATOR_DEF} Robot {{\n'
        '  name "Évaluateur Grand Prix variable"\n'
        '  supervisor TRUE\n'
        '  synchronization TRUE\n'
        f'  controller "{EVALUATOR_CONTROLLER}"\n'
        f'  controllerArgs [ "{identifier}" ]\n'
        '  description ""\n'
        '}\n'
    )
    return scene + evaluator
