// Passive IPC/input observation for a disposable neutral Chrome profile.
// No Runtime.evaluate, Input, permission, gesture, or policy command.
'use strict';
const fs = require('node:fs');
const [profile, dest] = process.argv.slice(2);
(async () => {
  const port = fs.readFileSync(profile + '/DevToolsActivePort', 'utf8').split('\n')[0];
  const version = await (await fetch('http://127.0.0.1:' + port + '/json/version')).json();
  const socket = new WebSocket(version.webSocketDebuggerUrl);
  const pending = new Map(), events = [], counts = {};
  let id = 0, total = 0, truncated = false, completeResolve;
  const complete = new Promise(resolve => { completeResolve = resolve; });
  function bounded(promise, ms, message) {
    let timer;
    return Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(Error(message)), ms);
    })]).finally(() => clearTimeout(timer));
  }
  function call(method, params = {}) {
    return bounded(new Promise((resolve, reject) => {
      const current = ++id;
      pending.set(current, {resolve, reject});
      socket.send(JSON.stringify({id: current, method, params}));
    }), 10000, method + ' timeout');
  }
  socket.addEventListener('message', e => {
    const m = JSON.parse(e.data);
    if (m.id) {
      const request = pending.get(m.id);
      if (request) {
        pending.delete(m.id);
        if (m.error) request.reject(Error(JSON.stringify(m.error)));
        else request.resolve(m.result);
      }
    } else if (m.method === 'Tracing.dataCollected') {
      for (const event of m.params.value) {
        total++;
        const relevant = event.ph === 'M' ||
          /BroadcastChannel|UserActivation|ChooseEntries|FileSystemAccess|ForwardKeyboardEvent|LocalFrameHost|input.*Event/i.test(
            event.name + ' ' + JSON.stringify(event.args || {}));
        if (!relevant) continue;
        counts[event.name] = (counts[event.name] || 0) + 1;
        if (events.length < 40000) events.push(event);
        else truncated = true;
      }
    } else if (m.method === 'Tracing.tracingComplete') {
      completeResolve(m.params);
    }
  });
  await bounded(new Promise((resolve,reject) => {
    socket.addEventListener('open', resolve, {once:true});
    socket.addEventListener('error', reject, {once:true});
  }), 5000, 'trace socket open timeout');
  try {
    await call('Tracing.start', {transferMode:'ReportEvents',
      traceConfig:{recordMode:'recordUntilFull',includedCategories:['mojom','input','toplevel'] }});
    fs.writeFileSync(dest + '/ipc-trace-ready', 'started\n');
    await new Promise(resolve => { process.stdin.once('data', resolve); process.stdin.resume(); });
    await call('Tracing.end');
    const end = await bounded(complete, 20000, 'trace completion timeout');
    fs.writeFileSync(dest + '/activation-ipc.json', JSON.stringify({
      total, retained:events.length, truncated, dataLossOccurred:!!end.dataLossOccurred,
      counts, events
    }));
  } finally { socket.close(); process.stdin.pause(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
