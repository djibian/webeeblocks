"""Offline body-state proxy; not GPS/IMU/gyro or product RESET evidence."""
import hashlib, json, math, sys, zipfile
from pathlib import Path

base = Path(sys.argv[1])
archive = base / "16730489306.zip"
def require(ok, msg):
    if not ok:
        raise ValueError(msg)
def digest(b):
    return hashlib.sha256(b).hexdigest()
def angles(r):
    # Webots orientation matrix maps local coordinates to world coordinates.
    return (math.atan2(r[7], r[8]), math.asin(max(-1., min(1., -r[6]))),
            math.atan2(r[3], r[0]))
def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))
def analyse(d):
    rows = d["samples"]
    require(len(rows) == 627, "sample count")
    t0 = rows[0]["time_ms"]
    require([r["time_ms"] for r in rows] == list(range(t0,t0+5016,8)), "time")
    require(math.dist(d["origin"], [0,0,.015]) < 1e-9 and abs(d["origin_rotation"][3]) < 1e-9, "origin")
    origin = d["origin"]
    bad = {}
    start = None
    first = None
    max_window = 0
    last_bad = None
    for i, row in enumerate(rows[1:], 1):
        p, v, r = (row[k] for k in ("position","velocity","orientation"))
        require(len(p)==3 and len(v)==6 and len(r)==9 and all(math.isfinite(x) for x in p+v+r), "nonfinite")
        prev = rows[i-1]["position"]
        # First finite difference uses pre-teleport state; deliberately exclude
        # its stability contribution (real runtime also has pre-reset GPS).
        vel = [(a-b)/.008 for a,b in zip(p,prev)]
        gyro = [sum(r[3*k+j]*v[k+3] for k in range(3)) for j in range(3)]
        roll,pitch,yaw = angles(r)
        t = i*8
        tests = dict(x=abs(p[0]-origin[0])<.03, y=abs(p[1]-origin[1])<.03,
                     z=abs(p[2]-origin[2])<.05, xy_speed=math.hypot(*vel[:2])<.12,
                     z_speed=abs(vel[2])<.15, roll=abs(roll)<math.pi/90,
                     pitch=abs(pitch)<math.pi/90, yaw=abs(wrap(yaw))<math.pi/90,
                     gyro_x=abs(gyro[0])<.1, gyro_y=abs(gyro[1])<.1,
                     gyro_z=abs(gyro[2])<.1)
        if i==1 or not all(tests.values()):
            start = None
            if i!=1:
                last_bad=t
                for key, passed in tests.items():
                    if not passed: bad.setdefault(key, []).append(t)
        else:
            if start is None: start=t
            max_window=max(max_window,t-start)
            if first is None and t-start>=500: first=t
    return dict(first_proxy_window_end_ms=first, last_proxy_failed_ms=last_bad,
                longest_proxy_window_ms=max_window,
                failures={k:dict(count=len(v),first_ms=v[0],last_ms=v[-1]) for k,v in bad.items()})
with zipfile.ZipFile(archive) as z:
    require(z.testzip() is None, "CRC")
    names=z.namelist()
    result_names=[n for n in names if n.endswith("result.json") and n.rsplit("/",1)[-1]=="result.json"]
    require(len(result_names)==1,"summary inventory")
    summary=json.loads(z.read(result_names[0]))
    require(summary["native_starts"]==6 and summary["engine_sha256"]=="e45a90b580a00f50dc08746e6f43d1a86a83fcf1b23f55538737309154150545","subject")
    found={}
    for item in summary["observations"]:
        course,arm=item["configuration"],item["arm"]
        matches=[n for n in names if n.endswith(f"{course}/{arm}/ground.json")]
        require(len(matches)==1,"proof inventory")
        n=matches[0]
        raw=z.read(n)
        require(digest(raw)==item["proof_sha256"],"proof digest")
        world=z.read(n.replace("ground.json","world.wbt"))
        require(digest(world)==item["world_sha256"],"world digest")
        log=z.read(n.replace("ground.json","native.log")).decode("utf-8",errors="replace").splitlines()
        require(log.count("EXPERIMENT_GROUND_SHA256 "+digest(raw))==1 and log.count("EXPERIMENT_COMPLETE "+arm)==1,"witness")
        data=json.loads(raw)
        require(data["arm"]==arm and (course,arm) not in found,"arm")
        found[(course,arm)]=analyse(data)
    require(len(found)==6 and len({c for c,a in found})==2 and all({a for c,a in found if c==course}=={"free","normal","drain"} for course in {c for c,a in found}),"matrix")
out={"claim":"offline body-state proxy; not sensor or runtime acceptance; first sample excluded; integer ms, not exact C floating clock","source":"04da756f81c5ef7184d836c8f1a9cec87c049363","runtime":"7b5067c26745c549d84de8318e33a0b75f55a747","observations":[dict(course=c,arm=a,**v) for (c,a),v in sorted(found.items())]}
(base/"ground-window-proxy.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
print(json.dumps(out,indent=2,allow_nan=False))
