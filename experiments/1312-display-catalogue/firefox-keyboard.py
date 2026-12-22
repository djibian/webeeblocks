#!/usr/bin/env python3
"""Standalone neutral display catalogue, using only local WebDriver and keyboard."""
import json, os, pathlib, signal, socket, subprocess, time, urllib.error, urllib.request
out=pathlib.Path("display-firefox-result.json")
result={"status":"UNPROVEN","phases":[]}
proc=None; session=None
def req(method,path,body=None,timeout=15):
    data=None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(base+path,data=data,method=method,headers={"Content-Type":"application/json"}),timeout=timeout) as r:
        return json.load(r)["value"]
def execute(script):
    return req("POST",f"/session/{session}/execute/sync",{"script":script,"args":[]})
def keys(*values):
    actions=[]
    for v in values:
        actions += [{"type":"keyDown","value":v},{"type":"keyUp","value":v}]
    return req("POST",f"/session/{session}/actions",{"actions":[{"type":"key","id":"keyboard","actions":actions}]})
def snapshot(label):
    state=execute("return {focus:document.activeElement.id,activity:document.getElementById('activity').value,variant:document.getElementById('variant').value,variantDisabled:document.getElementById('variant').disabled,variants:document.getElementById('variant').options.length,status:document.getElementById('status').textContent,events:window.observedChanges||[]}")
    result["phases"].append({"label":label,"state":state})
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return state
try:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    with open("display-geckodriver.log","w") as log:
        proc=subprocess.Popen(["geckodriver","--host","127.0.0.1","--port",str(port)],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        for _ in range(30):
            try:
                if req("GET","/status")["ready"]: break
            except (OSError,ValueError,KeyError): pass
            time.sleep(.5)
        else: raise RuntimeError("driver not ready")
        start=time.monotonic(); result["session_request_started"]=True
        reply=req("POST","/session",{"capabilities":{"alwaysMatch":{"browserName":"firefox","moz:firefoxOptions":{"args":["-headless"]}}}},timeout=45)
        result["session_creation_seconds"]=round(time.monotonic()-start,3)
        session=reply["sessionId"];result["browser"]=reply["capabilities"]["browserVersion"]
        url=pathlib.Path("experiments/1312-display-catalogue/index.html").resolve().as_uri()
        req("POST",f"/session/{session}/url",{"url":url+"?verify=1"})
        result["oracle"]=execute("return document.body.dataset.catalogueVerdict")
        assert result["oracle"]=="PASS_DISPLAY_ONLY_8_ACTIVITIES_35_ORDINALS_5_REFUSALS"
        req("POST",f"/session/{session}/url",{"url":url})
        execute("window.observedChanges=[]; document.addEventListener('change',e=>window.observedChanges.push({id:e.target.id,value:e.target.value,trusted:e.isTrusted}));")
        initial=snapshot("neutral")
        assert initial["activity"]=="" and initial["variantDisabled"]
        keys("\ue004")
        assert snapshot("tab-to-activity")["focus"]=="activity"
        keys("\ue010")
        a=snapshot("keyboard-last-activity")
        assert a["activity"]=="8" and not a["variantDisabled"] and a["variants"]==13 and a["variant"]==""
        keys("\ue004")
        assert snapshot("tab-to-variant")["focus"]=="variant"
        keys("\ue010")
        b=snapshot("keyboard-last-variant")
        assert b["variant"]=="12" and "Parcours 12" in b["status"]
        req("POST",f"/session/{session}/actions",{"actions":[{"type":"key","id":"keyboard","actions":[{"type":"keyDown","value":"\ue008"},{"type":"keyDown","value":"\ue004"},{"type":"keyUp","value":"\ue004"},{"type":"keyUp","value":"\ue008"}]}]})
        assert snapshot("reverse-tab")["focus"]=="activity"
        keys("\ue011","\ue015")
        c=snapshot("keyboard-other-activity")
        assert c["activity"]=="1" and c["variant"]=="" and c["variants"]==2
        assert any(e["id"]=="activity" and e["value"]=="8" and e["trusted"] for e in c["events"])
        assert any(e["id"]=="variant" and e["value"]=="12" and e["trusted"] for e in c["events"])
        assert any(e["id"]=="activity" and e["value"]=="1" and e["trusted"] for e in c["events"])
        result["status"]="PASS_DISPLAY_FIREFOX_AND_TRUSTED_KEYBOARD"
except Exception as e:
    result["error"]=repr(e)
finally:
    if session:
        try:req("DELETE",f"/session/{session}")
        except Exception as e:result["session_retirement_error"]=repr(e);result["status"]="UNPROVEN"
    if proc:
        try:os.killpg(proc.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            proc.wait();result["status"]="UNPROVEN"
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(result["status"])
if result["status"]!="PASS_DISPLAY_FIREFOX_AND_TRUSTED_KEYBOARD": raise SystemExit(1)
