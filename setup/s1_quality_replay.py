"""Counterfactual first-unit selection on matched historical PLC and physical records."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import dry_io,cell_plc,wet_plc
from sim.materialflow.quality_release import checked_config,Segregation,require


def read(p):
    return json.loads(p.read_bytes())


def project(folder,readers,config):
    m=read(folder/'manifest.json')
    join=read(folder/'native_line/join.json')['join_tick']
    settings=checked_config(config,m['plan']['native_line'])
    rows=[]
    policy=Segregation(settings,join,rows.append)
    feed={'A':None,'B':None}
    with gzip.open(folder/'dry_plc_trace.jsonl.gz','rb') as f,(folder/'native_line/wet_plc_trace.jsonl').open('rb') as w:
        scans=(e for e in map(json.loads,w) if e['tick']>=join)
        for r in map(json.loads,f):
            if r['block']!='S':
                continue
            wr=next(scans)
            require(not wr['diff'] and not r['mismatch'] and r['rebuilt_ok'],'bad PLC transaction')
            _,status,_=wet_plc.decode(wr['qw'],wr['ql'],2)
            receipt=dict(wet_tick=wr['tick'])
            for i,lane in enumerate('AB',1):
                receipt[lane]=dict(batch=status['lines'][i]['released'],
                                   granted=status['heads'][str(i)+lane]['state']==2)
            policy.grant(r['tick'],receipt,feed)
            image=dry_io.unpack_outputs(r['qw'],r['ql'])
            feed={lane:cell_plc.item_name(image['FCItem'][i]) if image['FCmd'][i]&16 else None
                  for i,lane in enumerate('AB')}
        require(next(scans,None) is None,'wet tail after final dry row')
    # The following code is evaluator-only and runs after every policy decision.
    products=read(readers/'products.json')['products']
    require(set(policy.lots)=={x['uid'] for x in products},'grant census')
    live=[]
    pending=[]
    for row in products:
        uid=row['uid']
        lot=policy.lots[uid]
        require(lot['batch']==row['batch'] and lot['recipe']==row['recipe'],'release and grade disagree')
        if row['route']=='WIP':
            pending.append(uid)
            continue
        dest='REJECT' if row['route']=='REJECT' else 'QA' if lot['first'] else 'OUTBOUND'
        live.append(dict(uid=uid,recipe=lot['recipe'],batch=lot['batch'],first=lot['first'],
                         destination=dest,off_spec_good=row['off_spec_good'],conforming_good=row['conforming_good']))
    n=Counter(x['destination'] for x in live)
    require(n['QA']<=settings['slot_count'],'insufficient external positions for projection')
    return dict(scope='classification projection only, no changed timing, physical collection or customer release',
                grants=rows,processed=len(live),first=[x for x in live if x['first']],wip=pending,
                projected_counts=dict(n),unheld_conforming=sum(x['conforming_good'] and x['destination']=='OUTBOUND' for x in live),
                conforming_held=[x['uid'] for x in live if x['conforming_good'] and x['destination']=='QA'],
                off_spec_unheld=[x['uid'] for x in live if x['off_spec_good'] and x['destination']=='OUTBOUND'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    options=parser.parse_args()
    cfg=read(ROOT/'configs/design/s1_quality_release_v1.json')
    result={}
    for case,path,run in [('short','s1_guard_coupled_20261221/trial01/short','01'),
                          ('long','s1_speed_20261213/optimized/campaign','02')]:
        root=ROOT/'outputs'/path
        result[case]=project(root/('run'+run)/'attempt_1',root/('readers'+run),cfg)
        print(case,result[case]['projected_counts'],result[case]['off_spec_unheld'],flush=True)
    with options.output.open('x') as f:
        json.dump(result,f,indent=2,allow_nan=False)
