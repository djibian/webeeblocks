const id=()=>crypto.randomUUID(),page=id();
const marker=(store,key)=>{try {let v=store.getItem(key);if(!v){v=id();store.setItem(key,v);}return v;}catch{return null;}};
const origin=marker(localStorage,'inert:origin'),tab=marker(sessionStorage,'inert:tab');
const doc=document.querySelector('#doc');
let documentProbe=null;
const report=async(event,extra={})=>{
 const res=await fetch('http://127.0.0.1:8765/event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({event,page,origin,tab,text:doc.value,document:documentProbe?documentProbe.state():null,...extra})});
 if(!res.ok)throw Error('observer refused');return res.json();
};
addEventListener('pagehide',()=>{report('PAGEHIDE').catch(()=>{});});
const role=await report('PAGE');
if(role.primary===true) {
 const {createDocumentProbe}=await import('./document_probe.js');documentProbe=createDocumentProbe();
 const {default:RobotWindow}=await import('../blockly_v2/webots/RobotWindow.js');
 let current=null,pending=false,deadline=0,terminal=false,ping=null,retry=null;
 const seen=new Set();
 const fail=e=>{terminal=true;clearInterval(ping);clearTimeout(retry);report('ERROR',{message:String(e)}).catch(()=>{});};
 function reconnect(){
  if(terminal||!pending)return;
  if(Date.now()>=deadline){fail('bounded reconnect expired');return;}
  clearTimeout(retry);retry=setTimeout(connect,500);
 }
 function connect(){
  if(terminal)return;
  if(pending&&Date.now()>=deadline){fail('bounded reconnect expired');return;}
  const bridgeId=id();let bridge;
  try{bridge=new RobotWindow({preserveDocument:true});}catch(e){if(pending)reconnect();else fail(e);return;}
  current=bridge;
  report('BRIDGE',{bridge:bridgeId}).catch(fail);
  bridge.socket.addEventListener('open',()=>report('SOCKET_OPEN',{bridge:bridgeId}).catch(fail));
  bridge.socket.addEventListener('close',()=>report('WIRE_CLOSED',{bridge:bridgeId}).catch(fail));
  bridge.addCloseListener(()=>{
   if(current!==bridge)return;clearInterval(ping);current=null;
   report('SOCKET_CLOSED',{bridge:bridgeId}).catch(fail);
   reconnect();
  });
  bridge.receive=async value=>{
   if(current!==bridge||terminal)return;
   const m=/^INERT ([AB]) ([0-9a-f]{32})$/.exec(String(value));if(!m||seen.has(m[2]))return;seen.add(m[2]);
   try {
    if(seen.size>1)documentProbe.stable();
    const result=await report('CONNECTED',{label:m[1],instance:m[2],bridge:bridgeId});
    if(current!==bridge)throw Error('connection changed during observer acknowledgement');
    pending=false;
    if(result.seed){await documentProbe.seed();doc.value='fictitious unsaved document';await report('DOC_SEEDED',{instance:m[2],bridge:bridgeId});await report('SEEDED',{instance:m[2],bridge:bridgeId});}
    if(result.next){
     await report('NEXT',{instance:m[2],bridge:bridgeId});
     pending=true;deadline=Date.now()+12000;
     await report('PLANNED_RETIRE',{bridge:bridgeId,instance:m[2]});
     bridge.send('NEXT '+m[2]);
     bridge.endSession('PLANNED_TEST_TRANSITION');
    }else{terminal=true;clearInterval(ping);await documentProbe.finish();await report('DOC_SAVED',{instance:m[2],bridge:bridgeId});}
   }catch(e){fail(e);}
  };
  clearInterval(ping);ping=setInterval(()=>{
   if(current!==bridge||terminal)return;
   if(pending&&Date.now()>=deadline){fail('bounded reconnect expired');return;}
   if(bridge.socket.readyState===1)try{bridge.send('PING');}catch(e){fail(e);}
  },250);
 }
 connect();
}else await report('SECONDARY_PAGE');
