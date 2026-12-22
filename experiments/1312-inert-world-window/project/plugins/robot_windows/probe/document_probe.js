export function createDocumentProbe() {
 const workspace=new Blockly.Workspace();
 const block=workspace.newBlock('math_number');block.setFieldValue('10','NUM');
 const id=crypto.randomUUID(),workspaceId=workspace.id;
 let profile={id:'inert-document-v1',world:'worlds/inert.wbt',toolbox:['math_number'],parameterBounds:{},fieldOptions:{}};
 const target={name:'inert.wbb',async createWritable(){
  if(deny){denials++;throw Object.assign(Error('synthetic permission refusal'),{name:'NotAllowedError'});}
  streams++;let pending=null;
  return {async write(text){pending=text;},async close(){commits.push(pending);},async abort(){pending=null;}};
 }};
 let picks=0,releases=0,streams=0,denials=0,deny=false,expected=null;
 const commits=[];
 const host={async showOpenFilePicker(){throw Error('unused synthetic picker');},
   async showSaveFilePicker(){picks++;return target;}};
 const transport=WebeeBlocksProjectFiles.createBrowserTransport(host,{});
 const originalRelease=transport.release;
 transport.release=async function(handle){releases++;return originalRelease.call(transport,handle);};
 const deps={Blockly,profiles:{resolveById(){throw Error('not used: inert saving only');}},
  activitiesDocument:{activities:[profile]},blockCatalog:{},semanticAst:{compileWorkspace(){throw Error('not used: inert saving only');}},
  activityContract:{preflightWorkspace(p,w){if(w!==workspace||w.getAllBlocks(false).length!==1||w.getAllBlocks(false)[0]!==block||block.type!=='math_number')throw Error('not the inert workspace');}}};
 const manager=WebeeBlocksProjectFiles.createManager({...deps,workspace,transport,getProfile:()=>profile,setProfile:p=>{profile=p;}});
 function state(){return {id,workspaceId,blockId:block.id,version:Blockly.VERSION,
  current:manager.encodeCurrent(),name:manager.currentName(),target:manager.hasCurrentTarget(),
  picks,releases,streams,denials,commits:commits.slice()};}
 function check(ok,msg){if(!ok)throw Error(msg);}
 function stable(){check(expected!==null&&JSON.stringify(state())===JSON.stringify(expected),'document/target changed across synthetic scene context');}
 return {state,stable,async seed(){
   await manager.saveAs('inert');block.setFieldValue('11','NUM');expected=state();
   check(expected.picks===1&&expected.streams===1&&expected.releases===0&&expected.denials===0&&expected.commits.length===1&&expected.current!==expected.commits[0]&&expected.target&&expected.name==='inert.wbb','invalid seed');
  },async finish(){
   stable();deny=true;
   try{await manager.save();throw Error('synthetic refusal accepted');}
   catch(e){if(e.name!=='NotAllowedError')throw e;}
   check(denials===1&&streams===1&&commits.length===1&&picks===1&&releases===0&&manager.hasCurrentTarget()&&manager.currentName()==='inert.wbb','failed save changed document target');
   deny=false;await manager.save();
   const last=state();check(last.current===expected.current&&last.commits.length===2&&last.commits[1]===expected.current&&last.streams===2&&last.picks===1&&last.releases===0&&last.denials===1&&last.target,'final explicit save did not reuse target');
  }};
}
