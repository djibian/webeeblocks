'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Blockly = require('../../plugins/robot_windows/blockly_v2/node_modules/blockly');
require('../../plugins/robot_windows/blockly_v2/node_modules/blockly/blocks');
const dir = '../../plugins/robot_windows/blockly/webeeblocks/';
global.Blockly = Blockly;
require(dir + 'crazyflie_v2');
const Compiler = require(dir + 'semantic_ast');
delete global.Blockly;
const Activities = require(dir + 'activities');
const Profiles = require(dir + 'activity_profiles');
const Contract = require(dir + 'activity_contract');
const Projects = require(dir + 'project_files');
const Progression = require(dir + 'grand_prix_progression');

const setup = fs.readFileSync('plugins/robot_windows/grand_prix_route_v2/setup.js', 'utf8');
function page(lesson = null, progression = Progression) {
  const context = {
    WebeeBlocksActivities: Activities,
    WebeeBlocksGrandPrixProgression: progression,
    WebeeBlocksRuntimeOutcome: {classify() {}},
    WebeeBlocksWwiBackend: function() {},
    Blockly: {inject() {}},
    document: {currentScript: {getAttribute(name) {
      assert.equal(name, 'data-progression-activity');
      return lesson;
    }}}
  };
  context.window = context;
  vm.runInNewContext(setup, context);
  const activitiesDocument = context.WebeeBlocksActivities.DOCUMENT;
  const profile = Profiles.resolveById(activitiesDocument, context.WebeeBlocksInitialActivityId,
    Activities.BLOCK_CATALOG);
  return {profile, options: {Blockly, profiles: Profiles, activitiesDocument,
    portableActivitiesDocument: context.WebeeBlocksActivities.PROJECT_DOCUMENT,
    blockCatalog: Activities.BLOCK_CATALOG, semanticAst: Compiler, activityContract: Contract}};
}

const expectedIntroductions = [
  ['webeeblocks_v2_takeoff', 'webeeblocks_v2_move', 'webeeblocks_v2_turn',
    'webeeblocks_v2_speed', 'math_number', 'webeeblocks_v2_land'],
  ['webeeblocks_v2_vertical'],
  ['controls_repeat_ext'],
  ['webeeblocks_v2_range', 'math_arithmetic'],
  ['logic_compare', 'controls_if', 'variables_set', 'variables_get', 'math_change'],
  ['logic_operation'],
  ['controls_whileUntil', 'procedures_defnoreturn', 'procedures_callnoreturn']
];
const pages = expectedIntroductions.map((blocks, index) => {
  const activity = index + 1;
  const entry = page(String(activity));
  const {profile, options} = entry;
  assert.equal(profile.id, 'progression-grand-prix-a' + activity + '-v1');
  assert.equal(profile.starterVisible, true, 'blank activity starter must be available');
  assert.deepEqual(Array.from(options.activitiesDocument.activities).filter(candidate =>
    candidate.id.startsWith('progression-') && candidate.starterVisible !== false &&
    candidate.world === profile.world).map(candidate => candidate.id), [profile.id],
  'the classroom chooser must expose only the selected lesson, never A8 or another world');
  assert.equal(profile.evaluation.oracle, 'grand-prix-route-v2');
  const previous = expectedIntroductions.slice(0, index).flat();
  assert.deepEqual(profile.toolbox.filter(type => !previous.includes(type)), blocks);
  assert.deepEqual(profile.toolbox, [...previous, ...blocks]);
  assert.deepEqual(profile.runtime.moveDirections, activity < 4 ? ['forward', 'back'] :
    ['forward', 'back', 'left', 'right']);
  assert.deepEqual(profile.runtime.verticalDirections, activity === 1 ? [] : ['up', 'down']);
  assert.deepEqual(profile.runtime.rangeDirections, activity < 4 ? [] : ['front', 'back', 'left', 'right']);
  const starter = Projects.createStarterText(profile.id);
  const opened = Projects.validateProjectText(starter, profile, options);
  assert.deepEqual(opened.project.workspace.blocks.blocks, []);
  assert.equal(opened.ast, null);
  assert.deepEqual(Object.keys(opened.project.activity).sort(), ['id', 'semantics']);
  return entry;
});
assert.equal(new Set(pages.map(({profile}) => profile.world)).size, 7);
const a8 = page();
assert.equal(a8.profile.id, 'progression-grand-prix-route-v2');
assert.equal(a8.profile.world, 'worlds/grand_prix_route_v2.wbt');
assert(a8.profile.toolbox.includes('webeeblocks_v2_until'));
assert.deepEqual(page(null, null).profile, a8.profile, 'A8 needs no progression module');
for (const invalid of ['', '0', '8', '1.0', 'a1', '01'])
  assert.throws(() => page(invalid), /Profil pédagogique Grand Prix indisponible/);
assert.throws(() => page('1', null), /Profil pédagogique Grand Prix indisponible/);

function verifyField(pageNumber, type, field, accepted, rejected) {
  const {profile, options} = pages[pageNumber - 1];
  const workspace = new Blockly.Workspace();
  try {
    const block = workspace.newBlock(type);
    block.setFieldValue(accepted, field);
    if (type === 'logic_operation') {
      const conditional = workspace.newBlock('controls_if');
      conditional.getInput('IF0').connection.connect(block.outputConnection);
    }
    if (type === 'math_arithmetic') {
      const takeoff = workspace.newBlock('webeeblocks_v2_takeoff');
      takeoff.getInput('HEIGHT').connection.connect(block.outputConnection);
    }
    const project = Projects.encodeProject(profile, workspace, options);
    const parsed = Projects.parseProject(project);
    const top = parsed.workspace.blocks.blocks[0];
    const saved = type === 'logic_operation' ? top.inputs.IF0.block :
      type === 'math_arithmetic' ? top.inputs.HEIGHT.block : top;
    assert.equal(saved.fields[field], accepted);
    Projects.validateProjectText(project, profile, options);
    saved.fields[field] = rejected;
    assert.throws(() => Projects.validateProjectText(JSON.stringify(parsed), profile, options),
      /workspace field forbidden by profile/);
    block.setFieldValue(rejected, field);
    assert.throws(() => Contract.preflightWorkspace(profile, workspace), error => {
      assert.match(error.message, /field option forbidden by profile/);
      assert.equal(error.code, 'PROGRAM_INVALID');
      const detail = require(dir + 'runtime_outcome').classify(error).detail;
      if (type === 'webeeblocks_v2_move')
        assert.match(detail,/déplacement.*aller à gauche.*avancer \/ reculer/);
      else if (type === 'logic_operation')
        assert.match(detail,/opération logique.*« OU ».*Choisissez : ET\./);
      else if (type === 'math_arithmetic')
        assert.match(detail,/calcul.*puissance.*Choisissez : \+ \/ − \/ × \/ ÷/);
      return true;
    });
  } finally {
    workspace.dispose();
  }
}
verifyField(1, 'webeeblocks_v2_move', 'DIRECTION', 'back', 'left');
verifyField(6, 'logic_operation', 'OP', 'AND', 'OR');
verifyField(4, 'math_arithmetic', 'OP', 'ADD', 'POWER');
// A7 unlocks both valid logical and conditional-loop options, not just a
// subset of the choices already drawn on the Blockly blocks.
function verifyAllowedField(activity, type, field, value) {
  const {profile, options} = pages[activity - 1];
  const workspace = new Blockly.Workspace();
  try {
    const block = workspace.newBlock(type);
    block.setFieldValue(value, field);
    if (type === 'logic_operation') {
      const conditional = workspace.newBlock('controls_if');
      conditional.getInput('IF0').connection.connect(block.outputConnection);
    }
    assert.equal(block.getFieldValue(field), value);
    Contract.preflightWorkspace(profile, workspace);
    const saved = Projects.encodeProject(profile, workspace, options);
    Projects.validateProjectText(saved, profile, options);
  } finally {
    workspace.dispose();
  }
}
verifyAllowedField(7, 'logic_operation', 'OP', 'OR');
verifyAllowedField(7, 'controls_whileUntil', 'MODE', 'UNTIL');
for (const mode of ['WHILE', 'UNTIL'])
  assert(pages[6].profile.fieldOptions.controls_whileUntil.MODE.includes(mode));
for (const mode of ['AND', 'OR'])
  assert(pages[6].profile.fieldOptions.logic_operation.OP.includes(mode));
for (const op of ['ADD', 'MINUS', 'MULTIPLY', 'DIVIDE'])
  assert(pages[3].profile.fieldOptions.math_arithmetic.OP.includes(op));
for (const type of ['logic_compare', 'controls_if']) {
  assert(!pages[3].profile.toolbox.includes(type), type + ' must not be unlocked in A4');
  assert(pages[4].profile.toolbox.includes(type), type + ' must be unlocked in A5');
  const unavailable = new Blockly.Workspace();
  try {
    unavailable.newBlock(type);
    assert.throws(() => Contract.preflightWorkspace(pages[3].profile, unavailable), error =>
      /block forbidden by profile/.test(error.message)&&error.code==='PROGRAM_INVALID'&&
      (type==='logic_compare'?/« comparaison »/:/« si \/ sinon »/).test(error.studentDetail));
    assert(Contract.preflightWorkspace(pages[4].profile, unavailable));
  } finally {
    unavailable.dispose();
  }
}

// Unknown data must not be echoed as a pupil option; absent field is a
// technical failure, not an instruction to change a nonexistent control.
{
  const profile=pages[0].profile;
  const workspace=new Blockly.Workspace();
  try {
    const block=workspace.newBlock('webeeblocks_v2_move');
    const field=block.getField('DIRECTION');
    const getValue=field.getValue, getField=block.getField;
    try {
      field.getValue=()=>'/internal/diagnostic';
      assert.throws(()=>Contract.preflightWorkspace(profile,workspace),error=>
        error.code==='PROGRAM_INVALID'&&!error.studentDetail.includes('/internal/'));
      block.getField=()=>null;
      assert.throws(()=>Contract.preflightWorkspace(profile,workspace),error=>
        /field-option target unavailable/.test(error.message)&&error.code!=='PROGRAM_INVALID');
    } finally {field.getValue=getValue;block.getField=getField;}
  } finally {workspace.dispose();}
}
const a1 = pages[0];
const workspace = new Blockly.Workspace();
try {
  const takeoff = workspace.newBlock('webeeblocks_v2_takeoff');
  const move = workspace.newBlock('webeeblocks_v2_move');
  const land = workspace.newBlock('webeeblocks_v2_land');
  for (const [action, socket, value] of [[takeoff, 'HEIGHT', .9], [move, 'DISTANCE', .2]]) {
    const number = workspace.newBlock('math_number');
    number.setFieldValue(String(value), 'NUM');
    action.getInput(socket).connection.connect(number.outputConnection);
  }
  move.setFieldValue('back', 'DIRECTION');
  takeoff.nextConnection.connect(move.previousConnection);
  move.nextConnection.connect(land.previousConnection);
  const beforeSave = Compiler.compileWorkspace(workspace);
  const text = Projects.encodeProject(a1.profile, workspace, a1.options);
  assert.deepEqual(Projects.validateProjectText(text, page('1').profile, a1.options).ast, beforeSave);
  assert.throws(() => Projects.validateProjectText(text, a8.profile, a8.options), /activity id must resolve exactly once/);
  assert.throws(() => Projects.validateProjectText(text, pages[1].profile, {
    ...a1.options, activitiesDocument: {version: 1, activities: [a1.profile, pages[1].profile]}
  }), /incompatible with the current Webots world/);
} finally {
  workspace.dispose();
}
assert.deepEqual(pages[6].profile.parameterBounds.controls_whileUntil.MAX_ITERATIONS,
  {min: 1, max: 100, step: 1});
assert.deepEqual(page().profile, a8.profile, 'generating lessons altered the A8 contract');
const Interpreter = require(dir + 'interpreter');
const Outcome = require(dir + 'runtime_outcome');
function numeric(workspace, value) {
  const block = workspace.newBlock('math_number');
  block.setFieldValue(String(value), 'NUM');
  return block;
}
async function provePupilVocabulary() {
  // A4: a real pupil-built sensor MINUS safety margin is a valid movement
  // expression. The exact .wbb survives a new window and the AST interpreter
  // executes the computed displacement, not a hard-coded distance.
  const a4 = pages[3];
  const w = new Blockly.Workspace();
  try {
    const takeoff = w.newBlock('webeeblocks_v2_takeoff');
    const forward = w.newBlock('webeeblocks_v2_move');
    const left = w.newBlock('webeeblocks_v2_move');
    const land = w.newBlock('webeeblocks_v2_land');
    const minus = w.newBlock('math_arithmetic');
    const sensed = w.newBlock('webeeblocks_v2_range');
    minus.setFieldValue('MINUS', 'OP');
    sensed.setFieldValue('front', 'DIRECTION');
    minus.getInput('A').connection.connect(sensed.outputConnection);
    minus.getInput('B').connection.connect(numeric(w, 0.70).outputConnection);
    takeoff.getInput('HEIGHT').connection.connect(numeric(w, 0.50).outputConnection);
    forward.getInput('DISTANCE').connection.connect(minus.outputConnection);
    left.setFieldValue('left', 'DIRECTION');
    left.getInput('DISTANCE').connection.connect(numeric(w, 0.50).outputConnection);
    takeoff.nextConnection.connect(forward.previousConnection);
    forward.nextConnection.connect(left.previousConnection);
    left.nextConnection.connect(land.previousConnection);
    Contract.preflightWorkspace(a4.profile, w);
    const ast = Compiler.compileWorkspace(w);
    Contract.preflightAst(a4.profile, ast);
    assert.equal(ast.program[1].distance_m.kind, 'arithmetic');
    assert.equal(ast.program[1].distance_m.op, 'MINUS');
    const saved = Projects.encodeProject(a4.profile, w, a4.options);
    assert.deepEqual(Projects.validateProjectText(saved, a4.profile, a4.options).ast, ast);
    const old = new Blockly.Workspace();
    try {
      Blockly.serialization.workspaces.load(Blockly.serialization.workspaces.save(w), old);
      assert.deepEqual(Compiler.compileWorkspace(old), ast);
    } finally {
      old.dispose();
    }
    assert.throws(() => Contract.preflightWorkspace(pages[2].profile, w), /block forbidden by profile/);
    const effects = [];
    const backend = {
      async takeoff(height) { effects.push(['takeoff', height]); },
      async readRange(direction) { assert.equal(direction, 'front'); return 1.0; },
      async move(direction, distance) { effects.push([direction, distance]); },
      async land() { effects.push(['land']); }
    };
    await Interpreter.run(ast, backend, {maxSteps: 500});
    assert.deepEqual(effects.map(effect => effect[0]), ['takeoff', 'forward', 'left', 'land']);
    assert.equal(effects[0][1], 0.5);
    assert(Math.abs(effects[1][1] - 0.3) < 1e-9, 'sensor-minus-margin distance must remain precise');
    assert.equal(effects[2][1], 0.5);
  } finally {
    w.dispose();
  }

  // A5: the conditional structure and comparison both compile and pass the
  // current profile; the A4 profile refuses them without relaxing its oracle.
  const a5 = pages[4];
  const conditional = new Blockly.Workspace();
  try {
    const decision = conditional.newBlock('controls_if');
    decision.loadExtraState({elseIfCount: 1, hasElse: true});
    for (let i = 0; i <= 1; i++) {
      const compare = conditional.newBlock('logic_compare');
      compare.setFieldValue(i ? 'GTE' : 'LT', 'OP');
      compare.getInput('A').connection.connect(numeric(conditional, i).outputConnection);
      compare.getInput('B').connection.connect(numeric(conditional, 1).outputConnection);
      decision.getInput('IF' + i).connection.connect(compare.outputConnection);
    }
    assert(Contract.preflightWorkspace(a5.profile, conditional));
    assert.equal(Compiler.compileStatement(decision).else[0].kind, 'if');
    assert.throws(() => Contract.preflightWorkspace(a4.profile, conditional), /block forbidden by profile/);
  } finally {
    conditional.dispose();
  }

  // A7: OR is not merely a visible field; it feeds a bounded UNTIL loop and
  // produces executable AST without forcing a particular pupil syntax.
  const a7 = pages[6];
  const w7 = new Blockly.Workspace();
  try {
    const takeoff = w7.newBlock('webeeblocks_v2_takeoff');
    const bounded = w7.newBlock('controls_whileUntil');
    const logic = w7.newBlock('logic_operation');
    const land = w7.newBlock('webeeblocks_v2_land');
    takeoff.getInput('HEIGHT').connection.connect(numeric(w7, 0.5).outputConnection);
    bounded.setFieldValue('UNTIL', 'MODE');
    bounded.setFieldValue('2', 'MAX_ITERATIONS');
    logic.setFieldValue('OR', 'OP');
    for (const input of ['A', 'B']) {
      const compare = w7.newBlock('logic_compare');
      compare.setFieldValue(input === 'A' ? 'LT' : 'GT', 'OP');
      compare.getInput('A').connection.connect(numeric(w7, input === 'A' ? 1 : 0).outputConnection);
      compare.getInput('B').connection.connect(numeric(w7, input === 'A' ? 2 : 3).outputConnection);
      logic.getInput(input).connection.connect(compare.outputConnection);
    }
    bounded.getInput('BOOL').connection.connect(logic.outputConnection);
    takeoff.nextConnection.connect(bounded.previousConnection);
    bounded.nextConnection.connect(land.previousConnection);
    Contract.preflightWorkspace(a7.profile, w7);
    const ast = Compiler.compileWorkspace(w7);
    Contract.preflightAst(a7.profile, ast);
    assert.equal(ast.program[1].mode, 'UNTIL');
    assert.equal(ast.program[1].condition.op, 'OR');
    const file = Projects.encodeProject(a7.profile, w7, a7.options);
    assert.deepEqual(Projects.validateProjectText(file, a7.profile, a7.options).ast, ast);
    const effects = [];
    await Interpreter.run(ast, {
      capabilities: {conditionalLoops: true},
      async takeoff() { effects.push('takeoff'); },
      async land() { effects.push('land'); }
    }, {maxSteps: 500});
    assert.deepEqual(effects, ['takeoff', 'land']);
  } finally {
    w7.dispose();
  }

  // Exhausting the same physical safety limit must not masquerade as a
  // retryable preflight error or lose its intelligible pupil diagnosis.
  const infinite = {
    version: 1, semantics: 'webeeblocks-ast-v1',
    program: [
      {kind: 'takeoff', height_m: 0.5},
      {kind: 'while', mode: 'WHILE', max_iterations: 2,
        condition: {kind: 'compare', op: 'LT',
          left: {kind: 'number', value: 1}, right: {kind: 'number', value: 2}},
        body: [{kind: 'move', direction: 'forward', distance_m: 0.1}]},
      {kind: 'land'}
    ]
  };
  let loopError;
  const trace = [];
  try {
    await Interpreter.run(infinite, {
      capabilities: {conditionalLoops: true},
      async takeoff() { trace.push('takeoff'); },
      async move() { trace.push('move'); },
      async land() { trace.push('land'); }
    }, {maxSteps: 500});
  } catch (error) {
    loopError = error;
  }
  assert(loopError, 'loop iteration limit must interrupt execution');
  assert.equal(loopError.code, 'LOOP_ITERATION_LIMIT');
  assert.match(loopError.studentDetail, /2 itérations/);
  assert(!Outcome.isRetryable(loopError), 'an interrupted flight must require reset');
  const classified = Outcome.classify(loopError);
  assert.equal(classified.state, 'ARRÊTÉ');
  assert.match(classified.detail, /Réinitialisez/);
  assert.deepEqual(trace, ['takeoff', 'move', 'move']);
  assert.deepEqual(page().profile, a8.profile, 'A8 changed after teaching-profile tests');
}
async function provePortableGrandPrixCatalog() {
  const all = [...pages, a8];
  for (const target of all) {
    assert.equal(target.options.activitiesDocument.activities.length, 1);
    assert.equal(target.options.portableActivitiesDocument.activities.length, 8);
    for (const source of all) {
      const workspace = new Blockly.Workspace();
      let switches = 0, preparations = 0;
      try {
        const sourceText = Projects.createStarterText(source.profile.id);
        const manager = Projects.createManager({...target.options, workspace,
          getProfile: () => target.profile,
          setProfile() { switches++; },
          async prepareProfile() { preparations++; },
          transport: {async open() { return {name: 'portable.wbb', text: sourceText}; }}
        });
        const opened = await manager.openIntoCurrentActivity();
        assert.equal(opened.sourceActivity, source.profile.id);
        assert.equal(opened.activity, target.profile.id);
        assert.equal(switches, 0);
        assert.equal(preparations, 0);
        if (source !== target)
          assert.throws(() => Projects.validateProjectText(sourceText, target.profile, target.options),
            /activity id must resolve exactly once/);
      } finally { workspace.dispose(); }
    }
  }
}
// Non-empty, valid source programs exercise progressively unlocked blocks.
// The 0.25 m/s SPEED is deliberately not representable on the generic 0.1 grid.
function portableProgram(source, level) {
  const w = new Blockly.Workspace();
  try {
    const takeoff = w.newBlock('webeeblocks_v2_takeoff');
    const speed = w.newBlock('webeeblocks_v2_speed');
    const move = w.newBlock('webeeblocks_v2_move');
    const land = w.newBlock('webeeblocks_v2_land');
    takeoff.getInput('HEIGHT').connection.connect(numeric(w, .5).outputConnection);
    move.getInput('DISTANCE').connection.connect(numeric(w, .2).outputConnection);
    move.setFieldValue(level >= 4 ? 'left' : 'back', 'DIRECTION');
    const nodes = [takeoff, speed];
    if (level >= 2) {
      const rise = w.newBlock('webeeblocks_v2_vertical');
      rise.setFieldValue('up', 'DIRECTION');
      rise.getInput('DISTANCE').connection.connect(numeric(w, .1).outputConnection);
      nodes.push(rise);
    }
    if (level >= 3) {
      const repeat = w.newBlock('controls_repeat_ext');
      repeat.getInput('TIMES').connection.connect(numeric(w, 2).outputConnection);
      repeat.getInput('DO').connection.connect(move.previousConnection);
      nodes.push(repeat);
    } else nodes.push(move);
    if (level >= 5) {
      const compare = (elapsed = false) => {
        const c = w.newBlock('logic_compare');
        c.setFieldValue('LT', 'OP');
        c.getInput('A').connection.connect((elapsed ?
          w.newBlock('webeeblocks_v2_elapsed') : numeric(w, 1)).outputConnection);
        c.getInput('B').connection.connect(numeric(w, 2).outputConnection);
        return c;
      };
      let condition = compare(level === 8);
      if (level >= 6) {
        const logic = w.newBlock('logic_operation');
        logic.setFieldValue(level >= 7 ? 'OR' : 'AND', 'OP');
        logic.getInput('A').connection.connect(condition.outputConnection);
        logic.getInput('B').connection.connect(compare().outputConnection);
        condition = logic;
      }
      const decision = w.newBlock(level >= 7 ? 'controls_whileUntil' : 'controls_if');
      if (level >= 7) {
        decision.setFieldValue('UNTIL', 'MODE');
        decision.setFieldValue('2', 'MAX_ITERATIONS');
      }
      decision.getInput(level >= 7 ? 'BOOL' : 'IF0').connection.connect(condition.outputConnection);
      nodes.push(decision);
    }
    nodes.push(land);
    for (let i = 0; i < nodes.length - 1; i++)
      nodes[i].nextConnection.connect(nodes[i + 1].previousConnection);
    Contract.applyFieldBounds(source.profile, w);
    speed.setFieldValue('0.25', 'SPEED');
    assert.equal(Number(speed.getFieldValue('SPEED')), .25);
    const ast = Compiler.compileWorkspace(w);
    Contract.preflightAst(source.profile, ast);
    return {text: Projects.encodeProject(source.profile, w, source.options), ast,
      count: w.getAllBlocks(false).length};
  } finally { w.dispose(); }
}

async function provePortableNonemptyMatrix() {
  const all = [...pages, a8];
  const programs = all.map((entry, i) => portableProgram(entry, i + 1));
  for (const [ti, target] of all.entries()) for (const [si, source] of all.entries()) {
    const w = new Blockly.Workspace();
    const witness = programs[si];
    let bytes = witness.text, writes = 0, preparations = 0, switches = 0, effects = 0;
    const handle = {};
    const manager = Projects.createManager({...target.options, workspace: w,
      getProfile: () => target.profile,
      setProfile() { switches++; },
      async prepareProfile() { preparations++; },
      transport: {
        async open() { return {handle, name: 'portable.wbb', text: bytes}; },
        async save(h, name, text) {
          assert.equal(h, handle);
          assert.equal(name, 'portable.wbb');
          bytes = text; writes++;
          return {handle, name};
        }
      }
    });
    try {
      const opened = await manager.openIntoCurrentActivity();
      assert.equal(opened.sourceActivity, source.profile.id);
      assert.equal(opened.activity, target.profile.id);
      assert.equal(writes, 0);
      assert.deepEqual(Compiler.compileWorkspace(w), witness.ast);
      assert.equal(w.getAllBlocks(false).length, witness.count);
      assert.equal(Number(w.getBlocksByType('webeeblocks_v2_speed', false)[0].getFieldValue('SPEED')), .25);
      // The progressive feature unique to a higher source is not executable
      // in the lower target. A8's elapsed block is unavailable in A1–A7.
      if (si > ti) {
        await assert.rejects(Contract.execute(target.profile, w, Compiler,
          {async run() { effects++; }},
          {capabilities: {simulationScenes: true}, async prepareActivity() { preparations++; }}, {}),
          /forbidden by profile|unavailable in profile/);
        assert.equal(effects, 0);
      } else {
        Contract.preflightWorkspace(target.profile, w);
        Contract.preflightAst(target.profile, Compiler.compileWorkspace(w));
      }
      await manager.save();
      assert.equal(Projects.parseProject(bytes).activity.id,
        si > ti ? source.profile.id : target.profile.id);
      const saved = bytes;
      await manager.openIntoCurrentActivity();
      assert.deepEqual(Compiler.compileWorkspace(w), witness.ast);
      assert.equal(w.getAllBlocks(false).length, witness.count);
      await manager.save();
      assert.equal(bytes, saved, 'same-file Save/Open changed the program');
      assert.equal(writes, 2);
      assert.equal(preparations, 0);
      assert.equal(switches, 0);
    } finally { w.dispose(); }
  }
  // Reject a non-grid speed rather than silently round it to a new program.
  const malformed = JSON.parse(programs[0].text);
  function corrupt(node) {
    if (!node || typeof node !== 'object') return;
    if (node.type === 'webeeblocks_v2_speed') node.fields.SPEED = .26;
    Object.values(node).forEach(corrupt);
  }
  corrupt(malformed.workspace);
  assert.throws(() => Projects.validateProjectText(JSON.stringify(malformed),
    a1.profile, a1.options, true), /serialized speed outside profile bounds or step/);

  // FieldNumber normally clamps 999 degrees to 179 before the AST exists.
  // Reject the original malformed file without replacing the current target.
  const live = new Blockly.Workspace(), previousHandle = {}, rejectedHandle = {};
  let bytes = programs[0].text, handle = previousHandle, name = 'valid.wbb';
  let writes = 0, releases = [], nativeEffects = 0;
  const manager = Projects.createManager({...a1.options, workspace: live,
    getProfile: () => a1.profile,
    setProfile() { nativeEffects++; },
    async prepareProfile() { nativeEffects++; },
    transport: {
      async open() { return {handle, name, text: bytes}; },
      async release(h) { releases.push(h); },
      async save(h, n, text) {
        assert.equal(h, previousHandle);
        assert.equal(n, 'valid.wbb');
        assert.equal(text, programs[0].text);
        writes++;
        return {handle: h, name: n};
      }
    }});
  try {
    await manager.openIntoCurrentActivity();
    const before = JSON.stringify(Blockly.serialization.workspaces.save(live));
    handle = rejectedHandle; name = 'malformed.wbb';
    for (const angle of [999, 90.5, '90', 0]) {
      const invalid = JSON.parse(programs[0].text);
      const start = invalid.workspace.blocks.blocks[0];
      start.next = {block: {type: 'webeeblocks_v2_turn', id: 'invalid-turn',
        fields: {ANGLE: angle}, next: start.next}};
      bytes = JSON.stringify(invalid);
      await assert.rejects(manager.openIntoCurrentActivity(), /serialized numeric field/);
      assert.equal(JSON.stringify(Blockly.serialization.workspaces.save(live)), before);
      assert.deepEqual(Compiler.compileWorkspace(live), programs[0].ast);
      assert.equal(manager.currentName(), 'valid.wbb');
      assert.equal(nativeEffects, 0);
      assert.equal(writes, 0);
    }
    // The turn direction is not a profile-specific option restriction.
    // Blockly may normalize an invalid option to its default (left).
    for (const direction of ['bogus', 17, null]) {
      const invalid = JSON.parse(programs[0].text);
      const start = invalid.workspace.blocks.blocks[0];
      start.next = {block: {type: 'webeeblocks_v2_turn', id: 'invalid-turn-direction',
        fields: {ANGLE: 90, DIRECTION: direction}, next: start.next}};
      bytes = JSON.stringify(invalid);
      await assert.rejects(manager.openIntoCurrentActivity(), /serialized dropdown field/);
      assert.equal(JSON.stringify(Blockly.serialization.workspaces.save(live)), before);
      assert.deepEqual(Compiler.compileWorkspace(live), programs[0].ast);
      assert.equal(manager.currentName(), 'valid.wbb');
      assert.equal(nativeEffects, 0);
      assert.equal(writes, 0);
    }
    assert.deepEqual(releases, Array(7).fill(rejectedHandle));
    await manager.save();
    assert.equal(writes, 1);
  } finally { live.dispose(); }
}


async function proveBilateralConjunction() {
  // Host-only semantic discrimination on the actual A6 classroom profile.
  // Asymmetric inputs distinguish either omitted operand from conjunction;
  // reversing evaluation order also checks demand-driven short-circuit.
  // These are NOT claims about additional physical course configurations.
  const {profile} = pages[5];
  const cmp = direction => ({kind:'compare',op:'LT',
    left:{kind:'range',direction,unit:'m'},right:{kind:'number',value:.45}});
  for (const order of [['left','right'],['right','left']]) {
    const ast = {version:1,semantics:'webeeblocks-ast-v1',program:[
      {kind:'takeoff',height_m:.8},
      {kind:'if',condition:{kind:'logic',op:'AND',left:cmp(order[0]),right:cmp(order[1])},
        then:[{kind:'move',direction:'forward',distance_m:.3}]},
      {kind:'land'}
    ]};
    const facts = Contract.preflightAst(profile,ast);
    for (const left of [.2,.8]) for (const right of [.2,.8]) {
      const samples={left,right}, trace=[];
      const backend={capabilities:{actions:['takeoff','move','land'],
        rangeDirections:['left','right'],moveDirections:['forward'],verticalDirections:[]},
        async takeoff(h){trace.push(['takeoff',h]);},
        async readRange(d){assert(Object.hasOwn(samples,d));trace.push(['range',d]);return samples[d];},
        async move(d,x){trace.push(['move',d,x]);},
        async land(){trace.push(['land']);}};
      Contract.preflightBackend(profile,facts,backend);
      await Interpreter.run(ast,backend,{motionBounds:profile.runtime.astBounds});
      const expected=[['takeoff',.8],['range',order[0]]];
      if(samples[order[0]]<.45)expected.push(['range',order[1]]);
      if(left<.45&&right<.45)expected.push(['move','forward',.3]);
      expected.push(['land']);
      assert.deepEqual(trace,expected,JSON.stringify({order,left,right}));
    }
  }
}

// Execute the real browser UI and Runtime backend against the real A1 document
// contract and Blockly manager. Only the DOM, picker and transport endpoint are
// fixtures. No Webots effect is authorized by the test.
async function proveDocumentSessionSeparation() {
  const mainSource = fs.readFileSync('plugins/robot_windows/blockly_v2/main.js', 'utf8');
  const uiSource = fs.readFileSync('plugins/robot_windows/blockly_v2/project_ui.js', 'utf8');
  const backendSource = fs.readFileSync('plugins/robot_windows/blockly/webeeblocks/wwi_backend.js', 'utf8');
  // Use the real terminal transport and its codec, not a second model of
  // RobotWindow. Only the WebSocket and module loading seam are doubled.
  const robotSource = fs.readFileSync('plugins/robot_windows/blockly_v2/webots/RobotWindow.js', 'utf8')
    .replace(/^import .*;\n/m, '').replace('export default class RobotWindow', 'class RobotWindow') +
    '\nwindow.TestRobotWindow = RobotWindow;';
  const Outcome = require(dir + 'runtime_outcome');
  const entry = pages[0], witness = portableProgram(entry, 1);
  for (const scenario of ['native-timeout', 'native-healthy', 'broker-timeout']) {
    const native = scenario !== 'broker-timeout', healthy = scenario === 'native-healthy';
    const listeners = {}, elements = {}, events = [], sent = [], timers = [];
    let bytes = witness.text, commits = 0, effects = 0, pickerCalls = 0, clearCalls = 0;
    let releasePicker;
    const delivered = [];
    const live = new Blockly.Workspace();
    const handle = {name:'pupil.wbb',
      async getFile(){return {name:this.name, text:async()=>bytes};},
      async createWritable(){
        let pending;
        return {async write(text){pending=text;},
          async close(){bytes=pending;commits++;},async abort(){}};
      }};
    const element = id => id === 'activityVariant' ? null :
      (elements[id] || (elements[id]={dataset:{},disabled:true,checked:false,
        handlers:{},addEventListener(name,fn){this.handlers[name]=fn;},setAttribute(){}}));
    const context = {
      Blockly, document:{currentScript:null,body:{dataset:{}},getElementById:element},
      WebeeBlocksActivities:{DOCUMENT:entry.options.activitiesDocument,
        PROJECT_DOCUMENT:entry.options.portableActivitiesDocument,
        BLOCK_CATALOG:entry.options.blockCatalog},
      WebeeBlocksActivityProfiles:Profiles,WebeeBlocksSemanticAst:Compiler,
      WebeeBlocksActivityContract:{...Contract,async execute(){effects++;throw Error('unexpected execution');}},
      WebeeBlocksProjectFiles:Projects,WebeeBlocksRuntimeOutcome:Outcome,
      WebeeBlocksInterpreter:Interpreter,
      CustomEvent:function(type,init){this.type=type;this.detail=init&&init.detail;},
      console:{log(){},warn(){},error(){}},Date,
      setTimeout(fn){const timer={fn,active:true};timers.push(timer);return timer;},
      clearTimeout(timer){if(timer)timer.active=false;}
    };
    context.window=context;
    context.location={href:'http://localhost/robot_windows/test/index.html'};
    context.getGETQueryValue=()=> 'robot';
    context.crypto={getRandomValues(bytes){bytes.fill(7);return bytes;}};
    context.WebSocket=class {
      constructor(){this.readyState=0;}
      send(message){assert.equal(this.readyState,1);sent.push(message);}
      open(){this.readyState=1;this.onopen({});}
      close(){this.readyState=3;this.onclose({code:1000});}
      feed(message){this.onmessage({data:'robot:'+JSON.stringify({message,name:'robot'})});}
    };
    context.addEventListener=(name,fn)=>(listeners[name]||(listeners[name]=[])).push(fn);
    context.dispatchEvent=event=>{events.push(event);for(const fn of listeners[event.type]||[])fn(event);};
    // Explicitly deliver the simulated same-frame relay, independently of
    // the native runtime timeout fixtures above.
    let relayReceiver, relayDelivery;
    context.performance = performance;
    context.navigator = {userActivation:{isActive:true}};
    context.crypto.randomUUID = require('node:crypto').randomUUID;
    context.document.visibilityState = 'visible';
    context.document.hasFocus = () => true;
    context.document.addEventListener = () => {};
    context.BroadcastChannel = class {
      constructor(){if(!relayReceiver) relayReceiver=this;}
      postMessage(data){
        const receiver=relayReceiver;
        assert.equal(relayDelivery,undefined);
        relayDelivery=()=>receiver.onmessage({data});
      }
      close(){if(relayReceiver===this) relayReceiver=undefined;}
    };
    const deliverRelay = () => {
      assert.equal(typeof relayDelivery,'function');
      const deliver=relayDelivery;
      relayDelivery=undefined;
      deliver();
    };
    if(native){
      context.showOpenFilePicker=async()=>{pickerCalls++;return await new Promise(resolve=>{releasePicker=()=>resolve([handle]);});};
      context.showSaveFilePicker=async()=>handle; // Save picker returns one handle, unlike Open.
    }
    const flush=async()=>{for(let i=0;i<80;i++)await Promise.resolve();};
    try {
      vm.createContext(context);
      vm.runInContext(backendSource,context);
      vm.runInContext(mainSource,context);
      context.workspace=live;context.runtimeProfile=entry.profile;
      context.runtimeDebug={clearBreakpoints(){clearCalls++;},pruneBreakpoints(){}};
      context.profileFieldOptions=Profiles.createFieldOptionController(
        entry.options.activitiesDocument, entry.options.blockCatalog, Blockly);
      context.profileFieldOptions.setProfile(entry.profile,live);
      // The product registers this exact listener on Blockly's live workspace.
      live.addChangeListener(context.onWorkspaceChange);
      live.addChangeListener(event=>delivered.push(event));
      const awaitDelivery=async predicate=>{
        const until=Date.now()+2000;
        while(!delivered.some(predicate)){
          assert(Date.now()<until,'expected real Blockly workspace event');
          await new Promise(resolve=>setTimeout(resolve,5));
        }
      };
      vm.runInContext(robotSource,context);
      const robot=new context.TestRobotWindow({preserveDocument:true,
        documentSession:context.WebeeBlocksWwiBackend.createDocumentSession()});
      const backend=new context.WebeeBlocksWwiBackend(robot,
        {simulationAdmission:true,simulationStop:true,simulationReset:true,timeoutMs:35000});
      context.robotWindow=robot;context.runtimeBackend=backend;
      robot.receive=context.receiveMessage;
      robot.socket.open();
      const prefix='WEBEEBLOCKS_DOCUMENT_V1 ', runtime='WEBEEBLOCKS_RUNTIME_V2 ';
      const epoch='1'.repeat(32), doc='07'.repeat(32);
      const discovery='robot:robot:'+prefix+'DISCOVER '+doc;
      const claim='robot:robot:'+prefix+'CLAIM '+epoch+' '+doc;
      const envelope=prefix+'DATA '+epoch+' '+doc+' ';
      const stopFrame=new RegExp('^robot:robot:'+envelope+runtime+'REQUEST [1-9][0-9]* STOP$');
      context.setRuntimeStatus('INITIALISATION','Connexion à la simulation');
      const started=backend.waitUntilReady().then(
        ()=>context.setRuntimeStatus('PRÊT','Simulation connectée'),
        error=>context.failRuntimeStartup(error));
      vm.runInContext(uiSource,context);
      context.dispatchEvent({type:'load'});await flush();
      assert.equal(element('projectOpen').disabled,!native,scenario+' document availability before READY');
      assert.equal(element('projectSaveAs').disabled,!native);
      assert.equal(element('submit').disabled,true);
      if(native){
        element('projectOpen').handlers.click();deliverRelay();await flush();
        assert.equal(pickerCalls,1);
        assert.equal(context.runtimeProjectPending,true);
        assert.equal(element('submit').disabled,true);
        await context.runProgram();
        releasePicker();await flush();
        assert.equal(context.runtimeProjectPending,false);
        assert.deepEqual(Compiler.compileWorkspace(live),witness.ast);
        assert.equal(context.runtimeProfile.id,entry.profile.id);
        assert.equal(element('projectSave').disabled,false);
        assert.equal(context.document.body.dataset.runtimeState,'INITIALISATION');
        element('projectSaveAs').handlers.click();deliverRelay();await flush();
        assert.equal(commits,1);
        assert.equal(element('submit').disabled,true);
      }
      if(healthy){
        robot.socket.feed(prefix+'CHALLENGE '+epoch+' '+doc);
        assert.equal(sent.at(-1),claim);
        robot.socket.feed(envelope+runtime+'READY HELLO');
      }else for(const timer of timers)if(timer.active){timer.active=false;timer.fn();}
      await started;await flush();
      if(!native){
        assert.equal(context.document.body.dataset.projectFileMode,'unavailable');
        assert.equal(element('projectOpen').disabled,true);
        assert.match(element('projectFileState').textContent,/connexion à la simulation non établie/);
        assert.equal(context.runtimeBackend,null);
      }else if(healthy){
        assert.equal(context.runtimeBackend,backend);
        assert.equal(element('submit').disabled,false);
        // Execute the real STOP request and lose its native acknowledgement.
        const stopping=context.finishManualStop();
        assert.match(sent.at(-1),stopFrame);
        for(const timer of timers)if(timer.active){timer.active=false;timer.fn();}
        assert.equal(await stopping,false);
        assert.equal(context.runtimeSafetyUnknown,true);
        assert.equal(context.runtimeTerminal,true);
        assert.match(element('runtimeDetail').textContent,/réinitialisation est bloquée/);
        const warning=element('runtimeDetail').textContent;
        const mark=delivered.length;
        const block=live.newBlock('math_number');
        await awaitDelivery(event=>delivered.indexOf(event)>=mark &&
          event.type===Blockly.Events.BLOCK_CREATE && event.blockId===block.id);
        assert.equal(element('runtimeDetail').textContent,warning,
          'ordinary Blockly creation cannot replace the lost STOP warning');
        block.dispose(false);
        await awaitDelivery(event=>event.type===Blockly.Events.BLOCK_DELETE && event.blockId===block.id);
      }else{
        assert.equal(context.runtimeBackend,null);
        assert.equal(context.document.body.dataset.runtimeState,'ERREUR');
        robot.socket.feed(runtime+'READY');
        // Even a directly delivered stale event on the abandoned object
        // cannot restore its authority through document callbacks.
        backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 READY');
      }
      if(native){
        const previousDetail=element('runtimeDetail').textContent;
        element('projectSave').handlers.click();await flush();
        assert.equal(commits,2);
        const beforeOpen=delivered.length;
        element('projectOpen').handlers.click();deliverRelay();await flush();
        releasePicker();await flush();
        await awaitDelivery(event=>delivered.indexOf(event)>=beforeOpen && !event.isUiEvent);
        assert.equal(pickerCalls,2);
        assert.equal(clearCalls,2);
        assert.deepEqual(Compiler.compileWorkspace(live),witness.ast);
        assert.equal(context.document.body.dataset.runtimeState,'ERREUR');
        assert.equal(element('runtimeDetail').textContent,previousDetail);
        assert.equal(element('submit').disabled,true);
        assert.equal(element('resetSimulation').disabled,true);
        await context.runProgram();
        await context.resetSimulation();
        // A portable project from another activity keeps its document cue,
        // exact source program and current scene without replacing native status.
        const foreign = portableProgram(pages[1], 2);
        bytes = foreign.text;
        const beforeForeign = delivered.length;
        element('projectOpen').handlers.click();deliverRelay();await flush();
        releasePicker();await flush();
        await awaitDelivery(event=>delivered.indexOf(event)>=beforeForeign && !event.isUiEvent);
        assert.equal(pickerCalls,3);
        assert.equal(clearCalls,3);
        assert.match(element('projectFileState').textContent,/^Autre activité : vérifiez les blocs avant le vol/);
        assert.deepEqual(Compiler.compileWorkspace(live),foreign.ast);
        assert.equal(context.runtimeProfile.id,entry.profile.id);
        assert.throws(()=>Contract.preflightWorkspace(entry.profile,live),/forbidden by profile|unavailable in profile/);
        assert.equal(element('runtimeDetail').textContent,previousDetail);
        assert.equal(context.document.body.dataset.runtimeState,'ERREUR');
        assert.equal(element('submit').disabled,true);
        assert.equal(element('resetSimulation').disabled,true);
        // Exercise the real template transaction and its workspace events.
        const beforeTemplate=delivered.length;
        await context.WebeeBlocksProjectManager.openTemplateText(
          entry.profile.id+'.wbb',Projects.createStarterText(entry.profile.id));
        await awaitDelivery(event=>delivered.indexOf(event)>=beforeTemplate && !event.isUiEvent);
        assert.equal(live.getAllBlocks(false).length,0);
        assert.equal(context.runtimeProfile.id,entry.profile.id);
        assert.equal(element('runtimeDetail').textContent,previousDetail);
        assert.equal(context.document.body.dataset.runtimeState,'ERREUR');
        assert.equal(element('submit').disabled,true);
        assert.equal(element('resetSimulation').disabled,true);
      }
      assert.equal(effects,0);
      assert.deepEqual(sent.slice(0,2),['robot:robot:init robot window',discovery]);
      assert.equal(sent.length,healthy?4:2);
      if(healthy){
        assert.equal(sent[2],claim);
        assert.match(sent[3],stopFrame);
      }else{
        assert.equal(robot.transportClosed,true);
        assert.equal(robot.transportFailureCode,'STARTUP_FAILED');
        assert.equal(robot.socket.readyState,3);
        assert.equal(backend.ready,false);
        assert.equal(backend.readyWaiters.length,0);
        const beforeLate=sent.length;
        robot.socket.feed(prefix+'CHALLENGE '+epoch+' '+doc);
        robot.socket.feed(envelope+runtime+'READY HELLO');
        backend.handleMessage(runtime+'READY');
        assert.equal(sent.length,beforeLate);
        assert.equal(backend.ready,false);
        assert.equal(context.runtimeBackend,null);
      }
      assert.equal(timers.filter(timer=>timer.active).length,0);
    } finally {live.dispose();}
  }
  console.log('PASS modern Grand Prix document/native session separation: before READY, timeout, late READY, same target and unknown STOP; broker still fail-closed');
}

async function proveClassroomDocumentTransition() {
  const entry = pages[1], next = pages[2];
  const live = new Blockly.Workspace();
  const originalActivities=entry.options.activitiesDocument.activities;
  let active = entry.profile, consent = false, effects = 0, writes = 0, confirmations = 0;
  const program = portableProgram(entry, 2);
  const target = {};
  const browser = {nativeFileSystemAccess:true, async open() {
    return {name:'work.wbb', handle:target, text:program.text};
  }, async save(handle,name,text) {
    assert.equal(handle,target); assert.equal(name,'work.wbb');
    assert.equal(Projects.parseProject(text).activity.id,entry.profile.id);
    writes++;return {handle,name};
  }};
  const broker = {nativeFileSystemAccess:true};
  const manager = Projects.createManager({...entry.options, workspace:live,
    getProfile:()=>active, setProfile:p=>{active=p;}, preserveDocumentProfile:true, confirmDiscard:()=>{confirmations++;return consent;},
    transport:browser});
  try {
    await manager.openIntoCurrentActivity();
    const original=manager.encodeCurrent();
    const clean=manager.sessionDraft().clean;
    const before=JSON.stringify(Blockly.serialization.workspaces.save(live));
    const same=await manager.changeClassroomActivity(next.profile,async()=>browser);
    assert.equal(same.retainedTarget,true);
    assert.equal(active.id,next.profile.id);
    assert.equal(manager.encodeCurrent(),original,'compatible choice must not retag the file');
    assert.equal(manager.sessionDraft().clean,clean,'choice must not change cleanliness baseline');
    assert.equal(JSON.stringify(Blockly.serialization.workspaces.save(live)),before);
    await manager.save();
    assert.equal(writes,1);
    // Return to the original profile and edit an unsaved value.
    await manager.changeClassroomActivity(entry.profile,async()=>browser);

    const block=live.getAllBlocks(false).find(b=>b.type==='webeeblocks_v2_takeoff').getInputTargetBlock('HEIGHT');
    block.setFieldValue(.6,'NUM');
    const changed=manager.encodeCurrent();
    assert.notEqual(changed,original);
    const draft=JSON.parse(JSON.stringify(manager.sessionDraft()));
    const recoveredWorkspace=new Blockly.Workspace();let recoveredProfile=entry.profile;
    try {
      const restored=Projects.createManager({...entry.options,workspace:recoveredWorkspace,
        getProfile:()=>recoveredProfile,setProfile:p=>{recoveredProfile=p;},preserveDocumentProfile:true,confirmDiscard:()=>false,transport:browser});
      restored.restoreSessionDraft(draft,entry.profile,false);
      assert.equal(restored.encodeCurrent(),changed);
      assert.equal(restored.currentName(),'work.wbb');
      assert.equal(restored.hasCurrentTarget(),false,'browser handle not falsely restored');
      await assert.rejects(restored.openTemplateText(entry.profile.id+'.wbb',Projects.createStarterText(entry.profile.id)),/cancelled/);
      const epoch='1'.repeat(32), otherEpoch='2'.repeat(32);
      const wwi={...draft,reference:'native-reference',brokerEpoch:epoch};
      restored.restoreSessionDraft(wwi,entry.profile,true);
      assert.equal(restored.hasCurrentTarget(),false,'browser transport never inherits native target');
      const native=Projects.createManager({...entry.options,workspace:recoveredWorkspace,
        getProfile:()=>recoveredProfile,setProfile:p=>{recoveredProfile=p;},preserveDocumentProfile:true,confirmDiscard:()=>false,
        transport:{nativeFileSystemAccess:true,brokerEpoch:epoch}});
      native.restoreSessionDraft(wwi,entry.profile,false);
      assert.equal(native.hasCurrentTarget(),false,'unconfirmed broker never inherits target');
      native.restoreSessionDraft({...wwi,brokerEpoch:otherEpoch},entry.profile,true);
      assert.equal(native.hasCurrentTarget(),false,'different native incarnation never inherits target');
      native.restoreSessionDraft(wwi,entry.profile,true);
      assert.equal(native.hasCurrentTarget(),true,'confirmed retained native broker can keep reference');
      assert.equal(native.sessionDraft().brokerEpoch,epoch);
      await native.changeClassroomActivity(entry.profile,async()=>{
        assert.equal(native.sessionDraft().brokerEpoch,epoch,'pending admission cannot relabel target');
        return {nativeFileSystemAccess:true,brokerEpoch:otherEpoch};
      });
      assert.equal(native.sessionDraft().reference,null,'retired broker reference is not inherited');
      assert.equal(native.sessionDraft().brokerEpoch,null);
    } finally {recoveredWorkspace.dispose();}

    const confirmationCount=confirmations, originalState=JSON.stringify(Blockly.serialization.workspaces.save(live));
    await assert.rejects(manager.changeClassroomActivity(next.profile,async()=>{
      effects++;throw new Error('native unavailable');
    }),/native unavailable/);
    assert.equal(active,entry.profile);
    assert.equal(manager.encodeCurrent(),changed);
    assert.equal(manager.currentName(),'work.wbb');
    assert.equal(manager.hasCurrentTarget(),true);
    assert.equal(effects,1);
    const incompatible=pages[0];
    const moved=await manager.changeClassroomActivity(incompatible.profile,async()=>browser);
    assert.equal(moved.retainedTarget,true);
    assert.equal(active.id,incompatible.profile.id);
    assert.throws(()=>Contract.preflightWorkspace(active,live),/forbidden by profile|unavailable in profile/);
    assert.equal(manager.encodeCurrent(),changed,'foreign activity must not convert program');
    assert.equal(JSON.stringify(Blockly.serialization.workspaces.save(live)),originalState);
    const crossDraft=JSON.parse(JSON.stringify(manager.sessionDraft()));
    const crossWorkspace=new Blockly.Workspace();
    try {
      const restored=Projects.createManager({...entry.options,workspace:crossWorkspace,
        getProfile:()=>active,setProfile:p=>{active=p;},preserveDocumentProfile:true,
        confirmDiscard:()=>false,transport:browser});
      restored.restoreSessionDraft(crossDraft,incompatible.profile,false);
      assert.equal(restored.encodeCurrent(),changed);
      assert.equal(restored.currentName(),'work.wbb');
      assert.equal(restored.sessionDraft().clean,clean);
      assert.throws(()=>Contract.preflightWorkspace(incompatible.profile,crossWorkspace),/forbidden by profile|unavailable in profile/);
    } finally {crossWorkspace.dispose();}
    const fresh=await manager.changeClassroomActivity(next.profile,async()=>broker);
    assert.equal(fresh.retainedTarget,false);
    assert.equal(manager.currentName(),'work.wbb');
    assert.equal(manager.encodeCurrent(),changed);
    assert.equal(confirmations,confirmationCount,'context changes must not ask for document discard');
    assert.equal(writes,1,'context changes must not write a project');
    // Replacement consent remains enforced by explicit Nouveau.
    entry.options.activitiesDocument.activities=[next.profile];
    await assert.rejects(manager.openTemplateText(next.profile.id+'.wbb',Projects.createStarterText(next.profile.id)),/cancelled/);
    assert.equal(manager.encodeCurrent(),changed);
    consent=true;
    await manager.openTemplateText(next.profile.id+'.wbb',Projects.createStarterText(next.profile.id));
    assert.equal(active.id,next.profile.id);
    assert.equal(live.getAllBlocks(false).length,0);
    assert.equal(manager.currentName(),null);
  } finally {live.dispose();entry.options.activitiesDocument.activities=originalActivities;}
  console.log('PASS classroom context continuity: clean and dirty bytes, explicit new, incompatible preflight, cross-context recovery, no implicit Save and fresh broker');
}

// An unresolved Promise alone does not keep Node alive. Require suite completion.
process.exitCode = 1;
require('./test_grand_prix_classroom_context')().then(proveClassroomDocumentTransition).then(proveDocumentSessionSeparation).then(provePortableGrandPrixCatalog).then(provePortableNonemptyMatrix).then(provePupilVocabulary).then(proveBilateralConjunction).then(() => {
  console.log('PASS seven Grand Prix vocabulary profiles, A4 sensor arithmetic, A5 conditionals, A7 OR/UNTIL, loop safety diagnostic and A8 unchanged');
  process.exitCode = 0;
}).catch(error => { console.error(error); process.exitCode = 1; });
