"""Bounded scan-level fill-to-cap authority and physical handoff. Does not infer elapsed subscan state."""
import gzip,json,sys,hashlib
from pathlib import Path
from itertools import islice
from datetime import datetime
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from verify import P, PINS, controls, check, sha

def stages(folder):
    states={k:[] for k in 'AB'}
    with gzip.open(folder/'trace.delta.jsonl.gz','rb') as src:
        for j,line in enumerate(islice(src,1158),1):
            for k,first in [('A',852),('B',1155)]:
                if first-1<=j<=first+3:
                    t=json.loads(line)[3]
                    check(t['tick']==60*j,'clock')
                    u,cap,fill=k+'000','CAP_'+k,'FILL_'+k
                    image=t['instrument_image'][cap]
                    states[k].append(dict(n=j,physical=t['physical_owners'][u],reported=t['controller_locations'][u],
                        supports=t['items'][u]['support_forces_N'],present=u in image['present'],
                        fully_inside=u in image['fully_inside'],in_fill=u in t['instrument_image'][fill]['present'],
                        moves=[x for x in t['active_transfers'].values() if x['item_id']==u],
                        feed=t['feed_commands_next'][k],flow_kg_s=t['station_images'][k]['nozzle_flow_kg_s']))
    for k,s in states.items():
        check(len(s)==5,'missing boundary')
        u,cap,fill=k+'000','CAP_'+k,'FILL_'+k
        check(s[0]['physical']!=cap and all(x['physical']==cap and x['supports'][cap][2]>0 and x['present'] and
              not x['in_fill'] and not x['feed'] and abs(x['flow_kg_s'])<1e-12 for x in s[1:]),'handoff support')
        check(all(x['reported']==fill and not x['fully_inside'] and len(x['moves'])==1 and
                  x['moves'][0]['sender']==fill and x['moves'][0]['receiver']==cap for x in s[:-1]),'in flight')
        check(s[-1]['reported']==cap and s[-1]['fully_inside'] and not s[-1]['moves'],'handoff not confirmed')
    return states

if __name__=='__main__':
    label=sys.argv[1]
    check(label.isalnum(),'label')
    controls()
    a,b=map(stages,P)
    z=dict(manifests=PINS,reader=sha(Path(__file__)),point=a,band=b,identical=a==b,wall=datetime.now().isoformat(),
           scope='Two bounded macro windows at 10 Hz. 115.8 s confirmation is extra evidence beyond the 115.6 s cut.')
    with (HERE/f'handoff_{label}.json').open('x') as out:
        json.dump(z,out,indent=2,allow_nan=False)
    print(z['identical'])
