"""Compose the existing final verifier with the A8 shared payload checks."""
from pathlib import Path

from tools.ci.test_grand_prix_progression_windows_package import verify as verify_progression


def verify_payload(root):
    """Check the offline and Blockly closure shared by both distributions."""
    for name in ("Crazyflie", "Floor", "Parquetry", "TexturedBackground", "TexturedBackgroundLight"):
        if not (root / "protos" / (name + ".proto")).is_file():
            raise ValueError("Offline native R2025a PROTO absent: " + name)
    for direction in ("back", "bottom", "front", "left", "right", "top"):
        for ext in ("jpg", "hdr"):
            if not (root / "protos/textures/cubic" / f"mountains_{direction}.{ext}").is_file():
                raise ValueError("Offline native original skybox texture missing")
    for kind in ("base_color", "roughness", "normal", "occlusion"):
        if not (root / "protos/textures/parquetry" / f"chequered_parquetry_{kind}.jpg").is_file():
            raise ValueError("Native Floor appearance texture missing")
    if not (root / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe").is_file():
        raise ValueError("Real compiled Windows flight binary missing")
    if not (root / "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py").is_file():
        raise ValueError("Native evaluator bootstrap missing")
    if "SCENE_POLICY_CLASSROOM_STATIC" not in (root / "tools/grand_prix/evaluator_publisher_v2.py").read_text():
        raise ValueError("Static policy not shipped")
    route_ui = root / "plugins/robot_windows/grand_prix_route_v2"
    if not (route_ui / "setup.js").is_file():
        raise ValueError("Blockly variable profile missing")
    html = (route_ui / "grand_prix_route_v2.html").read_text(encoding="utf-8")
    js = (route_ui / "fps_settings.js").read_text(encoding="utf-8")
    css = (route_ui / "fps_settings.css").read_text(encoding="utf-8")
    setup = (route_ui / "setup.js").read_text(encoding="utf-8")
    _, start, rest = js.partition("function locked() {")
    locked, end, _ = rest.partition("function update() {")
    if not start or not end:
        raise ValueError("Accessible grounded-only FPS UI missing/inconsistent")
    if (html.count('id="gpFpsSlider"') != 1 or
            html.count('id="gpFpsToggle"') != 1 or
            'min="1" max="60" step="1" value="20" disabled' not in html or
            'src="fps_settings.js"' not in html or
            'href="fps_settings.css"' not in html or
            'GP_ROUTE_FPS_V1 ' not in setup or
            'GP_ROUTE_FPS_V1 ' not in js or
            "state !== 'PRÊT'" not in locked or
            'window.runtimeRunning === true ||' not in locked or
            '#gpFpsPanel[hidden]' not in css):
        raise ValueError("Accessible grounded-only FPS UI missing/inconsistent")
    # UI regression observed by the owner at half-window width (~688 px):
    # #primaryActions is a scrollable strip in the generic Blockly CSS.
    # A popover nested inside it is clipped and its gear can scroll away.
    # The Grand Prix-only control must be a direct header sibling, while its
    # 1..60 slider and native flight lock semantics remain unchanged.
    actions_start = html.index('id="primaryActions"')
    actions_end = html.index("</div>", actions_start)
    gear_start = html.index('id="gpFpsControl"')
    header_end = html.index("</header>", actions_end)
    if not (actions_start < actions_end < gear_start < header_end):
        raise ValueError("FPS control must be outside scrollable primaryActions")
    if (html.count('id="gpFpsControl"') != 1 or
            'grid-template-areas: "activity fps" "actions actions";' not in css or
            '#primaryActions {\n    grid-area: actions;' not in css or
            'flex-wrap: wrap;\n    overflow: visible;' not in css or
            '#gpFpsControl { grid-area: fps; justify-self: end;' not in css):
        raise ValueError("Half-window FPS control is not pinned outside scrolling actions")
    if not (root / "plugins/robot_windows/blockly_v2/vendor/VERSION").is_file():
        raise ValueError("Blockly version asset missing")
    if (root / "plugins/robot_windows/blockly_v2/vendor/VERSION").read_text().strip() != "13.2.1":
        raise ValueError("Wrong Blockly build")


def verify(root):
    result = verify_progression(root, include_a8=True)
    verify_payload(Path(root))
    return result
