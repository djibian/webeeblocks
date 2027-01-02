"""Research only. Classify IPC chronology, never infer activation payload."""
import json
import sys
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def classify(trace):
    require(trace['dataLossOccurred'] is False and trace['truncated'] is False, 'loss')
    events = trace['events']
    require(len(events) == trace['retained'], 'incomplete')
    def item(e):
        require(e['ph']=='X' and e['dur']>0, 'missing interval')
        return (e['ts'], e['ts']+e['dur'], e['pid'], e['tid'])
    def unique(rows):
        row, = rows
        return row
    def main(row, name, thread):
        require(any(e['name']=='process_name' and e['pid']==row[2] and
                    e['args']['name']==name for e in events), 'process')
        require(any(e['name']=='thread_name' and (e['pid'], e['tid'])==row[2:] and
                    e['args']['name']==thread for e in events), 'thread')
    keys = [e for e in events if e['name']=='WebFrameWidgetImpl::HandleInputEvent'
            and e['args']['type']!='MouseMove']
    require([e['args']['type'] for e in sorted(keys,key=lambda e:e['ts'])]==
            ['RawKeyDown','Char','KeyUp'], 'ambiguous input')
    key = unique(item(e) for e in keys if e['args']['type']=='RawKeyDown')
    main(key,'Renderer','CrRendererMain')
    require(all(item(e)[2:]==key[2:] for e in keys),'split input')
    def ipc(tag, code, kind='message'):
        rows=[]
        for e in events:
            if e['name']!='Receive mojo '+kind:
                continue
            info=e['args'].get('chrome_mojo_event_info',{})
            if info.get('mojo_interface_tag')=='blink.mojom.'+tag and info.get('ipc_hash')==code:
                rows.append(item(e))
        return sorted(rows)
    picker=unique(ipc('FileSystemAccessManager',282714755))
    reply=unique(ipc('FileSystemAccessManager',282714755,'reply'))
    main(picker,'Browser','CrBrowserMain')
    require(reply[2:]==key[2:] and key[0]<picker[0] and picker[1]<reply[0], 'reply or gesture')
    updates=ipc('LocalFrameHost',3398240618)
    require(all(u[2:]==picker[2:] and u[0]>=key[0] and
                (u[1]<picker[1] or u[0]>picker[1]) for u in updates),'ambiguous update')
    prior=[u for u in updates if u[1]<picker[1]]
    print(json.dumps(dict(key=key,updates=updates,picker=picker,reply=reply)))
    if not prior:
        update=unique(u for u in updates if picker[1]<u[0] and u[1]<reply[0])
        return 'PICKER_BEFORE_UPDATE'
    update=unique(prior)
    c1,c2=ipc('BroadcastChannelProvider',498377298)
    browser,renderer=ipc('BroadcastChannelClient',3440052994)
    require(c1[2:]==c2[2:]==browser[2:]==picker[2:] and renderer[2:]==key[2:], 'relay threads')
    chain=[update,c1,c2,browser,renderer,picker]
    print(json.dumps(dict(chain=chain)))
    require(all(a[1]<b[0] for a,b in zip(chain,chain[1:])), 'overlap or inversion')
    return 'ORDER_OBSERVED'


if __name__=='__main__':
    verdict=classify(json.loads(Path(sys.argv[1]).read_text()))
    print(verdict)
    sys.exit(verdict!='ORDER_OBSERVED')
