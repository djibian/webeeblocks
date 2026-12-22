from controller import Supervisor
from pathlib import Path
import sys, uuid
s = Supervisor()
label = sys.argv[1]
assert label in ('H','A','B')
instance = uuid.uuid4().hex
root = Path(__file__).resolve().parents[2]
print('INERT_START', label, instance, flush=True)
while s.step(int(s.getBasicTimeStep())) != -1:
    msg=s.wwiReceiveText()
    if msg=='PING': s.wwiSendText('INERT '+label+' '+instance)
    elif msg in ('SELECT A '+instance, 'SELECT B '+instance):
        target=msg.split()[1]
        print('INERT_SWITCH',label,instance,target,flush=True)
        s.worldLoad(str(root/'worlds'/({'A':'A-return.wbt','B':'B.wbt'}[target])))
        break
