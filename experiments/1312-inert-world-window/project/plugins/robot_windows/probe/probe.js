const id=()=>crypto.randomUUID();
const page=id();
const marker=(store,key)=>{try {let v=store.getItem(key);if(!v){v=id();store.setItem(key,v);}return v;}catch{return null;}};
const origin=marker(localStorage,'inert:origin'), tab=marker(sessionStorage,'inert:tab');
const doc=document.querySelector('#doc');
const report=async (event,extra={})=>{
 const res=await fetch('http://127.0.0.1:8765/event',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({event,page,origin,tab,text:doc.value,href:location.href,...extra})});
 if(!res.ok) throw Error('observer refused'); return res.json();
};
addEventListener('pagehide',()=>{report('PAGEHIDE').catch(()=>{});});
await report('PAGE');
const {default:RobotWindow}=await import('../blockly_v2/webots/RobotWindow.js');
const bridge=new RobotWindow({preserveDocument:true});
bridge.addCloseListener(()=>report('SOCKET_CLOSED').catch(()=>{}));
if(bridge.socket) bridge.socket.addEventListener('open',()=>report('SOCKET_OPEN').catch(()=>{}));
await report('BRIDGE');
const seen=new Set();
bridge.receive=async value=>{
 const match=/^INERT ([AB]) ([0-9a-f]{32})$/.exec(String(value));if(!match||seen.has(match[2]))return;seen.add(match[2]);
 try {
  const result=await report('CONNECTED',{label:match[1],instance:match[2]});
  if(result.seed){doc.value='fictitious unsaved document';await report('SEEDED',{instance:match[2]});}
  if(result.next){await report('NEXT',{instance:match[2]});bridge.send('NEXT '+match[2]);}
 }catch(e){report('ERROR',{message:String(e)}).catch(()=>{});}
};
setInterval(()=>{try{bridge.send('PING');}catch{}},500);
