"""Non-authorizing diagnostic: conditional command-resource bound, no value evaluation."""
import sys,json,subprocess
from pathlib import Path
from collections import namedtuple
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools/physical'))
import high_level_timing as t
R=namedtuple('R','seconds motions horizontal_m vertical_m reads')
ZERO=R(0.,0,0.,0.,0)
def add(a,b):return R(*(x+y for x,y in zip(a,b)))
def join(a,b):return R(*(max(x,y) for x,y in zip(a,b)))
def merge(*maps):
 r={}
 for m in maps:
  for speed,value in m.items():
   r[speed]=join(r[speed],value) if speed in r else value
 return r
def count_reads(e):
 if not isinstance(e,dict):return 0
 return int(e.get('kind')=='range')+count_reads(e.get('left'))+count_reads(e.get('right'))
def step_cost(n,bounds,speed):
 k=n['kind'];p=t.HighLevelTimingPolicy(speed)
 if k in ('move','vertical'):
  if k=='move':
   upper=min(t.MAX_MOVE_DISTANCE_M,bounds['move.distance_m']['max'],
      bounds['move.lateral.distance_m' if n['direction'] in ('left','right') else 'move.forward.distance_m']['max'])
  else: upper=min(t.MAX_VERTICAL_DISTANCE_M,bounds['vertical.distance_m']['max'])
  v=n['distance_m'];d=upper if isinstance(v,dict) else v
  # The source profile and physical timing bounds are independently checked.
  if d>upper:raise ValueError('literal exceeds intersection')
  return R(p.horizontal_move_duration(d) if k=='move' else p.vertical_move_duration(d),1,d if k=='move' else 0,d if k=='vertical' else 0,count_reads(v))
 if k=='turn':return R(p.turn_duration(n['angle_deg']),1,0.,0.,0)
 if k=='wait':return R(n['seconds'],0,0.,0.,0)
 if k in ('takeoff','land','set_speed','set_light'):
  return R(0,0,0,0,count_reads(n.get('height_m')))
 if k=='set_variable':return R(0,0,0,0,count_reads(n['value']))
 raise ValueError(f'unknown statement {k}')
def fold_seq(ns,bounds,states):
 for n in ns:
  k=n['kind']
  if k=='if':
   test=R(0,0,0,0,count_reads(n['condition']))
   states={s:add(r,test) for s,r in states.items()}
   states=merge(fold_seq(n['then'],bounds,states),fold_seq(n.get('else',[]),bounds,states))
  elif k in ('repeat','while','call'):
   if k=='call':
    states=fold_seq(n['body'],bounds,states);continue
   if k=='repeat':
    for _ in range(n['count']):states=fold_seq(n['body'],bounds,states)
    continue
   # Count each condition, including the final test and over-limit failure.
   test=R(0,0,0,0,count_reads(n['condition']))
   states={s:add(r,test) for s,r in states.items()}
   exits=states
   for _ in range(n['max_iterations']):
    states=fold_seq(n['body'],bounds,states)
    states={s:add(r,test) for s,r in states.items()}
    exits=merge(exits,states)
   states=exits
  elif k=='set_speed':
   speed=n['speed_m_s'];t.HighLevelTimingPolicy(speed)
   states={speed:join_values(states.values())}
  else:
   states={s:add(r,step_cost(n,bounds,s)) for s,r in states.items()}
 return states
def join_values(rs):
 r=ZERO
 for x in rs:r=join(r,x)
 return r
def summarize(ast,bounds):return join_values(fold_seq(ast['program'],bounds,{t.DEFAULT_HORIZONTAL_SPEED_M_S:ZERO}).values())

def trace_resources(trace):
 p=t.HighLevelTimingPolicy();r=ZERO
 for k,*args in trace:
  if k=='setSpeed':p.set_horizontal_speed(args[0])
  elif k=='move':r=add(r,R(p.horizontal_move_duration(args[1]),1,args[1],0,0))
  elif k=='vertical':r=add(r,R(p.vertical_move_duration(args[1]),1,0,args[1],0))
  elif k=='turn':r=add(r,R(p.turn_duration(args[0]),1,0,0,0))
  elif k=='wait':r=add(r,R(args[0],0,0,0,0))
  elif k=='readRange':r=add(r,R(0,0,0,0,1))
  elif k not in ('takeoff','land','setLight'):raise ValueError(k)
 return r

def main():
 if len(sys.argv)>2:raise ValueError('usage: probe.py [private_compiled_ast_records.json]')
 script=Path(__file__).with_name('probe.js')
 child=subprocess.run(['node',str(script),*sys.argv[1:]],capture_output=True,check=True,text=True,timeout=30)
 data=json.loads(child.stdout)
 for row in data['synthetic']:
  bound=summarize(row['ast'],row['bounds']);actual=trace_resources(row['trace'])
  # Only an indicative resource contrast, not an outward-rounded safety proof.
  if not all(x<=y+1e-8 for x,y in zip(actual,bound)):
   raise AssertionError('resource contrast failed '+row['id'])
  if row['id'] in ('early-exit','3-iterations','loop-limit','sensor-only-limit','slow-branch','fast-branch'):
   print(row['id'],row['status'],'cost',row['budget'],'observed',actual,'structural',bound)
 print(len(data['synthetic']),'synthetic traces satisfy the componentwise summary')
 print('prefix tests',json.dumps(data['syntheticPrefixes']))
 for row in data['privateRows']:
  r=summarize(row['ast'],row['bounds'])
  print('A'+str(row['activity']),row['budget'],r.motions,round(r.seconds,3),round(r.horizontal_m,3),round(r.vertical_m,3),r.reads)
 if data['privatePrefix'] is not None:
  print('A8 prefix',json.dumps(data['privatePrefix']))
 print('CONDITIONAL_DIAGNOSTIC_ONLY; flight_authorized=false; physical_qualification=UNPROVEN')

if __name__=='__main__':main()
