"""Remaining route-only LAND/contact assembly and observational witness.

TAKEOFF and the vertical preflights are selected in the shared native C.
Keep the residual transformations strict and preserve the historical contracts.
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
    """Compose the residual route LAND and trace additions exactly once."""
    if ("  double gp_land_contact_since = -1.0;" in source or
            "GP_PRODUCT_SAMPLE t=" in source):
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
    # Native H3 retest 42907396704 proved first touchdown and LAND_READY
    # could coincide (t=88.352): pre-contact pose stability had already
    # aged 1.120s. Require a FRESH continuous real-contact window. A bounced
    # or transient contact resets that window, but the existing touchdown
    # latch still keeps motors unpowered (irreversible safety).
    source = _once(source, "  double gp_ground_since = -1.0;",
                   "  double gp_ground_since = -1.0;\n"
                   "  double gp_land_contact_since = -1.0;",
                   "separate native contact window")
    original_contact = (
        "if (!land_touchdown && land_has_ground_contact(z, origin_z)) {"
    )
    native_contact = (
        "const int gp_contact_now = land_has_ground_contact(z, origin_z);\n"
        "      if (!gp_contact_now) gp_land_contact_since = -1.0;\n"
        "      else if (gp_land_contact_since < 0.0) gp_land_contact_since = now;\n"
        "      if (!land_touchdown && gp_contact_now) {"
    )
    source = _once(source, original_contact, native_contact,
                   "native contact sample refresh on every LAND cycle")
    # #956 H3: independent oracle observed native LAND ACK at t=87.744s
    # before any actual contact (touchdown only at t=88.416s). Tighten only
    # route-only LAND ACK: geometric ground stability cannot replace a
    # real Supervisor contact latch. The existing safety LAND and reset
    # policies remain unchanged; no oracle predicate is relaxed.
    land_anchor = (
        "if (now - stable_since >= STOP_WINDOW && gp_ground_sample &&\n"
        "            gp_ground_since >= 0.0 && now - gp_ground_since >= STOP_WINDOW) {"
    )
    land_guarded = land_anchor.replace(
        "            gp_ground_since >= 0.0",
        "            land_touchdown && gp_land_contact_since >= 0.0 && "
        "now - gp_land_contact_since >= STOP_WINDOW && gp_ground_since >= 0.0"
    )
    source = _once(source, land_anchor, land_guarded, "native contact-gated LAND")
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
