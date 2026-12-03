"""Remaining route-only observational witness.

TAKEOFF, vertical preflights, LAND and recovery are selected in native C.
Keep the final injection strict; preserve the historical safety contracts.
"""
from __future__ import annotations


def _once(source: str, anchor: str, replacement: str, name: str) -> str:
    if source.count(anchor) != 1:
        raise RuntimeError(f"route-only control anchor drift ({name})")
    return source.replace(anchor, replacement, 1)


# Observational only, compiled into the very same candidate binary and
# enabled only for the native R2025a qualification environment. It never
# alters the flight state, calls the oracle, nor writes motor setpoints.
_PRODUCT_TRACE = """    if (getenv("WBB_GP_PRODUCT_TRACE") &&
        strcmp(getenv("WBB_GP_PRODUCT_TRACE"), "1") == 0) {
      int gp_contact = -1;
      WbNodeRef gp_vehicle = wb_supervisor_node_get_self();
      if (gp_vehicle) {
        int gp_n = -1;
        const WbContactPoint *gp_points =
          wb_supervisor_node_get_contact_points(gp_vehicle, true, &gp_n);
        if (gp_n >= 0 && (gp_n == 0 || gp_points != NULL)) {
          gp_contact = 0;
          for (int k = 0; k < gp_n; ++k)
            if (isfinite(gp_points[k].point[2]) &&
                gp_points[k].point[2] <= origin_z) {
              gp_contact = 1; break;
            }
        }
      }
      const char *gp_phase =
          command == CMD_TAKEOFF ? "TAKEOFF" :
          command == CMD_MOVE ? "MOVE" :
          command == CMD_VERTICAL ? "VERTICAL" :
          command == CMD_TURN ? "TURN" :
          command == CMD_WAIT ? "WAIT" :
          command == CMD_LAND ? "LAND" : "IDLE";
      printf("GP_PRODUCT_SAMPLE t=%.6f cmd=%s x=%.9f y=%.9f "
             "z=%.9f vz=%.9f yaw=%.9f ref=%.9f target=%.9f "
             "contact=%d touchdown=%d airborne=%d\\n",
             now, gp_phase, x, y, z, vz, yaw,
             desired.altitude, target_z, gp_contact, land_touchdown, airborne);
      fflush(stdout);
    }
"""


def compose_route_vertical_product(source: str) -> str:
    """Compose the remaining observation exactly once."""
    if "GP_PRODUCT_SAMPLE t=" in source:
        raise RuntimeError("duplicate route-only vertical control injection")
    definition = "static double gp_route_upward_headroom(double measured_vz, double requested_up) {"
    if source.count(definition) != 1 or source.count("gp_route_upward_headroom(") != 3:
        raise RuntimeError("route-only native ceiling helper drift")
    if source.count("GP_CEILING_PREFLIGHT_V1 command=") != 2:
        raise RuntimeError("route-only native preflight marker drift")
    required = (
        '#include "../gp_route_takeoff_profile.h"',
        "gp_route_takeoff_next(&gp_route_takeoff,",
        "gp_route_takeoff_begin(&gp_route_takeoff, z)",
        "gp_route_takeoff_profile_t gp_route_takeoff = {origin_z, 0.0};",
        "gp_route_upward_headroom(vz, 0.0)",
        "gp_route_upward_headroom(vz, request.value)",
        "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
        "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
        "gp_route_observe_native(",
        "gp_u_deadline(now, gp_pose_confirmed)",
        "gp_u_reset_complete()",
        "const double corrected_u = 55.368085898",
        "  double gp_land_contact_since = -1.0;",
        "  double gp_a6_recovery_speed = 0.0;",
        "  double gp_a7_recovery_speed = 0.0;",
        "const int gp_land_contact_sampled = command == CMD_LAND;",
        "const int gp_land_contact_before_requests = gp_land_contact_sampled && land_has_ground_contact(z, origin_z);",
        "const int gp_contact_now = gp_land_contact_sampled ? gp_land_contact_before_requests : land_has_ground_contact(z, origin_z);",
        "land_touchdown = 0; /* Qualified RESET only. */",
        "land_touchdown = 0; /* New admitted TAKEOFF only. */",
        "if (active_id >= 1 && now - stable_since >= STOP_WINDOW",
        "land_touchdown && gp_land_contact_since >= 0.0 && now - gp_land_contact_since >= STOP_WINDOW",
        "if (active_id >= 1) gp_route_stop_land();",
        "if (land_touchdown) {\n#else",
        "gp_route_a6_envelope_contact(now)",
        "gp_route_a7_retreat(now)",
    )
    for marker in required:
        if source.count(marker) != 1:
            raise RuntimeError("route-only native safety/composition marker drift: " + marker)
    # Retain exact request boundaries; preflight order is checked on the
    # effective native source by the qualification tests.
    for boundary in ("      if (request.kind == REQUEST_TAKEOFF) {",
                     "      if (request.kind == REQUEST_MOVE) {",
                     "      if (request.kind == REQUEST_VERTICAL) {",
                     "      if (request.kind == REQUEST_TURN) {"):
        if source.count(boundary) != 1:
            raise RuntimeError("native request boundary changed: " + boundary)
    # Physical contact witness is emitted at the end of the actual control
    # cycle, including unpowered settling after a transient contact.
    phase_tail = """    } else {
      stop_motors(m1, m2, m3, m4);
    }

    previous_time = now;
    previous_x = x;
    previous_y = y;
    previous_z = z;
  }

  stop_motors(m1, m2, m3, m4);"""
    source = _once(source, phase_tail,
                   phase_tail.replace("    previous_time = now;",
                                      _PRODUCT_TRACE + "    previous_time = now;"),
                   "native contact/velocity witness")
    for must in (
        "if (command == CMD_LAND && land_touchdown)",
        "stop_motors(m1, m2, m3, m4)",
        "gp_u_deadline(now, gp_pose_confirmed)",
        "gp_route_observe_native(",
        "gp_route_upward_headroom(vz, request.value)",
        "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF",
        "GP_CEILING_PREFLIGHT_V1 command=VERTICAL",
    ):
        if must not in source:
            raise RuntimeError("mandatory native guard or pilot instrumentation missing: " + must)
    return source
