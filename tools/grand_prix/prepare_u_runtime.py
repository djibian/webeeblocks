"""Bounded build-time extension of CURRENT shared simulation flight source.
Native Grand Prix branches are selected explicitly; remaining changed anchors refuse.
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
    if route_observations:
        # Route-mode only. Preserve legacy U and the shared Crazyflie runtime.
        from tools.grand_prix.route_vertical_product import compose_route_vertical_product
        result = compose_route_vertical_product(result)
    destination=Path(output_dir) if output_dir is not None else ROOT/'controllers/grand_prix_u_flight/build'
    output=destination/'runtime_u.c'
    output.parent.mkdir(parents=True,exist_ok=True)
    if not output.exists() or output.read_text()!=result:output.write_text(result)
    broker=(ROOT/'controllers/crazyflie_runtime_v2/file_broker_runtime.cpp').read_text()
    anchor='  while ((message = wb_robot_wwi_receive_text()) != nullptr) {'
    if broker.count(anchor)!=1:raise RuntimeError('shared broker anchor changed; revalidation required')
    broker='#include "grand_prix_u_hook.h"\n'+broker.replace(anchor,anchor+'\n    if (!gp_u_filter_raw(message)) continue;')
    if route_observations:
        from tools.grand_prix.route_broker_outcome_v2 import compose_route_outcome_broker
        broker = compose_route_outcome_broker(broker)
    broker_output=output.with_name('file_broker_u.cpp')
    if not broker_output.exists() or broker_output.read_text()!=broker:broker_output.write_text(broker)
    print('GP_U_COMPOSED_BROKER_SHA256 '+hashlib.sha256(broker.encode()).hexdigest())
    if legacy_worlds and (ROOT/'tools/grand_prix/layout_u.py').exists():
        from tools.grand_prix.layout_u import generate,world_text
        for seed in (0,1,4):
            (ROOT/f'worlds/grand_prix_u_seed{seed}.wbt').write_text(world_text(generate(seed),controller='grand_prix_u_flight',window='grand_prix_u',evaluator=True))
    print('GP_U_SHARED_SOURCE_SHA256 '+hashlib.sha256(source.encode()).hexdigest())
    print('GP_U_COMPOSED_SOURCE_SHA256 '+hashlib.sha256(result.encode()).hexdigest())
if __name__=='__main__':prepare()
