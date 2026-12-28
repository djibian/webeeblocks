"""One-off diagnostic: adapt an exact checkout, never the canonical harness."""
from pathlib import Path
import subprocess
import sys
import re

BASE = '3296e24fa94874d9bfa148fe52ee47057c776107'
OFFICIAL = 'cyberbotics/webots@sha256:f0023e30daf38b172e4e6ad24ed345909bcd9551df34d63d824e121a7cebf099'
ATTRIBUTION = r'''
    path = ROOT / 'ci-artifacts/grand-prix-u-geometry/route-a8-v4-native/webots.log'
    if path.is_file():
        lines = path.read_text(errors='replace').splitlines()
        for index, line in enumerate(lines):
            if not re.fullmatch(r'/usr/local/webots/webots: line \d+:\s+' + str(pid) +
                                r'\s+(Segmentation fault|Aborted)\s+\(core dumped\)\s+"\$webots_home/bin/webots-bin" "\$@"', line):
                continue
            before = lines[:index]
            starts = [(i, m) for i, x in enumerate(before)
                      if (m := re.fullmatch(r'GP_U_ADMISSION attempt=(\d+) start_ms=(\d+)', x))]
            deadlines = [(i, m) for i, x in enumerate(before)
                         if (m := re.fullmatch(r'GP_U_DEADLINE time_ms=(\d+) command=LAND interrupted_id=(-?\d+)', x))]
            acks = [i for i, x in enumerate(before)
                    if x == 'WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2147483646 OK']
            grounds = [i for i, x in enumerate(before)
                       if re.match(r'^GP_U_LAND_GROUND_READY t=', x)]
            complete = (
                [int(m[1]) for _, m in starts] == list(range(1, 7))
                and len(deadlines) == len(acks) == 5
                and bool(grounds)
                and int(deadlines[-1][1][1]) - int(starts[-1][1][2]) == 210000
                and starts[-1][0] < deadlines[-1][0] < grounds[-1] < acks[-1] < index)
            matches.append(dict(trial=path.parent.name, log_line=index+1,
                                phase='AFTER_FINAL_LAND_ACK' if complete else 'UNPROVEN',
                                admissions=len(starts), deadlines=len(deadlines),
                                reserved_acks=len(acks)))
    if matches:
        return matches[0] if len(matches)==1 else dict(phase='UNPROVEN', matches=len(matches))
'''

def hash_blob(path):
    return subprocess.check_output(['git', 'hash-object', str(path)], text=True).strip()

def replace(s, old, new):
    assert s.count(old) == 1, (old, s.count(old))
    return s.replace(old, new)

def adapt(candidate, harness):
    assert subprocess.check_output(['git', '-C', str(candidate), 'rev-parse', 'HEAD'], text=True).strip() == BASE
    c = candidate / 'tools/ci/run_grand_prix_u_core_capture.py'
    h = harness / 'tools/ci/run_grand_prix_native_campaign.sh'
    assert hash_blob(c) == '190dcff3cca8c27622ee045450f642548d50d69e'
    assert hash_blob(h) == '340ef5f6bfcd04aaa466b9891181d84d55e5a337'
    orig_c, orig_h = c.read_text(), h.read_text()
    s = replace(orig_c, 'from tools.ci.run_grand_prix_u_geometry import IMAGE, retire_container',
                "from tools.ci.run_grand_prix_u_geometry import retire_container\nIMAGE = " + repr(OFFICIAL))
    s = replace(s, "run = subprocess.run([sys.executable,\n                                          str(ROOT / 'tools/ci/run_grand_prix_u_prototype.py')],",
                "run = subprocess.run(['bash', str(ROOT.parent / 'harness/tools/ci/run_grand_prix_native_campaign.sh')],")
    s = replace(s, "    matches = []\n    for path in OUT.glob('*/startup-failure.json'):",
                "    matches = []\n"+ATTRIBUTION+"    for path in OUT.glob('*/startup-failure.json'):")
    compile(s, str(c), 'exec')
    t = replace(orig_h, '      first) first=1; last=6 ;;', '      first) first=4; last=4 ;;')
    t = replace(t, 'docker run --rm --init --network host --shm-size=2g --entrypoint /bin/bash \\',
r'''test "$ACTIVITY:$A8_PARTITION" = 8:first
test "${WEBEEBLOCKS_GP_CONTAINER_CIDFILE:?}" = "${WEBEEBLOCKS_GP_CORE_DIR:?}/subject.cid"
core_lines="$(python3 -c 'import os; from tools.ci.run_grand_prix_u_core_capture import core_mount; print(chr(10).join(core_mount(os.environ["WEBEEBLOCKS_GP_CORE_DIR"])))')"
mapfile -t core_options <<< "$core_lines"
test "${#core_options[@]}" -eq 4
docker run --rm --init --network host --shm-size=2g --entrypoint /bin/bash \
  --cidfile "$WEBEEBLOCKS_GP_CONTAINER_CIDFILE" "${core_options[@]}" \
'''.rstrip('\n'))
    # Require the actual generated common projects to match the failed subject.
    t = replace(t, '  sha256sum "$evidence/"*.wbb',
                '  sha256sum "$evidence/"*.wbb\n'
                '  printf "%s\\n" "e7c344ca0f266e0bd0570a93d0512f3f0b6fd1753e650c95a28ba34a79a04605  $evidence/pupil-project.wbb" "d0bb4153ca962168582883bce6d9eb083fb59dcff3e8a38c3e82d5fa43a87f47  $evidence/wrong-landing.wbb" | sha256sum -c')
    c.write_text(s)
    h.write_text(t)
    subprocess.run(['bash','-n',str(h)],check=True)

if __name__ == '__main__':
    adapt(Path(sys.argv[1]), Path(sys.argv[2]))
