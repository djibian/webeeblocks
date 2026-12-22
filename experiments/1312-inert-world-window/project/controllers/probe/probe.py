from controller import Supervisor
from pathlib import Path
import sys, uuid
s = Supervisor()
label = sys.argv[1]
assert label in ('A','B')
instance = uuid.uuid4().hex
root = Path(__file__).resolve().parents[2]
print('INERT_START', label, instance, flush=True)
while s.step(int(s.getBasicTimeStep())) != -1:
    msg=s.wwiReceiveText()
    if msg=='PING': s.wwiSendText('INERT '+label+' '+instance)
    elif msg=='NEXT '+instance:
        print('INERT_SWITCH',label,instance,flush=True)
        s.worldLoad(str(root/'worlds'/('B.wbt' if label=='A' else 'A-return.wbt')))
        break
