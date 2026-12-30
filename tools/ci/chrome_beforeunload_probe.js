/* Private Linux CI profile only. Observe actual browser dialogs, never
 * synthesize beforeunload or write the pupil's document. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

async function observe(profile, origin, mode, evidence) {
  assert.equal(process.env.GITHUB_ACTIONS, 'true');
  assert.match(profile, /^\/tmp\/wbb-context-native-[^/]+\/chrome-profile$/);
  assert.match(origin, /^http:\/\/localhost:[0-9]+$/);
  assert(['reload','close','reauthorize','save-as'].includes(mode));
  const [port] = fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').trim().split('\n');
  assert.match(port,/^[0-9]+$/);
  const pages = await (await fetch('http://127.0.0.1:'+port+'/json/list',
    {signal:AbortSignal.timeout(5000)})).json();
  const subjects = pages.filter(p=>p.type==='page' && p.url.startsWith(origin+'/robot_windows/grand_prix_route_v2/'));
  assert.equal(subjects.length,1);
  const page=subjects[0];
  assert.equal(page.webSocketDebuggerUrl,'ws://127.0.0.1:'+port+'/devtools/page/'+page.id);
  const ws=new WebSocket(page.webSocketDebuggerUrl), pending=new Map(), dialogs=[];
  let next=0, fatal=null, opened=false;
  const record=(event,data={})=>fs.appendFileSync(evidence,JSON.stringify({event,...data})+'\n');
  ws.addEventListener('message', e=>{
    const msg=JSON.parse(e.data);
    if(msg.id && pending.has(msg.id)){
      const resolve=pending.get(msg.id);pending.delete(msg.id);resolve(msg);
    } else if(msg.method==='Page.javascriptDialogOpening') dialogs.push(msg.params);
  });
  ws.addEventListener('error',()=>{fatal=Error('CDP connection failed');});
  ws.addEventListener('open',()=>{opened=true;});
  const until=async (condition,ms)=>{
    const deadline=Date.now()+ms;
    while(Date.now()<deadline){
      if(fatal) throw fatal;
      const result=condition();if(result)return result;
      await new Promise(r=>setTimeout(r,25));
    }
    throw Error('native dialog observation timeout');
  };
  async function command(method,params={}){
    const id=++next;
    let result;
    pending.set(id,msg=>{result=msg;});
    ws.send(JSON.stringify({id,method,params}));
    const response=await until(()=>result,5000);
    if(response.error) throw Error(JSON.stringify(response.error));
    return response.result;
  }
  async function decision(accept,timeout){
    const dialog=await until(()=>dialogs.shift(),timeout);
    assert.equal(dialog.type,'beforeunload');
    assert(dialog.url.startsWith(origin+'/robot_windows/grand_prix_route_v2/'));
    record('dialog',{type:dialog.type,url:dialog.url,accept});
    await command('Page.handleJavaScriptDialog',{accept});
    record('decision',{accept});
  }
  try{
    await until(()=>opened,5000);
    if(mode==='reauthorize'||mode==='save-as'){
      // Read only the fixture's local witness after the host outcome. It may
      // be partial or absent. No Page.enable, input, permission or userGesture.
      const result=await command('Runtime.evaluate',{returnByValue:true,
        expression:mode==='reauthorize'?'window.__ciChromeReauthorize ?? null':'window.__ciChromeSaveAs ?? null'});
      assert(!result.exceptionDetails);
      record(mode,{value:result.result.value});
      return;
    }
    await command('Page.enable');
    record('ready',{mode});
    if(mode==='reload'){
      // The host arms the response only after the actual RELOAD_DIRTY event.
      await until(()=>fs.existsSync(evidence+'.armed'),60000);
      await decision(true,10000);
    } else {
      await decision(false,10000);
      const result=await command('Runtime.evaluate',{returnByValue:true,expression:
        "(()=>{const m=window.WebeeBlocksProjectManager,c=window.WebeeBlocksClassroomContexts;"+
        "return {bytes:m.encodeCurrent(),clean:JSON.parse(sessionStorage.getItem(c.storageKey+'-draft')).clean,name:m.currentName(),"+
        "target:m.hasCurrentTarget(),binding:history.state?.[c.storageKey+'-target']?.id,"+
        "running:window.runtimeRunning,safetyUnknown:window.runtimeSafetyUnknown};})()"});
      assert(!result.exceptionDetails);
      record('retained',{value:result.result.value});
      await until(()=>fs.existsSync(evidence+'.armed'),10000);
      // A closing target may disconnect CDP before the response returns.
      // Host independently requires actual window destruction after consent.
      const dialog=await until(()=>dialogs.shift(),10000);
      assert.equal(dialog.type,'beforeunload');
      assert(dialog.url.startsWith(origin+'/robot_windows/grand_prix_route_v2/'));
      record('dialog',{type:dialog.type,url:dialog.url,accept:true});
      ws.send(JSON.stringify({id:++next,method:'Page.handleJavaScriptDialog',params:{accept:true}}));
      record('accept-sent');
    }
  } finally {ws.close();}
}
observe(...process.argv.slice(2)).catch(error=>{console.error(error);process.exitCode=1;});
