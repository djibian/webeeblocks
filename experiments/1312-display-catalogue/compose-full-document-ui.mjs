import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import {spawn,spawnSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const uiPath='plugins/robot_windows/blockly_v2/project_ui.js';
const shaBlob=s=>createHash('sha1').update('blob '+Buffer.byteLength(s)+'\0').update(s).digest('hex');
assert.equal(shaBlob(await fs.readFile(uiPath,'utf8')),'b841859990728671d1d8c2c8346f62c572585e60');
const contrast=spawnSync('git',['apply','--whitespace=error','-'],{input:"--- a/plugins/robot_windows/blockly_v2/project_ui.js\n+++ b/plugins/robot_windows/blockly_v2/project_ui.js\n@@ -175,6 +175,16 @@\n     }\n   }\n \n+  async function documentReplacement(button, name, action) {\n+    var restoreFocus = document.activeElement === button;\n+    await operation(name, action);\n+    // A modal can close while its trigger is disabled. Restore the original\n+    // keyboard focus only after the operation has unlocked it, and only if\n+    // the browser did not already place focus on a useful element.\n+    if (restoreFocus && !button.disabled &&\n+        document.activeElement === document.body && document.hasFocus()) button.focus();\n+  }\n+\n   function applyProfile(profile) {\n     runtimeProfile = profile;\n     document.getElementById('activityTitle').textContent = profile.brief.visible ? profile.brief.title : 'WebeeBlocks';\n@@ -421,9 +431,8 @@\n       });\n     });\n     var activityButton = document.getElementById('projectActivity');\n-    activityButton.addEventListener('click', async function() {\n-      var restoreFocus = document.activeElement === activityButton;\n-      await operation('activity', async function() {\n+    activityButton.addEventListener('click', function() {\n+      return documentReplacement(activityButton, 'activity', async function() {\n         var profile = await chooseActivityProfile();\n         if (!profile) return null;\n         var starterName = profile.id + '.wbb';\n@@ -433,18 +442,14 @@\n         markProjectChanged('Activité démarrée');\n         return result;\n       });\n-      // The modal closes while its trigger is disabled. Restore the original\n-      // keyboard focus only after the operation has unlocked it, and only if\n-      // the browser did not already place focus on a useful element.\n-      if (restoreFocus && !activityButton.disabled &&\n-          document.activeElement === document.body && document.hasFocus()) activityButton.focus();\n     });\n \n     // `manager.openTemplate()` remains the explicit external-template API used\n     // by compatibility/tests. The Start activity action above deliberately uses\n     // embedded starter bytes so it never opens the generic OS project picker.\n-    document.getElementById('projectOpen').addEventListener('click', function() {\n-      operation('open', async function() {\n+    var openButton = document.getElementById('projectOpen');\n+    openButton.addEventListener('click', function() {\n+      return documentReplacement(openButton, 'open', async function() {\n         if (typeof manager.openIntoCurrentActivity !== 'function')\n           throw new Error('Ouverture portable indisponible : vérifier la version du paquet');\n         var result = await manager.openIntoCurrentActivity();\n",encoding:'utf8'});
assert.equal(contrast.status,0,contrast.stderr);
const source=await fs.readFile(uiPath,'utf8');
const blob=shaBlob(source);
assert.equal(blob,'ca9ecffa0472de79fb4bd3f69ce08d032f57b44d');
const display=await fs.readFile('experiments/1312-display-catalogue/index.html','utf8');
assert.equal(shaBlob(display),'5bf8667a742fee1ddccf87b5b912e538a16409b5');
const projectSource=await fs.readFile('plugins/robot_windows/blockly/webeeblocks/project_files.js','utf8');
const projectBlob=createHash('sha1').update('blob '+Buffer.byteLength(projectSource)+'\0').update(projectSource).digest('hex');
assert.equal(projectBlob,'9618d9c26e34e4fd580de3d3d060904370e62112');
const blocklyRoot='plugins/robot_windows/blockly_v2/node_modules/blockly/';
const assets=new Map([['/blockly.js',await fs.readFile(blocklyRoot+'blockly_compressed.js')],['/blocks.js',await fs.readFile(blocklyRoot+'blocks_compressed.js')],['/messages.js',await fs.readFile(blocklyRoot+'msg/en.js')],['/project-files.js',projectSource],['/project-ui.js',source]]);
function fixture(){
 const documentPart='<section aria-label="Document numérique fictif"><h2 id="activityTitle"></h2><p id="activityGoal"></p><button id="projectActivity" disabled>Démarrer une activité</button><button id="projectOpen" disabled>Ouvrir</button><button id="projectSaveAs" disabled>Enregistrer sous</button><button id="projectSave" disabled>Enregistrer</button><div id="projectFileState" role="status"></div><div id="blocklyDiv" tabindex="0">Document numérique fictif</div></section><script src="/blockly.js"></script><script src="/blocks.js"></script><script src="/messages.js"></script><script src="/project-files.js"></script><script>\n'
 +'var runtimeProjectPending=false,workspace=new Blockly.Workspace(),manager=null,selected=0,diagnostics=0,changed=0,writes=0,ready=false,opens=0,saves=0,stored=null;\n'
 +'var runtimeProfile={id:"progression-neutral-number-v1",world:"neutral-document",brief:{visible:true,title:"Choisir ce document",goal:"Nombre neutre"},parameterBounds:{math_number:{NUM:{min:0,max:100}}}}; var profileFieldOptions={setProfile(){},applyWorkspace(){}};function buildToolbox(){return {}} function updateRuntimeActions(){} var runtimeDebug={clearBreakpoints(){changed++}};\n'
 +'var block=workspace.newBlock("math_number");block.setFieldValue("1","NUM");var api=WebeeBlocksProjectFiles;var starter=api.createStarterText;api.createStarterText=function(id){selected++;return starter(id)};var WebeeBlocksActivities={DOCUMENT:{activities:[runtimeProfile]},PROJECT_DOCUMENT:{activities:[runtimeProfile]},BLOCK_CATALOG:{}};var WebeeBlocksActivityProfiles={resolveById(doc,id){if(id!==runtimeProfile.id)throw Error("unknown neutral profile");return runtimeProfile}};var WebeeBlocksSemanticAst={compileWorkspace(){return {semantics:api.SEMANTICS}}};var WebeeBlocksActivityContract={preflightWorkspace(p,w){if(w.getAllBlocks(false).some(b=>b.type!=="math_number"))throw Error("non-neutral block")},applyFieldBounds(){},preflightAst(){}};\n'
 +'var handle={name:"document.wbb",async createWritable(){var pending=null;return {async write(t){pending=t},async close(){if(typeof pending!=="string")throw Error("no bytes");stored=pending;writes++},async abort(){pending=null}}},async getFile(){return new File([stored],"document.wbb",{type:"application/json"})}};window.showSaveFilePicker=async()=>{saves++;return handle};window.showOpenFilePicker=async()=>{opens++;return [handle]};\n'
 +'var savedBytes=null,dirtyBytes=null;window.addEventListener("webeeblocks-project-file-diagnostic",()=>diagnostics++);window.addEventListener("webeeblocks-project-files-ready",()=>{manager=window.WebeeBlocksProjectManager;manager.saveAs("document.wbb").then(()=>{savedBytes=manager.encodeCurrent();block.setFieldValue("7","NUM");dirtyBytes=manager.encodeCurrent();ready=true;})});\n'
 +'var eventEvidence=[];for(const name of ["keydown","keyup","keypress","click","focusin","cancel","close"])document.addEventListener(name,e=>eventEvidence.push({type:e.type,key:e.key||null,tag:e.target.tagName,id:e.target.id,text:e.target.tagName==="BUTTON"?e.target.textContent:null,trusted:e.isTrusted}),true);\n</script><script src="/project-ui.js"></script>';return display.replace('</body>',documentPart+'</body>');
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
const state=()=>evalJS("return {a:document.getElementById('activity').value,v:document.getElementById('variant').value,url:location.pathname, focus:document.activeElement?.id||(document.activeElement?.tagName==='BUTTON'?document.activeElement.textContent.trim():document.activeElement?.tagName), hasFocus:document.hasFocus(), dialog:!!document.getElementById('activityChooser')?.open,inside:!!document.getElementById('activityChooser')?.contains(document.activeElement),disabled:document.getElementById('projectActivity')?.disabled,inert:document.getElementById('blocklyDiv')?.inert,pending:globalThis.runtimeProjectPending,selected:globalThis.selected,diagnostics:globalThis.diagnostics,fileState:document.getElementById('projectFileState')?.textContent,changed:globalThis.changed,writes:globalThis.writes,documentReady:globalThis.ready,docBytes:globalThis.ready?manager.encodeCurrent():null,dirtyBytes:globalThis.dirtyBytes,savedBytes:globalThis.savedBytes,target:globalThis.ready?manager.currentName():null,opens:globalThis.opens,saves:globalThis.saves,stored:globalThis.stored,blocks:globalThis.ready?workspace.getAllBlocks(false).length:null};");
async function until(pred,label){for(let i=0;i<100;i++){const s=await state();if(pred(s))return s;await pause(50)}throw Error(label+' '+JSON.stringify(await state()));}
const keys={Tab:'\uE004',Enter:'\uE007',Escape:'\uE00C',Shift:'\uE008',End:'\uE010'};
async function key(k,shift=false){const down=value=>({type:'keyDown',value}),up=value=>({type:'keyUp',value});const actions=[...(shift?[down(keys.Shift)]:[]),down(keys[k]),up(keys[k]),...(shift?[up(keys.Shift)]:[])];await cmd('POST','/actions',{actions:[{type:'key',id:'keyboard',actions}]});}
async function alertText(){for(let i=0;i<50;i++){try{return await cmd('GET','/alert/text')}catch(e){if(e.wdCode!=='no such alert')throw e;await pause(100)}}throw Error('native confirmation not observed')}
try{
 for(let i=0;i<100&&!endpoint;i++){if(spawnError||driver.exitCode!==null)throw Error('geckodriver unavailable: '+(spawnError||logs));const m=logs.match(/Listening on 127\.0\.0\.1:(\d+)/);if(m)endpoint='http://127.0.0.1:'+m[1];else await pause(100);}
 assert(endpoint,'geckodriver never became ready: '+logs);
 const session=await wd('POST','/session',{capabilities:{alwaysMatch:{browserName:'firefox',unhandledPromptBehavior:'ignore','moz:firefoxOptions':{args:['-headless']}}}});sessionId=session.sessionId;capabilities=session.capabilities;assert.equal(capabilities.browserName,'firefox');assert(capabilities.browserVersion);assert.equal(capabilities.unhandledPromptBehavior,'ignore');
 for(const decision of ['chooser-cancel','dismiss','accept','open-dismiss','open-accept']){
  const row={decision};results.push(row);
  await cmd('POST','/url',{url:'http://127.0.0.1:'+server.address().port+'/document'});
  await until(s=>s.url==='/document'&&!s.pending&&s.selected===0&&s.documentReady&&s.docBytes===s.dirtyBytes&&s.dirtyBytes!==s.savedBytes&&s.target==='document.wbb'&&s.hasFocus&&s.a===''&&s.v==='','initial fixture');
  await key('Tab');assert.equal((await state()).focus,'activity');
  await key('End');row.catalogueActivity=await until(s=>s.a==='8'&&s.v==='','activity choice');
  await key('Tab');assert.equal((await state()).focus,'variant');
  await key('End');row.catalogueVariant=await until(s=>s.a==='8'&&s.v==='12','variant choice');
  assert.equal(row.catalogueVariant.docBytes,row.catalogueVariant.dirtyBytes);assert.equal(row.catalogueVariant.target,'document.wbb');assert.equal(row.catalogueVariant.selected,0);assert.equal(row.catalogueVariant.writes,1);assert.equal(row.catalogueVariant.opens,0);assert.equal(row.catalogueVariant.saves,1);assert.equal(row.catalogueVariant.changed,0);
  await key('Tab');row.before=await until(s=>s.focus==='projectActivity','document button');
  if(decision.startsWith('open-')){
   await key('Tab');assert.equal((await state()).focus,'projectOpen');
   try{await key('Enter')}catch(e){if(e.wdCode!=='unexpected alert open')throw e;}
   row.prompt=await alertText();assert.equal(row.prompt,'Le projet contient des modifications non enregistrées. Continuer sans les enregistrer ?');
   await cmd('POST','/alert/'+decision.substring(5),{});
  }else{
   await key('Enter');row.during=await until(s=>s.dialog&&s.inside&&s.pending,'dialog open');assert(row.during.inert&&row.during.disabled);
   if(decision==='chooser-cancel')await key('Escape');
   else{
    await until(s=>s.focus==='Choisir ce document','keyboard chooser starter');
    try{await key('Enter')}catch(e){if(e.wdCode!=='unexpected alert open')throw e;}
    row.prompt=await alertText();assert.equal(row.prompt,'Le projet contient des modifications non enregistrées. Continuer sans les enregistrer ?');
    await cmd('POST','/alert/'+decision,{});
   }
  }
  row.after=await until(s=>!s.dialog&&!s.pending,'document operation closed');
  assert(!row.after.disabled&&!row.after.inert&&row.after.diagnostics===0&&row.after.writes===1&&row.after.hasFocus);
  assert.equal(row.after.selected,decision==='dismiss'||decision==='accept'?1:0);
  assert.equal(row.after.opens,decision.startsWith('open-')?1:0);assert.equal(row.after.saves,1);
  assert.equal(row.after.stored,row.after.savedBytes);
  if(decision==='accept'){assert.match(row.after.fileState,/^Activité : Choisir ce document/);assert.equal(row.after.blocks,0);assert.equal(row.after.target,null);assert.notEqual(row.after.docBytes,row.after.dirtyBytes);}
  else if(decision==='open-accept'){assert.equal(row.after.fileState,'Projet : document.wbb');assert.equal(row.after.blocks,1);assert.equal(row.after.target,'document.wbb');assert.equal(row.after.docBytes,row.after.savedBytes);}
  else{assert.equal(row.after.docBytes,row.after.dirtyBytes);assert.equal(row.after.target,'document.wbb');assert.equal(row.after.blocks,1);}
  assert.equal(row.after.changed,decision==='accept'||decision==='open-accept'?1:0,'actual private markProjectChanged clears breakpoints after accepted document replacement only');
  assert.equal(row.after.a,'8');assert.equal(row.after.v,'12');
  if(!decision.startsWith('open-')){assert.equal(row.after.focus,'projectActivity');await key('Tab');assert.equal((await state()).focus,'projectOpen');await key('Tab',true);assert.equal((await state()).focus,'projectActivity');}else{assert.equal(row.after.focus,'projectOpen','Open confirmation must retain the keyboard entry point when no other element has focus');await key('Tab');assert.equal((await state()).focus,'projectSaveAs');await key('Tab',true);assert.equal((await state()).focus,'projectOpen');}
  row.events=await evalJS('return globalThis.eventEvidence;');assert(row.events.some(e=>e.type==='keydown'&&e.key==='Enter'&&e.trusted));assert(row.events.some(e=>e.type==='keydown'&&e.key==='Tab'&&e.trusted));
 }
}catch(e){failure=String(e);process.exitCode=1;console.error(e);if(sessionId){try{results.push({lastState:await state(),lastEvents:await evalJS('return globalThis.eventEvidence')});}catch{}}}
finally{await fs.writeFile('catalogue-full-document-ui-result.json',JSON.stringify({blob,displayBlob:shaBlob(display),projectBlob,capabilities,results,failure:failure??null,logs,verdict:failure?'UNPROVEN_OR_REFUTED':'PASS_CATALOGUE_FULL_DOCUMENT_UI_SEPARATION'},null,2));if(sessionId)try{await cmd('DELETE','',undefined);}catch{}server.close();if(driver.exitCode===null)driver.kill();}
