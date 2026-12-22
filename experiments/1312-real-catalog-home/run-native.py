"""Neutral catalogue served by the existing generic Linux launcher, no activity or control."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
BASE=Path('/workspace')
ART=Path('/artifacts')
SRC=BASE/'experiments/1312-real-catalog-home/index.html'
ART.mkdir(exist_ok=True)
def blob(path):
 data=path.read_bytes()
 return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
if len(sys.argv)>1 and sys.argv[1]=='--child':
 print('CHILD_BEFORE_IMPORT',flush=True)
 sys.path.insert(0,str(BASE))
 from tools.grand_prix.launch_linux import launch_graphical
 print('CHILD_AFTER_IMPORT',flush=True)
 world=Path(sys.argv[2])
 home=Path(shutil.which('webots')).parent
 # Same unmodified generic product helper, on a technical neutral world only.
 variant=sys.argv[3]
 print('CHILD_LAUNCH',variant,str(home/'webots'),str(world),flush=True)
 if variant=='helper':
  result=launch_graphical(home,world,dict(os.environ),mode='realtime')
 elif variant=='batch':
  result=subprocess.run([str(home/'webots'),'--mode=realtime','--stdout','--stderr','--batch',str(world)],cwd=BASE,env=dict(os.environ),check=False)
 else: raise ValueError('unknown experiment arm')
 print('CHILD_RETURN',result.returncode,flush=True)
 raise SystemExit(result.returncode)
def main():
 variant=os.environ.get('NEUTRAL_CATALOGUE_ARM','helper')
 assert variant in ('helper','batch')
 assert blob(SRC)=='5ba398debde236bcff68141de6d298a76fd90389'
 launcher=BASE/'tools/grand_prix/launch_linux.py'
 assert blob(launcher).startswith('1eecb655')
 sys.path.insert(0,str(BASE/'tools/ci'))
 from grand_prix_u_log_capture import NativeLogCapture, stop_groups, owned_process_group_state, require_no_terminal_crash
 result={'arm':variant,'complete':False,'browser_page_exact':False,'source_blob':blob(SRC),'launcher_blob':blob(launcher),'observed_count':0}
 proc=None
 with tempfile.TemporaryDirectory(prefix='neutral-home-1312-') as tmp:
  project=Path(tmp)/'project'; world=project/'worlds/H.wbt'; world.parent.mkdir(parents=True)
  world.write_text('#VRML_SIM R2025a utf8\nWorldInfo { basicTimeStep 32 }\nViewpoint { position 0 0 3 }\nRobot { name "Inert welcome" controller "probe" window "probe" }\n')
  (world.parent/'.H.wbproj').write_text('Webots Project File version R2025a\nrobotWindow: Inert welcome\n')
  ctrl=project/'controllers/probe/probe.py';ctrl.parent.mkdir(parents=True)
  # Only keep the inert Robot Window alive: no devices, commands, supervisor or motion.
  ctrl.write_text('from controller import Robot\nrobot=Robot()\nwhile robot.step(int(robot.getBasicTimeStep())) != -1:\n    pass\n')
  page=project/'plugins/robot_windows/probe/probe.html';page.parent.mkdir(parents=True);shutil.copyfile(SRC,page)
  wrapper=Path(tmp)/'browser.sh'
  wrapper.write_text('''#!/usr/bin/env bash
set -eu
printf 'argc=%s argv=%s\n' "$#" "$*" >> /artifacts/browser-wrapper-entry.txt
[ "$#" = 1 ]
case "$1" in
  http://localhost:*/robot_windows/probe/probe.html\\?*|http://127.0.0.1:*/robot_windows/probe/probe.html\\?*) ;;
  *) printf 'Unexpected neutral window URL %s\\n' "$1" >&2; exit 2 ;;
esac
printf '%s\\n' "$1" >> /artifacts/browser-url.txt
timeout 35s /usr/bin/google-chrome --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --disable-background-networking --no-first-run --no-default-browser-check --dump-dom "$1&verify=1" > /artifacts/home-dom.tmp
mv /artifacts/home-dom.tmp /artifacts/home-dom.html
''');wrapper.chmod(0o755)
  config=Path.home()/'.config/Cyberbotics';config.mkdir(parents=True,exist_ok=True)
  (config/'Webots-R2025a.conf').write_text('[RobotWindow]\nbrowser='+str(wrapper)+'\nnewBrowserWindow=false\n')
  env=dict(os.environ,WEBOTS_WEB_BROWSER=str(wrapper),LIBGL_ALWAYS_SOFTWARE='true',WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
  log=NativeLogCapture(ART/'webots.log');log.__enter__()
  try:
   proc=subprocess.Popen([sys.executable,'-u',__file__,'--child',str(world),variant],cwd=project,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
   deadline=time.monotonic()+80
   while time.monotonic()<deadline and proc.poll() is None and not (ART/'home-dom.html').exists():time.sleep(.2)
   result['launcher_running_at_observation']=proc.poll() is None
   dom=(ART/'home-dom.html').read_text() if (ART/'home-dom.html').exists() else ''
   urls=(ART/'browser-url.txt').read_text().splitlines() if (ART/'browser-url.txt').exists() else []
   result['observed_count']=len(urls)
   result['catalogue_verdict']='PASS_8_ACTIVITIES_35_CHOICES_5_CATALOGUE_REFUSALS' if '<body data-catalogue-verdict="PASS_8_ACTIVITIES_35_CHOICES_5_CATALOGUE_REFUSALS">' in dom else 'UNPROVEN'
   if len(urls)==1 and result['launcher_running_at_observation']:
    with urllib.request.urlopen(urls[0],timeout=5) as response:
     result['browser_page_exact']=response.read()==SRC.read_bytes()
   result['complete']=result['browser_page_exact'] and result['catalogue_verdict'].startswith('PASS_') and result['observed_count']==1
  except Exception as e:result['error']=repr(e)
  finally:
   (ART/'result-before-retirement.json').write_text(json.dumps(result,indent=2,default=str))
   if proc:
    try:stop_groups([proc],via_launcher=(proc.poll() is None))
    except Exception as e:result['retirement_error']=repr(e)
    finally:result['exit']=proc.returncode;result['group']=owned_process_group_state(proc.pid)
   try:log.__exit__(None,None,None);log.finish();result['stdout_eof']=True
   except Exception as e:result['log_error']=repr(e)
  (ART/'result.json').write_text(json.dumps(result,indent=2,default=str))
  print(json.dumps(result,indent=2,default=str))
  require_no_terminal_crash(ART/'webots.log')
  assert result['complete'] and 'retirement_error' not in result and result.get('stdout_eof') is True,result
if __name__=='__main__':main()
