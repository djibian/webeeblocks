"""Host preparation for the existing Grand Prix Robot Window (#1312).

The offered entries are derived from successfully staged native resources.
They are not READY evidence: the selected controller must attest its identity.
No user-file access or flight authority belongs to this module.
"""
import hashlib
import html
import json
import re
import secrets

from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER

FREE_INDEX = 35
START_WORLD = "webeeblocks-classroom-start.wbt"
SETUP_TAGS = re.compile(r'<script\b[^>]*\ssrc="setup\.js(?:\?[^"]*)?"[^>]*></script>')


def world_name(index):
    if type(index) is not int or not 0 <= index <= FREE_INDEX:
        raise ValueError("Invalid classroom course index")
    return f"webeeblocks-course-{index:02d}.wbt"


def perspective_without_window(text):
    clean, count = re.subn(r"(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*\r?\n?", "", text)
    if count != 1 or re.search(r"(?m)^robotWindow:", clean):
        raise ValueError("Invalid classroom perspective")
    return clean


def stage_contexts(worlds, choices, *, auto_open_free):
    """choices: (activity, variant, canonical index, id, actual world text, view)."""
    offered = []
    for activity, variant, index, identifier, scene, view in choices:
        target = worlds / world_name(index)
        free = index == FREE_INDEX
        if (target.exists() or not re.fullmatch(r"[A-Za-z0-9_-]+", identifier)
                or free != (identifier == FREE_FLIGHT_IDENTIFIER)
                or (free and (activity, variant) != (0, 1))
                or (not free and activity == 0)):
            raise ValueError("Invalid or duplicated classroom context")
        target.write_text(scene, encoding="utf-8", newline="")
        clean = perspective_without_window(view)
        target.with_name("." + target.stem + ".wbproj").write_text(
            clean, encoding="utf-8", newline="")
        # Webots opens a Robot Window whenever the loaded perspective asks
        # for it. Only the initial Linux launch needs that request; returning
        # to free flight must retain the existing browser like any other LOAD.
        if free and auto_open_free:
            initial = worlds / START_WORLD
            if initial.exists():
                raise ValueError("Duplicated classroom startup world")
            initial.write_text(scene, encoding="utf-8", newline="")
            initial.with_name("." + initial.stem + ".wbproj").write_text(
                view, encoding="utf-8", newline="")
        offered.append(dict(activity=activity, variant=variant, index=index, course=identifier))
    start = worlds / world_name(FREE_INDEX)
    if not start.is_file() or not any(c["index"] == FREE_INDEX for c in offered):
        raise ValueError("Missing canonical free-flight context")
    return (worlds / START_WORLD if auto_open_free else start), offered


def require_setup_tag(page, setup_source):
    """Require the sole canonical setup entry, bound to the LF-normalized source."""
    revision = hashlib.sha256(setup_source.replace(b"\r\n", b"\n")).hexdigest()
    tag = f'<script src="setup.js?rev={revision}"></script>'
    if SETUP_TAGS.findall(page) != [tag]:
        raise ValueError("Invalid classroom Robot Window entry point")
    return tag


def catalog_tag(page, offered, setup_source):
    tag = require_setup_tag(page, setup_source)
    data = html.escape(json.dumps(offered, separators=(",", ":")), quote=True)
    return page.replace(tag, tag.replace('></script>',
                        f' data-classroom-session="{secrets.token_hex(16)}" data-classroom-contexts="{data}"></script>'))

