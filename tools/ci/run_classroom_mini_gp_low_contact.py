#!/usr/bin/env python3
"""A7 Draft Webots physical test: real low-z contact with two obstacles on L/R.

The genuine R2025a geometry probe teleports an unpowered Crazyflie through
seven real near-floor approaching offsets. It emits separate real obstacle-side
contact evidence, and issues fresh native attempt tokens to the independent C
A7 oracle. To pass, the C oracle must classify at least one corresponding
floor-height point as a REAL obstacle collision, never a benign floor point.
Not a pupil, PID or autonomous flight qualification.
"""
from pathlib import Path
import hashlib
import json
import math
import re
import subprocess
import sys

import run_classroom_mini_gp_native_observer as observer
import run_classroom_mini_gp_geometry as geometry

ROOT=observer.ROOT
ARTIFACT=ROOT/"ci-artifacts/progression-mini-gp-low-contact"
MARKER="# WEBEEBLOCKS_A7_LOW_PHYSICAL_CONTACT_CI_ONLY"
OLD='customData "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1"'
NATIVE="WB_MINI_NATIVE_COLLIDER_CONTACT"
PROBE="WEBEEBLOCKS_A7_LOW_CONTACT_PHYSICAL"
END="WEBEEBLOCKS_A7_LOW_CONTACT_PROBE_END"


def compose(letter,part):
    if type(letter) is not str or letter not in ("L","R"):
        raise ValueError("invalid A7 letter")
    if type(part) is not str or part not in ("CORNER_FRONT","CLOSED_PANEL"):
        raise ValueError("invalid obstacle identity")
    source=observer.compose(letter)
    new=f'customData "WEBEEBLOCKS_A7_LOW_CONTACT_{part}_V1"'
    if (source.count(OLD)!=1 or source.count(observer.MARKER)!=1 or
            source.count('controller "progression_mini_gp_geometry_probe"')!=1 or
            source.count('controller "progression_mini_grand_prix_v1"')!=1 or
            source.count(" Solid {")!=9 or MARKER in source):
        raise ValueError("untrusted physical A7 baseline")
    result=source.replace(OLD,new,1).rstrip()+"\n"+MARKER+"\n"
    if (result.count(new)!=1 or OLD in result or
            result.count(" Solid {")!=9 or
            result.count("boundingObject Box")!=9 or
            result.count(observer.MARKER)!=1):
        raise ValueError("untrusted low-contact probe mutation")
    return result


def contact_rejected(data, letter, part, node):
    """Correlate the evaluator's near-floor hit with its own attempt verdict."""
    attempts = re.split(r"(?m)^WB_MINI_NATIVE_ATTEMPT variant=([LR]) attempt=(\d+)\s*$", data)
    for variant, attempt, body in zip(attempts[1::3], attempts[2::3], attempts[3::3]):
        if variant != letter:
            continue
        contacts = re.findall(
            rf"(?m)^WB_MINI_NATIVE_COLLIDER_CONTACT type={part} z=(-?[0-9.]+) node_id={node}$",
            body)
        first = re.findall(
            rf"(?m)^WB_MINI_NATIVE_FIRST variant={letter} attempt={attempt} "
            r"time=[0-9.]+ x=-?[0-9.]+ y=-?[0-9.]+ z=-?[0-9.]+ contact=(\d+)(?: |$)",
            body)
        results = re.findall(r"(?m)^WB_MINI_NATIVE_RESULT .*$", body)
        expected = (f"WB_MINI_NATIVE_RESULT variant={letter} attempt={attempt} "
                    "status=not-achieved crossed=0 turned=0 reason=obstacle-contact")
        if (any(abs(float(height)) <= .025 for height in contacts)
                and first == ["1"] and results == [expected]):
            return True
    return False


def matching_physical(physical, node):
    return any(abs(float(height)) <= .025 and int(identifier) == node
               and int(count) > 0 for height, identifier, count in physical)


def contact_evidence(data,letter,part):
    """Use one predicate both at the retirement trigger and on the sealed log."""
    hits=re.findall(
        r"WB_MINI_NATIVE_COLLIDER_CONTACT type=([A-Z_]+) "
        r"z=(-?[0-9.]+) node_id=(\d+)",data)
    physical=re.findall(
        rf"WEBEEBLOCKS_A7_LOW_CONTACT_PHYSICAL variant={letter} "
        rf"obstacle={part} z=(-?[0-9.]+) contact_node_id=(\d+) contact_count=(\d+)",
        data)
    summary=re.findall(
        rf"WEBEEBLOCKS_A7_LOW_CONTACT_PROBE_END variant={letter} "
        rf"obstacle={part} low_contacts=(\d+) obstacle_id=(\d+) motors=OFF",
        data)
    native=[(kind,float(z),int(node)) for kind,z,node in hits
            if kind==part and math.isfinite(float(z))
            and abs(float(z))<=.025 and int(node)>0]
    if (not native or not physical or len(summary)!=1 or
            int(summary[0][0])<1 or
            native[0][2]!=int(summary[0][1]) or
            int(physical[0][1])<=0 or
            not matching_physical(physical,int(summary[0][1])) or
            not contact_rejected(data,letter,part,int(summary[0][1])) or
            "status=achieved" in data or
            "WB_MINI_NATIVE_FATAL" in data or
            "WEBEEBLOCKS_A7_NATIVE_FATAL" in data or
            any("ERROR:" in line for line in data.splitlines())):
        return None
    return native, summary


def run_one(letter,part):
    source=compose(letter,part)
    case=f"{letter.lower()}_{part.lower()}"
    world=ROOT/f"worlds/ci_mini_gp_low_contact_{case}.wbt"
    project=ROOT/f"worlds/.ci_mini_gp_low_contact_{case}.wbproj"
    log=ARTIFACT/case/"webots.log"
    data=geometry.run_sealed_probe(world,project,source,observer.PROJECT,MARKER,log,
                                   lambda data: contact_evidence(data,letter,part) is not None,46)
    evidence=contact_evidence(data,letter,part)
    if evidence is None:
        raise AssertionError(
            f"real low-floor {part} not detected by both supervisors: "
            +str(log)+" tail="+data[-2800:])
    native,summary=evidence
    digest=hashlib.sha256(source.encode("utf-8")).hexdigest()
    print(f"A7_NATIVE_LOW_CONTACT_REJECTED variant={letter} "
          f"obstacle={part} z={native[0][1]:.9f} "
          f"node_id={native[0][2]} world_sha256={digest} "
          "two_native_supervisors=true motors=off",flush=True)
    return {"variant":letter,"obstacle":part,"native_contact_z_m":native[0][1],
            "collider_node_id":native[0][2],"world_sha256":digest,
            "low_contacts":int(summary[0][0]),
            "native_independent_observer":True,
            "motorized_flight":False,"pupil_wbb":False}


def main():
    cases=[]
    for v in "LR":
        for p in ("CORNER_FRONT","CLOSED_PANEL"):
            path=ARTIFACT/f"{v.lower()}_{p.lower()}"/"result.json"
            if path.exists():
                raise FileExistsError("refuse stale A7 low-contact evidence")
            subprocess.run(["timeout","-k","5s","55s","xvfb-run","-a",
                            sys.executable,__file__,v,p],check=True)
            row=json.loads(path.read_text(encoding="utf-8"))
            expected=hashlib.sha256(compose(v,p).encode("utf-8")).hexdigest()
            if (row["variant"]!=v or row["obstacle"]!=p or
                    row["world_sha256"]!=expected):
                raise RuntimeError("A7 low-contact result identity mismatch")
            cases.append(row)
    ARTIFACT.mkdir(parents=True,exist_ok=True)
    (ARTIFACT/"summary.json").write_text(json.dumps({
        "schema":"webeeblocks-a7-low-obstacle-contact-v2",
        "webots":"R2025a","native_low_obstacle_contacts":4,
        "not_pupil_or_real_flight_evidence":True,"cases":cases},
        sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("A7_NATIVE_LOW_CONTACT_ALL_REJECTED L/R corner and panel",flush=True)


if __name__=="__main__":
    if len(sys.argv)==1:
        main()
    elif len(sys.argv)==3:
        v,p=sys.argv[1:]
        result=run_one(v,p)
        path=ARTIFACT/f"{v.lower()}_{p.lower()}"/"result.json"
        with path.open("x",encoding="utf-8") as handle:
            json.dump(result,handle,sort_keys=True)
    else:
        raise SystemExit("invalid A7 low-contact invocation")
