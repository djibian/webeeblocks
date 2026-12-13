"""Prepare legacy U worlds; compose C only for explicit engineering fixtures.
Production Makefiles compile the canonical Runtime directly.
"""
import hashlib
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
def prepare(output_dir=None, *, legacy_worlds=True, route_observations=False):
    source=(ROOT/'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c').read_text()
    result='#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n'+source
    if route_observations:
        result='#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n'+result
    if output_dir is not None:
        output=Path(output_dir)/'runtime_u.c'
        output.parent.mkdir(parents=True,exist_ok=True)
        if not output.exists() or output.read_text()!=result:output.write_text(result)
    if legacy_worlds and (ROOT/'tools/grand_prix/layout_u.py').exists():
        from tools.grand_prix.layout_u import generate,world_text
        for seed in (0,1,4):
            (ROOT/f'worlds/grand_prix_u_seed{seed}.wbt').write_text(world_text(generate(seed),controller='grand_prix_u_flight',window='grand_prix_u',evaluator=True))
    print('GP_U_SHARED_SOURCE_SHA256 '+hashlib.sha256(source.encode()).hexdigest())
    if output_dir is not None:
        print('GP_U_COMPOSED_SOURCE_SHA256 '+hashlib.sha256(result.encode()).hexdigest())
if __name__=='__main__':prepare()
