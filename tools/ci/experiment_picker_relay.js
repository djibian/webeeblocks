'use strict';
const assert = require('node:assert/strict');
const {randomUUID} = require('node:crypto');
const {createBrowserTransport} = require('../../plugins/robot_windows/blockly/webeeblocks/project_files.js');

async function trial(method, mode) {
  const opening = method === 'open';
  const w = new EventTarget(), doc = new EventTarget();
  const nativeError = new Error('native refusal');
  let calls = 0, closed = 0, writes = 0, now = 0, timer, nonce, rx, finish;
  const handle = {
    name: 'test.wbb',
    getFile: async () => ({name:'test.wbb', text: async () => 'bytes'}),
    createWritable: async () => ({
      write: async data => { assert.equal(data,'bytes'); writes++; },
      close: async () => {}, abort: async () => {}
    })
  };
  function picker(options) {
    calls++;
    assert.equal(this,w);
    if (opening) assert.equal(options.multiple,false);
    else assert.equal(options.suggestedName,handle.name);
    if (mode==='throw') throw nativeError;
    if (mode==='reject') return Promise.reject(nativeError);
    return new Promise(resolve => {finish=()=>resolve(opening?[handle]:handle);});
  }
  class Channel {
    constructor(topic) {
      if (!rx) rx=this;
      else assert.equal(rx.topic,topic);
      this.topic=topic;
    }
    postMessage(data) { nonce=data; if (mode==='send') throw Error('send'); }
    close() { closed++; }
  }
  Object.assign(w,{
    crypto:{randomUUID}, navigator:{userActivation:{isActive:true}},
    performance:{now:()=>now}, BroadcastChannel:mode==='missing'?undefined:Channel,
    setTimeout:fn=>{timer=fn;return 1;}, clearTimeout:()=>{},
    showOpenFilePicker:opening?picker:assert.fail, showSaveFilePicker:opening?assert.fail:picker
  });
  Object.assign(doc,{visibilityState:'visible',hasFocus:()=>true});
  const transport=createBrowserTransport(w,doc);
  const result=transport[method]('test','bytes');
  assert.equal(calls,0);
  if (mode!=='missing' && mode!=='send') {
    rx.onmessage({data:'wrong'});
    assert.equal(calls,0);
    if (mode==='timeout') timer();
    if (mode==='expired') now=5000;
    if (mode==='messageerror') rx.onmessageerror(new Event(mode));
    if (mode==='visibilitychange') doc.dispatchEvent(new Event(mode));
    if (mode==='inactive') w.navigator.userActivation.isActive=false;
    if (['keydown','pointerdown','touchend','blur','pagehide'].includes(mode)) {
      w.navigator.userActivation.isActive=false;
      w.dispatchEvent(new Event(mode));
      w.navigator.userActivation.isActive=true;
    }
    rx.onmessage({data:nonce});
    rx.onmessage({data:nonce});
    timer();
  }
  if (mode==='success') {
    assert.equal(calls,1);
    finish();
    const saved=await result;
    assert.equal(saved.handle,handle);
    if (opening) assert.equal(saved.text,'bytes');
  } else if (['throw','reject'].includes(mode)) {
    await assert.rejects(result,error=>error===nativeError);
    assert.equal(calls,1);
  } else {
    assert.equal(calls,0);
    await assert.rejects(result);
  }
  assert.equal(closed,mode==='missing'?0:2);
  assert.equal(writes,!opening && mode==='success'?1:0);
  await transport.save(handle,'test','bytes');
  assert.equal(writes,!opening && mode==='success'?2:1);
}

(async()=>{
  let count=0;
  for (const method of ['open','saveAs']) {
    for (const mode of ['success','throw','reject','missing','send','timeout','expired','messageerror',
      'visibilitychange','inactive','keydown','pointerdown','touchend','blur','pagehide']) {
      await trial(method,mode);
      count++;
    }
  }
  console.log(count,'relay cases passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
