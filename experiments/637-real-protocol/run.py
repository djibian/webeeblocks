#!/usr/bin/env python3
"""Off-main paired real C/broker RESET after deliberately forced deep contact."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'ci-artifacts/experiment-637-real-protocol'
BASE = '5efb12a382bd9675361205742328e634c6b78aa4'
CAND = '2dd1925a92b47cbc58319dd6f05d7ca0d2941351'
C_PATH = 'controllers/crazyflie_runtime_v2/crazyflie_runtime_v2.c'
PROBE = 'controllers/grand_prix_route_publisher_probe/grand_prix_route_publisher_probe.cpp'
MAKE = 'controllers/grand_prix_route_publisher_probe/Makefile'
FIXTURE = 'tools/ci/fixtures/gp_route_evaluator_probe.py'
HOST = 'tools/ci/run_grand_prix_route_evaluator_native.py'

def replace(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError('unexpected exact seam: '+repr(old))
    return s.replace(old,new,1)

def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def patch_sources(arm):
    # No Runtime edits other than exact original or exact previously exercised
    # candidate. Test fixtures alone are adapted in this disposable checkout.
    src=git('show',(BASE if arm=='baseline' else CAND)+':'+C_PATH)
    original=git('show',BASE+':'+C_PATH)
    if (ROOT/C_PATH).read_bytes()!=original:
        raise RuntimeError('unexpected starting Runtime')
    (ROOT/C_PATH).write_bytes(src)
    s=(ROOT/PROBE).read_text()
    s=replace(s,'#include <webots/robot.h>','#include <webots/robot.h>\n#include <webots/supervisor.h>')
    s=replace(s,'Phase phase=wait_first_ready;',r'''Phase phase=wait_first_ready;
int excitation_ticks=0;
long long reset_request_ms=-1;
void contact_sample(const char *label) {
  WbNodeRef n=wb_supervisor_node_get_self();
  if(!n)std::abort();
  double p[3],v[6],rot[9];
  const double *value=wb_supervisor_node_get_position(n);
  if(!value)std::abort();
  std::memcpy(p,value,sizeof p);
  value=wb_supervisor_node_get_velocity(n);
  if(!value)std::abort();
  std::memcpy(v,value,sizeof v);
  value=wb_supervisor_node_get_orientation(n);
  if(!value)std::abort();
  std::memcpy(rot,value,sizeof rot);
  int count=-1;
  const WbContactPoint *points=wb_supervisor_node_get_contact_points(n,true,&count);
  if(count<0 || (count>0 && !points))std::abort();
  double minz=0.;
  for(int i=0;i<count;++i) {
    if(!std::isfinite(points[i].point[2]))std::abort();
    minz=std::fmin(minz,points[i].point[2]);
  }
  std::printf("R637_NATIVE %s t=%lld p=%.17g,%.17g,%.17g v=%.17g,%.17g,%.17g,%.17g,%.17g,%.17g R=%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g contacts=%d minz=%.17g\n",
    label,std::llround(wb_robot_get_time()*1000),p[0],p[1],p[2],v[0],v[1],v[2],v[3],v[4],v[5],
    rot[0],rot[1],rot[2],rot[3],rot[4],rot[5],rot[6],rot[7],rot[8],count,minz);
  std::fflush(stdout);
  if(!std::strcmp(label,"incoming") && (count<1 || minz>-.035))std::abort();
}
void place(double z,double roll) {
  WbNodeRef n=wb_supervisor_node_get_self();
  WbFieldRef p=wb_supervisor_node_get_field(n,"translation");
  WbFieldRef r=wb_supervisor_node_get_field(n,"rotation");
  if(!n || !p || !r)std::abort();
  const double t[]={0.,0.,z}, a[]={1.,0.,0.,roll};
  wb_supervisor_field_set_sf_vec3f(p,t);
  wb_supervisor_field_set_sf_rotation(r,a);
  wb_supervisor_node_reset_physics(n);
}''')
    s=replace(s,'extern "C" const char *__wrap_wb_robot_wwi_receive_text(void) {',r'''// No nested or extra step in the Runtime: each excitation uses the next
// ordinary C control tick after the genuine independent LAND ACK.
extern "C" int __real_wb_robot_step(int);
extern "C" int __wrap_wb_robot_step(int ms) {
  const bool preparing=phase==send_reset && excitation_ticks<5;
  if(preparing) {
    if(ms!=8)std::abort();
    if(excitation_ticks==0)place(.65,0.);
    if(excitation_ticks==3)place(-.036638,-.632121);
    if(excitation_ticks==4) {
      const double v[6]={0.,0.,0.,0.,0.,0.};
      wb_supervisor_node_set_velocity(wb_supervisor_node_get_self(),v);
    }
  }
  const int status=__real_wb_robot_step(ms);
  if(status==-1)return status;
  if(preparing) {
    ++excitation_ticks;
    if(excitation_ticks==3)contact_sample("free");
    if(excitation_ticks==4)contact_sample("placed");
    if(excitation_ticks==5)contact_sample("incoming");
  } else if(phase==reset_sent) {
    const auto t=std::llround(wb_robot_get_time()*1000)-reset_request_ms;
    if(t==8 || t==16 || t==24 || t==5000 || t==5008)contact_sample("post");
  }
  return status;
}
extern "C" const char *__wrap_wb_robot_wwi_receive_text(void) {''')
    s=replace(s,'''  } else if(phase==send_reset) {
    phase=reset_sent;''','''  } else if(phase==send_reset) {
    if(excitation_ticks!=5)return __real_wb_robot_wwi_receive_text();
    phase=reset_sent;
    reset_request_ms=std::llround(wb_robot_get_time()*1000);
    std::printf("R637_REQUEST t=%lld\\n",reset_request_ms);std::fflush(stdout);''')
    s=replace(s,'''  } else if(phase==reset_sent && !std::strcmp(data,"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK")) {''',r'''  } else if(phase==reset_sent && !std::strcmp(data,"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 ERR RESET_TIMEOUT")) {
    const char *path=std::getenv("GP_ROUTE_PILOT_ACK_OUT");
    if(!path)std::abort();
    const std::string target=std::string(path)+".reset-error";
    const std::string pending=target+".pending";
    FILE *f=std::fopen(pending.c_str(),"w");if(!f)std::abort();
    if(std::fprintf(f,"%lld\n",now)<1 || std::fclose(f))std::abort();
    if(std::rename(pending.c_str(),target.c_str()))std::abort();
    phase=finished;
    std::printf("R637_ERROR id=2 time_ms=%lld\n",now);std::fflush(stdout);
  } else if(phase==reset_sent && !std::strcmp(data,"WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK")) {''')
    s=replace(s,'''      phase=first_takeoff_sent;
      std::puts("GP_ROUTE_PILOT_REQUEST id=1 command=TAKEOFF");std::fflush(stdout);
      return documentRequest("WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 TAKEOFF 0.4");''','''      // Before first admission: exercise RESET without overriding the
      // post-mission fresh-LAND fence.
      phase=send_reset;persist();
      return __real_wb_robot_wwi_receive_text();''')
    s=replace(s,'''  lastDelivered=inner;
  int reply=-1;''',r'''  lastDelivered=inner;
  if(inner.rfind("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 ",0)==0) {
    std::printf("R637_DOCUMENT_RESPONSE t=%lld %.*s\n",
      std::llround(wb_robot_get_time()*1000),static_cast<int>(inner.size()),inner.data());
    std::fflush(stdout);
  }
  int reply=-1;''')
    (ROOT/PROBE).write_text(s)
    m=(ROOT/MAKE).read_text()
    m=replace(m,'-Wl,--wrap=gp_u_send','-Wl,--wrap=gp_u_send -Wl,--wrap=wb_robot_step')
    (ROOT/MAKE).write_text(m)
    s=(ROOT/FIXTURE).read_text()
    s=replace(s,'''            if acks.get('reset_ack_ms', -1) >= 0:
                if 'failure_observed_ms' not in evidence:''','''            error_path = Path(str(ack_path)+'.reset-error')
            if error_path.is_file():
                if ('failure_observed_ms' not in evidence or
                        acks.get('reset_ack_ms', -1) != -1 or
                        acks.get('second_takeoff_ack_ms', -1) != -1 or
                        scene_checks[0] != 1):
                    raise RuntimeError('contradictory refusal evidence')
                v=evaluator._vehicle
                evidence.update(claim='native-route-deep-contact-reset-refusal-not-qualification',
                                acks=acks, reset_error_ms=int(error_path.read_text()),
                                observed_ms=now, final_position=list(v.getPosition()),
                                final_orientation=list(v.getOrientation()),
                                final_velocity=list(v.getVelocity()),
                                final_vehicle_data=vehicle_data, scene_checks=scene_checks[0])
                finish()
                return
            if acks.get('reset_ack_ms', -1) >= 0:
                if 'failure_observed_ms' not in evidence:''')
    s=replace(s,'''                cue_takeoff(1, now)
                phase = 'flying'
                continue''','''                cue_takeoff(1, now)
                phase = 'await-reset'
                continue''')
    s=replace(s,'''                if ('failure_observed_ms' not in evidence or
                        acks.get('reset_ack_ms', -1) != -1 or''','''                if (acks.get('reset_ack_ms', -1) != -1 or''')
    s=replace(s,'''                if 'failure_observed_ms' not in evidence:
                    raise RuntimeError('native failed outcome not observed before RESET')''','''                if acks.get('takeoff_ack_ms', -1) != -1 or acks.get('land_ack_ms', -1) != -1:
                    raise RuntimeError('pre-mission RESET unexpectedly followed an admitted flight')''')
    s=replace(s,'''                    evidence['acks'] = acks
                    evidence['second_takeoff']''','''                    evidence['claim'] = 'native-route-premission-deep-contact-reset-takeoff-not-mission'
                    evidence['acks'] = acks
                    evidence['second_takeoff']''')
    (ROOT/FIXTURE).write_text(s)
    s=(ROOT/HOST).read_text()
    s=replace(s,'''        classroom = mode.startswith('classroom-')''',r'''        # Only the quarantined expected-negative experiment can retire after
        # actual ERR; it never manufactures an ACK or a native flight PASS.
        if (mode=='flight-reset' and type(data) is dict and
                data.get('claim')=='native-route-deep-contact-reset-refusal-not-qualification'):
            _check_ready(data['ready'])
            acks=data['acks']
            err=data['reset_error_ms']
            req=re.findall(r'^R637_REQUEST t=(\d+)$',text,re.M)
            if (len(req)!=1 or not 5000 < err-int(req[0]) <= 5016 or
                    acks['reset_ack_ms']!=-1 or acks['second_takeoff_ack_ms']!=-1 or
                    acks['takeoff_ack_ms']!=-1 or acks['land_ack_ms']!=-1 or
                    data['configuration']!=course.identifier or data['scene_checks']!=1 or
                    text.splitlines().count(f'R637_ERROR id=2 time_ms={err}')!=1 or
                    text.splitlines().count(f'R637_DOCUMENT_RESPONSE t={err} WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 ERR RESET_TIMEOUT')!=1 or
                    text.count('WEBEEBLOCKS_RUNTIME_V2 RESET_TIMEOUT_DIAGNOSTIC id=2 ')!=1 or
                    'GP_ROUTE_PILOT_ACK id=2 ' in text or 'GP_ROUTE_PILOT_REQUEST id=3 ' in text or
                    text.splitlines().count('GP_ROUTE_EVALUATOR_NATIVE '+json.dumps(data,allow_nan=False,sort_keys=True))!=1 or
                    'Traceback (most recent call last)' in text or
                    any(l.startswith('ERROR:') for l in text.splitlines())):
                raise RuntimeError('native RESET refusal witness incomplete')
            return data,case
        if (mode=='flight-reset' and type(data) is dict and
                data.get('claim')=='native-route-premission-deep-contact-reset-takeoff-not-mission'):
            _check_ready(data['ready'])
            _check_ready(data['reset_ready'])
            acks=data['acks']; reset=acks['reset_ack_ms']; second=data['second_takeoff']
            req=re.findall(r'^R637_REQUEST t=(\d+)
    (ROOT/HOST).write_text(s)
    return {p:sha((ROOT/p).read_bytes()) for p in (C_PATH,PROBE,MAKE,FIXTURE,HOST)}

def native(arm):
    from tools.ci.run_grand_prix_route_evaluator_native import run_case
    from tools.ci import run_grand_prix_route_evaluator_native as harness
    from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
    home=Path(os.environ['WEBOTS_HOME'])
    if (home/'resources/version.txt').read_text().strip()!='R2025a':
        raise RuntimeError('wrong Webots version')
    harness.OUT=OUT/'cases'
    env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE='true',
             WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
    with (OUT/'build.log').open('w') as log:
        subprocess.run(['make','-C',str(ROOT/'controllers/grand_prix_route_publisher_probe')],
                       env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    data,case=run_case(home,env,'flight-reset')
    log=case/'native.log'
    require_no_terminal_crash(log)
    lines=log.read_text(errors='replace').splitlines()
    markers=[l for l in lines if l.startswith('R637_NATIVE ')]
    incoming=[l for l in markers if l.startswith('R637_NATIVE incoming ')]
    req=[l for l in lines if l.startswith('R637_REQUEST ')]
    if len(incoming)!=1 or len(req)!=1 or not any(l.startswith('R637_NATIVE post ') for l in markers):
        raise RuntimeError('missing actual excitation/RESET observations')
    t=int(req[0].split('=')[1])
    if not incoming[0].startswith(f'R637_NATIVE incoming t={t} '):
        raise RuntimeError('RESET not immediately after observed contact')
    terminal='RESET_TIMEOUT' if 'reset_error_ms' in data else 'OK'
    record=dict(arm=arm,terminal=terminal,request_ms=t,markers=markers,
                engine_sha256=sha((home/'bin/webots-bin').read_bytes()),evidence=data,
                case=case.name)
    (OUT/'result.json').write_text(json.dumps(record,indent=2,allow_nan=False)+'\n')
    print(json.dumps(record,allow_nan=False),flush=True)
    if terminal!=('RESET_TIMEOUT' if arm=='baseline' else 'OK'):
        raise RuntimeError('hypothesis not supported; retain result')

def host(arm):
    from tools.ci.run_grand_prix_u_geometry import IMAGE,SOURCE,retire_container
    OUT.mkdir(parents=True,exist_ok=False)
    identities=patch_sources(arm)
    (OUT/'source.json').write_text(json.dumps(dict(arm=arm,base=BASE,candidate=CAND,
        actual=identities,image=IMAGE,assets=SOURCE),indent=2)+'\n')
    with tempfile.TemporaryDirectory(prefix='r637-route-assets-') as tmp:
        tmp=Path(tmp); assets=tmp/'assets'
        subprocess.run(['git','clone','--depth=1','--filter=blob:none','--sparse',
                        '--branch','R2025a','https://github.com/cyberbotics/webots.git',str(assets)],check=True)
        subprocess.run(['git','-C',str(assets),'sparse-checkout','set',
                        'projects/robots/bitcraze/crazyflie','projects/objects/backgrounds',
                        'projects/objects/floors','projects/appearances','projects/default'],check=True)
        if subprocess.check_output(['git','-C',str(assets),'rev-parse','HEAD'],text=True).strip()!=SOURCE:
            raise RuntimeError('wrong assets')
        subprocess.run(['docker','pull',IMAGE],check=True)
        cid=tmp/'cid'
        args=['docker','run','--rm','--init','--network','none','--cidfile',str(cid),
              '--entrypoint','/bin/bash','-e','WEBOTS_HOME=/usr/local/webots',
              '-v',f'{ROOT}:/workspace','-v',f'{assets/"projects"}:/usr/local/webots/projects:ro',
              '-w','/workspace',IMAGE,'-lc',
              f'timeout -k 5s 600s xvfb-run -a python3 -u experiments/637-real-protocol/run.py --native {arm}']
        try:
            with (OUT/'docker.log').open('w') as log:
                subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=650)
        finally:
            retire_container(cid)
    if any(sha((ROOT/p).read_bytes())!=digest for p,digest in identities.items()):
        raise RuntimeError('source changed during experiment')

if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==2 and args[0]=='--native' and args[1] in ('baseline','restore'):
        native(args[1])
    elif len(args)==1 and args[0] in ('baseline','restore'):
        host(args[0])
    else:
        raise RuntimeError('wrong experiment arguments')
,text,re.M)
            if (len(req)!=1 or not 500<=reset-int(req[0])<=5000 or
                    acks['takeoff_ack_ms']!=-1 or acks['land_ack_ms']!=-1 or
                    not reset+500<data['reset_ready']['time_ms']<=second['start_ms']<acks['second_takeoff_ack_ms']<=second['observed_ms'] or
                    not .20<=second['airborne_z']<=1.165 or data['fresh_epoch'] is not True or
                    data['configuration']!=course.identifier or data['scene_checks']!=1 or
                    text.splitlines().count(f'GP_ROUTE_PILOT_ACK id=2 time_ms={reset}')!=1 or
                    text.splitlines().count(f'GP_ROUTE_PILOT_ACK id=3 time_ms={acks["second_takeoff_ack_ms"]}')!=1 or
                    text.splitlines().count(f'R637_DOCUMENT_RESPONSE t={reset} WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2 OK')!=1 or
                    'WEBEEBLOCKS_RUNTIME_V2 TRACE RESET ' not in text or
                    re.findall(r'^GP_U_ADMISSION attempt=(\d+) start_ms=(\d+)
    (ROOT/HOST).write_text(s)
    return {p:sha((ROOT/p).read_bytes()) for p in (C_PATH,PROBE,MAKE,FIXTURE,HOST)}

def native(arm):
    from tools.ci.run_grand_prix_route_evaluator_native import run_case
    from tools.ci import run_grand_prix_route_evaluator_native as harness
    from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
    home=Path(os.environ['WEBOTS_HOME'])
    if (home/'resources/version.txt').read_text().strip()!='R2025a':
        raise RuntimeError('wrong Webots version')
    harness.OUT=OUT/'cases'
    env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE='true',
             WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
    with (OUT/'build.log').open('w') as log:
        subprocess.run(['make','-C',str(ROOT/'controllers/grand_prix_route_publisher_probe')],
                       env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    data,case=run_case(home,env,'flight-reset')
    log=case/'native.log'
    require_no_terminal_crash(log)
    lines=log.read_text(errors='replace').splitlines()
    markers=[l for l in lines if l.startswith('R637_NATIVE ')]
    incoming=[l for l in markers if l.startswith('R637_NATIVE incoming ')]
    req=[l for l in lines if l.startswith('R637_REQUEST ')]
    if len(incoming)!=1 or len(req)!=1 or not any(l.startswith('R637_NATIVE post ') for l in markers):
        raise RuntimeError('missing actual excitation/RESET observations')
    t=int(req[0].split('=')[1])
    if not incoming[0].startswith(f'R637_NATIVE incoming t={t} '):
        raise RuntimeError('RESET not immediately after observed contact')
    terminal='RESET_TIMEOUT' if 'reset_error_ms' in data else 'OK'
    record=dict(arm=arm,terminal=terminal,request_ms=t,markers=markers,
                engine_sha256=sha((home/'bin/webots-bin').read_bytes()),evidence=data,
                case=case.name)
    (OUT/'result.json').write_text(json.dumps(record,indent=2,allow_nan=False)+'\n')
    print(json.dumps(record,allow_nan=False),flush=True)
    if terminal!=('RESET_TIMEOUT' if arm=='baseline' else 'OK'):
        raise RuntimeError('hypothesis not supported; retain result')

def host(arm):
    from tools.ci.run_grand_prix_u_geometry import IMAGE,SOURCE,retire_container
    OUT.mkdir(parents=True,exist_ok=False)
    identities=patch_sources(arm)
    (OUT/'source.json').write_text(json.dumps(dict(arm=arm,base=BASE,candidate=CAND,
        actual=identities,image=IMAGE,assets=SOURCE),indent=2)+'\n')
    with tempfile.TemporaryDirectory(prefix='r637-route-assets-') as tmp:
        tmp=Path(tmp); assets=tmp/'assets'
        subprocess.run(['git','clone','--depth=1','--filter=blob:none','--sparse',
                        '--branch','R2025a','https://github.com/cyberbotics/webots.git',str(assets)],check=True)
        subprocess.run(['git','-C',str(assets),'sparse-checkout','set',
                        'projects/robots/bitcraze/crazyflie','projects/objects/backgrounds',
                        'projects/objects/floors','projects/appearances','projects/default'],check=True)
        if subprocess.check_output(['git','-C',str(assets),'rev-parse','HEAD'],text=True).strip()!=SOURCE:
            raise RuntimeError('wrong assets')
        subprocess.run(['docker','pull',IMAGE],check=True)
        cid=tmp/'cid'
        args=['docker','run','--rm','--init','--network','none','--cidfile',str(cid),
              '--entrypoint','/bin/bash','-e','WEBOTS_HOME=/usr/local/webots',
              '-v',f'{ROOT}:/workspace','-v',f'{assets/"projects"}:/usr/local/webots/projects:ro',
              '-w','/workspace',IMAGE,'-lc',
              f'timeout -k 5s 600s xvfb-run -a python3 -u experiments/637-real-protocol/run.py --native {arm}']
        try:
            with (OUT/'docker.log').open('w') as log:
                subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=650)
        finally:
            retire_container(cid)
    if any(sha((ROOT/p).read_bytes())!=digest for p,digest in identities.items()):
        raise RuntimeError('source changed during experiment')

if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==2 and args[0]=='--native' and args[1] in ('baseline','restore'):
        native(args[1])
    elif len(args)==1 and args[0] in ('baseline','restore'):
        host(args[0])
    else:
        raise RuntimeError('wrong experiment arguments')
,text,re.M)!=[('2',str(second['start_ms']))] or
                    text.splitlines().count('GP_ROUTE_EVALUATOR_NATIVE '+json.dumps(data,allow_nan=False,sort_keys=True))!=1 or
                    'Traceback (most recent call last)' in text or
                    any(l.startswith('ERROR:') for l in text.splitlines())):
                raise RuntimeError('native pre-mission RESET/TAKEOFF witness incomplete')
            return data,case
        classroom = mode.startswith('classroom-')''')
    (ROOT/HOST).write_text(s)
    return {p:sha((ROOT/p).read_bytes()) for p in (C_PATH,PROBE,MAKE,FIXTURE,HOST)}

def native(arm):
    from tools.ci.run_grand_prix_route_evaluator_native import run_case
    from tools.ci import run_grand_prix_route_evaluator_native as harness
    from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
    home=Path(os.environ['WEBOTS_HOME'])
    if (home/'resources/version.txt').read_text().strip()!='R2025a':
        raise RuntimeError('wrong Webots version')
    harness.OUT=OUT/'cases'
    env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE='true',
             WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
    with (OUT/'build.log').open('w') as log:
        subprocess.run(['make','-C',str(ROOT/'controllers/grand_prix_route_publisher_probe')],
                       env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    data,case=run_case(home,env,'flight-reset')
    log=case/'native.log'
    require_no_terminal_crash(log)
    lines=log.read_text(errors='replace').splitlines()
    markers=[l for l in lines if l.startswith('R637_NATIVE ')]
    incoming=[l for l in markers if l.startswith('R637_NATIVE incoming ')]
    req=[l for l in lines if l.startswith('R637_REQUEST ')]
    if len(incoming)!=1 or len(req)!=1 or not any(l.startswith('R637_NATIVE post ') for l in markers):
        raise RuntimeError('missing actual excitation/RESET observations')
    t=int(req[0].split('=')[1])
    if not incoming[0].startswith(f'R637_NATIVE incoming t={t} '):
        raise RuntimeError('RESET not immediately after observed contact')
    terminal='RESET_TIMEOUT' if 'reset_error_ms' in data else 'OK'
    record=dict(arm=arm,terminal=terminal,request_ms=t,markers=markers,
                engine_sha256=sha((home/'bin/webots-bin').read_bytes()),evidence=data,
                case=case.name)
    (OUT/'result.json').write_text(json.dumps(record,indent=2,allow_nan=False)+'\n')
    print(json.dumps(record,allow_nan=False),flush=True)
    if terminal!=('RESET_TIMEOUT' if arm=='baseline' else 'OK'):
        raise RuntimeError('hypothesis not supported; retain result')

def host(arm):
    from tools.ci.run_grand_prix_u_geometry import IMAGE,SOURCE,retire_container
    OUT.mkdir(parents=True,exist_ok=False)
    identities=patch_sources(arm)
    (OUT/'source.json').write_text(json.dumps(dict(arm=arm,base=BASE,candidate=CAND,
        actual=identities,image=IMAGE,assets=SOURCE),indent=2)+'\n')
    with tempfile.TemporaryDirectory(prefix='r637-route-assets-') as tmp:
        tmp=Path(tmp); assets=tmp/'assets'
        subprocess.run(['git','clone','--depth=1','--filter=blob:none','--sparse',
                        '--branch','R2025a','https://github.com/cyberbotics/webots.git',str(assets)],check=True)
        subprocess.run(['git','-C',str(assets),'sparse-checkout','set',
                        'projects/robots/bitcraze/crazyflie','projects/objects/backgrounds',
                        'projects/objects/floors','projects/appearances','projects/default'],check=True)
        if subprocess.check_output(['git','-C',str(assets),'rev-parse','HEAD'],text=True).strip()!=SOURCE:
            raise RuntimeError('wrong assets')
        subprocess.run(['docker','pull',IMAGE],check=True)
        cid=tmp/'cid'
        args=['docker','run','--rm','--init','--network','none','--cidfile',str(cid),
              '--entrypoint','/bin/bash','-e','WEBOTS_HOME=/usr/local/webots',
              '-v',f'{ROOT}:/workspace','-v',f'{assets/"projects"}:/usr/local/webots/projects:ro',
              '-w','/workspace',IMAGE,'-lc',
              f'timeout -k 5s 600s xvfb-run -a python3 -u experiments/637-real-protocol/run.py --native {arm}']
        try:
            with (OUT/'docker.log').open('w') as log:
                subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=650)
        finally:
            retire_container(cid)
    if any(sha((ROOT/p).read_bytes())!=digest for p,digest in identities.items()):
        raise RuntimeError('source changed during experiment')

if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==2 and args[0]=='--native' and args[1] in ('baseline','restore'):
        native(args[1])
    elif len(args)==1 and args[0] in ('baseline','restore'):
        host(args[0])
    else:
        raise RuntimeError('wrong experiment arguments')
