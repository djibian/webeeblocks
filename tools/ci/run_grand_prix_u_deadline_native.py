"""Real R2025a clock/field interleavings plus composed flight compilation.
No dynamic landing/trajectory claim; those belong to the later #591 composition.
"""
import os
from pathlib import Path
import subprocess
import re
import json
import tempfile

from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'ci-artifacts/grand-prix-u-geometry'

def run_native(home):
    if (home/'resources/version.txt').read_text().strip()!='R2025a':
        raise RuntimeError('R2025a required')
    env=os.environ.copy()
    env.update(WEBOTS_HOME=str(home),LIBGL_ALWAYS_SOFTWARE='true',
               WEBOTS_DISABLE_SAVE_SCREEN_PERSPECTIVE_ON_CLOSE='true')
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'deadline-build.log').open('w') as log:
        for controller in ('grand_prix_u_flight','grand_prix_route_flight','grand_prix_u_deadline_probe',
                           'grand_prix_route_observation_probe'):
            subprocess.run(['make','-C',str(ROOT/'controllers'/controller)],env=env,
                           stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    target=ROOT/'worlds/ci_gp_u_deadline.wbt'
    try:
        for case in range(5):
            target.write_text('#VRML_SIM R2025a utf8\n'
                'WorldInfo { basicTimeStep 8 }\n'
                'DEF GP_U_EVALUATOR Robot { name "Évaluateur échéance" controller "<none>" }\n'
                'Robot { name "Probe échéance" supervisor TRUE controller "grand_prix_u_deadline_probe" window "<none>" '
                f'controllerArgs [ "{case}" ] }}\n')
            logpath=OUT/f'deadline-{case}.log'
            record=OUT/f'deadline-{case}-native.txt'
            record.unlink(missing_ok=True)
            env['GP_U_DEADLINE_OUT']=str(record)
            with logpath.open('w') as log:
                subprocess.run([str(home/'webots'),'--batch','--mode=fast','--stdout','--stderr',str(target)],
                               cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=45,check=True)
            require_no_terminal_crash(logpath)
            text=logpath.read_text()
            expected=f'GP_U_NATIVE_DEADLINE case={case} triggers={0 if case==0 else 1} trigger_ms={-1 if case==0 else 210000} claim=time-fields-only'
            observed=record.read_text().strip() if record.exists() else None
            markers=[line for line in text.splitlines() if line.startswith('GP_U_NATIVE_DEADLINE ')]
            if observed!=expected or any(line!=expected for line in markers) or 'GP_U_NATIVE_FAIL' in text or any(line.startswith('ERROR:') for line in text.splitlines()):
                raise RuntimeError('native deadline evidence failed: '+str(logpath))
            print('PASS real R2025a time/fields '+expected,flush=True)
    finally:
        target.unlink(missing_ok=True)
        target.with_name('.ci_gp_u_deadline.wbproj').unlink(missing_ok=True)
    run_pose_native(home,env)
    run_route_observation_native(home,env)
    # Both evaluator witnesses are instead in an independent *required*
    # Runtime CI leg, so geometry, L and H cannot be cut off by their wall cost.


def route_observation_scene():
    """Real, production-equivalent Crazyflie range deck in an isolated bench.

    A bare R2025a Crazyflie PROTO has four horizontal sensors but not range_up:
    the fifth sensor is an extensionSlot node of the actual WebeeBlocks robot.
    Reuse those exact native devices; absent/drifted template is a hard failure.
    """
    from tools.grand_prix.route_courses_v2 import reference_course
    config = reference_course(5).identifier
    source = (ROOT/'worlds/crazyflie_runtime_v2.wbt').read_text(encoding='utf-8')
    anchor = '# WEBEEBLOCKS_SEQUENCE_EVALUATOR_V1_BEGIN'
    if source.count('Crazyflie {') != 1 or source.count(anchor) != 1:
        raise RuntimeError('noncanonical Crazyflie student Robot template')
    robot = source[source.index('Crazyflie {'):source.index(anchor)]
    required = ('controller "crazyflie_runtime_v2"', 'window "blockly_v2"',
                '  synchronization TRUE', '  extensionSlot [', 'name "range_up"')
    if any(robot.count(part) != 1 for part in required):
        raise RuntimeError('missing or ambiguous native student sensor deck')
    robot = robot.replace('Crazyflie {',
                          'DEF GP_SAMPLE_VEHICLE Crazyflie {\n  translation 0 0 .65', 1)
    robot = robot.replace('controller "crazyflie_runtime_v2"',
                          'controller "grand_prix_route_observation_probe"', 1)
    robot = robot.replace('window "blockly_v2"', 'window "<none>"', 1)
    robot = robot.replace('  synchronization TRUE',
                          f'  synchronization TRUE\n  controllerArgs [ "{config}" ]', 1)
    return ('#VRML_SIM R2025a utf8\n'
        'EXTERNPROTO "webots://projects/robots/bitcraze/crazyflie/protos/Crazyflie.proto"\n'
        'EXTERNPROTO "webots://projects/objects/floors/protos/Floor.proto"\n'
        'WorldInfo { basicTimeStep 8 }\n'
        'Floor { size 4 4 }\n'
        'Solid { translation .8 0 .65 locked TRUE children [ Shape { '
        'geometry Box { size .1 2 1.3 } } ] boundingObject Box { size .1 2 1.3 } }\n'
        f'{robot}\n'
        'DEF GP_ROUTE_EVALUATOR Robot { name "Native range reader" supervisor TRUE '
        'controller "grand_prix_route_observation_reader" window "<none>" '
        f'controllerArgs [ "{config}" ] }}\n'
        'DEF GP_SAMPLE_PHASE Robot { name "Transport bench phase" controller "<none>" window "<none>" }\n')


def run_route_observation_native(home,env):
    from tools.grand_prix.route_courses_v2 import reference_course
    # Each invocation owns its world, logs and output; no previous record can pass.
    with tempfile.NamedTemporaryFile(mode='w',suffix='.wbt',prefix='ci-route-samples-',
                                     dir=ROOT/'worlds',delete=False) as world:
        target=Path(world.name)
        world.write(route_observation_scene())
    record=OUT/(target.stem+'-native.json')
    logpath=OUT/(target.stem+'.log')
    # Separate controller traces survive Webots batch exit=1. They are
    # diagnostic only, not substitutes for native JSON + stdout agreement.
    producer_trace=OUT/(target.stem+'-producer.trace')
    reader_trace=OUT/(target.stem+'-reader.trace')
    native_env=dict(env,GP_ROUTE_SAMPLE_OUT=str(record),
                    GP_ROUTE_SAMPLE_PROBE_TRACE=str(producer_trace),
                    GP_ROUTE_SAMPLE_READER_TRACE=str(reader_trace))
    try:
        with logpath.open('w') as log:
            subprocess.run([str(home/'webots'),'--batch','--mode=fast','--stdout','--stderr',str(target)],
                           cwd=ROOT,env=native_env,stdout=log,stderr=subprocess.STDOUT,
                           timeout=45,check=True)
        require_no_terminal_crash(logpath)
        text=logpath.read_text()
        data=json.loads(record.read_text()) if record.exists() else None
        markers=[json.loads(line.split(' ',1)[1]) for line in text.splitlines()
                 if line.startswith('GP_ROUTE_SAMPLE_NATIVE ')]
        if (data is None or data.get('claim')!='native-cross-robot-range-transport-no-admission' or
                data.get('webots')!='R2025a' or
                data.get('configuration')!=reference_course(5).identifier or markers!=[data] or
                [case['phase'] for case in data['cases']]!=['far','near','shifted','invalid','stale','reset','new-epoch'] or
                any(line.startswith('ERROR:') for line in text.splitlines()) or
                'Traceback (most recent call last)' in text or 'GP_ROUTE_SAMPLE_FAIL' in text):
            raise RuntimeError('native route sample evidence failed: '+str(logpath))
        print('PASS real R2025a cross-Robot range transport; no READY/flight/RESET qualification',flush=True)
    finally:
        target.unlink(missing_ok=True)
        target.with_name('.'+target.stem+'.wbproj').unlink(missing_ok=True)

def run_pose_native(home,env):
    from test_grand_prix_u_pose import instrument, CASES, FILE_PROBES, expected_reset, expected_restores
    build=ROOT/'controllers/grand_prix_u_pose_probe/build'
    build.mkdir(parents=True,exist_ok=True)
    instrument(build)
    with (OUT/'pose-build.log').open('w') as log:
        subprocess.run(['make','-C',str(build.parent)],env=env,
                       stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    source=(ROOT/'worlds/crazyflie_runtime_v2.wbt').read_text()
    robot=source[source.index('Crazyflie {'):source.index('# WEBEEBLOCKS_SEQUENCE_EVALUATOR_V1_BEGIN')]
    # The initial native reset fields must match the imposed startup pose.
    robot=robot.replace('Crazyflie {','Crazyflie {\n  translation 0 0 0.023\n  rotation 1 0 0 0',1)
    robot=robot.replace('controller "crazyflie_runtime_v2"','controller "grand_prix_u_pose_probe"')
    robot=robot.replace('window "blockly_v2"','window "<none>"')
    externs='\n'.join(line.replace('https://raw.githubusercontent.com/cyberbotics/webots/R2025a/','webots://')
                      for line in source.splitlines() if line.startswith('EXTERNPROTO '))
    target=ROOT/'worlds/ci_gp_u_pose.wbt'
    try:
        target.write_text('#VRML_SIM R2025a utf8\n'+externs+'\n'
            'DEF WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD WorldInfo { basicTimeStep 8 gravity 0 }\n'+robot+'\n'
            'DEF GP_U_EVALUATOR Robot { name "Évaluateur pose" controller "<none>" }\n')
        # Fresh processes keep these scenarios independent. Exercise the newly
        # repaired boundary first without removing any historical case.
        for case,files in list(FILE_PROBES)+[(case,'') for case in CASES]:
            identifier=f'pose-{case}'+(f'-files-{files}' if files else '')
            record=OUT/f'{identifier}-native.txt';record.unlink(missing_ok=True)
            file_record=OUT/f'{identifier}-provider-native.txt';file_record.unlink(missing_ok=True)
            env.update(GP_U_POSE_CASE=case,GP_U_POSE_OUT=str(record),GP_U_FILE_PROBE=files,
                       GP_U_FILE_OUT=str(file_record) if files else '')
            logpath=OUT/f'{identifier}.log'
            with logpath.open('w') as log:
                # Pose/RESET/LAND and provider evidence use native state, not
                # viewport images. Avoid continuous software 3D rendering here
                # without changing the worlds, steps, cases or time budgets.
                subprocess.run([str(home/'webots'),'--batch','--mode=fast','--stdout','--stderr',
                                '--no-rendering',str(target)],
                               cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=45,check=True)
            require_no_terminal_crash(logpath)
            text=logpath.read_text()
            expected=('GP_U_FILE_STARTUP_PASS' if files=='startup-reset' else
                      f'GP_U_POSE_PASS case={case} restores={int(expected_restores(case))} reset_ok={int(expected_reset(case))} claim=controlled-pose-composition')
            if not record.exists() or record.read_text().strip()!=expected:
                raise RuntimeError('missing exact composed native pose evidence: '+str(logpath))
            # Webots may drop the final stdout, but the exact persisted record
            # follows every assertion. LAND is earlier and must also be observed.
            deadlines=[line for line in text.splitlines() if line.startswith('GP_U_DEADLINE ')]
            if (len(deadlines)!=(0 if files=='startup-reset' else 1) or
                    (deadlines and 'time_ms=212048 command=LAND' not in deadlines[0]) or
                    any(line.startswith('ERROR:') for line in text.splitlines()) or 'Assertion' in text):
                raise RuntimeError('native composed pose/LAND failed: '+str(logpath))
            if files:
                data=file_record.read_text().strip() if file_record.exists() else ''
                match=re.fullmatch(r'GP_U_FILE_PASS probe='+re.escape(files)+
                    r' requests=(\d+) denied=(\d+) calls=(\d+) creations=(\d+) claim=blocking-provider-composition',data)
                if not match:raise RuntimeError('missing exact blocking-provider evidence: '+str(logpath))
                requests,denied,calls,creations=map(int,match.groups())
                if denied<15 or calls!=requests-denied+creations or creations!=int(requests>denied):
                    raise RuntimeError('invalid provider entry/denial counts')
                if (files in ('warm','startup-reset') and requests-denied<10):
                    raise RuntimeError('resting file semantics not demonstrated')
                if case in ('land','land-timeout') and files!='startup-reset' and text.count('GP_U_CONTROL_APPLIED time_ms=212048 command=LAND')!=1:
                    raise RuntimeError('first native LAND control not applied at exact expiry')
                print('PASS real R2025a '+data,flush=True)
            print('PASS real R2025a composed '+expected,flush=True)
    finally:
        target.unlink(missing_ok=True)
        target.with_name('.ci_gp_u_pose.wbproj').unlink(missing_ok=True)
