'use strict';
const fs=require('fs'),path=require('path');
const base=path.resolve(__dirname,'../../plugins/robot_windows/blockly/webeeblocks');
const I=require(path.join(base,'interpreter.js')), A=require(path.join(base,'activities.js')), G=require(path.join(base,'grand_prix_progression.js')), P=require(path.join(base,'activity_profiles.js')), C=require(path.join(base,'activity_contract.js'));
const grandPrix=A.grandPrixRouteProfile(A.BLOCK_CATALOG);
const profileFor=i=>P.resolveProfile(i===8?grandPrix:G.profileFor(i,grandPrix),A.BLOCK_CATALOG);
const profile=profileFor(7);
const prefixStop=Symbol('verification-only');
async function inspectPrefix(ast, bounds, maxSteps){
 const calls=[];let height=null,status='unexpected';
 const b={capabilities:{conditionalLoops:true,procedures:true}};
 for(const method of ['move','vertical','turn','wait','setSpeed','setLight','land','readRange','readElapsedTime'])
   b[method]=async()=>{calls.push(method);throw Error('nondeterministic or effectful prefix')};
 b.takeoff=async(value)=>{height=value;calls.push('takeoff-intent-only');throw prefixStop};
 try{await I.run(ast,b,{maxSteps,motionBounds:bounds})}
 catch(e){status=e===prefixStop?'prefix-resolved':e.code||e.message}
 return {height,calls,status};
}
async function inspectSyntheticPrefixes(){
 const v={id:'synthetic',name:'synthetic'}, num=value=>({kind:'number',value});
 const assign=value=>({kind:'set_variable',variable:v,value});
 const lift={kind:'takeoff',height_m:{kind:'variable_get',variable:v}},land={kind:'land'};
 const envelope=program=>({version:1,semantics:'webeeblocks-ast-v1',program});
 const p=profileFor(8), bounds=p.runtime.astBounds;
 const trials=[
  ['pure',envelope([assign(num(.7)),lift,land]),'prefix-resolved',.7,['takeoff-intent-only']],
  ['sensor',envelope([assign({kind:'range',direction:'front',unit:'m'}),lift,land]),'nondeterministic or effectful prefix',null,['readRange']],
  ['arithmetic',envelope([assign({kind:'arithmetic',op:'DIVIDE',left:num(1),right:num(0)}),lift,land]),'PROGRAM_INVALID',null,[]],
  ['out-of-profile',envelope([assign(num(1.2)),lift,land]),'PROGRAM_INVALID',null,[]]
 ];
 const results=[];
 for(const [label,ast,status,height,calls] of trials){
  const r=await inspectPrefix(ast,bounds,p.runtime.maxSteps);
  if(r.status!==status||r.height!==height||JSON.stringify(r.calls)!==JSON.stringify(calls))
   throw Error('unexpected prefix result: '+label);
  results.push({label,...r});
 }
 return results;
}
const n=value=>({kind:'number',value});
const range={kind:'range',direction:'front',unit:'m'};
const condition={kind:'compare',op:'GT',left:range,right:n(1)};
const move=distance_m=>({kind:'move',direction:'forward',distance_m});
const speed=speed_m_s=>({kind:'set_speed',speed_m_s});
const ast=program=>({version:1,semantics:'webeeblocks-ast-v1',program:[{kind:'takeoff',height_m:.8},...program,{kind:'land'}]});
const lp=(max_iterations,body)=>({kind:'while',mode:'WHILE',condition,max_iterations,body});
const s1=ast([speed(.1),lp(100,[move(1.9)])]);
const s2=ast([{kind:'if',condition,then:[speed(.1),move(.5)],else:[speed(.35),move(1.9)]},move(1.9)]);
const s3=ast([speed(.35),{kind:'repeat',count:3,body:[{kind:'if',condition,then:[speed(.1),move(.1)],else:[speed(.35),move(.5)]},move(.2)]}]);
const s4=ast([{kind:'call',name:'test',body:[lp(3,[{kind:'if',condition,then:[move(.2)],else:[move(.5)]}])]}]);
const cases=[{id:'sensor-only-limit',ast:ast([lp(100,[])]),ranges:Array(101).fill(2)},{id:'early-exit',ast:s1,ranges:[.5]},{id:'3-iterations',ast:s1,ranges:[2,2,2,.5]},{id:'loop-limit',ast:s1,ranges:Array(101).fill(2)},{id:'slow-branch',ast:s2,ranges:[2]},{id:'fast-branch',ast:s2,ranges:[.5]}];
for(let mask=0;mask<8;mask++)cases.push({id:'repeat-'+mask,ast:s3,ranges:Array.from({length:3},(_,i)=>mask&(1<<i)?2:.5)});
for(let mask=0;mask<128;mask++)cases.push({id:'procedure-'+mask,ast:s4,ranges:Array.from({length:7},(_,i)=>mask&(1<<i)?2:.5)});
(async()=>{
 const results=[];
 for(const test of cases){
  C.preflightAst(profile,test.ast);
  const budget=I.validateExecutionBudget(test.ast);
  const trace=[], b={capabilities:{conditionalLoops:true,procedures:true}};
  for(const key of ['takeoff','land','move','vertical','turn','wait','setSpeed','setLight'])b[key]=async(...args)=>{trace.push([key,...args])};
  let index=0;
  b.readRange=async(direction)=>{
   if(index>=test.ranges.length)throw Error('test exhausted fake values');
   const value=test.ranges[index++];trace.push(['readRange',direction,value]);return value;
  };
  let status='ok',consumed;
  try {const r=await I.run(test.ast,b,{motionBounds:profile.runtime.astBounds});consumed=1000-r.remainingBudget;}
  catch(e){if(e.code!=='LOOP_ITERATION_LIMIT')throw e;status=e.code;}
  results.push({id:test.id,ast:test.ast,bounds:profile.runtime.astBounds,budget,status,consumed,trace});
 }
 // Optional locally provided corpus of eight already compiled ASTs in order.
 // This private JSON is sent only to the Python parent, which prints aggregates.
 const privateRows=[];
 let privatePrefix=null;
 if(process.argv[2]){
  const rows=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
  if(!Array.isArray(rows)||rows.length!==8)throw Error('eight compiled AST records required');
  for(const [i,row] of rows.entries()){
   const p=profileFor(i+1);
   C.preflightAst(p,row.ast);
   privateRows.push({activity:i+1,ast:row.ast,bounds:p.runtime.astBounds,budget:I.validateExecutionBudget(row.ast,p.runtime.maxSteps)});
   if(i===7)privatePrefix={...await inspectPrefix(row.ast,p.runtime.astBounds,p.runtime.maxSteps),
                           assignmentsBeforeTakeoff:row.ast.program.findIndex(s=>s.kind==='takeoff')};
  }
 }
 process.stdout.write(JSON.stringify({synthetic:results,syntheticPrefixes:await inspectSyntheticPrefixes(),
                                      privateRows,privatePrefix}));
})().catch(e=>{console.error(e);process.exit(1)});
