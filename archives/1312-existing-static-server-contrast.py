# Inputs alongside this file (copy via Git at exact main eee061fd21d19311adcebe4c7e2d0ab7d682ba43):
# launcher.source: packaging/windows/progression_launcher.py
# ui.source: plugins/robot_windows/blockly_v2/project_ui.js
# manager.source: plugins/robot_windows/blockly/webeeblocks/project_files.js
# transport.source: plugins/robot_windows/blockly/webeeblocks/project_file_wwi_transport.js
# Only the exact six passive HTTP definitions are evaluated; all served bytes
# are neutral fixtures. Local contrast PASS 23 Dec 2026.
import ast, hashlib, threading, tempfile, subprocess, json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

D = Path(__file__).parent
def blob(b):
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
raw=(D/"launcher.source").read_bytes()
print("launcher",blob(raw))
assert blob(raw) == "a5aa0d0f7c78e020712bb1137ff7814ec5038fb3"
tree=ast.parse(raw)
names={"refuse","reparse","within","checked_file","asset_server"}
selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="MIME" for t in n.targets)]
assert len(selected)==6
exec(compile(ast.Module(body=selected,type_ignores=[]),"<exact generic methods>","exec"))
paths={
"ui":"plugins/robot_windows/blockly_v2/project_ui.js",
"manager":"plugins/robot_windows/blockly/webeeblocks/project_files.js",
"transport":"plugins/robot_windows/blockly/webeeblocks/project_file_wwi_transport.js"}
expected={
"ui":"b841859990728671d1d8c2c8346f62c572585e60",
"manager":"9618d9c26e34e4fd580de3d3d060904370e62112",
"transport":"f7d2b6fa79d4b9de77e46f7371cc39537d799d84"}
for k in paths:
    raw=(D/(k+".source")).read_bytes()
    print(k,blob(raw))
    assert blob(raw)==expected[k]
opener=build_opener(ProxyHandler({}))
def request(port,path,expected_status,method="GET"):
    try:
        r=opener.open(Request("http://127.0.0.1:"+str(port)+path,method=method),timeout=4)
    except HTTPError as e:
        r=e
    with r:
        content=r.read()
        assert r.status==expected_status,(path,r.status,expected_status)
        print(method,path,r.status,r.headers.get("Content-Type"))
        return content,r.headers
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    f={
        "/plugins/robot_windows/blockly_v2/welcome.html":b'<script src="../blockly/webeeblocks/project_files.js"></script><script src="project_ui.js"></script>',
        "/plugins/robot_windows/blockly_v2/catalogue.json":b'{"names":["fictif"],"counts":[1]}',
        **{"/"+v:("/* neutral fixture "+k+" */").encode() for k,v in paths.items()}}
    for p,b in f.items():
        dest=root/p.lstrip("/")
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(b)
    outside=root/"private.json"
    outside.write_bytes(b"must not be accessible")
    (root/"plugins/robot_windows/blockly_v2/in_root_link.js").symlink_to(root/paths["ui"])
    (root/"plugins/robot_windows/blockly_v2/outside_link.json").symlink_to(outside)
    with asset_server(root) as port:
        for p,b in f.items():
            body,headers=request(port,p,200)
            assert body==b
            assert headers["Access-Control-Allow-Origin"]=="*"
            assert "no-store" in headers["Cache-Control"]
            suffix=Path(p).suffix
            assert headers["Content-Type"]==MIME[suffix]
        # Dynamic import uses a synthetic main script URL to exercise only URL resolution, no need to load it.
        q=subprocess.check_output(["node","-e",'console.log(new URL("../blockly/webeeblocks/project_file_wwi_transport.js?rev=20261015-control-busy",process.argv[1]).href)',f"http://127.0.0.1:{port}/plugins/robot_windows/blockly_v2/main.js"],text=True).strip()
        assert urlsplit(q).path=="/"+paths["transport"]
        body,h=request(port,urlsplit(q).path+"?"+urlsplit(q).query,200)
        assert body==f["/"+paths["transport"]]
        for p in ("/document","/blockly.js","/project-files.js","/project-ui.js","/blockly/webeeblocks/project_file_wwi_transport.js?rev=20261015-control-busy","/private.json","/plugins/robot_windows/blockly_v2/","/plugins/robot_windows/blockly_v2/missing.js","/plugins/robot_windows/blockly_v2/in_root_link.js","/plugins/robot_windows/blockly_v2/outside_link.json","/plugins/robot_windows/blockly_v2/%2e%2e/%2e%2e/%2e%2e/private.json"):
            request(port,p,404)
        request(port,"/"+paths["ui"],405,"POST")
        request(port,"/"+paths["ui"],501,"PUT")
        assert outside.read_bytes()==b"must not be accessible"
    print("PASS contract: 3 exact module locations, static page, JSON, version query; fixture aliases and link/escape/write refusals")
