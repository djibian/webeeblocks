import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const source=await fs.readFile('plugins/robot_windows/blockly_v2/project_ui.js','utf8');
const blob=createHash('sha1').update('blob '+Buffer.byteLength(source)+'\0').update(source).digest('hex');
assert.equal(blob,'70ed125ed85dc993cc885396dff35dca98e37819');
function extract(a,b){const start=source.indexOf(a),end=source.indexOf(b,start+1);assert(start>=0&&end>start);return source.slice(start,end)}
const render=extract('  function renderButtons()','  function setRuntimeLocked');
const operation=extract('  async function operation(','  function applyProfile');
const choose=extract('  function chooseActivityProfile()','  function bindProjectButtons');
const oldBinding="    document.getElementById('projectActivity').addEventListener('click', function() {\n      operation('activity', async function() {\n        var profile = await chooseActivityProfile();\n        if (!profile) return null;\n        var starterName = profile.id + '.wbb';\n        var starterText = WebeeBlocksProjectFiles.createStarterText(profile.id);\n        var result = await manager.openTemplateText(starterName, starterText);\n        fileState('Activité : ' + profile.brief.title + ' — utilisez Enregistrer sous pour votre travail', false);\n        markProjectChanged('Activité démarrée');\n        return result;\n      });\n    });";
const fixedBinding="    var activityButton = document.getElementById('projectActivity');\n    activityButton.addEventListener('click', async function() {\n      var restoreFocus = document.activeElement === activityButton;\n      var cancelled = false;\n      await operation('activity', async function() {\n        var profile = await chooseActivityProfile();\n        if (!profile) { cancelled = true; return null; }\n        var starterName = profile.id + '.wbb';\n        var starterText = WebeeBlocksProjectFiles.createStarterText(profile.id);\n        var result = await manager.openTemplateText(starterName, starterText);\n        fileState('Activité : ' + profile.brief.title + ' — utilisez Enregistrer sous pour votre travail', false);\n        markProjectChanged('Activité démarrée');\n        return result;\n      });\n      // The modal closes while its trigger is disabled. Restore the original\n      // keyboard focus only after the operation has unlocked it, and only if\n      // the browser did not already place focus on a useful element.\n      if (cancelled && restoreFocus && !activityButton.disabled &&\n          document.activeElement === document.body && document.hasFocus()) activityButton.focus();\n    });";
assert.equal(source.split(oldBinding).length,2);
const candidateSource=source.replace(oldBinding,fixedBinding);
const candidateBlob=createHash('sha1').update('blob '+Buffer.byteLength(candidateSource)+'\0').update(candidateSource).digest('hex');
assert.equal(candidateBlob,'d7acc7d82bce71cf7515ea33292fb995f1abb822');
const exactBlob=candidateBlob;
const repairedBinding=fixedBinding.replace('      var cancelled = false;\n','').replace('if (!profile) { cancelled = true; return null; }','if (!profile) return null;').replace('if (cancelled && restoreFocus &&','if (restoreFocus &&');
assert.notEqual(repairedBinding,fixedBinding);const repairedSource=candidateSource.replace(fixedBinding,repairedBinding);const repairedBlob=createHash('sha1').update('blob '+Buffer.byteLength(repairedSource)+'\0').update(repairedSource).digest('hex');
const projectSource=await fs.readFile('plugins/robot_windows/blockly/webeeblocks/project_files.js','utf8');
const projectBlob=createHash('sha1').update('blob '+Buffer.byteLength(projectSource)+'\0').update(projectSource).digest('hex');
assert.equal(projectBlob,'9618d9c26e34e4fd580de3d3d060904370e62112');
const consentStart=projectSource.indexOf('    function requireReplacementConsent()'),consentEnd=projectSource.indexOf('    function sameTarget(',consentStart);
assert(consentStart>=0&&consentEnd>consentStart);const consent=projectSource.slice(consentStart,consentEnd);
const callMarker='confirmDiscard: WebeeBlocksActivities.PROJECT_DOCUMENT ? ',callStart=candidateSource.indexOf(callMarker)+callMarker.length,callEnd=candidateSource.indexOf(' : undefined,\n        transport:',callStart);
assert(callStart>=callMarker.length&&callEnd>callStart);const callback=candidateSource.slice(callStart,callEnd);
function fixture(repaired){return '<!doctype html><meta charset="utf-8"><title>Neutral document consent</title><button id="projectActivity">Démarrer une activité</button><button id="after">Après</button><div id="blocklyDiv" tabindex="0">Document fictif</div><script>\n'
+'var runtimeProjectPending=false,supported=true,workspace={},manager=null,selected=0,diagnostics=0,changed=0,writes=0;\n'
+'function documentRuntimeLocked(){return false} function progressionProfiles(){return [{id:"inert-one",brief:{title:"Choisir ce document"}}]} function updateRuntimeActions(){} function isCancellation(error){return error?.name==="AbortError"} function diagnostic(){diagnostics++} function fileState(){} function markProjectChanged(){changed++}\n'
+'var cleanBytes="Document initial"; function currentBytes(){return document.getElementById("blocklyDiv").textContent} var options={confirmDiscard:'+callback+'};\n'+consent
+'var WebeeBlocksProjectFiles={createStarterText(){selected++;return "Document de remplacement"}};manager={async openTemplateText(name,text){requireReplacementConsent();document.getElementById("blocklyDiv").textContent=text;cleanBytes=text;return {name}}};\n'
 +render+'\n'+operation+'\n'+choose+'\n'+(repaired?repairedBinding:fixedBinding)+'\nrenderButtons();\n'
+'var eventEvidence=[];for(const name of ["keydown","keyup","keypress","click","focusin","cancel","close"])document.addEventListener(name,e=>eventEvidence.push({type:e.type,key:e.key||null,tag:e.target.tagName,id:e.target.id,text:e.target.tagName==="BUTTON"?e.target.textContent:null,trusted:e.isTrusted}),true);\n</script>'}
const server=http.createServer((req,res)=>{if(!['/document','/repaired'].includes(req.url)){res.writeHead(404);res.end();return}res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(fixture(req.url==='/repaired'))});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const driver=spawn('geckodriver',['--host','127.0.0.1','--port','0'],{stdio:['ignore','pipe','pipe']});
let logs='',spawnError,sessionId,endpoint,capabilities,results=[],failure;
for(const stream of [driver.stdout,driver.stderr])stream.on('data',d=>logs+=d);
driver.on('error',e=>spawnError=e);
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function wd(method,route,body){const r=await fetch(endpoint+route,{method,...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),signal:AbortSignal.timeout(60000)});const j=await r.json();if(!r.ok||j.value?.error){const e=Error(JSON.stringify(j));e.wdCode=j.value?.error;throw e;}return j.value;}
const cmd=(method,route,body)=>wd(method,'/session/'+sessionId+route,body);
const evalJS=script=>cmd('POST','/execute/sync',{script,args:[]});
const state=()=>evalJS("return {url:location.pathname, focus:document.activeElement?.id||(document.activeElement?.tagName==='BUTTON'?document.activeElement.textContent.trim():document.activeElement?.tagName), hasFocus:document.hasFocus(), dialog:!!document.getElementById('activityChooser')?.open,inside:!!document.getElementById('activityChooser')?.contains(document.activeElement),disabled:document.getElementById('projectActivity')?.disabled,inert:document.getElementById('blocklyDiv')?.inert,pending:globalThis.runtimeProjectPending,selected:globalThis.selected,diagnostics:globalThis.diagnostics,changed:globalThis.changed,writes:globalThis.writes,document:document.getElementById('blocklyDiv')?.textContent};");
async function until(pred,label){for(let i=0;i<100;i++){const s=await state();if(pred(s))return s;await pause(50)}throw Error(label+' '+JSON.stringify(await state()));}
const keys={Tab:'\uE004',Enter:'\uE007',Escape:'\uE00C',Shift:'\uE008'};
async function key(k,shift=false){const down=value=>({type:'keyDown',value}),up=value=>({type:'keyUp',value});const actions=[...(shift?[down(keys.Shift)]:[]),down(keys[k]),up(keys[k]),...(shift?[up(keys.Shift)]:[])];await cmd('POST','/actions',{actions:[{type:'key',id:'keyboard',actions}]});}
async function alertText(){for(let i=0;i<50;i++){try{return await cmd('GET','/alert/text')}catch(e){if(e.wdCode!=='no such alert')throw e;await pause(100)}}throw Error('native confirmation not observed')}
try{
 for(let i=0;i<100&&!endpoint;i++){if(spawnError||driver.exitCode!==null)throw Error('geckodriver unavailable: '+(spawnError||logs));const m=logs.match(/Listening on 127\.0\.0\.1:(\d+)/);if(m)endpoint='http://127.0.0.1:'+m[1];else await pause(100);}
 assert(endpoint,'geckodriver never became ready: '+logs);
 const session=await wd('POST','/session',{capabilities:{alwaysMatch:{browserName:'firefox',unhandledPromptBehavior:'ignore','moz:firefoxOptions':{args:['-headless']}}}});sessionId=session.sessionId;capabilities=session.capabilities;assert.equal(capabilities.browserName,'firefox');assert(capabilities.browserVersion);assert.equal(capabilities.unhandledPromptBehavior,'ignore');
 for(const kind of ['document','repaired'])for(const decision of ['chooser-cancel','dismiss','accept']){
  const row={kind,decision};results.push(row);
  await cmd('POST','/url',{url:'http://127.0.0.1:'+server.address().port+'/'+kind});
  await until(s=>s.url==='/'+kind&&!s.pending&&s.selected===0&&s.document==='Document fictif'&&s.hasFocus,'initial fixture');
  await key('Tab');row.before=await until(s=>s.focus==='projectActivity','initial tab');
  await key('Enter');row.during=await until(s=>s.dialog&&s.inside&&s.pending,'dialog open');assert(row.during.inert&&row.during.disabled);
  if(decision==='chooser-cancel'){await key('Escape');}
  else{
   await until(s=>s.focus==='Choisir ce document','keyboard chooser starter');
   try{await key('Enter')}catch(e){if(e.wdCode!=='unexpected alert open')throw e;}
   row.prompt=await alertText();assert.equal(row.prompt,'Le projet contient des modifications non enregistrées. Continuer sans les enregistrer ?');
   await cmd('POST','/alert/'+decision,{});
  }
  row.after=await until(s=>!s.dialog&&!s.pending,'dialog closed');
  assert(!row.after.disabled&&!row.after.inert&&row.after.diagnostics===0&&row.after.writes===0&&row.after.hasFocus);
  assert.equal(row.after.selected,decision==='chooser-cancel'?0:1);
  assert.equal(row.after.document,decision==='accept'?'Document de remplacement':'Document fictif');
  assert.equal(row.after.changed,decision==='accept'?1:0);
  await key('Tab');row.next=(await state()).focus;await key('Tab',true);row.back=(await state()).focus;
  row.events=await evalJS('return globalThis.eventEvidence;');assert(row.events.some(e=>e.type==='keydown'&&e.key==='Enter'&&e.trusted));assert(row.events.some(e=>e.type==='keydown'&&e.key==='Tab'&&e.trusted));if(decision!=='chooser-cancel')assert(row.events.some(e=>e.type==='click'&&e.text==='Choisir ce document'&&e.trusted));
  if(decision==='chooser-cancel'||kind==='repaired'){assert.equal(row.after.focus,'projectActivity');assert.equal(row.next,'after');assert.equal(row.back,'projectActivity');}
 }
}catch(e){failure=String(e);process.exitCode=1;console.error(e);if(sessionId){try{results.push({lastState:await state(),lastEvents:await evalJS('return globalThis.eventEvidence')});}catch{}}}
finally{await fs.writeFile('neutral-focus-result.json',JSON.stringify({blob,candidateBlob,exactBlob,repairedBlob,projectBlob,capabilities,results,failure:failure??null,logs,verdict:failure?'UNPROVEN_OR_REFUTED':'NATIVE_CONFIRM_DOCUMENT_OUTCOMES_OBSERVED'},null,2));if(sessionId)try{await cmd('DELETE','',undefined);}catch{}server.close();if(driver.exitCode===null)driver.kill();}
