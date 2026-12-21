#!/usr/bin/env python3
"""Contract for the isolated Activity 4 real Blockly/.wbb pupil falsifier.

This is a CI witness exercising the real public pupil profile, not a human
Windows acceptance or an independent V5 review.
"""
from __future__ import annotations
import ast
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
JS=ROOT/'plugins/robot_windows/decision_h_pupil_probe/decision_h_pupil_probe.js'
HTML=ROOT/'plugins/robot_windows/decision_h_pupil_probe/decision_h_pupil_probe.html'
PREP=ROOT/'tools/ci/prepare_classroom_decision_h_pupil.py'
RUN=ROOT/'tools/ci/run_classroom_decision_h_pupil.py'
BACKEND=ROOT/'plugins/robot_windows/blockly/webeeblocks/wwi_backend.js'
ACTIVITIES=ROOT/'plugins/robot_windows/blockly/webeeblocks/activities.js'
PHYSICAL=ROOT/'controllers/crazyflie_runtime_v2/activity_scene.cpp'


class PupilA4Tests(unittest.TestCase):
    def test_real_blockly_project_and_same_bytes_both_variants(self):
        node=shutil.which('node')
        self.assertIsNotNone(node,'Node is mandatory for real JS syntax checks')
        for path in (JS,BACKEND):
            result=subprocess.run([node,'--check',str(path)],
                                  capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        html=HTML.read_text(encoding='utf-8')
        js=JS.read_text(encoding='utf-8')
        run=RUN.read_text(encoding='utf-8')
        self.assertIn('WB_A4_PUPIL_BOOTSTRAP',html)
        self.assertIn('decision_h_pupil_probe.js',html)
        profiles=(ROOT/'plugins/robot_windows/blockly/webeeblocks/activity_profiles.js').read_text(encoding='utf-8')
        for scene in ('decision-h-a-v1','decision-h-b-v1'):
            self.assertIn("profile.runtime.scene !== '"+scene+"'",profiles)
        self.assertIn("fail('runtime.scene must be sequence-v1",profiles)
        for resource in ('blockly_compressed.js','blocks_compressed.js',
                         'semantic_ast.js','interpreter.js','activity_contract.js',
                         'project_files.js','wwi_backend.js'):
            self.assertIn(resource,html)
        self.assertIn("const wbb=WebeeBlocksProjectFiles.encodeProject(",js)
        self.assertEqual(js.count('WebeeBlocksProjectFiles.encodeProject('),1)
        self.assertIn("for(const letter of ['a','b'])",js)
        self.assertIn('WebeeBlocksProjectFiles.validateProjectText(',js)
        self.assertIn('Blockly.serialization.workspaces.load(',js)
        self.assertIn('WebeeBlocksActivityContract.execute(',js)
        self.assertIn("await backend.resetSimulation()",js)
        self.assertIn('backend.completeActivityMission(',js)
        self.assertIn('backend.readActivityOutcome(',js)
        self.assertIn("decision.elseCount_=1",js)
        self.assertIn("condition.condition.left.direction==='front'",js)
        self.assertIn("condition.condition.right.value===0.8",js)
        self.assertIn("condition.then.length===4&&condition.else.length===4",js)
        self.assertIn("const near=[vertical('down',0.35),move(0.75),vertical('up',0.25),vertical('up',0.20)]",js)
        self.assertIn("a4Number(ws,takeoff,'HEIGHT',0.50)",js)
        self.assertIn("const initialClimb=vertical('up',0.25)",js)
        self.assertIn("a4Chain([takeoff,speed,initialClimb,firstMove",js)
        catalog=ACTIVITIES.read_text(encoding='utf-8')
        self.assertIn("'takeoff.height_m': { min: 0.50, max: 0.50 }",catalog)
        self.assertIn("'vertical.distance_m': { min: 0.1, max: 0.35 }",catalog)
        self.assertIn("const far=[vertical('up',0.10),move(0.75),vertical('down',0.25),vertical('down',0.20)]",js)
        self.assertIn("'webeeblocks_v2_takeoff', 'webeeblocks_v2_speed'",catalog)
        self.assertNotIn('WB_DH_ACHIEVED',js)
        self.assertNotIn("wb_supervisor_node_set",js)
        for name in ('decision-h-a-v1','decision-h-b-v1'):
            self.assertIn("'"+name+"'",BACKEND.read_text(encoding='utf-8'))
            self.assertNotIn("'"+name+"'",PHYSICAL.read_text(encoding='utf-8'))
        self.assertNotIn("ci-decision-h-conditional-v1",ACTIVITIES.read_text(encoding='utf-8'))
        self.assertIn("getProfile('progression-decision-h-v1')",js)
        self.assertIn('activitiesDocument:WebeeBlocksActivities.DOCUMENT',js)
        self.assertIn("parsed.get('activity',{}).get('id')=='progression-decision-h-v1'",run)
        self.assertNotIn("id:'ci-decision-h-conditional-v1'",js)

    def test_ci_wwi_trace_is_bounded_and_does_not_weaken_oracle(self):
        js=JS.read_text(encoding='utf-8')
        run=RUN.read_text(encoding='utf-8')
        self.assertIn('const a4WwiFrames=[]',js)
        self.assertIn('a4WwiFrames.length<96',js)
        self.assertIn("a4TraceFrame('attempted_send',text)",js)
        self.assertIn("a4TraceFrame('received',text)",js)
        self.assertIn("'A4_PUPIL_WWI_TRACE',{frames:a4WwiFrames}",js)
        self.assertNotIn("a4WwiFrames.push({text",js)
        self.assertIn("'wwi_frames':wwi_frames",run)
        self.assertIn("'wwi_trace_attested':trace_ok",run)
        self.assertIn("valid=valid and trace_ok",run)
        self.assertIn("1<=len(wwi_frames)<=96",run)
        self.assertIn("f['id']==7 and f['kind']=='VERTICAL'",run)
        self.assertIn("f['id']==7 and f['kind']=='OK'",run)
        self.assertIn("sent<received",run)
        self.assertIn("outcomes==[('A','1','achieved','4'),('B','2','achieved','4')]",run)
        self.assertIn("events.count('A4_PUPIL_ERROR')==0",run)

    def test_a4_runner_diagnoses_early_webots_exit_without_forging_success(self):
        # Run only the pure, extracted classification function. No Webots
        # mock can claim that A/B succeeded or silently relax the oracle.
        source=RUN.read_text(encoding='utf-8')
        tree=ast.parse(source,filename=str(RUN))
        function=next(node for node in tree.body if
                      isinstance(node,ast.FunctionDef) and
                      node.name=='classify_live_watchdog')
        namespace={}
        exec(compile(ast.Module(body=[function],type_ignores=[]),
                     str(RUN),'exec'),namespace)
        classify=namespace['classify_live_watchdog']
        self.assertIsNone(classify(['A4_PUPIL_HTML_LOADED'],None,80))
        self.assertEqual(classify([],None,46),'browser_bootstrap_missing')
        self.assertEqual(classify(['A4_PUPIL_HTML_LOADED'],None,526),
                         'wall_deadline')
        for code in (0,1,-11,124,137):
            with self.subTest(exit=code):
                self.assertEqual(classify(['A4_PUPIL_HTML_LOADED'],code,150),
                                 'webots_terminated')
        self.assertEqual(classify(['A4_PUPIL_ERROR'],0,150),'browser_error')
        self.assertEqual(classify(['A4_PUPIL_TEST_COMPLETE'],None,120),
                         'complete')
        self.assertEqual(classify(['A4_PUPIL_ERROR','A4_PUPIL_TEST_COMPLETE'],
                                  None,140),'browser_error')
        self.assertIn("'runner_termination':termination",source)
        self.assertIn("termination['pre_cleanup_exit_code']=process.poll()",source)
        self.assertIn("A4_PUPIL_RUNNER_TERMINATION",source)
        self.assertIn("outcomes==[('A','1','achieved','4'),('B','2','achieved','4')]",source)
        self.assertIn("valid=valid and trace_ok",source)

    def test_both_a4_admission_guards_refuse_explicit_terminal_crash(self):
        # Exercise the actual post-verdict guard in both runners without
        # pretending to acquire a physical result in this host-only test.
        from tools.ci.grand_prix_u_log_capture import require_no_terminal_crash
        for path,fnname in (
                (RUN,'run'),
                (RUN.with_name('run_classroom_decision_h_blind.py'),'main')):
            tree=ast.parse(path.read_text(encoding='utf-8'),filename=str(path))
            function=next(n for n in tree.body if
                          isinstance(n,ast.FunctionDef) and n.name==fnname)
            guard_index=next(i for i,node in enumerate(function.body) if
                isinstance(node,ast.Try) and any(
                    isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                    and n.func.id=='require_no_terminal_crash'
                    for n in ast.walk(node)))
            guard=compile(ast.Module(
                body=function.body[guard_index-1:guard_index+2],
                type_ignores=[]),str(path),'exec')
            for tail,expected_crash in (
                ('INFO: observer: Terminating.\n',False),
                ("WARNING: 'observer' controller crashed.\n",False),
                ('WEBEEBLOCKS_RUNTIME_V2 FATAL unsafe attitude or action timeout\n',False),
                ('Segmentation fault (core dumped)\n',True),
                ('Fatal glibc error: synthetic controlled refusal\n',True)):
                for prior_valid in (True,False):
                    with self.subTest(path=path.name,tail=tail,prior=prior_valid):
                        with tempfile.TemporaryDirectory() as d:
                            log=Path(d)/'webots.log'
                            log.write_text('MISSION RESULT recorded\n'+tail,
                                           encoding='utf-8')
                            namespace={'require_no_terminal_crash':require_no_terminal_crash,
                                       'log_path':log,'logfile':log,'valid':prior_valid}
                            exec(guard,namespace)
                            self.assertEqual(namespace['valid'],
                                             prior_valid and not expected_crash)
                            self.assertEqual(namespace['native_terminal_crash'] is not None,
                                             expected_crash)

    def test_browser_script_never_generates_a_fresh_second_project(self):
        js=JS.read_text(encoding='utf-8')
        begin=js.index("const wbb=WebeeBlocksProjectFiles.encodeProject(")
        loop=js.index("for(const letter of ['a','b'])")
        self.assertLess(begin,loop)
        within=js[loop:]
        self.assertIn("wbb,profile,a4Options(profile)",within)
        self.assertNotIn('encodeProject(',within)
        self.assertNotIn('a4Workspace(',within)
        self.assertIn('A4_PUPIL_PROJECT_REOPENED',within)
        self.assertIn('identical_bytes:true',within)

    def test_native_webots_world_and_runner_fail_closed(self):
        prep=PREP.read_text(encoding='utf-8')
        run=RUN.read_text(encoding='utf-8')
        ast.parse(prep,filename=str(PREP))
        ast.parse(run,filename=str(RUN))
        self.assertIn('prepare_classroom_altitude_scene_ack as ack',prep)
        self.assertIn('controller "crazyflie_classroom_v2"',prep)
        self.assertIn('window "decision_h_pupil_probe"',prep)
        self.assertIn('refusing overwrite of existing A4 pupil CI world',prep)
        for t in ('A4_PUPIL_WBB_CHUNK','pupil-project.wbb',
                  "hashlib.sha256(project.encode('utf-8')).hexdigest()",
                  'A4_PUPIL_NATIVE_RESET','A4_PUPIL_NATIVE_ACHIEVED',
                  "outcomes==[('A','1','achieved','4'),('B','2','achieved','4')]",
                  'WEBEEBLOCKS_RUNTIME_V2 TRACE RANGE front'):
            self.assertIn(t,run)
        self.assertIn('browser bootstrap missing after 45s',run)
        self.assertIn("browser_log=ARTIFACT/'browser-launch.log'",run)
        self.assertNotIn('set_sf_vec3f',run)
        self.assertNotIn('wb_motor_set_',run)

if __name__=='__main__':
    unittest.main()
