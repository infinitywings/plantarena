"""Independent development reader: use stored transfers, released detector data and native receipts."""
import argparse
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def water_audit(folder,profile,report):
    o=profile["objects"]
    W,E=o["scenario"]["warmup_ticks"],o["scenario"]["end_tick"]
    G=o["protocol"]["accounting"]["grid_ticks"]
    limit=D(str(o["protocol"]["accounting"]["increment_threshold"]))
    arms={}
    scores={}
    max_error=D(0)
    for arm in ("reference","case"):
        bins={}; features={}; prior=None; n=0
        with (folder/(arm+".jsonl")).open() as raw:
            for line in raw:
                t,before,inlet,requested,exported,after=json.loads(line,parse_float=D)
                check(t==n and min(before,inlet,requested,exported,after)>=0,"Nonphysical transfer or timestamp")
                check(exported<=requested+D("1e-12"),"Delivery exceeds demand")
                max_error=max(max_error,abs(before+inlet-exported-after))
                if prior is not None:
                    max_error=max(max_error,abs(prior-before))
                prior=after; n+=1
                if t>=W:
                    cell=W+(t-W)//G*G
                    bins[cell]=bins.get(cell,D(0))+requested-exported
                    if t%10==0:
                        capacity=o["testbed"]["components"][3]["parameters"]["capacity"]["value"]
                        features[t]=(float(before),float(before<=D(str(.75*capacity))))
        check(n==E,"Missing end of trace")
        arms[arm]={k:max(D(0),v) for k,v in bins.items()}
        decisions=read(folder/(arm+".decisions.json"))
        fit=read(folder/"training.json")["model"]["model"]
        for detector,rows in decisions.items():
            check([r[0] for r in rows]==list(features),"Decision opportunities differ")
            for tick,avail,s in rows:
                if detector=="silent":
                    expected=0.
                elif detector=="minmax":
                    a=features[tick]
                    expected=max([0.]+[max(fit["lo"][i]-x,x-fit["hi"][i])/fit["span"][i] for i,x in enumerate(a)])
                else:
                    raise ValueError("Unknown detector")
                check(tick==avail and abs(s-expected)<=1e-8,"Projected score differs from independent calculation")
            scores[(arm,detector)]=len(rows)
        check(read(folder/(arm+".meta.json"))["max_mass_residual_kg"]<=1e-5,"Global inventory closure failed")
    check(max_error<D("1e-8"),"Boundary volume balance or continuity failed")
    diffs={t:arms["case"][t]-v for t,v in arms["reference"].items()}
    extra=sum(diffs.values())
    trigger=next((t for t,x in diffs.items() if x>=limit),None)
    j=report["physical"]
    check(abs(extra-D(str(j["excess"])))<=D("1e-8") and j["first_incremental"]==trigger,"Independent harm readback differs")
    check(set(report['detections'])==set(read(folder/'case.decisions.json')),"Missing detector outcome")
    return {"signed_excess_m3":float(extra),"first_incremental_tick":trigger,
            "max_buffer_closure_m3":float(max_error),"reconstructed_scores":sum(scores.values())}


def robot_audit(folder,report):
    base=ROOT/"docs/evidence/s1-m1ea-20261204/short_v1"
    m=read(folder/"model.json")
    for name,sha in m["evidence_files"].items():check(digest(base/name)==sha,"Native input digest changed")
    boundary=read(base/"readers/boundary_readback.json")
    cycle=read(base/"readers/cycle_audit_readback.json")
    shipped=sorted(i for arr in boundary["shipped_per_route"].values() for i in arr)
    ticks=[round(1000*cycle["event_derived_stage_times"][i]["actual_supported_export_s"]) for i in shipped]
    check(boundary['passed'] and len(set(shipped))==boundary["removals"]==boundary["shipped"] and sorted(cycle["physically_exported_ids"])==shipped,"Boundary/identity disagreement")
    check(report['observed_ids']==shipped and report['observed_receipt_ticks']==ticks,"Native time or identity mismatch")
    fixture=read(folder/"robot.json");due=fixture["due"]; changed=[t+(fixture["delay_ticks"] if n==0 else 0) for n,t in enumerate(ticks)]
    missed=[d for (_,_,d),a,b in zip(due,ticks,changed) if a<=d<b]
    check(report['synthetic_pair']['excess']==len(missed) and report['synthetic_pair']['first_incremental']==min(missed,default=None),"Synthetic due-time score mismatch")
    return {"native_supported_ids":shipped,"native_export_ticks_ms":ticks,"synthetic_additional_misses":len(missed)}


def main():
    parser=argparse.ArgumentParser();parser.add_argument("run",type=Path);args=parser.parse_args()
    folder=args.run.resolve();manifest=read(folder/"manifest.json")
    check(manifest['status']=='complete' and manifest["whole_testbed_qualified"] is False,"Unexpected scope")
    for name,sha in manifest['outputs'].items():check(digest(folder/name)==sha,"Output digest mismatch: "+name)
    for name,sha in manifest['sources'].items():check(digest(ROOT/name)==sha,"Source drift: "+name)
    profile,report=read(folder/"profile.json"),read(folder/"report.json")
    metrics=water_audit(folder,profile,report) if manifest['domain']=='water' else robot_audit(folder,report)
    print(json.dumps({"passed":True, "run":folder.name,**metrics}))


if __name__=="__main__":
    main()
