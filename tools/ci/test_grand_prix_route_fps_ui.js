'use strict';
/* Deterministic isolated browser DOM/WWI contract tests; not a GUI acceptance. */
const assert = require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const Activities=require('../../plugins/robot_windows/blockly/webeeblocks/activities');
const listeners={};
function makeElement() {
  return {
    value:'20', disabled:true, hidden:true, textContent:'', dataset:{}, attributes:{}, listeners:{},
    addEventListener(name,callback) {(this.listeners[name]??=[]).push(callback);},
    setAttribute(name,value){this.attributes[name]=value;},
    contains(target){return target===this;},
    focus(){},
    fire(name,props={}){for(const fn of this.listeners[name]||[])fn(props);}
  };
}
const elements={};
for(const id of ['gpFpsControl','gpFpsToggle','gpFpsPanel','gpFpsSlider','gpFpsValue','gpFpsStatus'])
  elements[id]=makeElement();
const document={
  readyState:'complete',
  getElementById(id){return elements[id]??null;},
  addEventListener() {}
};
const sent=[];
let id=0, timerId=0;
const timers=new Map();
const window={
  crypto:{getRandomValues(arr){for(let i=0;i<arr.length;i++)arr[i]=(i+id)%256;id++;}},
  runtimeBackend:{ready:true,robotWindow:{send(msg){sent.push(msg);}}},
  runtimeRunning:false,runtimeTerminal:false,runtimeResetPending:false,runtimeStopPending:false,
  runtimeOutcomePending:false,runtimeScenePending:false,runtimeProjectPending:false,
  addEventListener(name,fn){(listeners[name]??=[]).push(fn);},
  setTimeout(fn){const key=++timerId;timers.set(key,fn);return key;},
  clearTimeout(key){timers.delete(key);}
};
const context={window,document,Uint8Array,Number,Array,String};
vm.runInNewContext(
  fs.readFileSync('plugins/robot_windows/grand_prix_route_v2/fps_settings.js','utf8'),context);
function event(name,detail){for(const fn of listeners[name]||[])fn({detail});}
function response(kind,request,value){
  const nonce=request.match(/nonce=([0-9a-f]{32})$/)?.[1];
  assert.ok(nonce,'request has a nonce');
  event('webeeblocks-gp-fps-response',{raw:'GP_ROUTE_FPS_V1 '+kind+
    ' nonce='+nonce+' '+(kind==='REFUSED'?'reason='+value:'fps='+value)});
}
const slider=elements.gpFpsSlider, status=elements.gpFpsStatus;
assert.equal(slider.disabled,true,'locked during initialization');
event('webeeblocks-runtime-v2',{state:'PRÊT'});
assert.match(sent[0],/^GP_ROUTE_FPS_V1 GET nonce=[0-9a-f]{32}$/);
response('CURRENT',sent[0],20);
assert.equal(slider.disabled,false,'unlocked after verified native READY & GET');
slider.value='15';slider.fire('input');slider.fire('change');
assert.match(sent[1],/^GP_ROUTE_FPS_V1 SET fps=15 nonce=[0-9a-f]{32}$/);
assert.equal(slider.disabled,true,'locked until native APPLIED response');
response('APPLIED',sent[1],15);
assert.equal(slider.disabled,false);
assert.equal(elements.gpFpsValue.textContent,'15 FPS');
assert.match(status.textContent,/appliqué/i);
window.runtimeRunning=true;
event('webeeblocks-runtime-v2',{state:'EXÉCUTION'});
assert.equal(slider.disabled,true,'disabled throughout flight');
slider.value='25';slider.fire('change');
assert.equal(sent.length,2,'no message during a flight even on scripted change event');
assert.equal(slider.value,'15','revert unapproved preview');
window.runtimeRunning=false;
window.runtimeTerminal=true;
event('webeeblocks-runtime-v2',{state:'TERMINÉ'});
assert.equal(slider.disabled,true,'must reset before another change');
window.runtimeTerminal=false;
event('webeeblocks-runtime-v2',{state:'PRÊT'});
assert.match(sent[2],/^GP_ROUTE_FPS_V1 GET nonce=[0-9a-f]{32}$/);
response('CURRENT',sent[2],15);
assert.equal(slider.disabled,false);
slider.value='23';slider.fire('change');
response('REFUSED',sent[3],'BUSY');
assert.equal(slider.value,'15','native BUSY preserves last confirmed setting');
assert.match(status.textContent,/refusé/i);
slider.value='23';slider.fire('change');
response('APPLIED',sent[4],23);
assert.equal(slider.value,'23');
assert.equal(slider.disabled,false);
elements.gpFpsToggle.fire('click');
assert.equal(elements.gpFpsPanel.hidden,false,'popover opens');
assert.equal(elements.gpFpsToggle.attributes['aria-expanded'],'true');
elements.gpFpsToggle.fire('click');
assert.equal(elements.gpFpsPanel.hidden,true,'popover closes');
// Closing may precede the WebSocket close event. No uncaught UI error,
// retransmission or residual timer, and no fabricated native SET outcome.
const rw=window.runtimeBackend.robotWindow;
const ordinarySend=rw.send;
const countBeforeClose=sent.length;
rw.send=()=>{throw Object.assign(new Error('closing'),{code:'TRANSPORT_CLOSED'});};
slider.value='25';
assert.doesNotThrow(()=>slider.fire('change'));
assert.equal(timers.size,0);
assert.equal(slider.value,'23');
assert.equal(slider.disabled,true);
assert.doesNotThrow(()=>event('webeeblocks-runtime-v2',{state:'PRÊT'}));
assert.equal(timers.size,0);
assert.equal(sent.length,countBeforeClose);
// Independent nominal contrast in this transport double, not reconnection.
rw.send=ordinarySend;
event('webeeblocks-runtime-v2',{state:'PRÊT'});
response('CURRENT',sent.at(-1),23);
slider.value='27';slider.fire('change');
const ambiguousSet=sent.at(-1);
assert.match(ambiguousSet,/^GP_ROUTE_FPS_V1 SET fps=27 /);
assert.equal(timers.size,1);
rw.transportClosed=true;window.runtimeBackend.ready=false;window.runtimeSafetyUnknown=true;
event('webeeblocks-runtime-v2',{state:'ERREUR'});
assert.equal(timers.size,0);
assert.equal(slider.disabled,true);
assert.equal(slider.value,'23');
response('APPLIED',ambiguousSet,27); // Even a directly injected late UI event has no authority.
assert.equal(slider.value,'23');
assert.match(status.textContent,/indisponible/i);
assert.equal(sent.length,countBeforeClose+2);
// Execute the actual shared onload up to the injection call, with the
// original setup in scope. This same oracle runs inside the extracted ZIP.
// The document base deliberately differs from the immutable script origin.
async function checkMedia() {
  const layouts = [
    ['http://127.0.0.1:41234/plugins/robot_windows/blockly_v2/main.js?rev=abc',
     'http://127.0.0.1:41234/plugins/robot_windows/blockly_v2/vendor/media/'],
    ['http://127.0.0.1:41235/robot_windows/blockly_v2/main.js',
     'http://127.0.0.1:41235/robot_windows/blockly_v2/vendor/media/'],
    ['http://localhost:1234/blockly_v2/main.js',
     'http://localhost:1234/blockly_v2/vendor/media/'],
    ['http://localhost:1234/blockly_v2_0123456789abcdef/main.js?wb=abc',
     'http://localhost:1234/blockly_v2_0123456789abcdef/vendor/media/']
  ];
  for (const [src, expected] of layouts) {
    const inject = (element, options) => {
      assert.equal(element, 'blocklyDiv');
      assert.equal(options.media, expected);
      assert.equal(options.renderer, 'zelos');
      assert.equal(options.sounds, false);
      throw new Error('MEDIA_INJECTION_OBSERVED');
    };
    const profile = {brief:{title:'Grand Prix', mission:'Mission'}};
    const nodes = {};
    const page = {
      WebeeBlocksActivities:{...Activities,BLOCK_CATALOG:{}},
      WebeeBlocksWwiBackend:function(){}, URL,
      WebeeBlocksActivityProfiles:{
        createFieldOptionController:()=>({setProfile(){}}),
        resolveById:()=>profile
      },
      Blockly:{inject, Theme:{defineTheme:()=>({})}, Themes:{Classic:{}}},
      document:{currentScript:{src:src.replace('/blockly_v2/', '/grand_prix_route_v2/').replace('main.js','setup.js'),getAttribute:()=>null},
        baseURI:'http://127.0.0.1:49199/writable/session.html',
        getElementById:id=>nodes[id]??(nodes[id]={})}
    };
    page.window=page;
    vm.createContext(page);
    vm.runInContext(fs.readFileSync('plugins/robot_windows/grand_prix_route_v2/setup.js','utf8'),page);
    assert.equal(page.Blockly.inject, inject, 'setup must not replace the global injector');
    page.document.currentScript={src};
    vm.runInContext(fs.readFileSync('plugins/robot_windows/blockly_v2/main.js','utf8'),page);
    // Browser currentScript is null by the time the load callback executes.
    page.document.currentScript=null;
    page.applySemanticBuiltinStyles=()=>{};
    page.buildToolbox=()=>[];
    await assert.rejects(page.onload(), /MEDIA_INJECTION_OBSERVED/);
    assert.notEqual(expected, new URL('vendor/media/',page.document.baseURI).href);
  }
  console.log('GP_ROUTE_FPS_WEB_UI_STATE_AND_NONCE_PASS');
}
checkMedia().catch(error=>{console.error(error);process.exitCode=1;});
