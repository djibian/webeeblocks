"""Read-only replay of original static observations. Not native acquisition or Gate."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import zipfile

root, out = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from tools.ci import run_grand_prix_v2_h_native as h
from tools.ci import run_grand_prix_v2_contact_native as c
from tools.ci import run_grand_prix_v2_l_native as l
from tools.grand_prix.route_courses_v2 import reference_course

prior = [["088c983a7bcb9b250928f435019f617c1997726f",16676858527,"ee8b8a0a73a9b6f2b89b0a40328bcbaec360ff38b19e9230f79bad6a3bb32b30"],["da02ad72c6120a713be51abdf7cbc16994e6079f",16678579279,"2c2b4cd4e23c33c6b6f60708329726b3ee33c34bf3f47b90d66c33b0dfc0bebb"],["d478a98e5c062ef74be11b4ed4d6e7e03efe36cf",16680870045,"4d9277c28dad5eefef05c61ab432654327bbe67b79635a6f2734ae6ac1ac8940"],["ffb775c3770f66b91760bb4faf6a588227bb84b2",16680299128,"5964d5b239e8b173aeb8e01654feb7ae129f5399852ddfa50ead3b87d8a3298a"]]
families = [
    ("route-contact-native", c, c.CLAIM, "webots", "world_sha256", "GP_V2_CONTACT_NATIVE "),
    ("route-h-native", h, h.CLAIM, "webots", "world_sha256", "GP_V2_H_NATIVE "),
    ("route-l-range-native", l, "L-only-native-teleport-perception-not-flight", "webots_version", "generated_world_sha256", "GP_V2_L_NATIVE "),
]

def digest(x):
    return hashlib.sha256(x).hexdigest()

def require(ok, label):
    if not ok:
        raise RuntimeError(label)

def rejects(callback, label):
    try:
        callback()
    except RuntimeError:
        return
    raise RuntimeError("false acceptance: " + label)

def validate(module, observed, course):
    module.check_native(observed, course)
    if module is h:
        h.check_contacts(observed, course)

def main():
    start = time.monotonic()
    report = {"claim": "replay-only; not native freshness or Gate", "archives": [], "comparisons": []}
    by_case = {}
    require(not (root / ".git").exists() and not (root / "plugins").exists(), "projection leaked")
    for sha, aid, expected_digest in prior:
        original = out / (str(aid) + ".zip")
        require(digest(original.read_bytes()) == expected_digest, "ZIP sha")
        with zipfile.ZipFile(original) as z:
            require(z.testzip() is None, "CRC")
            names = z.namelist()
            require(len(set(names)) == len(names), "duplicate entries")
            manifests = [n for n in names if n == "sha256.json" or n.endswith("/sha256.json")]
            require(len(manifests) == 1, "unique aggregate manifest")
            mp = manifests[0]
            prefix = mp[:-len("sha256.json")]
            manifest = json.loads(z.read(mp))
            require(set(names) == {mp} | {prefix + k for k in manifest}, "manifest coverage")
            for p, d in manifest.items():
                require(digest(z.read(prefix + p)) == d, "aggregate sha " + p)
            records = []
            for folder, mod, claim, version_key, world_key, marker in families:
                summaries = [n for n in names if "/" + folder + "/" in "/" + n and n.endswith("/summary.json")]
                require(len(summaries) == 1, folder + " summary")
                sp = summaries[0]
                summary = json.loads(z.read(sp))
                require(summary.get("claim") == claim and summary.get(version_key) == "R2025a", "claim/version")
                require(len(summary["results"]) == 12, "matrix count")
                for i, record in enumerate(summary["results"]):
                    course = reference_course(i)
                    key = (folder, course.identifier)
                    require(record["configuration"] == course.identifier, "configuration order")
                    expected = f"{i:02d}-{course.identifier}/native.json"
                    require(record["evidence_file"] == expected, "path")
                    rawpath = sp.rsplit("/", 1)[0] + "/" + expected
                    logpath = rawpath.removesuffix("native.json") + "native.log"
                    require(rawpath[len(prefix):] in manifest and logpath[len(prefix):] in manifest, "raw not sealed")
                    raw = z.read(rawpath)
                    log = z.read(logpath)
                    require(digest(raw) == record["evidence_sha256"], "case sha")
                    require(digest(mod.probe_scene(i).encode()) == record[world_key], "world changed")
                    observed = json.loads(raw)
                    lines = log.decode(errors="replace").splitlines()
                    require(not any(s.startswith("ERROR:") or "Traceback (most recent call last)" in s for s in lines), "native diagnostic")
                    require(lines.count(marker + json.dumps(observed, sort_keys=True, allow_nan=False)) == 1, "stdout binding")
                    validate(mod, observed, course)
                    wrong = copy.deepcopy(observed)
                    wrong["timestep_ms"] = 32
                    rejects(lambda: validate(mod, wrong, course), "wrong timestep")
                    wrong = copy.deepcopy(observed)
                    if mod is c:
                        wrong["additional"]["target_node_id"] = wrong["target_node_id"]
                    elif mod is l:
                        wrong["samples"][0]["far"]["front"] = wrong["samples"][0]["near"]["front"]
                    else:
                        wrong["contact_witnesses"] = []
                    rejects(lambda: validate(mod, wrong, course), "corrupted physical observation")
                    d = dict(family=folder, configuration=course.identifier, raw_sha256=digest(raw),
                             log_sha256=digest(log), world_sha256=record[world_key])
                    by_case.setdefault(key, []).append(d)
                    records.append(d)
            report["archives"].append(dict(subject=sha, artifact=aid, zip_sha256=expected_digest,
                                            entries=len(names), records=records, rejected_mutations=2*len(records)))
            print("REPLAY", aid, len(records), "negative controls", 2*len(records), flush=True)
    for key, records in sorted(by_case.items()):
        require(len(records)==4, "incomplete comparisons")
        report["comparisons"].append(dict(family=key[0], configuration=key[1],
            unique_raw=len({r["raw_sha256"] for r in records}),
            unique_log=len({r["log_sha256"] for r in records}),
            unique_world=len({r["world_sha256"] for r in records})))
    imported = {k: str(v.__file__) for k,v in sys.modules.items() if k.startswith("tools.") and getattr(v,"__file__",None)}
    require(all(Path(p).is_relative_to(root) for p in imported.values()), "import escape")
    report.update(imported=imported, elapsed_seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    for family, *_ in families:
        cases = [x for x in report["comparisons"] if x["family"]==family]
        print("COMPARISON", family, "raw equal",sum(x["unique_raw"]==1 for x in cases),
            "log equal",sum(x["unique_log"]==1 for x in cases),
            "world equal",sum(x["unique_world"]==1 for x in cases),flush=True)
    print("C4_FULL_MATRIX_REPLAY",len(by_case),sum(len(a["records"]) for a in report["archives"]),
          "observations",sum(a["rejected_mutations"] for a in report["archives"]),
          "negatives",report["elapsed_seconds"],"seconds; not native PASS",flush=True)

if __name__=="__main__":
    main()
