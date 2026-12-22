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
function fixture(fixed){return `<!doctype html><meta charset="utf-8"><title>Neutral document chooser focus</title>
<button id="projectActivity">Démarrer une activité</button><button id="after">Après</button><div id="blocklyDiv" tabindex="0">Document fictif</div>
<script>
var runtimeProjectPending=false,supported=true,workspace={},manager=null,selected=0,diagnostics=0;
function documentRuntimeLocked(){return false}
function progressionProfiles(){return [{id:'inert-one',brief:{title:'Document fictif'}}]}
function updateRuntimeActions(){}
function isCancellation(){return false}
function diagnostic(){diagnostics++}
function fileState(){}
var WebeeBlocksProjectFiles={createStarterText(){selected++;throw Error('selection unexpected')}};
${render}\n${operation}\n${choose}\n${fixed?fixedBinding:oldBinding}
renderButtons();
var eventEvidence=[];
for(const name of ['keydown','keyup','keypress','click','focusin','cancel','close'])document.addEventListener(name,e=>eventEvidence.push({type:e.type,key:e.key||null,tag:e.target.tagName,id:e.target.id,text:e.target.tagName==='BUTTON'?e.target.textContent:null,trusted:e.isTrusted}),true);
</script>`}
const server=http.createServer((req,res)=>{if(!['/candidate','/baseline'].includes(req.url)){res.writeHead(404);res.end();return}res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(fixture(req.url==='/candidate'))});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const dir=await fs.mkdtemp(path.join(os.tmpdir(),'wb-neutral-focus-'));
const chrome=spawn('google-chrome',['--headless=new','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--disable-background-networking','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+dir,'about:blank'],{stdio:['ignore','ignore','pipe']});
let stderr='';chrome.stderr.on('data',d=>stderr+=d);
const pause=ms=>new Promise(r=>setTimeout(r,ms));
let socket,results=[];
try {
 let port;for(let i=0;i<100&&!port;i++){try{port=(await fs.readFile(path.join(dir,'DevToolsActivePort'),'utf8')).split('\n')[0]}catch{}if(!port){assert.equal(chrome.exitCode,null,'browser terminated '+stderr);await pause(100)}}
 assert(port,'Chrome debug port unavailable');
 const endpoint='http://127.0.0.1:'+port;
 const pages=await (await fetch(endpoint+'/json/list')).json();
 const page=pages.find(p=>p.type==='page');assert(page);
 socket=new WebSocket(page.webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true})});
 let seq=0,pending=new Map();
 socket.addEventListener('message',e=>{const message=JSON.parse(e.data);const waiter=pending.get(message.id);if(waiter){pending.delete(message.id);clearTimeout(waiter.timer);message.error?waiter.reject(new Error(JSON.stringify(message.error))):waiter.resolve(message.result)}});
 function cdp(method,params={}){return new Promise((resolve,reject)=>{const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout: '+method))},5000);pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}))})}
 async function evaluate(expression){const r=await cdp('Runtime.evaluate',{expression,returnByValue:true});assert(!r.exceptionDetails,JSON.stringify(r.exceptionDetails));return r.result.value}
 const state=()=>evaluate(`(()=>({url:location.pathname,focus:document.activeElement?.id||(document.activeElement?.tagName==='BUTTON'?document.activeElement.textContent.trim():document.activeElement?.tagName),focusTag:document.activeElement?.tagName,dialog:!!document.getElementById('activityChooser')?.open,inside:!!document.getElementById('activityChooser')?.contains(document.activeElement),disabled:document.getElementById('projectActivity')?.disabled,inert:document.getElementById('blocklyDiv')?.inert,pending:globalThis.runtimeProjectPending,selected:globalThis.selected,diagnostics:globalThis.diagnostics,document:document.getElementById('blocklyDiv')?.textContent}))()`);
 async function until(fn,label='state'){let error;for(let i=0;i<100;i++){try{const v=await fn();if(v)return v}catch(e){error=String(e)}await pause(50)}throw Error(label+' not reached; state='+JSON.stringify(await state())+'; events='+JSON.stringify(await evaluate('globalThis.eventEvidence||[]'))+'; last error='+error)}
 const keycodes={Tab:9,Enter:13,Escape:27};
 async function key(k,modifiers=0){const p={key:k,code:k,windowsVirtualKeyCode:keycodes[k],nativeVirtualKeyCode:keycodes[k],modifiers};const enter=k==='Enter';await cdp('Input.dispatchKeyEvent',{type:enter?'keyDown':'rawKeyDown',...p,...(enter?{text:'\r',unmodifiedText:'\r'}:{})});await cdp('Input.dispatchKeyEvent',{type:'keyUp',...p})}
 for(const kind of ['baseline','candidate'])for(const cancelPath of ['button','escape']){
   await cdp('Page.navigate',{url:'http://127.0.0.1:'+server.address().port+'/'+kind});
   await until(async()=>{let s=await state();return s.url==='/'+kind&&!s.pending&&s.selected===0&&s.document==='Document fictif'});
   await key('Tab');const before=await until(async()=>{let s=await state();return s.focus==='projectActivity'&&s});
   results.push({kind,cancelPath,phase:'before',before});
   await key('Enter');const during=await until(async()=>{const s=await state();return s.dialog&&s.inside&&s.pending&&s},'open after Enter');
   results.push({kind,cancelPath,phase:'during',during});
   assert(during.inert);assert.equal(during.disabled,true);
   if(cancelPath==='button'){await key('Tab');await until(async()=>{let s=await state();return s.focus==='Annuler'});await key('Enter')}else await key('Escape');
   const after=await until(async()=>{let s=await state();return !s.dialog&&!s.pending&&s});
   assert(!after.disabled&&!after.inert&&after.selected===0&&after.diagnostics===0&&after.document==='Document fictif');
   const restored=after.focus==='projectActivity';
   await key('Tab');const next=await state();await key('Tab',8);const back=await state();
   results.push({kind,cancelPath,phase:'complete',before,during,after,restored,next:next.focus,back:back.focus,events:await evaluate('eventEvidence')});
 }
 const baseline=results.filter(x=>x.kind==='baseline'&&x.phase==='complete');
 const candidate=results.filter(x=>x.kind==='candidate'&&x.phase==='complete');
 assert(baseline.length===2&&baseline.every(x=>!x.restored&&x.after.focus==='BODY'),'baseline did not reproduce');
 assert(candidate.length===2&&candidate.every(x=>x.restored&&x.next==='after'&&x.back==='projectActivity'),'candidate failed focus restoration');
 console.log(JSON.stringify({blob,candidateBlob,results,verdict:'FIXED_WITH_LOCKS_PRESERVED'},null,2));
 await fs.writeFile('neutral-focus-result.json',JSON.stringify({blob,candidateBlob,results},null,2));
} catch(e){console.error(e,stderr);process.exitCode=1;await fs.writeFile('neutral-focus-result.json',JSON.stringify({blob,candidateBlob,results,error:String(e),stderr},null,2))}finally{socket?.close();server.close();if(chrome.exitCode===null){chrome.kill();await Promise.race([new Promise(r=>chrome.once('exit',r)),pause(1500)])}await fs.rm(dir,{recursive:true,force:true}).catch(()=>{})}
