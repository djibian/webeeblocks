'use strict';
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const ROOT = path.resolve(__dirname, '../..');
const Blockly = require(path.join(ROOT, 'plugins/robot_windows/blockly_v2/node_modules/blockly'));
require(path.join(ROOT, 'plugins/robot_windows/blockly_v2/node_modules/blockly/blocks'));
const Profiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_profiles.js'));
const Activities = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activities.js'));
const SemanticAst = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/semantic_ast.js'));
const Interpreter = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/interpreter.js'));
const ActivityContract = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/activity_contract.js'));
const ExecutionObserver = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/execution_observer.js'));
const ProjectFiles = require(path.join(ROOT, 'plugins/robot_windows/blockly/webeeblocks/project_files.js'));

global.Blockly=Blockly;
require(path.join(ROOT,'plugins/robot_windows/blockly/webeeblocks/crazyflie_v2.js'));
delete global.Blockly;

function connectStatement(a,b){a.nextConnection.connect(b.previousConnection);}
function buildWorkspace(){
  const workspace=new Blockly.Workspace();
  const variable=workspace.getVariableMap().createVariable('distance mémorisée','', 'memo-distance');
  const takeoff=workspace.newBlock('webeeblocks_v2_takeoff');
  const set=workspace.newBlock('variables_set');
  const range=workspace.newBlock('webeeblocks_v2_range');
  const change=workspace.newBlock('math_change');
  const delta=workspace.newBlock('math_number');
  const decision=workspace.newBlock('controls_if');
  const compare=workspace.newBlock('logic_compare');
  const get=workspace.newBlock('variables_get');
  const threshold=workspace.newBlock('math_number');
  const move=workspace.newBlock('webeeblocks_v2_move');
  const land=workspace.newBlock('webeeblocks_v2_land');
  const altitude=workspace.newBlock('math_number');altitude.setFieldValue('0.8','NUM');
  takeoff.getInput('HEIGHT').connection.connect(altitude.outputConnection);
  set.getField('VAR').setValue(variable.getId());
  range.setFieldValue('front','DIRECTION');
  set.getInput('VALUE').connection.connect(range.outputConnection);
  change.getField('VAR').setValue(variable.getId());
  delta.setFieldValue('-1','NUM');
  change.getInput('DELTA').connection.connect(delta.outputConnection);
  compare.setFieldValue('LT','OP');
  get.getField('VAR').setValue(variable.getId());
  threshold.setFieldValue('0','NUM');
  compare.getInput('A').connection.connect(get.outputConnection);
  compare.getInput('B').connection.connect(threshold.outputConnection);
  decision.getInput('IF0').connection.connect(compare.outputConnection);
  move.setFieldValue('left','DIRECTION');
  const distance=workspace.newBlock('math_number');distance.setFieldValue('0.3','NUM');
  move.getInput('DISTANCE').connection.connect(distance.outputConnection);
  decision.getInput('DO0').connection.connect(move.previousConnection);
  connectStatement(takeoff,set);connectStatement(set,change);connectStatement(change,decision);connectStatement(decision,land);
  return workspace;
}
// Use the actual classroom A5 profile and its selected activity document, not a
// legacy warehouse mission or a copied toolbox. This is a host semantic test.
function classroomDocument(lesson){
  const context={
    Blockly:{inject(){}},
    document:{currentScript:{getAttribute(name){
      assert.strictEqual(name,'data-progression-activity');
      return String(lesson);
    }}},
    WebeeBlocksActivities:Activities,
    WebeeBlocksGrandPrixProgression:require(path.join(ROOT,'plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js')),
    WebeeBlocksWwiBackend:function(){},
    WebeeBlocksRuntimeOutcome:{classify(){}}
  };
  context.window=context;
  const setup=path.join(ROOT,'plugins/robot_windows/grand_prix_route_v2/setup.js');
  vm.runInNewContext(fs.readFileSync(setup,'utf8'),context,{filename:setup});
  return JSON.parse(JSON.stringify(context.WebeeBlocksActivities.DOCUMENT));
}
const documentA5=classroomDocument(5);
function profile(){return Profiles.resolveById(documentA5,'progression-grand-prix-a5-v1',Activities.BLOCK_CATALOG);}
function compile(workspace){const p=profile();ActivityContract.preflightWorkspace(p,workspace);const ast=SemanticAst.compileWorkspace(workspace);ActivityContract.preflightAst(p,ast);return ast;}
function backend(log,samples){return{capabilities:{actions:['takeoff','move','land'],rangeDirections:['front'],moveDirections:['left','right'],verticalDirections:[]},async takeoff(v){log.push(['takeoff',v]);},async land(){log.push(['land']);},async move(d,v){log.push(['move',d,v]);},async readRange(d){assert(samples.length>0,'unexpected sensor reread');log.push(['range',d]);return samples.shift();}};}
async function execute(ast,hooks,samples=[0.4]){
  const log=[],remaining=[...samples],p=profile(),b=backend(log,remaining);
  const facts=ActivityContract.preflightAst(p,ast);
  ActivityContract.preflightBackend(p,facts,b);
  const result=await Interpreter.run(ast,b,{hooks:hooks||{},motionBounds:p.runtime.astBounds});
  assert.strictEqual(remaining.length,0,'expected fresh measurement not consumed');
  return{log,result};
}
function memoryTransport(){const state={text:null,writes:0};const handle={name:'memoire.wbb'};return{state,nativeFileSystemAccess:true,async open(){return{handle,name:handle.name,text:state.text,mode:'test'};},async saveAs(name,text){state.text=text;state.writes++;return{handle,name,mode:'test'};},async save(target,name,text){assert.strictEqual(target,handle);state.text=text;state.writes++;return{handle,name,mode:'test'};}};}
async function roundTrip(workspace, expectedAst){const p={value:profile()},transport=memoryTransport();const manager=ProjectFiles.createManager({Blockly,profiles:Profiles,activitiesDocument:documentA5,blockCatalog:Activities.BLOCK_CATALOG,semanticAst:SemanticAst,activityContract:ActivityContract,workspace,getProfile:()=>p.value,setProfile:value=>{p.value=value;},transport});await manager.saveAs('memoire');const bytes=transport.state.text;assert(bytes.includes('distance mémorisée'),'serialized project lost variable name');workspace.clear();transport.state.text=bytes;await manager.open();assert.deepStrictEqual(compile(workspace),expectedAst,'project Save/Open changed variable AST identity or semantics');}
function arithmeticBlock(workspace,op,leftValue,rightValue){
  const arithmetic=workspace.newBlock('math_arithmetic');
  const left=workspace.newBlock('math_number');
  const right=workspace.newBlock('math_number');
  arithmetic.setFieldValue(op,'OP');left.setFieldValue(String(leftValue),'NUM');right.setFieldValue(String(rightValue),'NUM');
  arithmetic.getInput('A').connection.connect(left.outputConnection);arithmetic.getInput('B').connection.connect(right.outputConnection);
  return arithmetic;
}

// An unresolved Promise alone does not keep Node alive. Require suite completion.
process.exitCode = 1;
(async function(){
  const productMain=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/main.js'),'utf8');
  assert(productMain.includes("overrideBuiltinBlockStyle('math_change', 'variable_blocks')"),'math_change must use the Variables semantic block style on the product path');
  const p4=Profiles.resolveById(classroomDocument(4),'progression-grand-prix-a4-v1',Activities.BLOCK_CATALOG),p5=profile();
  assert.notStrictEqual(p4.world,p5.world,'modern activities have separate worlds');
  assert(p4.toolbox.every(type=>p5.toolbox.includes(type)),'A5 must preserve the A4 toolbox');
  for(const type of ['variables_set','variables_get','math_change']){
    assert(!p4.toolbox.includes(type),'variables must not leak into A4');
    assert(p5.toolbox.includes(type),'A5 missing '+type);
  }
  assert(p5.runtime.allowedStatementKinds.includes('set_variable'));
  assert(p5.parameterBounds.math_number.NUM.min<=-1,'negative change must be pupil-authorable');
  const workspace=buildWorkspace(),ast=compile(workspace);
  const assignments=ast.program.filter(node=>node.kind==='set_variable');
  assert.strictEqual(assignments.length,2,'variable set + change should compile to two generic assignments');
  const set=assignments[0],change=assignments[1];
  assert.deepStrictEqual(set.variable,{id:'memo-distance',name:'distance mémorisée'});assert.strictEqual(set.value.kind,'range');
  assert.deepStrictEqual(change,{kind:'set_variable',variable:{id:'memo-distance',name:'distance mémorisée'},value:{kind:'arithmetic',op:'ADD',left:{kind:'variable_get',variable:{id:'memo-distance',name:'distance mémorisée'}},right:{kind:'number',value:-1}}},'math_change did not lower to backend-neutral assignment + arithmetic');
  const normal=await execute(ast,{}),variableEvents=[];
  const observed=await execute(ast,{onNode:async()=>{},beforeStep:async()=>{},onSensor:async()=>{},onVariables:async detail=>{variableEvents.push(detail.values);}});
  assert.deepStrictEqual(observed.log,normal.log,'debug hooks changed normal execution semantics');assert.deepStrictEqual(normal.result.variables,{'distance mémorisée':-0.6});assert.deepStrictEqual(variableEvents.at(-1),{'distance mémorisée':-0.6});assert.deepStrictEqual(normal.log,[['takeoff',0.8],['range','front'],['move','left',0.3],['land']],'changed value was not reused in decision');
  // 0.4 is initially positive, -0.6 after change is negative: a stale
  // value must choose the other branch. A second run of the identical AST
  // with 2.0 must not move; a third run proves there is no cross-run memory.
  const positive=await execute(ast,{},[2]);
  assert.deepStrictEqual(positive.result.variables,{'distance mémorisée':1});
  assert.deepStrictEqual(positive.log,[['takeoff',0.8],['range','front'],['land']]);
  assert.deepStrictEqual(await execute(ast,{},[0.4]),normal);
  // A later sensor read must neither implicitly overwrite the previous
  // variable nor cause a new read when the saved value is used. Conversely,
  // explicit assignment to the same stable ID must replace its value.
  // This separates generic semantics from the retired parcel geometry.
  const first={id:'first-range',name:'première mesure'},fresh={id:'fresh-range',name:'nouvelle mesure'};
  const read={kind:'range',direction:'front',unit:'m'};
  const ref=variable=>({kind:'variable_get',variable});
  const compare=(op,variable)=>({kind:'compare',op,left:ref(variable),right:{kind:'number',value:1}});
  const decision=(op,direction)=>({kind:'if',condition:compare(op,first),
    then:[{kind:'move',direction,distance_m:0.3}]});
  const memory={version:1,semantics:'webeeblocks-ast-v1',program:[
    {kind:'takeoff',height_m:0.8},
    {kind:'set_variable',variable:first,value:read},
    {kind:'set_variable',variable:fresh,value:read},
    decision('LT','left'),
    {kind:'set_variable',variable:first,value:ref(fresh)},
    decision('GT','right'),{kind:'land'}
  ]};
  const snapshots=[];
  const forward=await execute(memory,{onVariables:detail=>snapshots.push(detail.values)},[0.4,2]);
  assert.deepStrictEqual(forward.log,[['takeoff',0.8],['range','front'],['range','front'],['move','left',0.3],['move','right',0.3],['land']]);
  assert.deepStrictEqual(snapshots,[{'première mesure':0.4},{'première mesure':0.4,'nouvelle mesure':2},{'première mesure':2,'nouvelle mesure':2}]);
  const reverse=await execute(memory,{},[2,0.4]);
  assert.deepStrictEqual(reverse.log,[['takeoff',0.8],['range','front'],['range','front'],['land']]);
  assert.deepStrictEqual(reverse.result.variables,{'première mesure':0.4,'nouvelle mesure':0.4});

  const observerVariableEvents=[],activeEvents=[];
  const observer=ExecutionObserver.create(workspace,{
    onActive:detail=>{activeEvents.push({blockId:detail.blockId,kind:detail.node&&detail.node.kind});},
    onVariables:detail=>{observerVariableEvents.push(detail.values);}
  });
  const observerHooks=observer.begin(true);
  observer.continueRun();
  const throughObserver=await execute(ast,observerHooks);
  observer.finish();
  const setBlock=workspace.getAllBlocks(false).find(block=>block.type==='variables_set');
  const changeBlock=workspace.getAllBlocks(false).find(block=>block.type==='math_change');
  assert.deepStrictEqual(throughObserver.log,normal.log,'execution observer changed variable-program semantics');
  assert.deepStrictEqual(observerVariableEvents.at(-1),{'distance mémorisée':-0.6},'execution observer did not surface changed variable values');
  assert(activeEvents.some(detail=>detail.kind==='set_variable'&&detail.blockId===setBlock.id),'set-variable interpreter event did not map back to its real Blockly block');
  assert(activeEvents.some(detail=>detail.kind==='set_variable'&&detail.blockId===changeBlock.id),'change-variable interpreter event did not map back to its real Blockly block');

  let backendActions=0;await assert.rejects(Interpreter.run({version:1,semantics:'webeeblocks-ast-v1',program:[{kind:'takeoff',height_m:0.8},{kind:'if',condition:{kind:'variable_get',variable:{id:'x',name:'x'}},then:[],else:[]},{kind:'land'}]},{async takeoff(){backendActions++;},async land(){backendActions++;}}),/read before assignment/);assert.strictEqual(backendActions,0,'uninitialized variable was not rejected before backend action');
  const pupilUninitialized = {version:1,semantics:'webeeblocks-ast-v1',program:[
    {kind:'takeoff',height_m:0.8},
    {kind:'if',condition:{kind:'variable_get',variable:{id:'pupil-var',name:'élément'}},then:[],else:[]},
    {kind:'land'}
  ]};
  let pupilActions=0;
  await assert.rejects(Interpreter.run(pupilUninitialized,{
    async takeoff(){pupilActions++;},async land(){pupilActions++;}
  }),error=>error&&error.code==='PROGRAM_INVALID'&&
    /read before assignment/.test(error.message)&&
    /variable « élément »/.test(error.studentDetail)&&
    /définir élément à/.test(error.studentDetail),
    'uninitialized variables must produce correctable, actionable pupil feedback');
  assert.strictEqual(pupilActions,0,'pupil error must be detected before any native action');
  await assert.rejects(Interpreter.evaluate(
    {kind:'variable_get',variable:{id:'pupil-var',name:'élément'}},
    {},{remaining:5},0,{},['probe']
  ),error=>error&&error.code==='PROGRAM_INVALID'&&
    /variable « élément »/.test(error.studentDetail),
    'runtime variable read must report the same pupil-facing diagnostic');
  const uninitializedChangeWorkspace=new Blockly.Workspace();
  const changeOnlyVariable=uninitializedChangeWorkspace.getVariableMap().createVariable('compteur','', 'counter');
  const changeOnly=uninitializedChangeWorkspace.newBlock('math_change');
  const changeOnlyDelta=uninitializedChangeWorkspace.newBlock('math_number');
  changeOnly.getField('VAR').setValue(changeOnlyVariable.getId());changeOnlyDelta.setFieldValue('1','NUM');changeOnly.getInput('DELTA').connection.connect(changeOnlyDelta.outputConnection);
  const changeOnlyAst=SemanticAst.compileStatement(changeOnly);
  await assert.rejects(Interpreter.run({version:1,semantics:'webeeblocks-ast-v1',program:[{kind:'takeoff',height_m:0.8},changeOnlyAst,{kind:'land'}]},{async takeoff(){},async land(){}},{maxSteps:20}),/read before assignment/,'change before initial assignment must remain fail-closed');
  uninitializedChangeWorkspace.dispose();
  await assert.rejects(Interpreter.run(ast,backend([]),{maxSteps:1}),/execution budget exceeded/);
  await roundTrip(workspace,ast);

  const arithmeticWorkspace=new Blockly.Workspace();
  const compiledArithmetic=SemanticAst.compileExpression(arithmeticBlock(arithmeticWorkspace,'MULTIPLY',3,4));
  assert.deepStrictEqual(compiledArithmetic,{kind:'arithmetic',op:'MULTIPLY',left:{kind:'number',value:3},right:{kind:'number',value:4}},'standard Blockly arithmetic did not compile to backend-neutral AST');
  assert.deepStrictEqual(SemanticAst.ARITHMETIC_OPS,['ADD','MINUS','MULTIPLY','DIVIDE']);
  const arithmeticCases=[['ADD',7,5,12],['MINUS',7,5,2],['MULTIPLY',7,5,35],['DIVIDE',10,4,2.5]];
  for(const [op,left,right,expected] of arithmeticCases){
    const value=await Interpreter.evaluate({kind:'arithmetic',op,left:{kind:'number',value:left},right:{kind:'number',value:right}},{},{remaining:20},0,{},['arithmetic']);
    assert.strictEqual(value,expected,op+' arithmetic result mismatch');
  }
  const nestedValue=await Interpreter.evaluate({kind:'arithmetic',op:'MULTIPLY',left:{kind:'arithmetic',op:'ADD',left:{kind:'range',direction:'front',unit:'m'},right:{kind:'number',value:0.1}},right:{kind:'number',value:2}},{async readRange(){return 0.4;}},{remaining:30},0,{},['nested']);
  assert.strictEqual(nestedValue,1,'nested sensor arithmetic did not compose');
  const arithmeticProgram={version:1,semantics:'webeeblocks-ast-v1',program:[{kind:'takeoff',height_m:0.8},{kind:'set_variable',variable:{id:'x',name:'x'},value:{kind:'arithmetic',op:'ADD',left:{kind:'number',value:2},right:{kind:'number',value:3}}},{kind:'set_variable',variable:{id:'y',name:'y'},value:{kind:'arithmetic',op:'MULTIPLY',left:{kind:'variable_get',variable:{id:'x',name:'x'}},right:{kind:'number',value:4}}},{kind:'land'}]};
  const arithmeticRun=await Interpreter.run(arithmeticProgram,{async takeoff(){},async land(){}},{maxSteps:50});
  assert.deepStrictEqual(arithmeticRun.variables,{x:5,y:20},'arithmetic did not compose with variable assignment/read');
  await assert.rejects(
    Interpreter.evaluate({kind:'arithmetic',op:'DIVIDE',left:{kind:'number',value:1},right:{kind:'number',value:0}},{},{remaining:20},0,{},['divide']),
    error=>error&&error.code==='PROGRAM_INVALID'&&/division by zero/.test(error.message)&&/division par zéro/.test(error.studentDetail),
    'division by zero must fail with a correctable student outcome'
  );
  arithmeticWorkspace.dispose();
  await require('./test_runtime_v2_while.js')();
  await require('./test_runtime_v2_procedures.js')();
  await require('./test_runtime_v2_else_if.js')();
  await require('./test_runtime_v2_elapsed_time.js')();
  require('child_process').execFileSync('python3',[require('path').join(__dirname,'test_simulation_clock.py')],{stdio:'inherit'});
  // Classroom starter: real product Blockly + incomplete WBB + logical Save/Open.
  // The spawned process isolates custom block registrations from this suite.
  require('child_process').execFileSync(process.execPath,
    [path.join(ROOT,'experiments/grand-prix-pupil-observation/verify.js')],
    {cwd:ROOT, stdio:'inherit'});
  await require('./test_grand_prix_motion_expressions.js')();
  console.log('PASS variables-memory: Blockly set/change -> stable AST -> fail-closed interpreter -> execution observer -> project round-trip -> finite basic arithmetic');
  process.exitCode = 0;
})().catch(error=>{console.error(error);process.exit(1);});
