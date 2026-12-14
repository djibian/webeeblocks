"""Raw ZIP analysis for the local restore contrast; not independent V5 review."""
import hashlib, json, math, sys, zipfile
from pathlib import Path
out=Path(sys.argv[1])
old_path=Path(sys.argv[2])
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(x): return hashlib.sha256(x).hexdigest()
def norm(xs): return math.sqrt(sum(x*x for x in xs))
def load(path, count):
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None,'CRC')
        names=z.namelist()
        result=[n for n in names if n.rsplit('/',1)[-1]=='result.json']
        need(len(result)==1,'summary')
        summary=json.loads(z.read(result[0]))
        need(summary['native_starts']==count and summary['engine_sha256']=='e45a90b580a00f50dc08746e6f43d1a86a83fcf1b23f55538737309154150545','engine')
        data={}; worlds=set()
        for item in summary['observations']:
            arm=item['arm']
            matches=[n for n in names if n.endswith('/'+arm+'/ground.json')]
            need(len(matches)==1 and arm not in data,'inventory')
            path=matches[0]
            raw=z.read(path); world=z.read(path.replace('ground.json','world.wbt'))
            need(sha(raw)==item['proof_sha256'] and sha(world)==item['world_sha256'],'digest')
            worlds.add(sha(world))
            log=z.read(path.replace('ground.json','native.log')).decode(errors='replace').splitlines()
            need(log.count('EXPERIMENT_GROUND_SHA256 '+sha(raw))==1 and log.count('EXPERIMENT_COMPLETE '+arm)==1,'native witness')
            need(not any('Traceback (most recent call last)' in l or l.startswith('ERROR:') or 'Segmentation fault' in l for l in log),'native error')
            d=json.loads(raw); need(d['arm']==arm and item['incoming']==d['incoming'],'arm')
            data[arm]=(d,item)
        need(len(worlds)==1 and len(data)==count,'matrix')
        return data, len(names)
def analyze(d):
    rows=d['samples']; t0=rows[0]['time_ms']
    need(len(rows)==627 and all(row['time_ms']==t0+8*i for i,row in enumerate(rows)), 'clock')
    ref=d['reference']['rpy']; origin=d['origin']
    first=start=None; bad={}; period_counts={}; missing=0
    for i,row in enumerate(rows[1:],1):
        p=row['gps']; a=row['rpy']; g=row['gyro']; prev=rows[i-1]['gps']; t=i*8
        periods=tuple(row['sampling_periods'])
        period_counts[str(periods)]=period_counts.get(str(periods),0)+1
        if any(v is None for v in p+a+g+prev+ref):
            start=None; missing+=1
            bad['missing_sensor_or_previous_gps']=bad.get('missing_sensor_or_previous_gps',0)+1
            continue
        v=[(x-y)/.008 for x,y in zip(p,prev)]
        tests=(periods==(8,8,8),abs(p[0]-origin[0])<.03,abs(p[1]-origin[1])<.03,
               abs(p[2]-origin[2])<.05,norm(v[:2])<.12,abs(v[2])<.15,
               abs(a[0]-ref[0])<math.pi/90,abs(a[1]-ref[1])<math.pi/90,
               abs(math.remainder(a[2]-ref[2],2*math.pi))<math.pi/90,
               *(abs(x)<.1 for x in g))
        if all(tests):
            if start is None: start=t
            if first is None and t-start>=500: first=t
        else:
            start=None
            for key,ok in zip(('periods','x','y','z','xy','vz','roll','pitch','yaw','gx','gy','gz'),tests):
                if not ok: bad[key]=bad.get(key,0)+1
    return dict(window_ms=first,failures=bad,omega=max(norm(row['velocity'][3:]) for row in rows[1:]),
                max_xy=max(norm(row['position'][:2]) for row in rows[1:]),period_counts=period_counts,
                missing_samples=missing,first_tick=rows[1],second_tick=rows[2],final=rows[-1])
current,entries=load(out/'16738255504.zip',6)
baseline,_=load(old_path,8)
need(set(current)=={'free','free-restore','deep-tilt','deep-tilt-restore','deep-tilt-spin','deep-tilt-spin-restore'},'arm matrix')
metrics={}
for arm,(d,item) in current.items():
    a=analyze(d)
    need(a['window_ms']==item['sensor_window_end_ms'] and a['failures']==item['sensor_failures'],'sensor reanalysis')
    need(math.isclose(a['omega'],item['max_angular_velocity'],abs_tol=1e-12) and math.isclose(a['max_xy'],item['max_horizontal_displacement'],abs_tol=1e-12),'physical reanalysis')
    metrics[arm]=a
def strip_period(row): return {k:v for k,v in row.items() if k!='sampling_periods'}
contrasts={}
for arm in ('free','deep-tilt','deep-tilt-spin'):
    original=current[arm][0]; restore=current[arm+'-restore'][0]; old=baseline[arm][0]
    ref=current['free-restore'][0]
    contrasts[arm]=dict(incoming_equal=original['incoming']==restore['incoming'],
                       prior_control_equal_samples=sum(strip_period(x)==y for x,y in zip(original['samples'],old['samples'])),
                       prior_control_equal_incoming=strip_period(original['incoming'])==old['incoming'],
                       restore_free_equal_post_samples=sum(x==y for x,y in zip(restore['samples'][1:],ref['samples'][1:])))
record=dict(claim='raw ZIP reanalysis; sampled sensor predicates, not C Runtime ACK or independent V5 review',
            zip_entries=entries,observations=metrics,contrasts=contrasts)
(out/'raw-reanalysis.json').write_text(json.dumps(record,indent=2,allow_nan=False)+'\n')
print(json.dumps({a:{k:m[k] for k in ('window_ms','omega','max_xy','failures','period_counts','missing_samples')} for a,m in metrics.items()}))
print(json.dumps(contrasts))
