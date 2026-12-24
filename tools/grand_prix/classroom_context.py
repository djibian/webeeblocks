"""Host preparation for the existing Grand Prix Robot Window (#1312).

The offered entries are derived from successfully staged native resources.
They are not READY evidence: the selected controller must attest its identity.
No user-file access or flight authority belongs to this module.
"""
import html
import json
from pathlib import Path
import re
import secrets

HOME = "webeeblocks-home.wbt"
HOME_ID = "home"
SETUP_TAG = '<script src="setup.js?rev=20261126-portable-open"></script>'
NEUTRAL = '''#VRML_SIM R2025a utf8
WorldInfo { basicTimeStep 8 FPS 20 }
Viewpoint { orientation 1 0 0 0.9 position 0 -3 3 }
Background { skyColor [ 0.8 0.86 0.92 ] }
DirectionalLight { direction 0.2 0.4 -1 }
Robot {
  name "Crazyflie WebeeBlocks"
  supervisor TRUE
  controller "grand_prix_route_evaluator"
  controllerArgs [ "--classroom-home" ]
  window "grand_prix_route_v2"
}
'''


def world_name(index):
    if type(index) is not int or not 0 <= index < 35:
        raise ValueError("Invalid classroom course index")
    return f"webeeblocks-course-{index:02d}.wbt"


def perspective_without_window(text):
    clean, count = re.subn(r"(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*\r?\n?", "", text)
    if count != 1 or re.search(r"(?m)^robotWindow:", clean):
        raise ValueError("Invalid classroom perspective")
    return clean


def stage_contexts(worlds, choices, perspective, *, auto_open_home):
    """choices: (activity, variant, canonical index, id, actual world text, view)."""
    offered = []
    for activity, variant, index, identifier, scene, view in choices:
        target = worlds / world_name(index)
        if target.exists() or not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
            raise ValueError("Invalid or duplicated classroom context")
        target.write_text(scene, encoding="utf-8", newline="")
        target.with_name("." + target.stem + ".wbproj").write_text(
            perspective_without_window(view), encoding="utf-8", newline="")
        offered.append(dict(activity=activity, variant=variant, index=index, course=identifier))
    if not offered:
        raise ValueError("No available classroom contexts")
    home = worlds / HOME
    home.write_text(NEUTRAL, encoding="utf-8", newline="")
    home.with_name("." + home.stem + ".wbproj").write_text(
        perspective if auto_open_home else perspective_without_window(perspective),
        encoding="utf-8", newline="")
    return home, offered


def catalog_tag(page, offered):
    if page.count(SETUP_TAG) != 1:
        raise ValueError("Invalid classroom Robot Window entry point")
    data = html.escape(json.dumps(offered, separators=(",", ":")), quote=True)
    return page.replace(SETUP_TAG, SETUP_TAG.replace('></script>',
                        f' data-classroom-session="{secrets.token_hex(16)}" data-classroom-contexts="{data}"></script>'))


def serve_home(robot):
    """Inert native home controller: no aircraft, files or runtime commands."""
    if Path(robot.getWorldPath()).name != HOME:
        raise RuntimeError("Neutral classroom controller outside its world")
    epoch = secrets.token_hex(16)
    while robot.step(8) != -1:
        while raw := robot.wwiReceiveText():
            query = re.fullmatch(r"GP_CONTEXT_V1 GET nonce=([0-9a-f]{32})", raw)
            if query:
                robot.wwiSendText(f"GP_CONTEXT_V1 CURRENT nonce={query[1]} course=home epoch={epoch}")
                continue
            load = re.fullmatch(r"GP_CONTEXT_V1 LOAD index=(0|[1-9][0-9]?) nonce=([0-9a-f]{32}) epoch=([0-9a-f]{32})", raw)
            if not load:
                continue
            index = int(load[1])
            if load[3] != epoch or index >= 35:
                robot.wwiSendText(f"GP_CONTEXT_V1 REFUSED nonce={load[2]}")
                continue
            target = Path(robot.getWorldPath()).parent / world_name(index)
            if not target.is_file():
                robot.wwiSendText(f"GP_CONTEXT_V1 REFUSED nonce={load[2]}")
                continue
            robot.wwiSendText(f"GP_CONTEXT_V1 SWITCHING nonce={load[2]}")
            robot.worldLoad(str(target))
            return  # Do not process any further requests from the retired context.
