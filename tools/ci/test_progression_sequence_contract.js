'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '../..');
const Blockly = require(path.join(ROOT, 'plugins/robot_windows/blockly_v2/node_modules/blockly'));
const Activities = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activities.js'));
const Profiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_profiles.js'));
const SemanticAst = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/semantic_ast.js'));
const ActivityContract = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_contract.js'));
const ProjectFiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/project_files.js'));
const Interpreter = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/interpreter.js'));

// Native scene identity belongs to each profile; no ID-based fallback is safe.
assert.strictEqual(Activities.DOCUMENT.activities.length, 15, 'retain all historical profiles while adding native A6');
const nativeA6Profiles = Activities.DOCUMENT.activities.filter(p => p.id === 'grand-prix-a6-native-experimental-v1');
assert.strictEqual(nativeA6Profiles.length, 1, 'one and only one native A6 profile is present');
assert.strictEqual(nativeA6Profiles[0].starterVisible, false,
  'A6 native witness must remain hidden until independent and teacher acceptance');
for (const activity of Activities.DOCUMENT.activities) {
  const expected = activity.id === 'progression-sequence-v1' ? 'sequence-v1' :
    activity.id === 'progression-altitude-v1' ? 'altitude-v1' :
    activity.id === 'progression-orientation-3d-v1' ? 'orientation-v1' :
    activity.id === 'progression-decision-h-v1' ? 'decision-h-a-v1' :
    activity.id === 'progression-mini-grand-prix-v1' ? 'mini-grand-prix-l-v1' :
    activity.id === 'grand-prix-a6-native-experimental-v1' ? undefined : 'legacy-v1';
  const resolved = Profiles.resolveById(Activities.DOCUMENT, activity.id, Activities.BLOCK_CATALOG);
  assert.strictEqual(activity.runtime.scene, expected, 'wrong native scene for ' + activity.id);
  assert.strictEqual(resolved.runtime.scene, expected, 'resolved profile lost scene for ' + activity.id);
  // Dedicated-world profiles may omit this field. The WWI scene backend
  // independently refuses absence before any native import (project tests).
  const dedicated = JSON.parse(JSON.stringify(activity));
  delete dedicated.runtime.scene;
  assert.strictEqual(Profiles.validateProfile(dedicated, Activities.BLOCK_CATALOG), true);
  for (const invalid of [null, '', '../secret', 'unknown-v2']) {
    const changed = JSON.parse(JSON.stringify(activity));
    changed.runtime.scene = invalid;
    assert.throws(() => Profiles.validateProfile(changed, Activities.BLOCK_CATALOG),
      /runtime.scene must be sequence-v1, legacy-v1, altitude-v1, orientation-v1, decision-h-a-v1, decision-h-b-v1, mini-grand-prix-l-v1 or mini-grand-prix-r-v1/, 'ambiguous scene accepted for ' + activity.id);
  }
}

// Exactly one independently attested native school profile selects altitude.
const pAlt = Profiles.resolveById(Activities.DOCUMENT, 'progression-altitude-v1', Activities.BLOCK_CATALOG);
assert.deepStrictEqual(Activities.DOCUMENT.activities.filter(p => p.runtime.scene === 'altitude-v1').map(p => p.id),[pAlt.id]);
assert.strictEqual(pAlt.starterVisible, undefined);
assert.strictEqual(Profiles.validateProfile(pAlt, Activities.BLOCK_CATALOG),true);
// The A2 pupil brief invites observing two conflicting heights, not an
// ordered block solution, a numeric flight recipe, or a speed objective.
assert.match(pAlt.brief.mission,/Avant de programmer, compare la hauteur libre sous l’auvent et au-dessus de l’obstacle/);
assert.match(pAlt.brief.mission,/que remarques-tu \?/);
assert.doesNotMatch(pAlt.brief.mission,/monte de|avance de|répète|vitesse|bloc|\b0[.,][0-9]+\s*m\b/i);
assert(pAlt.toolbox.includes('webeeblocks_v2_vertical'),
  'A2 retains the relative vertical tool, unlike the simple A1 mission');

// Native A3 orientation and repeat are now offered as one pupil mission.
const pOrient = Profiles.resolveById(Activities.DOCUMENT, 'progression-orientation-3d-v1', Activities.BLOCK_CATALOG);
const pRepeatLegacy = Profiles.resolveById(Activities.DOCUMENT, 'progression-repeat-v1', Activities.BLOCK_CATALOG);
assert.deepStrictEqual(Activities.DOCUMENT.activities.filter(p => p.runtime.scene === 'orientation-v1').map(p => p.id),[pOrient.id]);
assert.strictEqual(pOrient.starterVisible, undefined);
assert.strictEqual(pRepeatLegacy.starterVisible, false);
assert.strictEqual(pRepeatLegacy.runtime.scene, 'legacy-v1');
assert.strictEqual(pOrient.evaluation.oracle,'progression-orientation-3d-v1');
assert.match(pOrient.brief.mission, /dans l’ordre A, B, C/);
assert.match(pOrient.brief.mission, /dans la zone colorée à sa hauteur/);
assert.match(pOrient.brief.mission, /orienté dans le sens de la flèche/);
// Retain the old profile's pedagogical boundary without its dedicated flight fixture.
assert(pOrient.brief.mission.includes('Avant de programmer, observe les étapes du trajet'));
assert(pOrient.brief.mission.includes('qu’ont-elles en commun ?'));
for (const prescribed of ['REPEAT(', 'répète deux fois', 'tourne à droite puis',
                          'avance de 0,45', 'controls_repeat_ext']) {
  assert(!pOrient.brief.mission.includes(prescribed));
}
assert.deepStrictEqual(pOrient.toolbox,[
  'webeeblocks_v2_takeoff','webeeblocks_v2_speed','webeeblocks_v2_move',
  'webeeblocks_v2_turn','webeeblocks_v2_vertical','controls_repeat_ext',
  'math_number','webeeblocks_v2_land'
]);
assert.deepStrictEqual(pOrient.runtime.allowedStatementKinds,
  ['takeoff','set_speed','move','turn','vertical','repeat','land']);
assert.deepStrictEqual(pOrient.runtime.moveDirections,['forward']);
assert.deepStrictEqual(pOrient.runtime.verticalDirections,['up','down']);
assert.deepStrictEqual(pOrient.runtime.astBounds['turn.angle_deg_abs'],{min:90,max:90});
assert.deepStrictEqual(pOrient.runtime.astBounds['repeat.count'],{min:1,max:3});
assert.strictEqual(Profiles.validateProfile(pOrient,Activities.BLOCK_CATALOG),true);
const noRepeatAst={version:1,semantics:'webeeblocks-ast-v1',program:[
  {kind:'takeoff',height_m:0.63},{kind:'set_speed',speed_m_s:0.10},
  {kind:'move',direction:'forward',distance_m:0.45},
  {kind:'turn',direction:'right',angle_deg:90},
  {kind:'land'}
]};
assert(ActivityContract.preflightAst(pOrient,noRepeatAst),
  'no AST-shape rule may require repeat; only native trajectory decides success');

// A4: one canonical pupil project ID, teacher-selectable native scene outside .wbb.
const pDecision = Profiles.resolveById(Activities.DOCUMENT, 'progression-decision-h-v1', Activities.BLOCK_CATALOG);
const pDecisionOld = Profiles.resolveById(Activities.DOCUMENT, 'progression-simple-decision-v1', Activities.BLOCK_CATALOG);
const oldA4Starter=JSON.parse(fs.readFileSync(path.join(ROOT,'activities/historique/04-simple-decision.wbb'),'utf8'));
assert.deepStrictEqual(oldA4Starter,JSON.parse(ProjectFiles.createStarterText(pDecisionOld.id)),
  'Activity 4 historical starter must remain reopenable, but archived');
assert.strictEqual(pDecision.brief.title, '4 — Observer pour décider');
assert.strictEqual(pDecision.starterVisible, undefined);
assert.strictEqual(pDecisionOld.starterVisible, false);
assert.strictEqual(pDecisionOld.runtime.scene, 'legacy-v1');
assert.strictEqual(pDecision.runtime.scene, 'decision-h-a-v1');
assert.strictEqual(pDecision.evaluation.oracle, 'progression-decision-h-v1');
assert.deepStrictEqual(pDecision.runtime.rangeDirections, ['front']);
assert.deepStrictEqual(pDecision.runtime.allowedStatementKinds,
  ['takeoff','set_speed','move','vertical','turn','repeat','if','land']);
assert.deepStrictEqual(pDecision.runtime.astBounds['takeoff.height_m'], {min:0.5,max:0.5});
assert.deepStrictEqual(pDecision.runtime.astBounds['move.distance_m'], {min:0.1,max:0.8});
assert.deepStrictEqual(pDecision.runtime.astBounds['vertical.distance_m'], {min:0.1,max:0.35});
assert(Profiles.validateProfile(pDecision,Activities.BLOCK_CATALOG));
const pDecisionB=JSON.parse(JSON.stringify(pDecision));
pDecisionB.runtime.scene='decision-h-b-v1';
assert(Profiles.validateProfile(pDecisionB,Activities.BLOCK_CATALOG));
assert.strictEqual(pDecisionB.id,pDecision.id);
assert.deepStrictEqual(pDecisionB.evaluation,pDecision.evaluation);
const decisionWorkspace=new Blockly.Workspace();
const decisionOptions={Blockly,profiles:Profiles,activitiesDocument:Activities.DOCUMENT,
  blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract};
assert.strictEqual(ProjectFiles.encodeProject(pDecision,decisionWorkspace,decisionOptions),
  ProjectFiles.encodeProject(pDecisionB,decisionWorkspace,decisionOptions),
  'the same saved .wbb bytes must work after a teacher A/B scene change');
decisionWorkspace.dispose();
const pupilStarter=JSON.parse(fs.readFileSync(path.join(ROOT,'activities/progression/04-observer-decision.wbb'),'utf8'));
assert.deepStrictEqual(pupilStarter,JSON.parse(ProjectFiles.createStarterText(pDecision.id)),
  'A4 starter must be empty, with no hidden route algorithm');
assert.deepStrictEqual(pupilStarter.workspace.blocks.blocks,[]);
const decisionBlindSyntax={version:1,semantics:'webeeblocks-ast-v1',program:[
  {kind:'takeoff',height_m:0.50},{kind:'move',direction:'forward',distance_m:0.20},{kind:'land'}]};
assert(ActivityContract.preflightAst(pDecision,decisionBlindSyntax),
  'A4 mission may not require the SI/SINON AST shape; native behavior must judge it');
const variantUi=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8');
const variantHtml=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/blockly_v2.html'),'utf8');
assert(variantHtml.includes('id="activityVariant"') && variantHtml.includes('hidden disabled'));
assert(variantUi.includes("operation('variant'") &&
  variantUi.includes('await prepareProfileScene(next)') &&
  variantUi.includes('runtimeProfile = next') &&
  variantUi.includes("runtimeProfile.runtime.scene === 'decision-h-a-v1'") &&
  variantUi.includes("isDecisionPupilProfile(runtimeProfile)"),
  'A4 scene switching must be session-only, guarded, and use native scene ACK');
assert(!variantUi.includes("next.id ="),'switching scene must not mutate .wbb activity ID');


const pMini = Profiles.resolveById(Activities.DOCUMENT, 'progression-mini-grand-prix-v1', Activities.BLOCK_CATALOG);
const oldA7 = Profiles.resolveById(Activities.DOCUMENT, 'progression-memory-v1', Activities.BLOCK_CATALOG);
assert.strictEqual(oldA7.starterVisible,false);
assert.strictEqual(oldA7.runtime.scene,'legacy-v1');
// Historical project compatibility only; the parcel scenario is not a
// modern mission requirement or an independent executable qualification.
assert.deepStrictEqual(oldA7.evaluation,{type:'mission-state-v1',oracle:'progression-memory-v1'});
assert.deepStrictEqual(oldA7.runtime.rangeDirections,['front','left','right']);
assert(oldA7.toolbox.includes('math_arithmetic'));
assert.strictEqual(fs.existsSync(path.join(ROOT,'activities/progression/07-memory.wbb')),false);
assert.strictEqual(pMini.brief.title, '7 — Mini Grand Prix');
assert.strictEqual(pMini.runtime.scene, 'mini-grand-prix-l-v1');
assert.strictEqual(pMini.evaluation.oracle, 'progression-mini-grand-prix-v1');
assert(pMini.toolbox.includes('variables_set') && pMini.toolbox.includes('controls_repeat_ext'),
  'activity 7 must preserve generic learned memory and loops');
// A5/A6 teach a bounded conditional loop. A7 must allow reusing that
// learned generic construct, without prescribing its use as an AST-shape oracle.
// Limit 80 is enforced both by the pupil's editable field and by preflight.
assert(pMini.toolbox.includes('controls_whileUntil'),
  'A7 must offer the conditional loop already learned in A5/A6');
assert(pMini.runtime.allowedStatementKinds.includes('while'),
  'A7 must admit its compiled while AST');
assert.deepStrictEqual(pMini.runtime.astBounds['while.max_iterations'], {min:1,max:80});
assert.deepStrictEqual(pMini.parameterBounds.controls_whileUntil.MAX_ITERATIONS,
  {min:1,max:80,step:1});
const miniWhile = {version:1,semantics:'webeeblocks-ast-v1',program:[
  {kind:'takeoff',height_m:0.5},
  {kind:'while',mode:'WHILE',max_iterations:80,
    condition:{kind:'compare',op:'LT',
      left:{kind:'range',direction:'front',unit:'m'},
      right:{kind:'number',value:0.5}},
    body:[{kind:'move',direction:'forward',distance_m:0.15}]},
  {kind:'land'}
]};
assert(ActivityContract.preflightAst(pMini,miniWhile));
assert(Interpreter.validateExecutionBudget(miniWhile,5000)>0);
const oversizedMiniWhile=JSON.parse(JSON.stringify(miniWhile));
oversizedMiniWhile.program[1].max_iterations=81;
assert.throws(()=>ActivityContract.preflightAst(pMini,oversizedMiniWhile),
  /while.max_iterations outside profile bounds/);
assert.throws(()=>ActivityContract.preflightAst(pDecision,miniWhile),
  /AST statement forbidden by profile: while/);

const pMiniR=JSON.parse(JSON.stringify(pMini));
pMiniR.runtime.scene='mini-grand-prix-r-v1';
assert(Profiles.validateProfile(pMiniR,Activities.BLOCK_CATALOG));
const miniWs=new Blockly.Workspace();
assert.strictEqual(ProjectFiles.encodeProject(pMini,miniWs,decisionOptions),
  ProjectFiles.encodeProject(pMiniR,miniWs,decisionOptions),
  'the two A7 worlds must preserve identical .wbb project bytes');
miniWs.dispose();
const miniStarter=JSON.parse(fs.readFileSync(path.join(ROOT,'activities/progression/07-mini-grand-prix.wbb'),'utf8'));
assert.deepStrictEqual(miniStarter,JSON.parse(ProjectFiles.createStarterText(pMini.id)));
assert.deepStrictEqual(miniStarter.workspace.blocks.blocks,[]);
const historicalA7=JSON.parse(fs.readFileSync(path.join(ROOT,'activities/historique/07-memory.wbb'),'utf8'));
assert.deepStrictEqual(historicalA7,JSON.parse(ProjectFiles.createStarterText(oldA7.id)));
const miniBlind={version:1,semantics:'webeeblocks-ast-v1',program:[
  {kind:'takeoff',height_m:0.5},{kind:'move',direction:'forward',distance_m:0.2},{kind:'land'}]};
assert(ActivityContract.preflightAst(pMini,miniBlind),
  'activity 7 accepts alternate AST structures; only native outcome judges success');

const p1 = Profiles.resolveById(Activities.DOCUMENT, 'progression-sequence-v1', Activities.BLOCK_CATALOG);
const p2 = Profiles.resolveById(Activities.DOCUMENT, 'progression-precise-movement-v1', Activities.BLOCK_CATALOG);
const initialProfile = Profiles.resolveById(Activities.DOCUMENT, 'reactive-obstacle-v2', Activities.BLOCK_CATALOG);
assert.strictEqual(p1.world, initialProfile.world);
assert.strictEqual(p2.world, initialProfile.world);
assert.strictEqual(pAlt.world, initialProfile.world);
assert.strictEqual(p2.starterVisible, false);
// Unqualified new A5/A6 scenes must never be replaced in Start by obsolete
// warehouse missions. Those older projects still open by their stable IDs.
const archivedIntermediate = [
  ['progression-reactive-v1','05-reactive.wbb'],
  ['progression-combined-decisions-v1','06-multi-perception.wbb']
];
for (const [id,starter] of archivedIntermediate) {
  const profile = Profiles.resolveById(Activities.DOCUMENT,id,Activities.BLOCK_CATALOG);
  assert.strictEqual(profile.starterVisible,false,'obsolete intermediate lesson offered in Start: '+id);
  assert.strictEqual(profile.runtime.scene,'legacy-v1');
  assert(Profiles.validateProfile(profile,Activities.BLOCK_CATALOG));
  const file=JSON.parse(fs.readFileSync(path.join(ROOT,'activities/progression',starter),'utf8'));
  assert.deepStrictEqual(file,JSON.parse(ProjectFiles.createStarterText(id)),
    'archived student .wbb must remain openable with unchanged activity ID');
}
const visibleIds=Activities.DOCUMENT.activities.filter(p=>p.id.startsWith('progression-') &&
  p.starterVisible!==false).map(p=>p.id);
assert.deepStrictEqual(visibleIds,[
  'progression-sequence-v1','progression-altitude-v1',
  'progression-orientation-3d-v1','progression-decision-h-v1',
  'progression-mini-grand-prix-v1','progression-autonomous-strategy-v1'
], 'offer only the qualified current missions; A5/A6 are still under development');
// Public 4e/3e starting projects must be truly blank. A passing native CI
// witness is never an algorithm to ship to pupils. This guard is limited
// to the currently published activities 1–4 and 7, not Activity 8.
const pupilBlankStarters = [
  ['01-sequence.wbb', 'progression-sequence-v1'],
  ['02-altitude.wbb', 'progression-altitude-v1'],
  ['03-orientation.wbb', 'progression-orientation-3d-v1'],
  ['04-observer-decision.wbb', 'progression-decision-h-v1'],
  ['07-mini-grand-prix.wbb', 'progression-mini-grand-prix-v1']
];
for (const [filename, id] of pupilBlankStarters) {
  const profile = Profiles.resolveById(Activities.DOCUMENT, id, Activities.BLOCK_CATALOG);
  assert.notStrictEqual(profile.starterVisible, false, 'published lesson hidden: ' + id);
  const pupilProject = JSON.parse(fs.readFileSync(
    path.join(ROOT, 'activities/progression', filename), 'utf8'));
  assert.deepStrictEqual(pupilProject, JSON.parse(ProjectFiles.createStarterText(id)),
    'public pupil starter diverges from the actual embedded Start behavior: ' + filename);
  assert.deepStrictEqual(pupilProject.workspace.blocks.blocks, [],
    'pupil starter leaks prebuilt Blockly code: ' + filename);
}
assert.match(fs.readFileSync(path.join(ROOT, 'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8'), /profile\.starterVisible !== false/);
assert.strictEqual(p1.brief.title, '1 — Prendre son envol en 3D');
assert.strictEqual(p2.brief.title, '2 — Livrer le colis fragile');
assert.strictEqual(p2.brief.mission,
  'Un colis fragile doit être déposé sur la petite zone de livraison située à gauche du couloir. Fais terminer le drone posé et immobile entièrement dans cette zone, sans toucher l’obstacle rouge.');
assert.strictEqual(p2.brief.goal, p2.brief.mission,
  'legacy presentation compatibility must derive from the authoritative student mission');
assert.strictEqual(p2.pedagogy.objective,
  'Choisir et ajuster les paramètres de déplacement pour obtenir un déplacement précis en réutilisant une séquence ordonnée.');
assert.notStrictEqual(p2.brief.mission, p2.pedagogy.objective);
assert.deepStrictEqual(p2.evaluation, {type:'mission-state-v1', oracle:'progression-precise-movement-v1'});
assert.deepStrictEqual(p2.toolbox, ['webeeblocks_v2_takeoff','webeeblocks_v2_move','webeeblocks_v2_land']);
assert.deepStrictEqual(p2.fieldOptions.webeeblocks_v2_move.DIRECTION, ['forward','left']);
assert(!p2.parameterBounds.webeeblocks_v2_takeoff && !p2.parameterBounds.webeeblocks_v2_move,
  'motion bounds belong to runtime.astBounds, not a fixed numeric field');
assert.deepStrictEqual(p2.runtime.astBounds['takeoff.height_m'], {min:0.5,max:0.5});
assert.deepStrictEqual(p2.runtime.astBounds['move.distance_m'], {min:0.1,max:0.6});

// Ordinary shared AST pipeline: no AST-shape success oracle is introduced.
assert.strictEqual(pAlt.brief.title,'2 — Maîtriser l’altitude');
assert.deepStrictEqual(pAlt.evaluation,{type:'mission-state-v1',oracle:'progression-altitude-3d-v1'});
assert.deepStrictEqual(pAlt.toolbox,[
  'webeeblocks_v2_takeoff','webeeblocks_v2_move','webeeblocks_v2_vertical',
  'webeeblocks_v2_speed','webeeblocks_v2_land'
]);
assert.deepStrictEqual(pAlt.runtime.allowedStatementKinds,['takeoff','move','vertical','set_speed','land']);
assert.deepStrictEqual(pAlt.runtime.moveDirections,['forward']);
assert.deepStrictEqual(pAlt.runtime.verticalDirections,['up']);
assert.deepStrictEqual(pAlt.runtime.astBounds['takeoff.height_m'],{min:0.4,max:0.8});
assert.deepStrictEqual(pAlt.runtime.astBounds['move.distance_m'],{min:0.1,max:1.2});
assert.deepStrictEqual(pAlt.runtime.astBounds['vertical.distance_m'],{min:0.1,max:0.8});
const altitudeFlight={version:1,semantics:'webeeblocks-ast-v1',program:[
  {kind:'takeoff',height_m:0.45},{kind:'set_speed',speed_m_s:0.14},
  {kind:'move',direction:'forward',distance_m:0.32},
  {kind:'vertical',direction:'up',distance_m:0.36},
  {kind:'move',direction:'forward',distance_m:1.03},{kind:'land'}
]};
assert(ActivityContract.preflightAst(pAlt,altitudeFlight));
assert(ActivityContract.preflightAst(pAlt,{...altitudeFlight,
  program:altitudeFlight.program.filter(s=>s.kind!=='vertical')}),
  'no-climb remains syntax-legal; the native physical mission must reject it');
for(const [index,field,value] of [[0,'height_m',0.81],[2,'direction','left'],
    [3,'direction','down'],[3,'distance_m',0.81],[1,'speed_m_s',0.3]]) {
  const invalid=JSON.parse(JSON.stringify(altitudeFlight));
  invalid.program[index][field]=value;
  assert.throws(()=>ActivityContract.preflightAst(pAlt,invalid),/outside profile bounds|unavailable in profile/);
}
async function proveAltitudeSharedInterpreter(){
  const calls=[];
  const backend={
    takeoff:async z=>calls.push(['takeoff',z]),setSpeed:async s=>calls.push(['speed',s]),
    move:async(d,m)=>calls.push(['move',d,m]),
    vertical:async(d,m)=>calls.push(['vertical',d,m]),land:async()=>calls.push(['land'])
  };
  await Interpreter.run(altitudeFlight,backend,{motionBounds:pAlt.runtime.astBounds});
  assert.deepStrictEqual(calls,[
    ['takeoff',0.45],['speed',0.14],['move','forward',0.32],
    ['vertical','up',0.36],['move','forward',1.03],['land']
  ]);
}

const remainingProgression = Activities.DOCUMENT.activities.filter(profile =>
  profile.id.startsWith('progression-') &&
  profile.id !== 'progression-sequence-v1' &&
  profile.id !== 'progression-altitude-v1' &&
  profile.id !== 'progression-orientation-3d-v1' &&
  profile.id !== 'progression-decision-h-v1' &&
  profile.id !== 'progression-precise-movement-v1' &&
  profile.id !== 'progression-repeat-v1' &&
  profile.id !== 'progression-simple-decision-v1' &&
  profile.id !== 'progression-reactive-v1' &&
  profile.id !== 'progression-combined-decisions-v1' &&
  profile.id !== 'progression-memory-v1' &&
  profile.id !== 'progression-mini-grand-prix-v1' &&
  profile.id !== 'progression-autonomous-strategy-v1');
assert.strictEqual(remainingProgression.length, 0);

for (const missionProfile of [p1, p2, pAlt, pOrient]) {
  const missingMission = JSON.parse(JSON.stringify(missionProfile));
  delete missingMission.brief.mission;
  assert.throws(() => Profiles.validateProfile(missingMission, Activities.BLOCK_CATALOG), /brief\.mission must be a non-empty string/);
  const missingPedagogy = JSON.parse(JSON.stringify(missionProfile));
  delete missingPedagogy.pedagogy;
  assert.throws(() => Profiles.validateProfile(missingPedagogy, Activities.BLOCK_CATALOG), /mission-state-v1 requires pedagogy/);
  const missingOracle = JSON.parse(JSON.stringify(missionProfile));
  delete missingOracle.evaluation.oracle;
  assert.throws(() => Profiles.validateProfile(missingOracle, Activities.BLOCK_CATALOG), /evaluation\.oracle must be a non-empty string/);
}

const mainSource = fs.readFileSync(path.join(ROOT, 'plugins/robot_windows/blockly_v2/main.js'), 'utf8');
const projectUiSource = fs.readFileSync(path.join(ROOT, 'plugins/robot_windows/blockly_v2/project_ui.js'), 'utf8');
assert.doesNotMatch(mainSource, /pedagogy\.objective/);
assert.doesNotMatch(projectUiSource, /pedagogy\.objective/);
assert.match(projectUiSource, /profile\.brief\.mission\s*\|\|\s*profile\.brief\.goal/);
assert.match(projectUiSource, /createStarterText\(profile\.id\)[\s\S]*manager\.openTemplateText\(starterName, starterText\)/);

const worldSource = fs.readFileSync(path.join(ROOT, 'worlds/crazyflie_runtime_v2.wbt'), 'utf8');
assert.match(worldSource, /WEBEEBLOCKS_SEQUENCE_MISSION_V1_BEGIN/);
assert.match(worldSource, /WEBEEBLOCKS_PRECISE_MOVEMENT_MISSION_V1_BEGIN/);
assert.match(worldSource, /name "Progression sequence evaluator"[\s\S]*"sequence-evaluator-v1"/);
assert.match(worldSource, /name "Progression precise movement evaluator"[\s\S]*"precise-evaluator-v1"/);

const preciseEvaluatorSource = fs.readFileSync(path.join(ROOT, 'controllers/crazyflie_runtime_v2/progression_precise_evaluator.c'), 'utf8');
assert.match(preciseEvaluatorSource, /progression-precise-movement-v1/);
assert.match(preciseEvaluatorSource, /wb_supervisor_node_get_contact_points/);
assert.match(preciseEvaluatorSource, /WEBEEBLOCKS_PRECISE_COLLISION/);
assert.match(preciseEvaluatorSource, /collision_seen[\s\S]*precise_publish_outcome\(custom_data, active_attempt, "not-achieved"\)/,
  'red-obstacle contact must remain an observable terminal mission failure even if Runtime fail-safe interrupts normal completion');
assert.doesNotMatch(preciseEvaluatorSource, /Blockly|workspace|allowedStatementKinds|webeeblocks_v2_/);

const sequenceSceneSource = fs.readFileSync(path.join(ROOT, 'worlds/scenes/sequence-v1.wbo'), 'utf8');
const sequenceEvaluatorSource = fs.readFileSync(path.join(ROOT, 'controllers/progression_sequence_3d/progression_sequence_3d.c'), 'utf8');
const sequenceCore = fs.readFileSync(path.join(ROOT, 'controllers/progression_sequence_3d/sequence_core.h'), 'utf8');
const lockedSequenceEvaluatorSource = fs.readFileSync(path.join(ROOT, 'controllers/crazyflie_runtime_v2/progression_sequence_evaluator.c'), 'utf8');
assert.match(lockedSequenceEvaluatorSource, /#define SEQUENCE_TARGET_X 0\.25/,
  'hash-locked shared physical controller must retain the historical evaluator');
assert.match(sequenceCore, /#define WB_SEQ_ORACLE "progression-sequence-3d-v1"/);
assert.match(sequenceSceneSource, /controller "progression_sequence_3d"[\s\S]*?supervisor TRUE/);
assert.match(sequenceEvaluatorSource, /#include <webots\/supervisor\.h>/);
assert.match(sequenceEvaluatorSource, /wb_supervisor_node_get_velocity\(craft\)/);
assert.match(sequenceEvaluatorSource, /wb_supervisor_node_get_contact_points\(craft,/);
assert.doesNotMatch(sequenceEvaluatorSource.replace(/\/\*[\s\S]*?\*\//g, ''), /Blockly|workspace|allowedStatementKinds/);
assert.doesNotMatch(sequenceCore.replace(/\/\*[\s\S]*?\*\//g, ''), /Blockly|workspace|allowedStatementKinds/);
const sequencePad = sequenceSceneSource.match(
  /Pose \{ translation (0\.35) (0\.28) 0\.002[^\n]*baseColor 0\.10 0\.72 0\.28[^\n]*geometry Box \{ size ([0-9.]+) ([0-9.]+) 0\.004 \}/);
assert.ok(sequencePad, 'Activity 1 green receiving pad must be loaded from the actual isolated scene');
const sequencePadX = Number(sequencePad[1]);
const sequencePadY = Number(sequencePad[2]);
const sequencePadW = Number(sequencePad[3]);
const sequencePadD = Number(sequencePad[4]);
assert.strictEqual((sequenceSceneSource.match(/Pose \{ translation [^\n]+ 0\.0042 children/g) || []).length, 16,
  'Activity 1 checkerboard must contain all sixteen visible squares');
assert.doesNotMatch(sequenceSceneSource, /boundingObject|Solid\s*\{/,
  'Activity 1 checkerboard cannot introduce a hidden physical obstacle');

const precisePad = worldSource.match(
  /WEBEEBLOCKS_PRECISE_MOVEMENT_MISSION_V1_BEGIN[\s\S]*?translation (0\.30) (0\.40) 0\.002[\s\S]*?baseColor 0\.92 0\.72 0\.10[\s\S]*?geometry Box \{ size ([0-9.]+) ([0-9.]+) 0\.004 \}/);
assert.ok(precisePad, 'Historical Activity 2 target must remain unchanged on legacy scene');
const precisePadX = Number(precisePad[1]);
const precisePadY = Number(precisePad[2]);
const precisePadW = Number(precisePad[3]);
const precisePadD = Number(precisePad[4]);
assert.ok(precisePadW < sequencePadW && precisePadD < sequencePadD,
  'historical precision target remains materially smaller');
assert.ok(sequencePadX > sequencePadW / 2 + 0.05 && sequencePadY > sequencePadD / 2 + 0.05,
  'neither a pure-forward nor a pure-lateral strategy may achieve the offset Activity 1 landing');

function numberDefine(source, name) {
  const match = source.match(new RegExp('#define ' + name + ' ([0-9.]+)'));
  assert.ok(match, 'missing evaluator constant ' + name);
  return Number(match[1]);
}
const sequenceX = numberDefine(sequenceCore, 'WB_SEQ_X');
const sequenceY = numberDefine(sequenceCore, 'WB_SEQ_Y');
const sequenceXTolerance = numberDefine(sequenceCore, 'WB_SEQ_X_TOL');
const sequenceYTolerance = numberDefine(sequenceCore, 'WB_SEQ_Y_TOL');
assert.strictEqual(sequenceX, sequencePadX);
assert.strictEqual(sequenceY, sequencePadY);
assert.ok(Math.abs(sequenceXTolerance - (sequencePadW / 2 - 0.09)) < 1e-12,
  'landing must keep the complete drone inside the visible X extent');
assert.ok(Math.abs(sequenceYTolerance - (sequencePadD / 2 - 0.09)) < 1e-12,
  'landing must keep the complete drone inside the visible Y extent');
const preciseX = numberDefine(preciseEvaluatorSource, 'PRECISE_TARGET_X');
const preciseY = numberDefine(preciseEvaluatorSource, 'PRECISE_TARGET_Y');
const preciseXTol = numberDefine(preciseEvaluatorSource, 'PRECISE_TARGET_X_TOLERANCE');
const preciseYTol = numberDefine(preciseEvaluatorSource, 'PRECISE_TARGET_Y_TOLERANCE');
const visibleHalf = numberDefine(preciseEvaluatorSource, 'PRECISE_VISIBLE_TARGET_HALF_EXTENT');
const bodyClearance = numberDefine(preciseEvaluatorSource, 'PRECISE_BODY_CLEARANCE');
assert.strictEqual(preciseX, precisePadX);
assert.strictEqual(preciseY, precisePadY);
assert.strictEqual(visibleHalf, precisePadW / 2);
assert.strictEqual(precisePadW, precisePadD);
assert.ok(Math.abs(preciseXTol - (visibleHalf - bodyClearance)) < 1e-12,
  'Activity 2 X acceptance must equal visible half-extent minus body clearance');
assert.ok(Math.abs(preciseYTol - (visibleHalf - bodyClearance)) < 1e-12,
  'Activity 2 Y acceptance must equal visible half-extent minus body clearance');
assert.ok(bodyClearance >= 0.046,
  'whole-craft success must reserve at least the approximate Crazyflie half-span inside the visible zone');
assert.ok(preciseXTol >= 0.06 && preciseYTol >= 0.06,
  'precision target must retain comfortable deterministic landing margin rather than become a simulator-noise lesson');

const sequenceProbeSource = fs.readFileSync(path.join(ROOT, 'plugins/robot_windows/sequence_probe/sequence_probe.js'), 'utf8');
assert.match(sequenceProbeSource, /SEQUENCE_FORWARD_ONLY_NOT_ACHIEVED/);
assert.match(sequenceProbeSource, /PRECISE_UNDERSHOOT_NOT_ACHIEVED/);
assert.match(sequenceProbeSource, /PRECISE_OVERSHOOT_NOT_ACHIEVED/);
assert.match(sequenceProbeSource, /PRECISE_LATERAL_NOT_ACHIEVED/);
assert.match(sequenceProbeSource, /PRECISE_COLLISION_NOT_ACHIEVED/);
assert.match(sequenceProbeSource, /PRECISE_ALTERNATIVE_ACHIEVED/);
assert.match(sequenceProbeSource, /collisionError\.code !== 'UNSAFE_OR_TIMEOUT'/,
  'real collision proof must preserve Runtime fail-safe semantics while still observing mission failure');
assert.match(sequenceProbeSource,
  /move\('left', 0\.4\)[\s\S]*move\('forward', 0\.5\)[\s\S]*PRECISE_OVERSHOOT_NOT_ACHIEVED/,
  'overshoot proof must avoid the red obstacle first and then land beyond the precise target');

// The product remains at 35s. Only the two CI probe backends carry a
// bounded 60s wall budget. Silence must still timeout, and only the actual
// native UNSAFE_OR_TIMEOUT terminal is accepted for negative collision.
async function exerciseProgressionNativeWallBudget() {
  const declaration = sequenceProbeSource.match(/const PROGRESSION_CI_TIMEOUT_MS = (\d+);/);
  assert.ok(declaration, 'missing explicit CI-only response budget');
  assert.strictEqual(Number(declaration[1]), 60000);
  assert.strictEqual((sequenceProbeSource.match(/timeoutMs: PROGRESSION_CI_TIMEOUT_MS/g) || []).length, 2,
    'initial and reattached test windows must have the same bounded budget');
  assert.doesNotMatch(sequenceProbeSource, /waitForNativeCollisionFailSafe/,
    'collision must still use the normal unmodified backend operation');
  const Backend = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/wwi_backend.js'));
  const transport = {messages:[], send(message) { this.messages.push(message); }};
  const normal = new Backend(transport, {simulationReset:true, simulationScenes:true});
  assert.strictEqual(normal.timeoutMs, 35000, 'student/client default must not change');

  const originalSetTimeout = global.setTimeout;
  const originalClearTimeout = global.clearTimeout;
  let pendingTimer = null;
  let milliseconds = null;
  try {
    global.setTimeout = function(callback, delay) {
      pendingTimer = callback;
      milliseconds = delay;
      return 1;
    };
    global.clearTimeout = function() {};
    const backend = new Backend(transport, {
      simulationReset:true, simulationScenes:true, timeoutMs:Number(declaration[1])
    });
    const missing = backend.move('forward', 0.4);
    assert.strictEqual(milliseconds, 60000, 'silence must have a bounded real timeout');
    pendingTimer();
    await assert.rejects(missing, /Runtime v2 request timeout id=/,
      'a silent native request must fail, never produce a synthetic native error');
    assert.strictEqual(Object.keys(backend.pending).length, 0);
    const native = backend.move('forward', 0.4);
    const request = transport.messages[transport.messages.length - 1].match(/REQUEST (\d+) MOVE/);
    assert.ok(request);
    backend.handleMessage('WEBEEBLOCKS_RUNTIME_V2 RESPONSE ' + request[1] + ' ERR UNSAFE_OR_TIMEOUT');
    await assert.rejects(native, error => {
      assert.strictEqual(error.code, 'UNSAFE_OR_TIMEOUT');
      return true;
    }, 'only actual native terminal carries the code');
    assert.strictEqual(Object.keys(backend.pending).length, 0);
  } finally {
    global.setTimeout = originalSetTimeout;
    global.clearTimeout = originalClearTimeout;
  }
}

const runtimeEntrySource = fs.readFileSync(path.join(ROOT, 'controllers/crazyflie_runtime_v2/runtime_entry.c'), 'utf8');
const runtimeMakefileSource = fs.readFileSync(path.join(ROOT, 'controllers/crazyflie_runtime_v2/Makefile'), 'utf8');
assert.match(runtimeEntrySource, /precise-evaluator-v1/);
assert.match(runtimeMakefileSource, /progression_precise_evaluator\.c/);

async function exerciseEmbeddedStartActivityPath(profile) {
  const workspace = new Blockly.Workspace();
  const profileRef = {value: initialProfile};
  const transportState = {opens:0, writes:0};
  const transport = {
    nativeFileSystemAccess: true,
    async open() { transportState.opens += 1; throw new Error('embedded Start activity must not open OS picker'); },
    async saveAs() { transportState.writes += 1; throw new Error('embedded Start activity must not save implicitly'); },
    async save() { transportState.writes += 1; throw new Error('embedded Start activity must not save implicitly'); },
    async release() {}
  };
  const manager = ProjectFiles.createManager({
    Blockly,
    profiles: Profiles,
    activitiesDocument: Activities.DOCUMENT,
    blockCatalog: Activities.BLOCK_CATALOG,
    semanticAst: SemanticAst,
    activityContract: ActivityContract,
    workspace,
    getProfile: () => profileRef.value,
    setProfile: next => { profileRef.value = next; },
    transport
  });
  try {
    const starterText = ProjectFiles.createStarterText(profile.id);
    const result = await manager.openTemplateText(profile.id + '.wbb', starterText);
    assert.strictEqual(result.mode, 'embedded');
    assert.strictEqual(profileRef.value.id, profile.id);
    assert.strictEqual(profileRef.value.world, initialProfile.world);
    assert.strictEqual(manager.hasCurrentTarget(), false);
    assert.strictEqual(transportState.opens, 0);
    assert.strictEqual(transportState.writes, 0);
  } finally {
    workspace.dispose();
  }
}

(async function() {
  await exerciseProgressionNativeWallBudget();
  await exerciseEmbeddedStartActivityPath(p1);
  await exerciseEmbeddedStartActivityPath(p2);
  await exerciseEmbeddedStartActivityPath(pAlt);
  await proveAltitudeSharedInterpreter();
  console.log('PASS progression Activities 1 and 2 preserve embedded start, mission/pedagogy separation, whole-craft visible precision, disjoint targets, solution-shape independence and complete Activity-2 evidence contract');
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
