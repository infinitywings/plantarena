"""Quantify first-unit dilution from metered stocks and packets. Offline counterfactual only."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup.s1_readback_v2 import check, read, close, TOL
from setup.s1_product_readback import SHARE, CONCENTRATE


def assess(kg,tracer,target):
    check(kg>0 and math.isfinite(kg) and math.isfinite(tracer) and tracer>=0,'invalid liquid')
    share=tracer/(kg*CONCENTRATE)
    return dict(mass_kg=kg,stock_share=share,weight_ok=abs(kg-1.)<=.02,composition_ok=abs(share-target)<=.03,
                margin_fraction=.03-abs(share-target))


def screen(packets,target):
    """Remove an initial measured prefix without refilling. Do not retune the cutoff online."""
    total=[math.fsum(e['body_received'][i] for e in packets) for i in range(3)]
    diverted=[0.,0.,0.]
    positive=0
    choices=[]
    for k,e in enumerate(packets):
        left=[a-b for a,b in zip(total,diverted)]
        if left[0]<.98-1e-12:
            break
        grade=assess(left[0],left[1],target)
        if grade['weight_ok'] and grade['composition_ok']:
            confirm=[math.fsum(t['body_received'][i] for t in packets[k:]) for i in range(3)]
            check(close(confirm,left,TOL),'counterfactual mass, tracer or energy loss')
            choices.append(dict(through_tick=packets[k-1]['tick'] if k else None,
                                significant_scans=positive,diverted_kg_tracer_J=diverted[:],remaining=grade))
        taken=e['body_received']
        positive+=int(taken[0]>1e-8)
        diverted=[a+b for a,b in zip(diverted,taken)]
    return dict(original_kg_tracer_J=total,original=assess(*total[:2],target),
                first=choices[0] if choices else None,last=choices[-1] if choices else None,
                passing_cutoffs=len(choices))


def startup(path,legacy):
    archived=read(legacy/'products.json')
    events=read(path/'liquid_transfer_events.json')
    plan=read(path/'manifest.json')['plan']['native_line']
    jt=read(path/'native_line/join.json')['join_tick']
    selected={}
    for lane in 'AB':
        uid=lane+'000'
        product=next(e for e in archived['products'] if e['uid']==uid)
        packets=[e for e in events if e['actual_receiver']==uid and e['body_received'][0]>0]
        check(all(t['packet_id']==str(t['tick'])+':'+lane for t in packets),'packet identity')
        first=next(e for e in packets if e['body_received'][0]>1e-8)
        last=next(e for e in reversed(packets) if e['body_received'][0]>1e-10)
        before=jt+first['tick']//60-1
        after=jt+last['tick']//60
        selected[lane]=(product,packets,before,after)
    stamps={k for _,_,i,j in selected.values() for k in (i,j)}
    with (path/'native_line/line_res.csv').open(newline='') as f:
        data={}
        for i,row in enumerate(csv.DictReader(f)):
            if i in stamps:
                check(abs(float(row['time'])-i/10)<1e-6,'wet clock')
                data[i]=row
            if i>=max(stamps):
                break
    report={}
    for lane,(product,packets,i,j) in selected.items():
        head,h=plan['lane_heads'][lane]
        tube=f'line[{head}].fill{h}.'
        tank=f'line[{head}].receiver.'
        result=screen(packets,SHARE[product['recipe']])
        kg,tracer,_=result['original_kg_tracer_J']
        initial,final=data[i],data[j]
        line_mass=float(initial[tube+'mass'])
        line_tracer=float(initial[tube+'tracerMass'])
        delta_mass=float(final[tube+'mass'])-line_mass
        delta_tracer=float(final[tube+'tracerMass'])-line_tracer
        out=[float(final[tube+k])-float(initial[tube+k]) for k in ('transferredMass','transferredTracer','transferredEnthalpy')]
        check(close(out,result['original_kg_tracer_J'],(1e-8,1e-12,.01)),'meter vs package discrepancy')
        # The receiver immediately before first flow is the relevant upstream source.
        upstream=float(initial[tank+'tracerMass'])/float(initial[tank+'mass'])/CONCENTRATE
        given=out[0]+delta_mass
        inferred=(out[1]+delta_tracer)/(given*CONCENTRATE)
        estimate=(given*upstream*CONCENTRATE-delta_tracer)/(out[0]*CONCENTRATE)
        check(abs(kg-product['mass_kg'])<1e-8 and abs(result['original']['stock_share']-product['stock_share'])<1e-8,
              'stored grade disagreement')
        result.update(uid=product['uid'],recipe=product['recipe'],reported_route=product['route'],
                      first_flow_s=(i+1-jt)/10,initial_retained_kg=line_mass,initial_retained_tracer_kg=line_tracer,
                      final_retained_kg=float(final[tube+'mass']),tracer_gain_kg=delta_tracer,
                      inferred_hose_feed_kg=given,receiver_share_before=upstream,upstream_from_balance=inferred,
                      predicted_share=estimate,prediction_error=estimate-result['original']['stock_share'],
                      hypothetical_replacement_share=upstream)
        report[lane]=result
    return dict(scope='Historical partition only, no simulated diversion actuator or production credit',
                calibration='Each cutoff partitions archived mass, tracer and energy without replenishment',
                cases=report,actual_good=archived['conforming_good'],actual_off_spec=archived['off_spec_good'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('attempt','legacy','output'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    result=startup(args.attempt,args.legacy)
    with args.output.open('x') as out:json.dump(result,out,indent=2,allow_nan=False)
    for lane,q in result['cases'].items():
        print(lane,q['original'],q['first'],q['prediction_error'])
