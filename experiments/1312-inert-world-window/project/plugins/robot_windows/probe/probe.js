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
 async function chooseByDom(m,bridgeId){
 const select=document.querySelector('#destination'),go=document.querySelector('#select'),cancel=document.querySelector('#cancel');
 const context={instance:m[2],bridge:bridgeId,label:m[1]}, before=JSON.stringify(documentProbe.state());
 let chosen=null,work=Promise.resolve();
 const same=()=>{if(pending||JSON.stringify(documentProbe.state())!==before)throw Error('choice changed document or connection');};
 const emit=(event,extra={})=>report(event,{...context,...extra});
 const enqueue=fn=>{work=work.then(fn);};
 select.disabled=go.disabled=cancel.disabled=false;select.value='';
 go.onclick=()=>enqueue(async()=>{
  same();const v=select.value;
  if(!['A','B'].includes(v)||v===m[1]){await emit('SELECTION_REFUSED',{destination:v});return;}
  if(chosen!==null)throw Error('duplicate selection');
  chosen=v;await emit('SELECTION_ACCEPTED',{destination:v});
 });
 cancel.onclick=()=>enqueue(async()=>{same();select.value='';await emit('SELECTION_CANCELLED');});
 try {
  // Test driver only. A real user's click is NOT claimed; no actual file-picker permission.
  select.value='B';cancel.click();await work;
  if(select.value!==''||chosen!==null)throw Error('cancel did not clear');
  go.click();await work;if(chosen!==null)throw Error('empty selected');
  const bad=document.createElement('option');bad.value='UNKNOWN';bad.textContent='Unknown';select.appendChild(bad);select.value='UNKNOWN';go.click();await work;bad.remove();
  if(chosen!==null)throw Error('unknown selected');
  same();select.value=m[1]==='H'?'B':'A';go.click();await work;
  if(!chosen)throw Error('no real selection event accepted');same();return chosen;
 }finally{select.disabled=go.disabled=cancel.disabled=true;go.onclick=cancel.onclick=null;}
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
   const m=/^INERT ([HAB]) ([0-9a-f]{32})$/.exec(String(value));if(!m||seen.has(m[2]))return;seen.add(m[2]);
   try {
    if(seen.size>1)documentProbe.stable();
    const result=await report('CONNECTED',{label:m[1],instance:m[2],bridge:bridgeId});
    if(current!==bridge)throw Error('connection changed during observer acknowledgement');
    pending=false;
    if(result.seed){await documentProbe.seed();doc.value='fictitious unsaved document';await report('DOC_SEEDED',{instance:m[2],bridge:bridgeId});await report('SEEDED',{instance:m[2],bridge:bridgeId});}
    if(result.next){
     const destination=await chooseByDom(m,bridgeId);
     if(current!==bridge)throw Error('bridge changed during selection');
     await report('NEXT',{instance:m[2],bridge:bridgeId,destination});
     pending=true;deadline=Date.now()+12000;
     await report('PLANNED_RETIRE',{bridge:bridgeId,instance:m[2],destination});
     bridge.send('SELECT '+destination+' '+m[2]);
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
