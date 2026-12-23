const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function fixture(source) {
  const events = {};
  const elements = new Map();
  const document = { hasFocus: () => true, body: {dataset: {}}, getElementById: id => elements.get(id) || null };
  document.activeElement = document.body;
  class Element {
    constructor(id) { this.id = id; this.dataset = {}; this.style = {}; this.children = []; this.events = {}; this._disabled = true; this.focuses = 0; }
    set disabled(value) { this._disabled = value; if (value && document.activeElement === this) document.activeElement = document.body; }
    get disabled() { return this._disabled; }
    addEventListener(name, fn) { this.events[name] = fn; }
    focus() { assert(!this.disabled, 'cannot focus disabled element'); document.activeElement = this; this.focuses++; }
    setAttribute() {}
    appendChild(el) { this.children.push(el); if (el.id) elements.set(el.id, el); }
    showModal() { this.open = true; this.children.at(-1)._disabled=false; document.activeElement = this.children.at(-1); }
    close() { this.open = false; document.activeElement = document.body; }
    remove() { elements.delete(this.id); }
    click() { return this.events.click(); }
  }
  for(const id of ['projectActivity','projectOpen','projectSaveAs','projectSave','projectFileState','blocklyDiv','activityTitle','activityGoal','useful']) elements.set(id,new Element(id));
  elements.get('useful').disabled=false;
  document.createElement = tag => new Element(tag);
  document.body.appendChild = el => elements.set(el.id, el);
  const profile = { id:'progression-neutral-number-v1', world:'document', brief:{ visible:true,title:'Document',goal:'Number'}, };
  const n = {open:0,start:0,save:0,saveAs:0,diagnostic:0,clear:0};
  let onOpen = async () => ({name:'sample.wbb'});
  let onStart = async () => ({name:'starter.wbb'});
  let onSave = async () => ({name:'sample.wbb'});
  let onSaveAs = async () => ({name:'sample.wbb'});
  const manager = {
    nativeFileSystemAccess:true, hasCurrentTarget:()=>true,currentName:()=> 'sample.wbb',
    async openIntoCurrentActivity() { n.open++; return onOpen(); },
    async openTemplateText() { n.start++; return onStart(); },
    async save() { n.save++; return onSave(); },
    async saveAs() { n.saveAs++; return onSaveAs(); },
  };
  let ready;
  const init = new Promise(r=>ready=r);
  const win = {
    addEventListener(name,fn){ events[name]=fn; },
    dispatchEvent(evt){ if(evt.type==='webeeblocks-project-files-ready') ready(); if(evt.type==='webeeblocks-project-file-diagnostic') n.diagnostic++; },
  };
  const context = {
    console:{error(){}}, document, window:win, CustomEvent: class {constructor(type, data){this.type=type;this.detail=data.detail}},
    HTMLDialogElement:class{}, workspace:{}, runtimeProfile:profile, Blockly:{},
    WebeeBlocksActivities:{ DOCUMENT:{activities:[profile]},PROJECT_DOCUMENT:{activities:[profile]},BLOCK_CATALOG:{} },
    WebeeBlocksActivityProfiles:{}, WebeeBlocksSemanticAst:{}, WebeeBlocksActivityContract:{},
    WebeeBlocksProjectFiles:{ encodeProject:()=>'', createBrowserTransport:()=>({nativeFileSystemAccess:true}), createManager:()=>manager,
      createStarterText:()=>'', normalizeName:s=>s, isCancellation:e=>e?.name==='AbortError' },
    runtimeProjectPending:false, updateRuntimeActions(){}, runtimeDebug:{clearBreakpoints(){n.clear++}},
  };
  vm.runInNewContext(source, context);
  events.load(); await init;
  assert.equal(elements.get('projectOpen').disabled,false);
  const defer=(kind)=> {let resolve,reject;const promise=new Promise((r,j)=>{resolve=r;reject=j;}); if(kind==='open') onOpen=()=>promise; else if(kind==='start') onStart=()=>promise; else if(kind==='save') onSave=()=>promise; else onSaveAs=()=>promise; return {resolve,reject};};
  const settled=async()=>{for(let i=0;i<20&&context.runtimeProjectPending;i++) await new Promise(r=>setImmediate(r));assert.equal(context.runtimeProjectPending,false);await new Promise(r=>setImmediate(r));};
  return {document,elements,context,n,events,defer,settled};
}

const source = fs.readFileSync(process.argv[2], 'utf8');
const cases=[];
function test(name, fn){cases.push({name,fn});}
const abort = Object.assign(new Error('declined'),{name:'AbortError'});
for (const outcome of ['reject','resolve','technical']) test('Open '+outcome+' restores original keyboard trigger on BODY after unlock',async f=>{
  const button=f.elements.get('projectOpen');button.focus();
  const p=f.defer('open');button.click();
  assert(button.disabled);assert(f.elements.get('blocklyDiv').inert);assert.equal(f.document.activeElement,f.document.body);
  if(outcome==='reject') p.reject(abort); else if(outcome==='technical') p.reject(new Error('read failed')); else p.resolve({name:'sample.wbb'});
  await f.settled();
  assert(!button.disabled);assert(!f.elements.get('blocklyDiv').inert);
  assert.equal(f.document.activeElement,button);assert.equal(f.n.open,1);
  assert.equal(f.n.diagnostic,outcome==='technical'?1:0);assert.equal(f.n.clear,outcome==='resolve'?1:0);
});
test('Open preserves a different useful focus',async f=>{
  const button=f.elements.get('projectOpen'),useful=f.elements.get('useful');button.focus();
  const p=f.defer('open');button.click();useful.focus();p.reject(abort);await f.settled();
  assert.equal(f.document.activeElement,useful);assert.equal(button.focuses,1);
});
test('Open does not focus if it was never focused',async f=>{
  const button=f.elements.get('projectOpen');const p=f.defer('open');button.click();p.reject(abort);await f.settled();
  assert.equal(f.document.activeElement,f.document.body);assert.equal(button.focuses,0);
});
test('Open does not focus while document is unfocused',async f=>{
  const button=f.elements.get('projectOpen');button.focus();const p=f.defer('open');button.click();f.document.hasFocus=()=>false;
  p.reject(abort);await f.settled();assert.equal(f.document.activeElement,f.document.body);assert.equal(button.focuses,1);
});
test('Open does not restore if document action remains locked',async f=>{
  const button=f.elements.get('projectOpen');button.focus();const p=f.defer('open');button.click();
  f.context.runtimeOutcomePending=true;p.reject(abort);await f.settled();
  assert(button.disabled);assert(f.elements.get('blocklyDiv').inert);assert.equal(button.focuses,1);
});
test('Open cannot execute when already pending',async f=>{
  const button=f.elements.get('projectOpen');button.focus();f.context.runtimeProjectPending=true;button.click();
  assert.equal(f.n.open,0);await new Promise(r=>setImmediate(r));assert.equal(button.focuses,1);
});
for (const decision of ['cancel','decline','accept']) test('Start '+decision+' retains prior focus invariant',async f=>{
  const button=f.elements.get('projectActivity');button.focus();const p=f.defer('start');button.click();
  const dialog=f.elements.get('activityChooser');assert(dialog.open);assert(button.disabled);
  if(decision==='cancel') dialog.events.cancel({preventDefault(){}});else{dialog.children[2].children[0].children[0].click(); if(decision==='decline') p.reject(abort);else p.resolve({name:'starter.wbb'});}
  await f.settled();assert.equal(f.document.activeElement,button);assert.equal(f.n.start,decision==='cancel'?0:1);assert.equal(f.n.clear,decision==='accept'?1:0);
});
for(const [id,kind] of [['projectSave','save'],['projectSaveAs','saveAs']]) test(id+' unaffected by new focus policy',async f=>{
  const button=f.elements.get(id);button.focus();const p=f.defer(kind);button.click();assert(button.disabled);p.resolve({name:'sample.wbb'});await f.settled();assert.equal(f.n[kind],1);assert.equal(f.document.activeElement,f.document.body);assert.equal(button.focuses,1);
});
(async()=>{let fail=0;for(const c of cases){try{await c.fn(await fixture(source));console.log('PASS',c.name)}catch(e){fail++;console.log('FAIL',c.name,e.message)}}console.log(cases.length-fail+'/'+cases.length+' passed');process.exitCode=fail?1:0;})();
