'use strict';
const fs=require('node:fs');
const {setTimeout: delay}=require('node:timers/promises');
const [port,dir]=process.argv.slice(2);
const socket=new WebSocket('ws://127.0.0.1:'+port+'/');
const send=m=>{ console.log('TX '+m);socket.send('robot:Probe:'+m); };
const mark=n=>fs.writeFileSync(dir+'/'+n,n+'\n');
async function wait(n) {
  for(let i=0;i<600;i++){
    if(fs.existsSync(dir+'/error')) throw Error('native experiment error');
    if(fs.existsSync(dir+'/'+n)) return;
    await delay(25);
  }
  throw Error('missing marker '+n);
}
socket.onmessage=e=>console.log('WS '+String(e.data));
socket.onerror=e=>{console.error('WWI socket failure',e.message||String(e.error||e));process.exit(1);};
socket.onopen=async()=>{
  try{
    socket.send('robot:Probe:init robot window');
    await wait('prime-ready');
    send('P'.repeat(512)); await delay(400); mark('prime-sent');
    await wait('first-ready');
    send('WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000001 SPIN');
    send('WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000002 TAKEOFF not-a-number');
    await delay(400);mark('first-sent');
    await wait('first-read');
    send('WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000003 MOVE forward 0.3 extra');
    send('WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000004 LAND extra');
    await delay(400);mark('second-sent');
    await wait('done');socket.close();process.exit(0);
  }catch(e){console.error(e);socket.close();process.exit(1);}
};
setTimeout(()=>{console.error('global probe timeout');process.exit(2);},60000).unref();
