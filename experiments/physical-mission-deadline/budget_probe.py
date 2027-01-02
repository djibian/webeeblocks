"""Natural over-budget contrast; actual Node Runtime, no radio and no pacing."""
import subprocess
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/physical"), str(ROOT / "tools/ci")]
import shared_interpreter_host as subject
from test_physical_shared_interpreter import FakeBackend, binding
from probe import channel
from worker_probe import fails


def budget_ast():
    var = {"id": "x", "name": "x"}
    assign = {"kind": "set_variable", "variable": var}
    return {"version": 1, "semantics": "webeeblocks-ast-v1", "program": [
        {"kind": "takeoff", "height_m": 0.8},
        {**assign, "value": {"kind": "number", "value": 0}},
        {"kind": "repeat", "count": 20, "body": [
            {"kind": "repeat", "count": 20, "body": [
                {**assign, "value": {"kind": "arithmetic", "op": "ADD",
                    "left": {"kind": "variable_get", "variable": var},
                    "right": {"kind": "number", "value": 1}}}]}]},
        {"kind": "land"}]}


def proof_budget_ast():
    """Same natural witness with 16,000 increments; old Python proof rejected."""
    ast = budget_ast()
    leaf = ast["program"][2]["body"][0]["body"][0]
    ast["program"][2]["body"][0]["body"] = [
        {"kind": "repeat", "count": 20, "body": [leaf, leaf]}]
    return ast


def invalid_budget_ast(invalid):
    bad = budget_ast()
    if invalid == "structure":
        bad["program"][1]["value"] = {"kind": "variable_get", "variable": {"id": "never", "name": "never"}}
    elif invalid == "envelope":
        bad["program"].insert(-1, {"kind": "vertical", "direction": "up", "distance_m": 0.8})
    else:
        raise ValueError(invalid)
    return bad


def exercise():
    ast = budget_ast()
    exact = binding(ast)
    safety = subject.validate_bound_dynamic_program(exact)
    assert safety.ast_binding == exact
    # Bounded modes still refuse the identical valid expression-heavy AST
    # before dispatch. Direct JS legacy mode still counts actual steps.
    fails(lambda: subject.validate_bound_shared_program(exact), "budget")
    backend = FakeBackend()
    fails(lambda: subject.BoundSharedInterpreter(exact, backend).run(), "budget")
    assert not backend.trace
    fails(lambda: subject.PreparedSharedProgram(exact), "budget")
    print("PASS validation-only, standalone and ordinary prepared retain budget")
    script = r"""
const assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs');
const path='./plugins/robot_windows/blockly/webeeblocks/interpreter.js';
const I=require(path), ast=JSON.parse(process.argv[1]);
const trace=[], backend={takeoff:async()=>trace.push('takeoff'),land:async()=>trace.push('land')};
(async()=>{
  assert.equal(I.validateExecutionBudget(ast,2000),1625);
  await assert.rejects(I.run(ast,backend),e=>e.code==='EXECUTION_BUDGET_LIMIT');
  assert.deepEqual(trace,['takeoff']);
  trace.length=0;
  const r=await I.run(ast,backend,{maxSteps:2000});
  assert.equal(r.remainingBudget,375);assert.equal(r.variables.x,400);
  assert.deepEqual(trace,['takeoff','land']);
  const browser={};vm.runInNewContext(fs.readFileSync(path,'utf8'),browser);
  assert.equal(browser.WebeeBlocksInterpreter.runSupervised,undefined);
  await assert.rejects(browser.WebeeBlocksInterpreter.evaluate({kind:'number',value:1},{},null,0,{}));
  // Profile numerics cannot depend on the presence of the step counter.
  const A=require('./plugins/robot_windows/blockly/webeeblocks/activities');
  const P=require('./plugins/robot_windows/blockly/webeeblocks/grand_prix_progression');
  const C=require('./plugins/robot_windows/blockly/webeeblocks/activity_contract');
  const profile=P.profileFor(4,A.grandPrixRouteProfile(A.BLOCK_CATALOG));
  for (const [direction, source, expected] of [
    ['left',0.8,0.8-0.2], ['left',0.80000000005,0.80000000005-0.2],
    ['left',0.8000000002,null], ['forward',2.1,2.1-0.2], ['left',0.3,0.3-0.2]
  ]) {
    const intent={version:1,semantics:'webeeblocks-ast-v1',program:[
      {kind:'takeoff',height_m:0.8},
      {kind:'move',direction,distance_m:{kind:'arithmetic',op:'MINUS',
        left:{kind:'number',value:source},right:{kind:'number',value:0.2}}},
      {kind:'land'}]};
    C.preflightAst(profile,intent);
    for (const run of [browser.WebeeBlocksInterpreter.run,I.runSupervised]) {
      const moves=[];
      const b={takeoff:async()=>{},land:async()=>{},move:async(d,n)=>moves.push([d,n])};
      const execution=run(intent,b,{motionBounds:profile.runtime.astBounds});
      if (expected===null) await assert.rejects(execution,/out-of-bounds distance_m/);
      else await execution;
      assert.deepEqual(moves,expected===null?[]:[[direction,expected]]);
    }
  }
  const literal={version:1,semantics:'webeeblocks-ast-v1',program:[
    {kind:'takeoff',height_m:0.8},{kind:'move',direction:'left',distance_m:0.8-0.2},{kind:'land'}]};
  assert.throws(()=>C.preflightAst(profile,literal),/outside profile bounds/);
  console.log('PASS browser and supervised use identical numerical profile, unchanged values; literal preflight stays strict');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    subprocess.run(["node", "-e", script, exact], cwd=ROOT, check=True)
    print("PASS legacy JS cost 1625, bounded runtime and browser API unchanged")
    with channel() as (life, _, clock):
        guard = life.assert_open
        prepared = subject.PreparedSharedProgram(exact, assert_run_open=guard, mission_lifetime=life)
        assert prepared._io.process.poll() is None
        life.begin_mission(210)
        backend = FakeBackend()
        result = subject.BoundSharedInterpreter(exact, backend, safety_evidence=prepared.safety_evidence).run(
            assert_run_open=guard, prepared=prepared)
        assert result.remaining_budget is None and result.variables == {"x": 400}, result
        assert backend.trace == [("takeoff", 0.8), ("land",)], backend.trace
        assert prepared._io.process.poll() == 0
    print("PASS real prepared worker x=400, no remaining budget, normal completion")
    for mode in ("unarmed", "foreign"):
        with channel() as (life, _, _), channel() as (other, _, _):
            guard = life.assert_open
            prepared = subject.PreparedSharedProgram(exact, assert_run_open=guard, mission_lifetime=life)
            if mode == "foreign":
                life.begin_mission(210)
                other.begin_mission(210)
            backend = FakeBackend()
            fails(lambda: subject.BoundSharedInterpreter(exact, backend, safety_evidence=prepared.safety_evidence).run(
                assert_run_open=guard if mode == "unarmed" else other.assert_open, prepared=prepared),
                "not armed" if mode == "unarmed" else "binding changed")
            assert not backend.trace and prepared._io.process.poll() is not None
    print("PASS unarmed and foreign lifetime cannot resume over-budget program")
    for invalid in ("structure", "envelope"):
        bad = invalid_budget_ast(invalid)
        with channel() as (life, _, _):
            try:
                prepared = subject.PreparedSharedProgram(binding(bad), assert_run_open=life.assert_open, mission_lifetime=life)
            except RuntimeError as err:
                print("PASS pre-effect", invalid, "refused:", err)
            else:
                prepared.close()
                raise AssertionError("invalid supervised program parked")


if __name__ == "__main__":
    exercise()
