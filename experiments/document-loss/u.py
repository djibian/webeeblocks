from pathlib import Path
src=Path('tools/ci/probe_blockly_procedures_ui.mjs').read_text()
s=src[:src.index(' await page.waitForFunction(()=>workspace.getAllBlocks(false).length===11);')]
s=s[:s.index(',args:[')]+s[s.index('}).catch(error=>{server.close()'):]
s=s.replace("try{\n await page.goto", """page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,320))});
try{
 await page.goto""")
s+="""
 await page.waitForFunction(()=>!window.runtimeProjectPending);
 const result=await page.evaluate(()=>({status:runtimeState.textContent,files:projectFileState.textContent,blocks:workspace.getAllBlocks(false).map(b=>b.type),ready:runtimeBackend.ready,mode:document.body.dataset.projectFileMode,messages:window.testMessages}));
 console.log('U_OBS',JSON.stringify({...result,errors}));
 fs.writeFileSync(process.env.EVIDENCE,JSON.stringify({...result,errors}));
 if(!result.ready||errors.length)throw Error('not ready');
}finally{await browser.close();server.close();}
"""
Path('tools/ci/check-u.mjs').write_text(s)
