#!/usr/bin/env node
// #1176 R0/R1 — non-canonical read-only structural projection.
// No workflow written, no job run or skipped, no native/CI PASS asserted.
// Run from this experimental branch: node experiments/historical-r1/projection.cjs
// Baseline 5d21d31a675a1515365e3c129eb56e4eed3f3574; exact source blob identities checked.
const fs=require("node:fs"), cp=require("node:child_process");
const expected={
  ".github/workflows/ci-webots.yml": "587e8378290c2535c4823856ec5b77ad819fed7e",
  "tools/ci/test_workflow_contract.py": "7e50b13e1fb0cf695a6d8cec065ea10a2df397b7",
  ".github/workflows/human-checkpoint.yml": "6dc224dd68bdd61085f187a8403cc6dff3d9b53b",
  "tools/build_windows_classroom_release.ps1": "6358dfc57bd670002e1ec6e886a102f059e168ce",
  "tools/grand_prix/package_windows_route.py": "5437cb459e45482b5959b31c68f66c7d8cd7bd11",
  "plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html": "6b69e8f610ce981c82f1de13c385d9b173b5bb68"
};
function experiment(s) {
  const remove=["encoders-historical","gyro-gps-historical","light-sensor-historical"];
  const keep=["historical-blockly-ui","sensor-probing-historical","webots-smoke","robot-window-roundtrip"];
  const w=s[".github/workflows/ci-webots.yml"], c=s["tools/ci/test_workflow_contract.py"], h=s[".github/workflows/human-checkpoint.yml"], p=s["tools/build_windows_classroom_release.ps1"], route=s["tools/grand_prix/package_windows_route.py"], html=s["plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html"];
  const split=t=>{const m=[...t.matchAll(/^  ([\w-]+):[ \t]*$/gm)].filter(x=>x.index>t.indexOf("\njobs:\n"));return Object.fromEntries(m.map((x,i)=>[x[1],t.slice(x.index,m[i+1]?.index??t.length)]));};
  function verify(workflow){
    const j=split(workflow), expected=split(w), missing=Object.keys(expected).filter(k=>!(k in j)), extra=Object.keys(j).filter(k=>!(k in expected));
    if(JSON.stringify(missing.slice().sort())!==JSON.stringify(remove.slice().sort())||extra.length)throw Error("unexpected job inventory delta");
    for(const k of Object.keys(j))if(j[k]!==expected[k])throw Error("retained job changed: "+k);
    if(keep.some(k=>!j[k]))throw Error("protected historical/shared job missing");
    return {before:Object.keys(expected).length,after:Object.keys(j).length,removed:missing,retained:Object.keys(j)};
  }
  function boundary(page,pack,compose){
    const refs=[...page.matchAll(/(?:src|href)="([^"]+)"/g)].map(x=>x[1]);
    if(refs.some(x=>/google-blockly-31ee4ea|(?:^|\/)blockly\/(?:main\.js|blockly\.html)|blocklyServer|BoxWith/i.test(x)))throw Error("old browser path referenced");
    if(!refs.some(x=>x.includes("../blockly/webeeblocks/semantic_ast.js"))||!refs.some(x=>x.includes("../blockly/webeeblocks/interpreter.js")))throw Error("current pipeline absent");
    if(!pack.includes("$contractsSource = Join-Path $repoRoot 'plugins\\robot_windows\\blockly\\webeeblocks'")||!pack.includes("foreach ($directory in @('vendor', 'webots'))")||!pack.includes("$blocklySource = Join-Path $repoRoot 'plugins\\robot_windows\\blockly_v2'"))throw Error("expected bounded packaging source absent");
    if(/google-blockly-31ee4ea|BoxWith(?:Encoders|GyroGPS|LightSensor)|blocklyServer|controllers\\my_controller/.test(pack))throw Error("old path named in classroom packager");
    if(!compose.includes('for name in ("controllers", "worlds", "Activites"):')||!compose.includes('shutil.rmtree(output / name)'))throw Error("route replacement boundary absent");
    return {htmlRefs:refs.length,oldDirectRefs:0,sharedBlocklyDirectoryPreserved:true};
  }
  const j=split(w); if(remove.some(k=>!j[k])||keep.some(k=>!j[k]))throw Error("baseline inventory mismatch");
  let projected=w;for(const k of remove)projected=projected.replace(j[k],"");
  const inventory=verify(projected), closure=boundary(html,p,route);
  if(!j["webots-smoke"].includes("run_historical_blockly_oracle.py")||!j["sensor-probing-historical"].includes("getColor:"))throw Error("retained old consumers not found");
  const oldContract=c.split('"ci-webots.yml": {')[1]?.split("},")[0]??"";
  const requiredRemoved=remove.filter(k=>oldContract.includes('"'+k+'"'));
  if(requiredRemoved.length!==3||!h.includes("uses: ./.github/workflows/ci-webots.yml"))throw Error("contract/checkpoint coupling not established");
  const results=[];
  function reject(name,fn){try{fn();}catch(e){results.push({name,rejected:true,reason:e.message});return;}throw Error("mutation escaped: "+name);}
  reject("extra removal: historical UI",()=>verify(projected.replace(j["historical-blockly-ui"],"")));
  reject("extra removal: sensor probing",()=>verify(projected.replace(j["sensor-probing-historical"],"")));
  reject("extra removal: webots-smoke",()=>verify(projected.replace(j["webots-smoke"],"")));
  reject("retained oracle edited",()=>verify(projected.replace("run_historical_blockly_oracle.py","not_the_original_oracle.py")));
  reject("old vendor reintroduced in route HTML",()=>boundary(html+'\n<script src="../blockly/google-blockly-31ee4ea/blockly_compressed.js"></script>',p,route));
  reject("old controller explicitly packaged",()=>boundary(html,p+"\n# controllers\\my_controller",route));
  reject("route stops replacing classroom trees",()=>boundary(html,p,route.replace("shutil.rmtree(output / name)","pass")));
  reject("current AST removed",()=>boundary(html.replace("../blockly/webeeblocks/semantic_ast.js","missing.js"),p,route));
  return {inventory,closure,requiredRemoved,checkpointUsesWholeWebots:true,canonicalIntegration:"BLOCKED",mutations:results};
}
const s={};
for(const [p,blob] of Object.entries(expected)){
  const actual=cp.execFileSync("git",["hash-object",p],{encoding:"utf8"}).trim();
  if(actual!==blob)throw Error("Unexpected source blob: "+p+" "+actual);
  s[p]=fs.readFileSync(p,"utf8");
}
console.log(JSON.stringify(experiment(s),null,2));
