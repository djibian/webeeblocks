// Standalone experiment, not a product protocol or CI qualification.
// Run: node experiments/d2-single-document/client_contrast.cjs
// Uses the exact product modules from the parent candidate plus doubles.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.join(__dirname,'../..');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
async function contrast(read,assert) {
  const P='WBB_SESSION_V1 ', R='WEBEEBLOCKS_RUNTIME_V2 ';
  const ready=R+'READY', hello=R+'HELLO';
  const token=s=>/^[0-9a-f]{32}$/.test(s);
  const mk=(kind,e,d,p)=>P+kind+' '+e+' '+d+(p===undefined?'':' '+p);
  class Client {
    constructor(doc,wire,deliver,close) {Object.assign(this,{doc,wire,deliver,close,state:'discovering',epoch:null,hello:false});}
    start(){if(this.state==='discovering')this.wire(P+'DISCOVER '+this.doc);}
    send(s) {
      if(this.state==='bound')return this.wire(mk('DATA',this.epoch,this.doc,s));
      if(this.state!=='closed'&&s===hello){this.hello=true;return;}
      throw Error('SESSION_UNBOUND');
    }
    retire(){this.state='closed';this.hello=false;this.close();}
    receive(s){
      if(this.state==='closed')return;
      if(s===ready){if(this.epoch!==null)this.retire();return;}
      const m=/^WBB_SESSION_V1 (CHALLENGE|ACCEPT|REFUSE|DATA) ([0-9a-f]{32}) ([0-9a-f]{32})(?: (.+))?$/.exec(s);
      if(!m||m[3]!==this.doc||(m[1]==='DATA')!==(m[4]!==undefined))return;
      const [,kind,e,,body]=m;
      if(kind==='REFUSE'&&(!this.epoch||this.epoch===e)){this.retire();return;}
      if(kind==='CHALLENGE'){
        if(this.epoch!==null&&this.epoch!==e){this.retire();return;}
        if(this.state==='discovering'){this.epoch=e;this.state='claiming';this.wire(mk('CLAIM',e,this.doc));}
        return;
      }
      if(this.epoch!==e)return;
      if(kind==='ACCEPT'&&this.state==='claiming'){
        this.state='bound';if(this.hello){this.hello=false;this.send(hello);}
      }else if(kind==='DATA'&&this.state==='bound')this.deliver(body);
    }
  }
  // Mirror of standalone C++ gate; NOT the compiled C++ or native Webots.
  class Native {
    constructor(e){this.e=e;this.owner=null;this.effects=[];}
    receive(s){
      const d=/^WBB_SESSION_V1 DISCOVER ([0-9a-f]{32})$/.exec(s);
      if(d)return mk(!this.owner||this.owner===d[1]?'CHALLENGE':'REFUSE',this.e,d[1]);
      const m=/^WBB_SESSION_V1 (CLAIM|DATA) ([0-9a-f]{32}) ([0-9a-f]{32})(?: (.+))?$/.exec(s);
      if(!m||m[2]!==this.e)return;
      const [,kind,e,doc,body]=m;
      if(kind==='CLAIM'&&body===undefined){if(!this.owner)this.owner=doc;return mk(this.owner===doc?'ACCEPT':'REFUSE',e,doc);}
      if(kind==='DATA'&&body!==undefined&&this.owner===doc){
        if(body===hello)return mk('DATA',e,doc,ready+' HELLO');
        this.effects.push(body);
      }
    }
    reply(body){return mk('DATA',this.e,this.owner,body);}
  }
  let timers=new Set(),serial=0;
  let m={exports:{}};
  new Function('module','setTimeout','clearTimeout',read('plugins/robot_windows/blockly/webeeblocks/wwi_backend.js'))(m,()=>{let id=++serial;timers.add(id);return id;},id=>timers.delete(id));
  const Backend=m.exports;
  class Socket{
    constructor(){this.readyState=0;this.sent=[];}
    send(s){this.sent.push(s);}
    close(){this.readyState=3;this.onclose?.({code:1000});}
    open(){this.readyState=1;this.onopen({});}
    feed(s){if(this.readyState===1)this.onmessage({data:'robot:'+JSON.stringify({message:s,name:'robot'})});}
  }
  const raw=read('plugins/robot_windows/blockly_v2/webots/RobotWindow.js').replace(/^import .*;\n/m,'').replace('export default class RobotWindow','class RobotWindow');
  const RW=new Function('getGETQueryValue','window','WebSocket',raw+'\nreturn RobotWindow;')(()=> 'robot',{location:{href:'http://example.test/robot_windows/x.html'}},Socket);
  const setup=doc=>{
    assert(token(doc));
    const w=new RW({preserveDocument:true});
    const backend=new Backend(w,{simulationStop:true,simulationReset:true});
    const rawSend=w.send.bind(w);
    const client=new Client(doc,rawSend,s=>backend.handleMessage(s),()=>w.endSession());
    w.send=s=>s==='init robot window'?rawSend(s):client.send(s);
    w.receive=s=>client.receive(s);
    w.addCloseListener(()=>{client.state='closed';client.hello=false;});
    let status='pending';
    const wait=backend.waitUntilReady().then(()=>status='ready',e=>status='rejected:'+e.code);
    w.socket.open();client.start();
    return {w,backend,client,wait,status:()=>status};
  };
  const drain=(x,n)=>x.w.socket.sent.splice(0).map(s=>n.receive(s.slice('robot:robot:'.length))).filter(Boolean);
  const flush=async()=>{for(let i=0;i<5;i++)await Promise.resolve();};
  const e='1'.repeat(32),f='2'.repeat(32),a='a'.repeat(32),b='b'.repeat(32),c='c'.repeat(32);
  const n=new Native(e),A=setup(a),B=setup(b);
  assert.throws(()=>A.w.send(R+'REQUEST 1 STOP'),/SESSION_UNBOUND/);
  A.w.socket.feed(ready);B.w.socket.feed(ready);
  A.w.socket.feed(mk('ACCEPT',e,a)); // unsolicited
  assert.equal(A.client.state,'discovering');
  const initial=[...drain(A,n),...drain(B,n)];
  assert.equal(initial.length,2);
  const broadcast=(xs,frames)=>{for(const frame of frames)for(const x of xs)x.w.socket.feed(frame);};
  broadcast([A,B],initial);
  assert.equal(A.client.state,'claiming');assert.equal(B.client.state,'claiming');
  assert.equal(n.owner,null);
  broadcast([A,B],[...drain(A,n),...drain(B,n)]);
  assert.equal(n.owner,a);assert.equal(A.client.state,'bound');assert.equal(B.client.state,'closed');
  broadcast([A,B],drain(A,n));
  await Promise.all([A.wait,B.wait]);
  assert.equal(A.status(),'ready');assert.equal(B.status(),'rejected:TRANSPORT_CLOSED');
  assert.equal(n.effects.length,0);
  // Only the owner can issue an effect; raw/foreign ACKs cannot confirm one.
  A.backend.simulationStopped=true;let old='pending';
  const oldWait=A.backend.resetSimulation().then(()=>old='resolved',err=>old='rejected:'+err.code);
  drain(A,n);assert.deepEqual(n.effects,[R+'REQUEST 1 RESET']);
  A.w.socket.feed(R+'RESPONSE 1 OK');await flush();assert.equal(old,'pending');
  A.w.socket.feed(mk('DATA',e,b,R+'RESPONSE 1 OK'));await flush();assert.equal(old,'pending');
  assert.equal(n.receive(mk('DATA',e,b,R+'REQUEST 1 STOP')),undefined);
  assert.equal(n.effects.length,1);
  // New process, previous window did not see bare startup READY.
  const next=new Native(f),C=setup(c);
  broadcast([A,C],drain(C,next));broadcast([A,C],drain(C,next));broadcast([A,C],drain(C,next));
  await C.wait;assert.equal(C.status(),'ready');assert.equal(next.owner,c);
  let fresh='pending';const newWait=C.backend.resetSimulation().then(()=>fresh='resolved',err=>fresh='rejected:'+err.code);
  drain(C,next);assert.deepEqual(next.effects,[R+'REQUEST 1 RESET']);
  broadcast([A,C],[next.reply(R+'RESPONSE 1 OK')]);await flush();
  assert.equal(fresh,'resolved');assert.equal(old,'pending');assert.equal(A.backend.ready,false);
  assert.equal(A.backend.simulationStopped,true);
  A.w.socket.feed(ready);await oldWait;await newWait;
  assert.equal(old,'rejected:TRANSPORT_CLOSED');
  assert.equal(A.client.state,'closed');assert.equal(C.backend.ready,true);
  assert.equal(timers.size,0);
  return {old,fresh,owner:next.owner,initialEffects:n.effects,newEffects:next.effects,timers:timers.size};
}
if(require.main===module)contrast(read,assert).then(r=>console.log(JSON.stringify(r)));
module.exports=contrast;
