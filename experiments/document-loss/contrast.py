import os,sys,asyncio,json,pathlib,contextlib
from aiohttp import web,WSMsgType
from playwright.async_api import async_playwright
sys.path.insert(0,"packaging/windows")
import progression_launcher as launcher
root=pathlib.Path(sys.argv[1]).resolve()
async def trial(browser,code,mode='idle',lesson=1):
    ctx=await browser.new_context()
    errors=[];sent=[]; conns=[]
    setup="""window.pick=async()=>await (await navigator.storage.getDirectory()).getFileHandle("document.wbb",{create:true});
    window.showSaveFilePicker=()=>pick();window.showOpenFilePicker=async()=>[await pick()];""" if not mode.startswith("qt") else """window.showOpenFilePicker=window.showSaveFilePicker=undefined;"""
    if not os.environ.get('FIREFOX'):await ctx.add_init_script(setup)
    stack=contextlib.ExitStack()
    port=stack.enter_context(launcher.asset_server(root))
    html=launcher.rewrite_html(root,lesson,"dummy",port)
    async def serve(request):
        if request.headers.get('Upgrade','').lower()!="websocket":return web.Response(content_type="text/html",text=html if 'robot_windows' in request.path else '<html>Launch</html>')
        ws=web.WebSocketResponse();await ws.prepare(request);conns.append(ws)
        async def answer(m):await ws.send_str('robot:'+json.dumps({"message":m,"name":"test"},separators=(',',':')))
        async for message in ws:
            if message.type!=WSMsgType.TEXT:continue
            m=message.data.removeprefix('robot:test:');sent.append(m);f=m.split(' ')
            if m.endswith(' HELLO') and mode!='start':await answer('WEBEEBLOCKS_RUNTIME_V2 READY HELLO')
            elif m.startswith('GP_ROUTE_FPS_V1 GET '):await answer('GP_ROUTE_FPS_V1 CURRENT '+f[2]+' fps=20')
            elif m.startswith('WEBEEBLOCKS_FILE_BROKER_V1 REQUEST') and f[3]=='CAPABILITIES':await answer('WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE '+f[2]+' CAPABILITIES {"protocol":1,"operationsReady":true,"sameFileSave":true,"canonicalExtension":".wbb"}')
            elif m.startswith('WEBEEBLOCKS_FILE_BROKER_V1 REQUEST') and f[3]=='SAVE_AS' and mode!='qt':
                await answer('WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE '+f[2]+' SAVE_AS OK mytoken ZmlsZS53YmI=')
            elif m.startswith("GP_ROUTE_CLOCK_V1 SUBSCRIBE"):await answer("GP_ROUTE_CLOCK_V1 ACK "+f[2]+" attempt=1")
            elif m.startswith('GP_ROUTE_PAUSE_V1 PAUSE ') and mode!='pausing':await answer(m.replace(' PAUSE ',' PAUSED '))
            elif m.startswith("WEBEEBLOCKS_RUNTIME_V2 REQUEST"):
                payload={'ADMISSION':'VALUE 1','TAKEOFF':'OK','LAND':'OK','COMPLETE':'OK','OUTCOME':'STATE not-achieved','RESET':'OK','STOP':'OK'}.get(f[3])
                if f[3]=="TAKEOFF" and mode in ['flight','stop']:payload=None
                if f[3]==mode.upper() or (f[3]=='OUTCOME' and mode=='poll'):payload='ERR OUTCOME_UNAVAILABLE' if mode=='poll' else None
                if payload:await answer('WEBEEBLOCKS_RUNTIME_V2 RESPONSE '+f[2]+' '+payload)
        return ws
    app=web.Application();app.router.add_route('*','/{any:.*}',serve)
    runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,"127.0.0.1",0);await site.start()
    base="http://127.0.0.1:"+str(runner.addresses[0][1])
    try:
        index=await ctx.new_page();await index.goto(base)
        async with ctx.expect_page() as info:
            await index.evaluate('window.open("/robot_windows/grand_prix_route_v2/grand_prix_route_v2.html?name=test");void 0')
        p=await info.value;p.set_default_timeout(7000);p.on("pageerror",lambda e: errors.append(str(e)))
        p.on("console",lambda e:print('STATE',e.text[:400]) if e.type=='error' else None)
        await p.wait_for_function('window.WebeeBlocksProjectManager && window.runtimeBackend && (window.runtimeBackend?.ready || '+str(mode=="start").lower()+')')
        await p.evaluate("""() => {let a=workspace.newBlock("webeeblocks_v2_takeoff"), h=workspace.newBlock("math_number"), l=workspace.newBlock("webeeblocks_v2_land");
           h.setFieldValue("0.5","NUM");a.getInput("HEIGHT").connection.connect(h.outputConnection);a.nextConnection.connect(l.previousConnection);
           for(let b of [a,h,l]){b.initSvg();b.render()} window.testHeight=h;window.oldBackend=runtimeBackend;}""")
        await p.wait_for_timeout(90)
        if mode.startswith('qt'):
            await p.click('#projectSaveAs')
            if mode=='qt-save':
                await p.wait_for_function('!runtimeProjectPending && !projectSave.disabled')
                await p.click('#projectSave')
            if mode=='qt-open':
                await p.wait_for_function('!runtimeProjectPending && !projectSave.disabled')
                await p.click('#projectOpen')
        elif mode=='picker':
            await p.evaluate('() => {window.showSaveFilePicker=()=>new Promise(r=>window.resolvePick=r)}')
            await p.click('#projectSaveAs')
        else:
            await p.click('#projectSaveAs')
            await p.wait_for_function("!runtimeProjectPending && !projectSave.disabled")
            await p.evaluate('testHeight.setFieldValue("0.6","NUM")')
        if mode in ['flight','stop','pause','pausing','outcome','reset','poll','healthy','resume']:
            if mode in ['pause','pausing','resume']:await p.check('#stepMode')
            await p.click('#submit')
            if mode in ['pause','resume']:await p.wait_for_function('runtimeDebug.waiter?.ready')
            if mode=='resume':await p.click('#stepContinue')
            if mode in ['reset','healthy']:
                await p.wait_for_function('runtimeTerminal && !runtimeOutcomePending')
                await p.click('#resetSimulation')
                if mode=='healthy':await p.wait_for_function('!runtimeResetPending && !runtimeTerminal')
            if mode=='stop':
                await asyncio.sleep(.075)
                await p.click('#submit')
        await p.wait_for_timeout(110)
        before=await p.evaluate('({runtimeRunning, runtimeResetPending, runtimeStopPending,runtimeOutcomePending, runtimeProjectPending,state:runtimeState.textContent,readonly:workspace.isReadOnly(),ver:Blockly.VERSION})')
        assert before['ver']=='13.2.1'
        if mode in ['flight','pausing','pause','resume','stop']:assert before['runtimeRunning'] and before['readonly']
        if mode in ['poll','outcome']:assert before['runtimeOutcomePending']
        if mode.startswith('qt') or mode=='picker':assert before['runtimeProjectPending']
        if mode=='reset':assert before['runtimeResetPending']
        if mode=='stop':assert before['runtimeStopPending']
        if mode in ['healthy','idle']:assert before['state']=='PRÊT'
        if mode=='healthy':assert any(i.endswith(' RESET') for i in sent)
        ws=conns[-1]
        n_msg=len(sent)
        if code==0:
            # One Webots message batch: the restart and a plausible stale reply.
            frames=['WEBEEBLOCKS_RUNTIME_V2 READY','WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK']
            await ws.send_str('\n'.join('robot:'+json.dumps({"message":x,"name":"test"},separators=(',',':')) for x in frames))
        elif code==1006:ws._req.transport.abort()
        else:await ws.close(code=code)
        stack.close()
        await asyncio.sleep(.18)
        if p.is_closed():
            print(code,mode,"CLOSED",before,flush=True)
            assert not os.environ.get("CHECK")
            return
        if mode=='picker':await p.evaluate('resolvePick(pick())')
        await p.wait_for_timeout(110)
        after=await p.evaluate("""({state:runtimeState.textContent,detail:runtimeDetail.textContent,ready:runtimeBackend?.ready,run:!submit.disabled,reset:!document.querySelector('#resetSimulation').disabled,save:!projectSave.disabled,readonly:workspace.isReadOnly(),busy:runtimeProjectPending,files:projectFileState.textContent,queued:robotWindow.pendingMsgs.length, blocks:workspace.getAllBlocks(false).length,active:runtimeRunning||runtimeOutcomePending||runtimeResetPending||runtimeStopPending})""")
        print(code,mode, before,after,[v.split(' ')[3] if ' REQUEST ' in v else v[:21] for v in sent][-10:],errors,flush=True)
        if os.environ.get("CHECK"):
            assert not errors and not any(after[k] for k in ['run','reset','readonly','active','busy','queued']) and after["blocks"]==3 and after['state']=='ERREUR'
            await p.evaluate('async()=>{oldBackend.handleMessage("WEBEEBLOCKS_RUNTIME_V2 READY");oldBackend.handleMessage("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK");await Promise.all([resetSimulation(),runProgram(),stopSimulation()]);}')
            assert await p.evaluate('submit.disabled && document.getElementById("resetSimulation").disabled && !oldBackend.ready && robotWindow.pendingMsgs.length===0')
            if not mode.startswith("qt"):
                assert after['save']
                await p.evaluate('testHeight.setFieldValue("0.7","NUM")')
                await p.click('#projectSave');await p.wait_for_function("!runtimeProjectPending")
                assert await p.evaluate('async()=> JSON.parse(await (await (await pick()).getFile()).text()).workspace.blocks.blocks[0].inputs.HEIGHT.block.fields.NUM===0.7')
                await p.evaluate("workspace.clear()")
                await p.click('#projectOpen');await p.wait_for_function("!runtimeProjectPending && workspace.getAllBlocks(false).length === 3")
                assert await p.evaluate('submit.disabled && document.getElementById("resetSimulation").disabled && workspace.getAllBlocks(false).some(b=>b.getFieldValue("NUM")===0.7)')
            else:assert not after['save'] and await p.evaluate('projectOpen.disabled && projectSaveAs.disabled')
            assert len(conns)==1
            if code==0:assert len(sent)==n_msg
            if mode=='stop':assert 'pas confirmé' in after['detail']
            else:assert 'Session Webots interrompue' in after['detail']
            if mode.startswith('qt'):assert 'non confirmée' in after['files']
    except Exception:
        if not p.is_closed():
            print("EXC",code, mode,errors, [v[:80] for v in sent][-15:], await p.evaluate("({state:document.body.dataset,files:projectFileState.textContent,detail:runtimeDetail.textContent,backend:runtimeBackend?.ready})"))
        raise
    finally:
        stack.close();await ctx.close();await runner.cleanup()
async def main():
    async with async_playwright() as pw:
        browser=await pw.firefox.launch() if os.environ.get("FIREFOX") else await pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        print(browser.version)
        for pair in sys.argv[2:]:
            code,mode,*lesson=pair.split('/')
            print("TEST",pair,flush=True)
            try:await asyncio.wait_for(trial(browser,int(code),mode,int(lesson[0]) if lesson else 1),25)
            except Exception as e:
                if "closed" in str(e) and not os.environ.get("CHECK"):print("CLOSED",pair,str(e)[:100]);continue
                raise
        await browser.close()
        print("PASS",sys.argv[2:])
asyncio.run(main())
