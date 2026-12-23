const assert=require('assert'),crypto=require('crypto'),fs=require('fs'),path=require('path');
const ROOT=fs.mkdtempSync(path.join(require('os').tmpdir(),'webee-cache-contrast-'));
process.on('exit',()=>fs.rmSync(ROOT,{recursive:true,force:true}));
const file=path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js');
fs.mkdirSync(path.dirname(file),{recursive:true});
const bytes=require('child_process').execFileSync('git',['show','453c34347f1ac7275d1ab0d45e919ef0885a0ce7:plugins/robot_windows/blockly_v2/project_ui.js'],{encoding:'utf8'});
const git=(rev,rel)=>require('child_process').execFileSync('git',['show',rev+':'+rel],{encoding:'utf8'});const oldPage=git('453c34347f1ac7275d1ab0d45e919ef0885a0ce7','plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html'),newPage=git('c807b792c7db34d6b985a00830262e1f3798dc3d','plugins/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html');
const oldOracle=new Function('gpPage','assert',"  assert.strictEqual(gpPage.includes('project_ui.js?rev=20261223-document-recovery-close'),true,\n    'old cached project_ui.js URL is still in the Grand Prix page');");
const newOracle=new Function('gpPage','assert','crypto','fs','path','ROOT',"  // Key the browser URL to the script itself, not another hand-maintained literal.\n  // CRLF checkout conversion does not change the canonical source revision.\n  const uiSource=fs.readFileSync(path.join(ROOT,'plugins/robot_windows/blockly_v2/project_ui.js'),'utf8');\n  const revision=crypto.createHash('sha256').update(uiSource.replace(/\\r\\n/g,'\\n'),'utf8').digest('hex');\n  const urls=[...gpPage.replace(/<!--[\\s\\S]*?-->/g,'').matchAll(/<script\\b[^>]*\\ssrc=([\"'])([^\"']+)\\1[^>]*>/gi)]\n    .map(match=>match[2]).filter(url=>url.split(/[?#]/,1)[0]==='../blockly_v2/project_ui.js');\n  assert.deepStrictEqual(urls,[`../blockly_v2/project_ui.js?rev=${revision}`],\n    'project_ui.js URL must match its LF-normalized source SHA-256');");
function probe(name,which,page,source,accept){
 fs.writeFileSync(file,source);
 let passed=true;try{(which==='old'?oldOracle:newOracle)(page,assert,crypto,fs,path,ROOT);}catch(e){if(e.code!=='ERR_ASSERTION')throw e;passed=false;}
 assert.strictEqual(passed,accept,name);
 console.log(name,passed?'PASS':'REFUSED as expected');
}
const edit=bytes+'\n// neutral cache-revision mutation\n';
const rev=crypto.createHash('sha256').update(edit,'utf8').digest('hex');
const newRev=crypto.createHash('sha256').update(bytes,'utf8').digest('hex');
const scriptTag='<script src="../blockly_v2/project_ui.js?rev='+newRev+'"></script>';
probe('old nominal','old',oldPage,bytes,true);
probe('old silently accepts changed source','old',oldPage,edit,true);
probe('old falsely rejects fresh arbitrary rev','old',newPage,bytes,false);
probe('new nominal','new',newPage,bytes,true);
probe('new rejects unchanged URL after content edit','new',newPage,edit,false);
probe('new accepts revised source and corresponding URL','new',newPage.replace(newRev,rev),edit,true);
probe('new rejects unversioned script','new',newPage.replace('?rev='+newRev,''),bytes,false);
probe('new rejects original calendar tag','new',oldPage,bytes,false);
probe('new rejects two active occurrences','new',newPage.replace(scriptTag,scriptTag+'\n'+scriptTag),bytes,false);
probe('new rejects commented correct token with active stale script','new',newPage.replace(scriptTag,'<!--'+scriptTag+'-->'+scriptTag.replace(newRev,'stale')),bytes,false);
probe('new retains CRLF checkout identity','new',newPage,bytes.replace(/\n/g,'\r\n'),true);
