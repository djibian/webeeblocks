#!/usr/bin/env python3
"""Keep the shared runtime's Supervisor inventory explicit and body-local.

The legacy LAND actuation input remains private and body-local. Grand Prix
also has one post-touchdown diagnostic of that same body. Neither may query
another node, choose a mission target, or replace an independent outcome oracle.
Check all three native configurations and the unprojected API inventory. This static
inventory complements, and does not replace, native evidence.
"""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c"
API = re.compile(r"\b(wb_supervisor_[A-Za-z0-9_]+)\s*\(")
ALLOWED = {
    "wb_supervisor_node_get_self",
    "wb_supervisor_node_get_field",
    "wb_supervisor_field_get_sf_vec3f",
    "wb_supervisor_field_get_sf_rotation",
    "wb_supervisor_field_set_sf_vec3f",
    "wb_supervisor_field_set_sf_rotation",
    "wb_supervisor_node_reset_physics",
    "wb_supervisor_node_get_contact_points",
}


# The two new APIs are private to the Route RESET lifecycle. The legacy and
# U inventories retain the original exact set; raw source retains their union.
_ROUTE_RESTORE_APIS = {
    "wb_supervisor_node_save_state", "wb_supervisor_node_load_state",
}
_ROUTE_REMOVED_APIS = {
    "wb_supervisor_field_get_sf_vec3f", "wb_supervisor_field_get_sf_rotation",
    "wb_supervisor_field_set_sf_vec3f", "wb_supervisor_field_set_sf_rotation",
    "wb_supervisor_node_reset_physics",
}
_ROUTE_ALLOWED = (ALLOWED - _ROUTE_REMOVED_APIS) | _ROUTE_RESTORE_APIS
_RAW_ALLOWED = ALLOWED | _ROUTE_RESTORE_APIS

# Historical observational witness, used only as a read-only regression oracle.
# The production C is never generated from this reference.
_ROUTE_TRACE = r"""    if (getenv("WBB_GP_PRODUCT_TRACE") &&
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
             "contact=%d touchdown=%d airborne=%d\n",
             now, gp_phase, x, y, z, vz, yaw,
             desired.altitude, target_z, gp_contact, land_touchdown, airborne);
      fflush(stdout);
    }
"""
_ROUTE_TRACE_TAIL = """    } else {
      stop_motors(m1, m2, m3, m4);
    }

    previous_time = now;
    previous_x = x;
    previous_y = y;
    previous_z = z;
  }

  stop_motors(m1, m2, m3, m4);"""


BROKER_SELECTORS = (
    '-DWEBEEBLOCKS_GP_BROKER_FILTER', '-DWEBEEBLOCKS_GP_ROUTE_MODE',
    '-DWEBEEBLOCKS_CLASSROOM_BROKER_REASONS')
RUNTIME_SELECTORS = (
    '-DWEBEEBLOCKS_GP_U_COMPOSITION=1', '-DWEBEEBLOCKS_GP_ROUTE_COMPOSITION=1')


def native_configuration(controller, env):
    """Observe the C and broker subjects of the actual Make configuration."""
    report = "wb-native-configuration:\n\t@printf '%s\\n' '$(C_SOURCES)' '$(CXX_SOURCES)' '$(CFLAGS)'\n"
    result = subprocess.run(
        ['make', '-s', '-f', 'Makefile', '-f', '-', 'wb-native-configuration'],
        cwd=controller, env=env, input=report, capture_output=True, text=True,
        check=True, timeout=15)
    c_sources, cpp_sources, flags = result.stdout.strip().splitlines()
    runtimes = [Path(controller, token).resolve() for token in c_sources.split()
                if Path(token).name in ('crazyflie_runtime_v2.c', 'runtime_u.c')]
    brokers = [Path(controller, token).resolve() for token in cpp_sources.split()
               if Path(token).name.startswith('file_broker_') and token.endswith('.cpp')]
    if (len(runtimes) != 1 or not runtimes[0].is_file() or
            len(brokers) != 1 or not brokers[0].is_file()):
        raise RuntimeError('missing or ambiguous native Runtime/broker source')

    def selectors(expected):
        names = tuple(flag[2:].split('=')[0] for flag in expected)
        return tuple(flag for flag in flags.split()
                     if flag.startswith(('-D', '-U')) and
                     flag[2:].split('=')[0] in names)

    return ((runtimes[0], selectors(RUNTIME_SELECTORS)),
            (brokers[0], selectors(BROKER_SELECTORS)))


def _project(source: str, grand_prix: bool, route: bool = False) -> str:
    """Resolve the two flat native selectors; reject unknown or invalid profiles."""
    if route and not grand_prix:
        raise ValueError("route composition requires Grand Prix")
    selectors = {
        "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION": grand_prix,
        "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION": route,
    }
    lines = []
    branch = None
    opening = None
    matched = False
    seen_elif = False
    seen_else = False
    for line in source.splitlines():
        directive = line.strip()
        if directive in selectors:
            if branch is not None:
                raise ValueError("nested native composition guard")
            branch = selectors[directive]
            opening = directive
            matched = branch
            seen_elif = False
            seen_else = False
        elif directive == "#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)":
            if (branch is None or opening != "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION"
                    or seen_elif or seen_else):
                raise ValueError("unmatched native #elif")
            branch = not matched and grand_prix
            matched = matched or branch
            seen_elif = True
        elif directive == "#else":
            if branch is None or seen_else:
                raise ValueError("unmatched native #else")
            branch = not matched
            seen_else = True
        elif directive == "#endif":
            if branch is None:
                raise ValueError("unmatched native #endif")
            branch = None
        elif (re.match(r"^#\s*(?:if|ifdef|ifndef|elif|else|endif)\b", directive) or
              re.match(r"^#\s*(?:define|undef)\s+WEBEEBLOCKS_GP_(?:U|ROUTE)_COMPOSITION\b", directive)):
            raise ValueError("unresolved native composition directive")
        elif branch is None or branch:
            lines.append(line)
    if branch is not None:
        raise ValueError("unterminated native composition guard")
    return "\n".join(lines)


def project_generated(source: str, *, route: bool) -> str:
    """Select the actual generated profile after checking its exact macro prefix."""
    prefix = ("#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n" if route else "") + \
        "#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n"
    if not source.startswith(prefix):
        raise ValueError("unexpected generated native composition prefix")
    return _project(source[len(prefix):], True, route)


def _validate_private_land(source: str, expected_contacts: int, helper_sites: int = 2,
                           *, allowed=ALLOWED) -> None:
    used = set(API.findall(source))
    if used != allowed:
        raise ValueError(f"unexpected Runtime v2 Supervisor API set: used={sorted(used)} allowed={sorted(allowed)}")
    contact = "wb_supervisor_node_get_contact_points"
    if API.findall(source).count(contact) != expected_contacts:
        raise ValueError(f"expected exactly {expected_contacts} body-local contact observation sites")
    helper = re.search(
        r"static int land_has_ground_contact\(double z, double ground_z\) \{(?P<body>.*?)\n\}",
        source, re.S,
    )
    if helper is None:
        raise ValueError("private LAND contact helper missing")
    body = helper.group("body")
    if (set(API.findall(body)) != {contact, "wb_supervisor_node_get_self"} or
            not re.search(r"wb_supervisor_node_get_contact_points\(\s*"
                          r"wb_supervisor_node_get_self\(\),\s*true,\s*&count\s*\)", body)):
        raise ValueError("contact observation must query only the current body")
    land = re.search(r"\} else if \(command == CMD_LAND\) \{(?P<body>.*?)"
                     r"\} else if \(airborne\) \{", source, re.S)
    calls = re.findall(r"\bland_has_ground_contact\s*\(", source)
    if (land is None or len(calls) != helper_sites or
            len(re.findall(r"\bland_has_ground_contact\b", source)) != helper_sites or
            "land_has_ground_contact(z, origin_z)" not in land.group("body")):
        raise ValueError("contact observation must remain private to LAND")


def validate(source: str) -> None:
    # Raw inventory is checked too: an inactive branch cannot conceal an API
    # or an extra contact site from the scope contract.
    _validate_private_land(source, 3, 4, allowed=_RAW_ALLOWED)
    legacy = _project(source, False)
    u = _project(source, True)
    route = _project(source, True, True)
    _validate_private_land(legacy, 1)
    _validate_gp(u)
    _validate_gp(route, route=True)
    _validate_route_trace(source, legacy, u, route)
    _validate_route_reset(source, legacy, u, route)
    for name in ("gp_land_contact_sampled", "gp_land_contact_before_requests", "gp_contact_now"):
        if (len(re.findall(r"\b" + name + r"\b", source)) != 3 or
                re.search(r"\b" + name + r"\b", legacy) or
                re.search(r"\b" + name + r"\b", u)):
            raise ValueError("LAND contact cache must be exclusive to Route")


def _validate_route_reset(source: str, legacy: str, u: str, route: str) -> None:
    # Preserve the cached self body and a fixed, private snapshot name. Raw
    # token counts reject concealed calls and aliases even in inactive branches.
    key = '"webeeblocks-reset-origin"'
    for name in (*_ROUTE_RESTORE_APIS, "webeeblocks-reset-origin"):
        pattern = r"\b" + re.escape(name) + r"\b"
        expected = 2 if name == "webeeblocks-reset-origin" else 1
        if (len(re.findall(pattern, source)) != expected or
                len(re.findall(pattern, route)) != expected or
                re.search(pattern, legacy) or re.search(pattern, u)):
            raise ValueError("Route RESET restore escaped its private lifecycle")
    save = f"  wb_supervisor_node_save_state(self_node, {key});\n"
    before = "  wb_led_set(color_led, 0);\n"
    after = "\n  while (wb_robot_step(step) != -1 && wb_robot_get_time() < 2.0) {"
    raw_save = before + "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" + save + "#endif\n" + after
    if (source.count(raw_save) != 1 or route.count(before + save + after) != 1 or
            route.index(save) >= route.index("wb_robot_step(")):
        raise ValueError("Route RESET snapshot must precede the first positive physics step")
    # Exact admitted request boundary; restore motor velocity mode after native
    # load, then zero thrust and LED, without additional physics or authority.
    admitted = (
        "      if (command != CMD_IDLE) {\n"
        '        response_error(request.id, "BUSY");\n'
        "        continue;\n"
        "      }\n"
        "      if (request.kind == REQUEST_RESET) {\n"
        "        simulation_clock_revoke(&program_clock);\n"
        "        stop_motors(m1, m2, m3, m4);\n"
    )
    load = (
        "        // The local load resets native motor modes. Restore zero thrust.\n"
        f"        wb_supervisor_node_load_state(self_node, {key});\n"
        "        wb_motor_set_position(m1, INFINITY);\n"
        "        wb_motor_set_position(m2, INFINITY);\n"
        "        wb_motor_set_position(m3, INFINITY);\n"
        "        wb_motor_set_position(m4, INFINITY);\n"
        "        stop_motors(m1, m2, m3, m4);\n"
    )
    historical = (
        "        wb_supervisor_field_set_sf_vec3f(translation_field, initial_translation);\n"
        "        wb_supervisor_field_set_sf_rotation(rotation_field, initial_rotation);\n"
        "        wb_supervisor_node_reset_physics(self_node);\n"
    )
    tail = "        wb_led_set(color_led, 0);\n        init_pid_attitude_fixed_height_controller();\n"
    raw = admitted + "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" + load + \
        "#else\n" + historical + "#endif\n" + tail
    if (source.count(raw) != 1 or route.count(admitted + load + tail) != 1 or
            any(profile.count(admitted + historical + tail) != 1 for profile in (legacy, u))):
        raise ValueError("Route local restore must remain in admitted RESET and re-arm motors before continuing")


def _validate_route_trace(source: str, legacy: str, u: str, route: str) -> None:
    site = "    previous_time = now;"
    effective = _ROUTE_TRACE_TAIL.replace(site, _ROUTE_TRACE + site)
    raw = _ROUTE_TRACE_TAIL.replace(
        site, "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" +
        _ROUTE_TRACE + "#endif\n" + site)
    if source.count(raw) != 1 or route.count(effective) != 1:
        raise ValueError("Route observational witness changed or escaped cycle tail")
    for marker, count in (("GP_PRODUCT_SAMPLE t=", 1), ("WBB_GP_PRODUCT_TRACE", 2)):
        if (source.count(marker) != count or route.count(marker) != count or
                marker in legacy or marker in u):
            raise ValueError("Route observational witness is not exclusive")
    for name, count in (("gp_contact", 4), ("gp_vehicle", 3), ("gp_n", 5),
                        ("gp_points", 4), ("gp_phase", 2)):
        pattern = r"\b" + name + r"\b"
        if (len(re.findall(pattern, source)) != count or
                len(re.findall(pattern, route)) != count or
                re.search(pattern, legacy) or re.search(pattern, u)):
            raise ValueError("Route observational witness local escaped its scope")


def _validate_route_land(gp: str) -> None:
    early = (
        "    const int gp_land_contact_sampled = command == CMD_LAND;\n"
        "    const int gp_land_contact_before_requests = gp_land_contact_sampled && land_has_ground_contact(z, origin_z);\n"
        "    if (gp_land_contact_before_requests && !land_touchdown) {\n"
        "      land_touchdown = 1;\n"
        "      stop_motors(m1, m2, m3, m4);\n"
        '      printf(PREFIX " TRACE LAND_TOUCHDOWN time=%.9f\\n", now);\n'
        "      fflush(stdout);\n"
        "    }\n"
    )
    late = (
        "      const int gp_contact_now = gp_land_contact_sampled ? gp_land_contact_before_requests : land_has_ground_contact(z, origin_z);\n"
        "      if (!gp_contact_now) gp_land_contact_since = -1.0;\n"
        "      else if (gp_land_contact_since < 0.0) gp_land_contact_since = now;\n"
        "      if (!land_touchdown && gp_contact_now) {"
    )
    if (gp.count(early) != 1 or gp.count(late) != 1 or
            early + "    /* After genuine touchdown" not in gp):
        raise ValueError("Route LAND contact cutoff or continuous sample changed")
    land = re.search(r"\} else if \(command == CMD_LAND\) \{(?P<body>.*?)"
                     r"\} else if \(airborne\) \{", gp, re.S)
    if land is None or late not in land.group("body"):
        raise ValueError("Route LAND fallback escaped LAND")
    for marker in ("if (gp_u_deadline(now, gp_pose_confirmed))",
                   "request_t request = parse_request(message);"):
        if gp.count(marker) != 1 or gp.index(early) >= gp.index(marker):
            raise ValueError("Route LAND contact cutoff must precede authority changes")
    for name in ("gp_land_contact_sampled", "gp_land_contact_before_requests", "gp_contact_now"):
        if len(re.findall(r"\b" + name + r"\b", gp)) != 3:
            raise ValueError("Route LAND contact sample escaped its private consumers")


def _validate_gp(gp: str, *, route: bool = False) -> None:
    _validate_private_land(gp, 3 if route else 2, 3 if route else 2,
                           allowed=_ROUTE_ALLOWED if route else ALLOWED)
    if route:
        _validate_route_land(gp)
    contact = "wb_supervisor_node_get_contact_points"
    diagnostic = re.search(
        r"^    if \(command == CMD_LAND && land_touchdown\) \{\n"
        r"(?P<body>.*?)^    \}\n    const int gp_pose_confirmed\b",
        gp, re.M | re.S,
    )
    if diagnostic is None:
        raise ValueError("missing GP post-touchdown LAND diagnostic")
    body = diagnostic.group("body")
    sample = re.search(
        r"^      if \(gp_land_diag_at < 0\.0 \|\| now - gp_land_diag_at >= 0\.5\) \{\n"
        r"(?P<body>.*?)^      \}",
        body, re.M | re.S,
    )
    if (API.findall(body) != [contact] or sample is None or
            API.findall(sample.group("body")) != [contact] or
            not re.search(r"\bwb_supervisor_node_get_contact_points\(\s*"
                          r"self_node,\s*true,\s*&gp_contact_count\s*\)", sample.group("body"))):
        raise ValueError("GP diagnostic must observe only the current LAND body after touchdown")
    # Prove the existing cached body handle comes from self and is not
    # reassigned or passed by address. No additional Supervisor authority.
    if (gp.count("WbNodeRef self_node = wb_supervisor_node_get_self();") != 1 or
            len(re.findall(r"\bself_node\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", gp)) != 1 or
            re.search(r"(?:&|\+\+|--)\s*self_node\b", gp)):
        raise ValueError("GP diagnostic body handle must be the current body")


if __name__ == "__main__":
    validate(SOURCE.read_text())
    print("PASS exact Supervisor inventory; legacy LAND and U/route touchdown diagnostics are body-local")
