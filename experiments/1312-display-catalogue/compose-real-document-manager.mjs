import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const source=await fs.readFile('plugins/robot_windows/blockly_v2/project_ui.js','utf8');
const shaBlob=s=>createHash('sha1').update('blob '+Buffer.byteLength(s)+'\0').update(s).digest('hex');
const blob=shaBlob(source);
assert.equal(blob,'b841859990728671d1d8c2c8346f62c572585e60');
const display=await fs.readFile('experiments/1312-display-catalogue/index.html','utf8');
assert.equal(shaBlob(display),'5bf8667a742fee1ddccf87b5b912e538a16409b5');
function extract(a,b){const start=source.indexOf(a),end=source.indexOf(b,start+1);assert(start>=0&&end>start);return source.slice(start,end)}
const render=extract('  function renderButtons()','  function setRuntimeLocked');
const operation=extract('  async function operation(','  function applyProfile');
const choose=extract('  function chooseActivityProfile()','  function bindProjectButtons');
const binding=extract("    var activityButton = document.getElementById('projectActivity');","    // `manager.openTemplate()`");
const projectSource=await fs.readFile('plugins/robot_windows/blockly/webeeblocks/project_files.js','utf8');
const projectBlob=createHash('sha1').update('blob '+Buffer.byteLength(projectSource)+'\0').update(projectSource).digest('hex');
assert.equal(projectBlob,'9618d9c26e34e4fd580de3d3d060904370e62112');
const callMarker='confirmDiscard: WebeeBlocksActivities.PROJECT_DOCUMENT ? ',callStart=source.indexOf(callMarker)+callMarker.length,callEnd=source.indexOf(' : undefined,\n        transport:',callStart);
assert(callStart>=callMarker.length&&callEnd>callStart);const callback=source.slice(callStart,callEnd);
const blocklyRoot='plugins/robot_windows/blockly_v2/node_modules/blockly/';
const assets=new Map([['/blockly.js',await fs.readFile(blocklyRoot+'blockly_compressed.js')],['/blocks.js',await fs.readFile(blocklyRoot+'blocks_compressed.js')],['/messages.js',await fs.readFile(blocklyRoot+'msg/en.js')],['/project-files.js',projectSource]]);
function fixture(){
 const documentPart='<section aria-label="Document numérique fictif"><button id="projectActivity">Démarrer une activité</button><button id="after">Après</button><div id="blocklyDiv" tabindex="0">Document numérique fictif</div></section><script src="/blockly.js"></script><script src="/blocks.js"></script><script src="/messages.js"></script><script src="/project-files.js"></script><script>\n'
 +'var runtimeProjectPending=false,supported=true,workspace=new Blockly.Workspace(),manager=null,selected=0,diagnostics=0,changed=0,writes=0,releases=0,ready=false;\n'
 +'var profile={id:"inert-number",world:"neutral-document",brief:{title:"Choisir ce document"},parameterBounds:{math_number:{NUM:{min:0,max:100}}}}; function documentRuntimeLocked(){return false} function progressionProfiles(){return [profile]} function updateRuntimeActions(){} function isCancellation(error){return error?.name==="AbortError"} function diagnostic(){diagnostics++} function fileState(){} function markProjectChanged(){changed++}\n'
 +'var block=workspace.newBlock("math_number");block.setFieldValue("1","NUM");var api=WebeeBlocksProjectFiles;var starter=api.createStarterText;api.createStarterText=function(id){selected++;return starter(id)};var handle={kind:"fixture",id:"only"};var contract={preflightWorkspace(p,w){if(w.getAllBlocks(false).some(b=>b.type!=="math_number"))throw Error("non-neutral block")},applyFieldBounds(){},preflightAst(){}};manager=api.createManager({Blockly,workspace,getProfile:()=>profile,setProfile:p=>{profile=p},profiles:{resolveById(doc,id){if(id!==profile.id)throw Error("unknown neutral profile");return profile}},activitiesDocument:{},blockCatalog:{},semanticAst:{compileWorkspace(){return {semantics:api.SEMANTICS}}},activityContract:contract,transport:{nativeFileSystemAccess:false,async saveAs(name,text){writes++;return {handle,name}},async release(h){if(h!==handle)throw Error("unexpected target");releases++}},confirmDiscard:'+callback+'});\n'
 +'var savedBytes=null,dirtyBytes=null;manager.saveAs("document.wbb").then(()=>{savedBytes=manager.encodeCurrent();block.setFieldValue("7","NUM");dirtyBytes=manager.encodeCurrent();ready=true;renderButtons()});\n'
 +render+'\n'+operation+'\n'+choose+'\n'+binding+'\n'
 +'var eventEvidence=[];for(const name of ["keydown","keyup","keypress","click","focusin","cancel","close"])document.addEventListener(name,e=>eventEvidence.push({type:e.type,key:e.key||null,tag:e.target.tagName,id:e.target.id,text:e.target.tagName==="BUTTON"?e.target.textContent:null,trusted:e.isTrusted}),true);\n</script>';return display.replace('</body>',documentPart+'</body>');
}
const server=http.createServer((req,res)=>{if(assets.has(req.url)){res.writeHead(200,{'Content-Type':'application/javascript'});res.end(assets.get(req.url));return;}if(req.url!=='/document'){res.writeHead(404);res.end();return}res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(fixture())});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const driver=spawn('geckodriver',['--host','127.0.0.1','--port','0'],{stdio:['ignore','pipe','pipe']});
let logs='',spawnError,sessionId,endpoint,capabilities,results=[],failure;
for(const stream of [driver.stdout,driver.stderr])stream.on('data',d=>logs+=d);
driver.on('error',e=>spawnError=e);
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function wd(method,route,body){const r=await fetch(endpoint+route,{method,...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),signal:AbortSignal.timeout(60000)});const j=await r.json();if(!r.ok||j.value?.error){const e=Error(JSON.stringify(j));e.wdCode=j.value?.error;throw e;}return j.value;}
const cmd=(method,route,body)=>wd(method,'/session/'+sessionId+route,body);
const evalJS=script=>cmd('POST','/execute/sync',{script,args:[]});
const state=()=>evalJS("return {a:document.getElementById('activity').value,v:document.getElementById('variant').value,url:location.pathname, focus:document.activeElement?.id||(document.activeElement?.tagName==='BUTTON'?document.activeElement.textContent.trim():document.activeElement?.tagName), hasFocus:document.hasFocus(), dialog:!!document.getElementById('activityChooser')?.open,inside:!!document.getElementById('activityChooser')?.contains(document.activeElement),disabled:document.getElementById('projectActivity')?.disabled,inert:document.getElementById('blocklyDiv')?.inert,pending:globalThis.runtimeProjectPending,selected:globalThis.selected,diagnostics:globalThis.diagnostics,changed:globalThis.changed,writes:globalThis.writes,documentReady:globalThis.ready,docBytes:globalThis.ready?manager.encodeCurrent():null,dirtyBytes:globalThis.dirtyBytes,savedBytes:globalThis.savedBytes,target:globalThis.ready?manager.currentName():null,releases:globalThis.releases,blocks:globalThis.ready?workspace.getAllBlocks(false).length:null};");
async function until(pred,label){for(let i=0;i<100;i++){const s=await state();if(pred(s))return s;await pause(50)}throw Error(label+' '+JSON.stringify(await state()));}
const keys={Tab:'\uE004',Enter:'\uE007',Escape:'\uE00C',Shift:'\uE008',End:'\uE010'};
async function key(k,shift=false){const down=value=>({type:'keyDown',value}),up=value=>({type:'keyUp',value});const actions=[...(shift?[down(keys.Shift)]:[]),down(keys[k]),up(keys[k]),...(shift?[up(keys.Shift)]:[])];await cmd('POST','/actions',{actions:[{type:'key',id:'keyboard',actions}]});}
async function alertText(){for(let i=0;i<50;i++){try{return await cmd('GET','/alert/text')}catch(e){if(e.wdCode!=='no such alert')throw e;await pause(100)}}throw Error('native confirmation not observed')}
try{
 for(let i=0;i<100&&!endpoint;i++){if(spawnError||driver.exitCode!==null)throw Error('geckodriver unavailable: '+(spawnError||logs));const m=logs.match(/Listening on 127\.0\.0\.1:(\d+)/);if(m)endpoint='http://127.0.0.1:'+m[1];else await pause(100);}
 assert(endpoint,'geckodriver never became ready: '+logs);
 const session=await wd('POST','/session',{capabilities:{alwaysMatch:{browserName:'firefox',unhandledPromptBehavior:'ignore','moz:firefoxOptions':{args:['-headless']}}}});sessionId=session.sessionId;capabilities=session.capabilities;assert.equal(capabilities.browserName,'firefox');assert(capabilities.browserVersion);assert.equal(capabilities.unhandledPromptBehavior,'ignore');
 for(const decision of ['chooser-cancel','dismiss','accept']){
  const row={decision};results.push(row);
  await cmd('POST','/url',{url:'http://127.0.0.1:'+server.address().port+'/document'});
  await until(s=>s.url==='/document'&&!s.pending&&s.selected===0&&s.documentReady&&s.docBytes===s.dirtyBytes&&s.dirtyBytes!==s.savedBytes&&s.target==='document.wbb'&&s.hasFocus&&s.a===''&&s.v==='','initial fixture');
  await key('Tab');assert.equal((await state()).focus,'activity');
  await key('End');row.catalogueActivity=await until(s=>s.a==='8'&&s.v==='','activity choice');
  await key('Tab');assert.equal((await state()).focus,'variant');
  await key('End');row.catalogueVariant=await until(s=>s.a==='8'&&s.v==='12','variant choice');
  assert.equal(row.catalogueVariant.docBytes,row.catalogueVariant.dirtyBytes);assert.equal(row.catalogueVariant.target,'document.wbb');assert.equal(row.catalogueVariant.selected,0);assert.equal(row.catalogueVariant.writes,1);assert.equal(row.catalogueVariant.releases,0);assert.equal(row.catalogueVariant.changed,0);
  await key('Tab');row.before=await until(s=>s.focus==='projectActivity','document button');
  await key('Enter');row.during=await until(s=>s.dialog&&s.inside&&s.pending,'dialog open');assert(row.during.inert&&row.during.disabled);
  if(decision==='chooser-cancel'){await key('Escape');}
  else{
   await until(s=>s.focus==='Choisir ce document','keyboard chooser starter');
   try{await key('Enter')}catch(e){if(e.wdCode!=='unexpected alert open')throw e;}
   row.prompt=await alertText();assert.equal(row.prompt,'Le projet contient des modifications non enregistrées. Continuer sans les enregistrer ?');
   await cmd('POST','/alert/'+decision,{});
  }
  row.after=await until(s=>!s.dialog&&!s.pending,'dialog closed');
  assert(!row.after.disabled&&!row.after.inert&&row.after.diagnostics===0&&row.after.writes===1&&row.after.hasFocus);
  assert.equal(row.after.selected,decision==='chooser-cancel'?0:1);
  if(decision==='accept'){assert.equal(row.after.blocks,0);assert.equal(row.after.target,null);assert.equal(row.after.releases,1);assert.notEqual(row.after.docBytes,row.after.dirtyBytes);}else{assert.equal(row.after.docBytes,row.after.dirtyBytes);assert.equal(row.after.target,'document.wbb');assert.equal(row.after.releases,0);assert.equal(row.after.blocks,1);}
  assert.equal(row.after.changed,decision==='accept'?1:0);
  assert.equal(row.after.a,'8');assert.equal(row.after.v,'12');
  assert.equal(row.after.focus,'projectActivity');
  await key('Tab');assert.equal((await state()).focus,'after');await key('Tab',true);assert.equal((await state()).focus,'projectActivity');
  row.events=await evalJS('return globalThis.eventEvidence;');assert(row.events.some(e=>e.type==='keydown'&&e.key==='Enter'&&e.trusted));assert(row.events.some(e=>e.type==='keydown'&&e.key==='Tab'&&e.trusted));
 }
}catch(e){failure=String(e);process.exitCode=1;console.error(e);if(sessionId){try{results.push({lastState:await state(),lastEvents:await evalJS('return globalThis.eventEvidence')});}catch{}}}
finally{await fs.writeFile('catalogue-real-document-manager-result.json',JSON.stringify({blob,displayBlob:shaBlob(display),projectBlob,capabilities,results,failure:failure??null,logs,verdict:failure?'UNPROVEN_OR_REFUTED':'PASS_CATALOGUE_REAL_DOCUMENT_MANAGER_SEPARATION'},null,2));if(sessionId)try{await cmd('DELETE','',undefined);}catch{}server.close();if(driver.exitCode===null)driver.kill();}
