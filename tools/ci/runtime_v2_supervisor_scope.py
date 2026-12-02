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


def _validate_private_land(source: str, expected_contacts: int) -> None:
    used = set(API.findall(source))
    if used != ALLOWED:
        raise ValueError(f"unexpected Runtime v2 Supervisor API set: used={sorted(used)} allowed={sorted(ALLOWED)}")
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
    if (land is None or len(calls) != 2 or
            "land_has_ground_contact(z, origin_z)" not in land.group("body")):
        raise ValueError("contact observation must remain private to LAND")


def validate(source: str) -> None:
    # Raw inventory is checked too: an inactive branch cannot conceal an API
    # or an extra contact site from the scope contract.
    _validate_private_land(source, 2)
    _validate_private_land(_project(source, False), 1)
    _validate_gp(_project(source, True))
    _validate_gp(_project(source, True, True))


def _validate_gp(gp: str) -> None:
    _validate_private_land(gp, 2)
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
