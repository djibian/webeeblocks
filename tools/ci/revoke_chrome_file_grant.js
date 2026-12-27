/* Native Chromium settings stimulus, only in the disposable integrated CI
 * profile. No product-page evaluation, permission override, or global reset.
 * Reuse the runner's already installed Node 22 WebSocket and fetch. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

async function revoke(profile, origin, target) {
  assert.equal(process.env.GITHUB_ACTIONS, 'true');
  assert.match(profile, /^\/tmp\/wbb-context-native-[^/]+\/chrome-profile$/);
  assert.match(origin, /^http:\/\/localhost:[0-9]+$/);
  assert.equal(path.basename(target), 'chrome-reload.wbb');
  assert.equal(path.dirname(target), '/workspace/ci-artifacts/runtime-v2-project-files/classroom-context');
  const [port] = fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').trim().split('\n');
  assert.match(port, /^[0-9]+$/);
  const base = 'http://127.0.0.1:' + port;
  const request = async (suffix, method = 'GET') => {
    const response = await fetch(base + suffix, {method, signal: AbortSignal.timeout(5000)});
    assert(response.ok, suffix + ': HTTP ' + response.status);
    return response;
  };
  const pages = await (await request('/json/list')).json();
  assert.equal(pages.filter(p => p.type === 'page' &&
    p.url.startsWith(origin + '/robot_windows/grand_prix_route_v2/')).length, 1,
    'unique subject page in private Chrome instance required');
  const settings = await (await request('/json/new?chrome://settings/content/filesystem', 'PUT')).json();
  assert.match(settings.id, /^[A-Fa-f0-9]+$/);
  let ws;
  try {
    assert.equal(settings.webSocketDebuggerUrl, 'ws://127.0.0.1:' + port + '/devtools/page/' + settings.id);
    ws = new WebSocket(settings.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error('CDP connection timeout')), 5000);
      ws.addEventListener('open', () => {clearTimeout(timer); resolve();}, {once:true});
      ws.addEventListener('error', () => {clearTimeout(timer); reject(Error('CDP connection failed'));}, {once:true});
    });
    let next = 0;
    async function evaluate(expression) {
      const id = ++next;
      return new Promise((resolve, reject) => {
        function finish(error, value) {
          clearTimeout(timer);
          ws.removeEventListener('message', onMessage);
          if(error) reject(error); else resolve(value);
        }
        const onMessage = event => {
          const message = JSON.parse(event.data);
          if(message.id !== id) return;
          const result = message.result;
          if(message.error || !result || result.exceptionDetails)
            finish(Error(JSON.stringify(message)));
          else finish(null, result.result.value);
        };
        const timer = setTimeout(() => finish(Error('CDP evaluation timeout')), 8000);
        ws.addEventListener('message', onMessage);
        ws.send(JSON.stringify({id, method:'Runtime.evaluate', params:{
          expression, awaitPromise:true, returnByValue:true}}));
      });
    }
    // Navigation to WebUI can replace the initial about:blank execution
    // context. Retry only this read-only readiness observation, never revoke.
    let ready = false;
    const deadline = Date.now()+5000;
    while(!ready && Date.now()<deadline) {
      try {
        ready = await evaluate("location.protocol==='chrome:' && location.host==='settings' && "+
          "document.readyState==='complete' && typeof chrome.send==='function'");
      } catch(error) {
        if(!/context|navigat/i.test(String(error))) throw error;
      }
      if(!ready) await new Promise(r=>setTimeout(r,50));
    }
    assert.equal(ready,true,'native settings page readiness not established');
    const value = await evaluate(`(async () => {
      const limit = Date.now()+5000;
      const {sendWithPromise} = await import('chrome://resources/js/cr.js');
      const origin = ${JSON.stringify(origin)}, target = ${JSON.stringify(target)};
      const get = () => sendWithPromise('getFileSystemGrants');
      const exact = rows => rows.filter(row => new URL(row.origin).origin === origin)
        .flatMap(row => row.editGrants.filter(grant => !grant.isDirectory && grant.filePath===target));
      const before = await get();
      if(exact(before).length!==1) throw Error('exact writable grant not listed: '+JSON.stringify(before));
      chrome.send('revokeFileSystemGrant',[origin,target]);
      let after;
      do {
        after=await get();
        if(!exact(after).length) return {origin,target,beforeCount:1,afterCount:0};
        await new Promise(r=>setTimeout(r,50));
      } while(Date.now()<limit);
      throw Error('native grant did not disappear');
    })()`);
    assert.deepEqual(value,{origin,target,beforeCount:1,afterCount:0});
    console.log(JSON.stringify(value));
  } finally {
    if(ws) ws.close();
    await request('/json/close/' + settings.id);
  }
}

if(require.main === module) {
  revoke(...process.argv.slice(2)).catch(error => {console.error(error); process.exitCode=1;});
}
