# Local loopback neutral fixture; requires curl and Python; prepare_exact.py is the exact read-only helper blob e421b9cf12df2913a16280f925885f8653c5ccbb.
# Generate a one-day local-only test TLS certificate with localhost IP SAN and trust it only for this fixture. Do not edit product trust policy.
import os, ssl, threading, time, subprocess, hashlib, ast, json
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
PAYLOAD=b"neutral test package exact bytes\n"
src=ast.parse(Path("prepare_exact.py").read_text())
f=next(n for n in src.body if isinstance(n,ast.FunctionDef) and n.name=="verify_chrome")
mod=ast.Module(body=[f],type_ignores=[]); gl={"Path":Path,"os":os,"hashlib":hashlib}
exec(compile(mod,"exact_verify","exec"),gl);verify=gl["verify_chrome"]
digest=hashlib.sha256(PAYLOAD).hexdigest()
class Quiet(BaseHTTPRequestHandler):
 def do_GET(self):
  self.server.requests+=1
  data=self.server.payload
  self.send_response(200);self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
 def log_message(self,*a):pass
def run(label,flags,delay,payload=PAYLOAD):
 server=HTTPServer(("127.0.0.1",0),Quiet,bind_and_activate=False)
 server.server_bind();server.requests=0;server.payload=payload
 context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain("cert.pem","key.pem")
 server.socket=context.wrap_socket(server.socket,server_side=True)
 port=server.server_address[1]
 def launch():
  time.sleep(delay);server.server_activate();server.timeout=2;server.handle_request()
 th=threading.Thread(target=launch,daemon=True);th.start()
 out=Path(label+".deb");out.unlink(missing_ok=True)
 start=time.monotonic()
 p=subprocess.run(["curl","--fail","--silent","--show-error","--proto","=https","--noproxy","*","--cacert","cert.pem","--connect-timeout","2",*flags,"--output",str(out),"https://127.0.0.1:"+str(port)+"/fixture"],capture_output=True,timeout=12)
 elapsed=time.monotonic()-start
 actual=None
 if p.returncode==0:
  try:verify(out,len(PAYLOAD),digest);actual="VERIFIED"
  except ValueError:actual="REFUSED"
 th.join(timeout=3);server.server_close()
 return {"label":label,"curl":p.returncode,"duration":round(elapsed,3),"httpRequests":server.requests,"verification":actual,"stderr":p.stderr.decode()[:300]}
flags=["--retry","1","--retry-connrefused","--retry-max-time","15"]
results=[run("baseline",[],0.3),run("candidate",flags,0.3),run("candidate-bad-content",flags,0.3,b"X"*len(PAYLOAD)),run("candidate-still-unavailable",flags,2.0)]
print(json.dumps(results,indent=2))
assert results[0]["curl"]==7 and results[0]["httpRequests"]==0
assert results[1]["curl"]==0 and results[1]["verification"]=="VERIFIED" and results[1]["httpRequests"]==1
assert results[2]["curl"]==0 and results[2]["verification"]=="REFUSED"
assert results[3]["curl"]==7 and results[3]["httpRequests"]==0
print("PASS bounded pinned acquisition contrast")
