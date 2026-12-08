#!/usr/bin/env node
'use strict';
// Actual UI and bridge with mocked DOM/WWI; native qualification remains independent.
const fs = require('node:fs');
const path = require('node:path');
const dir = path.resolve(__dirname, '../../plugins/robot_windows/blockly');
const read = name => fs.readFileSync(path.join(dir, name), 'utf8');
function prove(ui, html, bridge) {
  function check(condition, message) { if (!condition) throw new Error(message); }
  check(!/generators\/python|myModal|textCodeArea/.test(html), 'archived Python/sidecar UI loaded');
  check(!/new WebSocket|SocketCommand|Blockly\.Python/.test(ui), 'archived transport or Python preview remains');
  const nodes = new Map();
  for (const name of ['webeeblocksChallenge', 'webeeblocksChallengeState',
    'webeeblocksChallengeResult', 'webeeblocksChallengeTime', 'submit', 'projectTitle',
    'blocklyContainer', 'toolbox']) {
    nodes.set(name, {textContent:'', disabled:false, addEventListener() {}});
  }
  const doc = {getElementById(name) {return nodes.get(name) || null;}};
  let top = [];
  const workspace = {getTopBlocks() {return top;}, addChangeListener() {}};
  const Blockly = {VERSION:'13.2.1', Blocks:{}, Events:{UI:'ui'}, inject(){return workspace;}, svgResize() {}};
  Object.defineProperty(Blockly,'Python',{get(){throw new Error('Python access');}});
  let socketAttempts = 0;
  function WebSocket(){socketAttempts++; throw new Error('sidecar access');}
  const sent=[], events=[], errors=[];
  const win={WebSocket,robotWindow:{send(message){sent.push(message);}},dispatchEvent(event){events.push(event);}};
  class CustomEvent { constructor(type,init){this.type=type;this.detail=init.detail;} }
  new Function('window','Blockly',bridge)(win,Blockly);
  const api = new Function('document','window','Blockly','WebSocket','CustomEvent','console','WebeeBlocksCrazyflie',
    ui + '\nreturn {convertCode, receiveMessage, realTimeUpdate, state: () => crazyflieRuntimeState, challenge: () => webeeblocksChallengeState};')
    (doc,win,Blockly,WebSocket,CustomEvent,{log(){},error(error){errors.push(String(error));}},win.WebeeBlocksCrazyflie);
  check(socketAttempts===0,'sidecar attempted during load');
  check(nodes.get('submit').disabled,'submit enabled before transport installation');
  function chain(items){
    let next=null;
    for(const [type,value] of items.slice().reverse()){
      const following=next;
      next={type,getFieldValue(){return value;},getNextBlock(){return following;}};
    }
    return next;
  }
  const valid=chain([['webeeblocks_takeoff'],['webeeblocks_forward',1],['webeeblocks_turn',90],['webeeblocks_forward',1],['webeeblocks_land']]);
  for(const invalid of [[],[chain([['text_print']])],[valid,valid],
      [chain([['webeeblocks_takeoff'],['text_print'],['webeeblocks_land']])],
      [chain([['webeeblocks_takeoff'],['webeeblocks_forward',.05],['webeeblocks_land']])]]){
    top=invalid;api.realTimeUpdate({type:'change'});api.convertCode();
    check(sent.length===0&&api.state()==='WAITING','unsupported/invalid workspace transmitted a mission');
  }
  top=[valid]; const expected=win.WebeeBlocksCrazyflie.workspaceToMissionMessage(workspace);
  api.convertCode();check(sent.length===1&&sent[0]===expected&&api.state()==='PENDING','valid V1 submission changed');
  api.convertCode();check(sent.length===1,'duplicate pending submit escaped');
  api.receiveMessage('WEBEEBLOCKS_MISSION_V1 ACK');
  api.receiveMessage('WEBEEBLOCKS_MISSION_V1 ERR BUSY');
  check(api.state()==='RUNNING','BUSY unlocked accepted mission');
  api.receiveMessage('WEBEEBLOCKS_CHALLENGE_V1 START');
  api.receiveMessage('WEBEEBLOCKS_CHALLENGE_V1 TICK elapsed=1.25');
  api.receiveMessage('WEBEEBLOCKS_CHALLENGE_V1 RESULT COLLISION elapsed=1.5');
  api.receiveMessage('WEBEEBLOCKS_MISSION_V1 DONE');
  check(api.state()==='RECOVERING'&&sent.length===2&&sent[1]==='WEBEEBLOCKS_MISSION_V1 DONE_ACK','terminal drain changed');
  check(api.challenge()==='FINISHED'&&nodes.get('webeeblocksChallengeTime').textContent==='1.50 s','terminal presentation changed');
  api.realTimeUpdate({type:'selected',isUiEvent:true});
  check(api.challenge()==='FINISHED'&&api.state()==='RECOVERING','UI-only event cleared terminal result');
  api.realTimeUpdate({type:'change',isUiEvent:false});
  check(api.challenge()==='READY'&&api.state()==='RECOVERING','edit changed transport authority');
  api.convertCode();check(sent.length===2,'submit escaped while recovering');
  api.receiveMessage('WEBEEBLOCKS_MISSION_V1 RUNTIME_READY');
  api.convertCode();check(api.state()==='PENDING'&&sent.length===3&&sent[2]===expected,'fresh readiness did not permit identical retry');
  check(socketAttempts===0,'sidecar attempted after UI events');
  return 'PASS: V1 actual UI/bridge; no sidecar or Python, five invalid workspaces, exact WWI, BUSY and terminal edit/rearm preserved';
}
console.log(prove(read('main.js'), read('blockly.html'), read('google-blockly-31ee4ea/blocks/crazyflie.js')));
