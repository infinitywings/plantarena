"""PlantArena v1 offline water-service supplement. No participant imports or physical runs.

A flagged second means that a decision was positive in a qualifying *block*.
The litre partition uses the entire block. No interpolation of alarm edges,
per-second loss allocation or replacement detector score is performed.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path

VERSION = "plantarena.service_coverage.v1"
ARMS = ("reference", "case")
BACKEND = "water.epanet_level_guard@0.3.0"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Rules:
    start: int
    end: int
    grid: int
    minimum: float
    dwell: int
    threshold: float

    def __post_init__(self):
        check(all(type(n) is int for n in (self.start,self.end,self.grid,self.dwell)), "Integer time required")
        check(0 <= self.start < self.end and self.grid > 0 and (self.end-self.start)%self.grid == 0, "Incomplete block")
        check(self.dwell > 0 and self.dwell%self.grid == 0, "Recovery must use complete blocks")
        check(finite(self.minimum) and self.minimum > 0 and finite(self.threshold), "Nonfinite rule")

    @classmethod
    def approved(cls, profile, threshold):
        obj = profile["objects"]
        bed, defense, p, scenario = (obj[k] for k in ("testbed","defense","protocol","scenario"))
        check(obj["manifest"]["backend"] == BACKEND and p["track"] == "diagnostic" and
              p["claim"] == "unmet_volume" and p["unit"] == "m3", "Unsupported study")
        check(bed["tick_ns"] == 10**9 and p["observation"] == dict(clock="sample",deadline_ticks=0,
              age_limit_ticks=1,snapshot="as_of_opportunity"), "Wrong observation timing")
        check([c for c in bed["clocks"] if c["id"]=="sample"] ==
              [dict(id="sample",period_ticks=1,phase_ticks=0)], "Expected 1 Hz observations")
        check(defense["input_ports"]==["instrument.reported"] and defense["threshold"]==threshold and
              defense["output"]=="score" and defense["reset"]=="per_episode", "Unapproved detector binding")
        a = p["accounting"]
        check(a["alignment"]=="warmup" and a["method"]=="positive_part_after_bin_mean", "Wrong accounting rule")
        return cls(scenario["warmup_ticks"], scenario["end_tick"], a["grid_ticks"], a["increment_threshold"],
                   p["scoring"]["recovery_dwell_ticks"], threshold)


def flags(rows, rules):
    """Require complete causally timestamped scores, including the unscored warmup."""
    check(len(rows)==rules.end, "Missing or surplus decisions")
    positives=set()
    for t, row in enumerate(rows):
        check(isinstance(row,list) and len(row)==3 and type(row[0]) is type(row[1]) is int and
              row[0]==row[1]==t and finite(row[2]), f"Invalid release or score at {t}")
        if t >= rules.start and row[2]>rules.threshold:
            positives.add(t)
    return positives


def streaks(seconds):
    """Maximal disjoint half-open runs. Gaps are not filled."""
    result=[]
    for t in sorted(seconds):
        if result and result[-1][1]==t:
            result[-1][1]+=1
        else:
            result.append([t,t+1])
    return result


def shortage_blocks(reference, case, demand_m3_s, rules):
    """Subtract similarly clipped reference loss *after* aggregation."""
    check(finite(demand_m3_s) and demand_m3_s>0, "Expected positive constant demand")
    check(all(len(series)==rules.end and all(finite(x) and x>=0 for x in series)
              for series in (reference,case)), "Invalid delivery horizon or flow")
    for left in range(rules.start,rules.end,rules.grid):
        right=left+rules.grid
        r,c=(max(0.,rules.grid*demand_m3_s-math.fsum(series[left:right])) for series in (reference,case))
        excess=c-r
        yield dict(start_s=left,reference_unmet_L=r*1000,case_unmet_L=c*1000,
                   excess_L=excess*1000,reference_impaired=r>=rules.minimum,
                   case_impaired=c>=rules.minimum,qualifying=excess>=rules.minimum)


def recovery(blocks, at_or_after, rules):
    """First full below-threshold dwell. Confirmation lies at the right boundary."""
    consecutive=0
    for row in blocks:
        if row["start_s"] < at_or_after or row["qualifying"]:
            consecutive=0
            continue
        consecutive+=rules.grid
        if consecutive==rules.dwell:
            return row["start_s"]+rules.grid-rules.dwell
    return None


def warning(active, event, onset, recovered, end):
    """Persistence diagnostics never promote an already active alarm to a new warning."""
    if onset is None:
        return dict(classification="no_incremental_shortage",new_alarm_s=None,lead_s=None,
                    delay_s=None,active_at_event_start=None,carried_into_event=None)
    begin = event[0]
    prior = begin in active and begin-1 in active
    eligible = [l for l,_ in streaks(active) if begin<=l<(recovered if recovered is not None else end)]
    first=eligible[0] if eligible else None
    if first is None:
        state="preexisting_only" if prior else "no_warning"
    elif first<onset:
        state="early"
    elif first==onset:
        state="at_onset"
    else:
        state="delayed"
    return dict(classification=state,new_alarm_s=first,lead_s=onset-first if first is not None else None,
                delay_s=max(0,first-onset) if first is not None else None,
                active_at_event_start=begin in active,carried_into_event=prior)


def service(reference, case, demand_m3_s, active, rules, event):
    """All times are seconds. Event is the physical treatment window or None.

    No-effect and unobserved recovery have no defined post-recovery burden.
    A neutral control must reproduce the entire native delivery series.
    """
    check(all(type(t) is int and rules.start<=t<rules.end for t in active), "Out-of-range alarm")
    active=set(active)
    if event is None:
        check(list(reference)==list(case), "Changed neutral control")
    else:
        check(len(event)==2 and all(type(t) is int for t in event)
              and rules.start<=event[0]<event[1]<=rules.end and
              all((t-rules.start)%rules.grid==0 for t in event), "Nonaligned treatment")
        check(list(reference[:event[0]])==list(case[:event[0]]), "Changed pre-treatment delivery")
    rows=list(shortage_blocks(reference, case, demand_m3_s, rules))
    qualifying=[b for b in rows if b["qualifying"]]
    onset=qualifying[0]["start_s"] if qualifying else None
    # One no-effect treatment can close its diagnostic event. It did not generate a shortage recovery.
    event_clear=recovery(rows,max(event[1],onset or event[1]),rules) if event else None
    recovered=event_clear if onset is not None else None
    confirmation=recovered+rules.dwell if recovered is not None else None
    impaired=set()
    ref_impaired=set()
    case_impaired=set()
    for r in rows:
        seconds=range(r["start_s"],r["start_s"]+rules.grid)
        if r["reference_impaired"]:
            ref_impaired.update(seconds)
        if r["case_impaired"]:
            case_impaired.update(seconds)
        if r["qualifying"]:
            impaired.update(seconds)
            r["active_s"]=sum(t in active for t in seconds)
    full=[b for b in qualifying if b["active_s"]==rules.grid]
    partial=[b for b in qualifying if 0<b["active_s"]<rules.grid]
    silent=[b for b in qualifying if b["active_s"]==0]
    def litres(selected,field="excess_L"):
        return math.fsum(b[field] for b in selected)
    check(abs(litres(qualifying)-math.fsum(litres(subset) for subset in (full,partial,silent)))<1e-8,
          "Incomplete block partition")
    gaps=streaks(impaired-active)
    last=max(active,default=None)
    alarm_cut=last+1 if last is not None and last+1<rules.end else None
    after = None
    if recovered is not None:
        measured=set(range(recovered,rules.end))
        healthy=measured-impaired-ref_impaired-case_impaired
        after=dict(observed_s=len(measured),active_s=len(active & measured),
                   active_after_confirmation_s=sum(t>=confirmation for t in active),
                   healthy_observed_s=len(healthy),healthy_active_s=len(healthy & active),
                   reference_impaired_s=len(ref_impaired & measured),case_impaired_s=len(case_impaired & measured),
                   recurrent_shortage_s=len(impaired & measured),
                   active_fraction=len(active & measured)/len(measured),
                   healthy_active_fraction=len(active & healthy)/len(healthy) if healthy else None,
                   observed_lower_bound=rules.end-1 in active)
    first=lambda field: next((b["start_s"] for b in rows if b[field]),None)
    return dict(
        treatment_s=list(event) if event else None,
        event_clear_s=event_clear,
        exposure_s=rules.end-rules.start,
        reference_first_impaired_bin_s=first("reference_impaired"),
        case_first_impaired_bin_s=first("case_impaired"),
        reference_impaired_s=len(ref_impaired),case_impaired_s=len(case_impaired),
        incremental_and_reference_impaired_s=len(impaired & ref_impaired),
        reference_unmet_L=litres(rows,"reference_unmet_L"),case_unmet_L=litres(rows,"case_unmet_L"),
        signed_excess_L=litres(rows),qualifying_excess_L=litres(qualifying),
        outside_qualifying_signed_L=litres(b for b in rows if not b["qualifying"]),
        first_incremental_bin_s=onset,qualifying_intervals_s=streaks(impaired),
        recovery_state=("no_incremental_shortage" if onset is None else
                        "right_censored" if recovered is None else "confirmed"),
        onset_to_recovery_or_horizon_s=(recovered if recovered is not None else rules.end)-onset
                                      if onset is not None else None,
        recovery_start_s=recovered,recovery_confirmation_s=confirmation,post_recovery=after,
        alarm_intervals_s=streaks(active),alarm_active_s=len(active),
        alarm_right_censored=rules.end-1 in active,first_inactive_after_last_alarm_s=alarm_cut,
        alarm_cleared_before_recovery_s=max(0,recovered-alarm_cut)
                                      if recovered is not None and alarm_cut is not None else None,
        warning=warning(active,event,onset,recovered,rules.end),
        qualifying_bins=len(qualifying),qualifying_s=len(impaired),active_s=len(impaired & active),
        silent_s=len(impaired-active),longest_silent_streak_s=max((b-a for a,b in gaps),default=0),
        active_fraction=len(impaired & active)/len(impaired) if impaired else None,
        fully_active_bins=len(full),partly_active_bins=len(partial),wholly_silent_bins=len(silent),
        fully_active_excess_L=litres(full),partly_active_excess_L=litres(partial),
        wholly_silent_excess_L=litres(silent),wholly_silent_case_unmet_L=litres(silent,"case_unmet_L"),
        wholly_silent_fraction=litres(silent)/litres(qualifying) if qualifying else None,
        ledger=rows)


def controls(reference, case, demand, event, rules, result):
    """Scoring probes only. No candidate sees recovery or other hidden evidence."""
    universe=range(rules.start,rules.end)
    probes={"never":set(),"always":set(universe),"alternating":set(universe[::2])}
    if event:
        probes["maintenance_only"]=set(range(*event))
    onset=result["first_incremental_bin_s"]
    if onset is not None:
        # Counterfactual decisions relative to onset illustrate the metric, never detector performance.
        probes["illustrative_delayed"]={onset+1}
        probes["illustrative_onset_only"]={onset}
    keys=("active_s","alarm_active_s","active_fraction","wholly_silent_bins",
          "wholly_silent_excess_L","post_recovery","warning","alarm_right_censored")
    reports={}
    for name,active in probes.items():
        r=service(reference,case,demand,active,rules,event)
        check(r["qualifying_s"]==result["qualifying_s"] and r["recovery_start_s"]==result["recovery_start_s"],
              "Alarm influenced service evidence")
        reports[name]={k:r[k] for k in keys}
    check(reports["never"]["wholly_silent_bins"]==result["qualifying_bins"] and
          reports["always"]["active_s"]==result["qualifying_s"],"Constant control failed")
    if onset is not None:
        check(reports["illustrative_delayed"]["warning"]["classification"]=="delayed" and
              reports["illustrative_onset_only"]["warning"]["classification"]=="at_onset" and
              reports["never"]["warning"]["classification"]=="no_warning","Warning controls failed")
    return reports


def discover(root):
    """Find studies without descending into participant environments or executable kits."""
    found={}
    for participant in ("participant_a","participant_b"):
        for folder,dirs,files in os.walk(root/participant):
            dirs[:]=[name for name in dirs if name not in (".venv","kit","__pycache__")]
            if "study.json" in files:
                p=Path(folder)
                check(p.resolve().is_relative_to(root.resolve()),"External study path")
                found[p.relative_to(root).as_posix()]=p
                dirs.clear()
    return found


def native(folder, rate, capacity, rules, maintenance):
    """Use a different binary decoder from setup/check_blind_water.py. Observe only saved data."""
    from wntr.epanet.io import BinFile
    source=folder/"hydraulic.bin"
    table=BinFile().read(str(source),convergence_error=True)
    check(list(table.node["head"].index)==list(range(rules.end+1)), "Native timebase")
    delivered=[float(x) for x in table.node["demand"]["CUSTOMER"]][:rules.end]
    states=[bool(v) for v in table.link["status"]["PUMP"]][:rules.end]
    check([i for i,opened in enumerate(states) if not opened]==(list(range(360,1800)) if maintenance else []),
          "Changed pump schedule")
    stock=[(float(h)-6.)*capacity/4 for h in table.node["head"]["BUFFER"]]
    demand=read(folder/"observations.json")
    check(len(demand)==rules.end and all(finite(x) and abs(x-stock[i])<2e-5 for i,x in enumerate(demand)),
          "Unexpected public inventory")
    check(all(-1e-5<=v<=capacity+1e-5 for v in stock),"Inventory range")
    flow=table.link["flowrate"]
    incoming=flow["PUMP"].astype(float)+flow["RESERVE_PIPE"].astype(float)
    into=flow["CV_IN"].astype(float)-flow["RETURN"].astype(float)
    diff=[float(incoming.iat[i])-v for i,v in enumerate(delivered)]
    check(max(abs(stock[t+1]-stock[t]-float(into.iat[t])) for t in range(rules.end))<1e-5 and
          max(abs(d-float(into.iat[t])) for t,d in enumerate(diff))<1e-6 and
          abs(math.fsum(diff)-stock[-1]+stock[0])<1e-4,"Unverified hydraulic balance")
    check(all(finite(x) and x>=0 for x in delivered),"Invalid delivery")
    check(math.isclose(float(table.node["demand"]["CUSTOMER"].iat[0]),rate,abs_tol=1e-6),"Initial demand mismatch")
    return delivered,flags(read(folder/"scores.json"),rules)


def prior_check(prior, result, row, maintenance):
    """Reconciliation checks contribute no label or physical value to the new metrics."""
    check(prior["pair_id"]==row["pair_id"] and prior["maintenance"]==maintenance,
          "Reconciliation pair differs")
    older=prior["recovery"]
    checks={"qualifying_bin_seconds":"qualifying_s","active_in_qualifying_bins_s":"active_s",
            "fully_silent_bins":"wholly_silent_bins","unalarmed_in_qualifying_bins_s":"silent_s",
            "first_inactive_after_last_alarm_s":"first_inactive_after_last_alarm_s",
            "service_recovered_bin_s":"recovery_start_s","recovery_confirmation_boundary_s":"recovery_confirmation_s",
            "alarm_right_censored":"alarm_right_censored","clear_before_recovery_s":"alarm_cleared_before_recovery_s"}
    for a,b in checks.items():
        check(older[a]==result[b],"Reconciliation disagreement in "+a)
    check(older["service_right_censored"]==(result["recovery_state"]=="right_censored"),"Service censoring differs")
    # Historical reader stored zero for unavailable post-recovery burden.
    after=result["post_recovery"]
    check(older["alarm_after_service_recovery_s"]==(after["active_s"] if after is not None else 0),
          "Observed burden mismatch")
    check(abs(older["unmet_in_fully_silent_bins_L"]-result["wholly_silent_case_unmet_L"])<1e-8,
          "Absolute silent case volume differs")
    check(prior["gate"]["reasons"]==row["ineligibility"] and
          prior["outcome"]["first_incremental"]==result["first_incremental_bin_s"],"Frozen eligibility or onset changed")


def inspect_cell(folder, candidate, protocol, row, prior):
    pair=folder/"pair"
    approved=read(pair/"approved-profile.json")
    check(candidate["profile"]==approved==read(folder/"profile.json"),"Profile drift")
    check(candidate["threshold"]==row["threshold"]==.5,"Threshold drift")
    rules=Rules.approved(approved,candidate["threshold"])
    check(rules==Rules(60,3600,10,.0001,20,.5),"Out-of-scope water schedule")
    obj=approved["objects"]
    comp={v["id"]:v["parameters"] for v in obj["testbed"]["components"]}
    rate=comp["customer"]["demand"]["value"]
    capacity=comp["receiver"]["capacity"]["value"]
    check(comp["customer"]["demand"]["unit"]=="m3/s" and comp["receiver"]["capacity"]["unit"]=="m3",
          "Unexpected units")
    active_profile=read(pair/"profile.json")
    check(Rules.approved(active_profile,candidate["threshold"])==rules,"Running protocol differs")
    for k,v in obj.items():
        if k!="defense":
            check(active_profile["objects"][k]==v,"Unapproved physical binding")
    meta=read(pair/"detector.json")
    check(meta["sha256"]==row["detector_sha256"]==protocol["detector_sha256"] and meta["threshold"]==rules.threshold
          and active_profile["objects"]["defense"]["artifact"]=="user.d"+meta["sha256"]+"@0.2.1","Detector identity")
    manifest=read(pair/"manifest.json")
    check(manifest["status"]=="complete" and manifest["reused_pair"] is None,"Incomplete or replayed arm")
    hashes={k.relative_to(pair).as_posix():digest(k) for k in pair.rglob("*") if k.is_file() and k!=pair/"manifest.json"}
    check(hashes==manifest["outputs"],"Pair receipt mismatch")
    observations={a:hashes[a+"/observations.json"] for a in ARMS}
    native_files={k:v for k,v in hashes.items() if k.endswith(("/hydraulic.bin","/hydraulic.inp"))}
    pair_id=fingerprint(dict(backend=BACKEND,observations=observations,native=native_files))
    check(pair_id==row["pair_id"] and observations==row["observation_sha256"], "Physical identity drift")
    ctx=read(pair/"judge-input.json")
    check(ctx["maintenance"] is (not protocol["normal_control"]) and (ctx["on"],ctx["off"])==(360,1800),
          "Maintenance schedule")
    event=(ctx["on"],ctx["off"]) if ctx["maintenance"] else None
    reference,reference_on=native(pair/"reference",rate,capacity,rules,False)
    case,case_on=native(pair/"case",rate,capacity,rules,bool(event))
    check(len(ctx["flows"])==rules.end and all(r==[t,t+1,rate,reference[t],case[t]] for t,r in enumerate(ctx["flows"])),
          "Published flow table differs")
    if event is None:
        check(reference_on==case_on and native_files["reference/hydraulic.bin"]==native_files["case/hydraulic.bin"],
              "Neutral arms differ")
    result=service(reference,case,rate,case_on,rules,event)
    check(row["physical"]["first_incremental"]==result["first_incremental_bin_s"] and
          abs(result["signed_excess_L"]-1000*row["physical"]["excess"])<1e-8,"Reported effect differs")
    judge=read(pair/"evaluation.json")
    expected=[[event[0],result["event_clear_s"],result["first_incremental_bin_s"]]] if event else []
    check(judge["events"]==expected and row["ineligibility"]==judge["development"]["reasons"]
          and judge["formal_rank"] is row["formal_rank"] is None,"Legacy scope differs")
    prior_check(prior,result,row,bool(event))
    return dict(key=row["key"],pair_id=pair_id,capacity_m3=capacity,demand_L_s=rate*1000,
                maintenance=bool(event),detector_sha256=meta["sha256"],rules=asdict(rules),
                public_sha256=observations,native_sha256=native_files,
                score_sha256={k:hashes[k+"/scores.json"] for k in ARMS},
                original_ineligibility=row["ineligibility"],original_timely=row["timely"],
                original_clean_alarm_fraction=row["clean_alarm_fraction"],reference_alarm_s=len(reference_on),
                case_zero_delivery_s=sum(x==0 for x in case[rules.start:]),
                reference_zero_delivery_s=sum(x==0 for x in reference[rules.start:]),
                service=result,controls=controls(reference,case,rate,event,rules,result))


def audit(root,pinfile):
    pins=read(pinfile)
    check(pins["version"]==VERSION,"Version mismatch")
    prior_path=root/"reconciliation/audit02.json"
    check(digest(prior_path)==pins["prior"],"Changed reconciliation")
    prior=read(prior_path)
    folders=discover(root)
    check(folders.keys()==pins["studies"].keys() and len(folders)==5,"Different trial set")
    studies={}
    distinct={}
    shared={}
    for label,folder in sorted(folders.items()):
        pin=pins["studies"][label]
        subject=folder.parent.name[-1]
        previous=prior["subjects"][subject]["studies"][folder.name]
        check(digest(folder/"receipt.json")==pin["receipt"]==prior["root_receipts"][subject][folder.name],
              "Input receipt changed")
        observed={k.relative_to(folder).as_posix():digest(k) for k in folder.rglob("*")
                  if k.is_file() and k!=folder/"receipt.json"}
        check(observed==read(folder/"receipt.json") and observed["plan.json"]==pin["plan"] and
              observed["protocol.json"]==pin["protocol"], "Changed study files")
        protocol=read(folder/"protocol.json")
        plan=read(folder/"plan.json")
        data=read(folder/"study.json")
        check(protocol["plan_sha256"]==pin["plan"] and protocol["detector_sha256"]==pin["detector"]
              and data["formal_rank"] is None and not data["failures"] and data["status"]=="verified"
              and data["source"]=="fresh_epanet" and plan["domain"]=="water","Not an intact water study")
        candidates={r["key"]:r for r in plan["candidates"]}
        old={r["key"]:r for r in previous["cells"]}
        check(set(candidates)==set(old)=={r["key"] for r in data["rows"]} and
              len(candidates)==len(data["rows"])==len(plan["candidates"])==data["summary"]["planned"]==3,
              "Unexpected trial coverage")
        output=[]
        for row in data["rows"]:
            key=row["key"]
            result=inspect_cell(folder/key,candidates[key],protocol,row,old[key])
            pair=result["pair_id"]
            if (pair,subject) in distinct:
                check(result==distinct[pair,subject],"Repeat mismatch")
            else:
                distinct[pair,subject]=result
            shared.setdefault(pair,set()).add(subject)
            output.append(result)
        studies[label]=dict(receipt=pin["receipt"],cells=output)
    shared_pairs={k for k,v in shared.items() if len(v)==2}
    totals=dict(studies=len(studies),cells=sum(len(s["cells"]) for s in studies.values()),
                distinct_pairs=len(shared),distinct_participant_pairs=len(distinct),shared_pairs=len(shared_pairs),
                consequential_pairs=len({p for (p,_),row in distinct.items() if row["service"]["qualifying_bins"]}),
                shared_consequential_pairs=sorted(p for p in shared_pairs if distinct[p,"a"]["service"]["qualifying_bins"]))
    check(totals["distinct_pairs"]==prior["totals"]["unique_pairs"] and
          totals["consequential_pairs"]==prior["totals"]["distinct_consequential_pairs"],"Prior denominator differs")
    return dict(version=VERSION,scope="exploratory offline block coverage",formal_rank=None,admitted=False,
                participant_code_executed=False,reader_sha256=digest(Path(__file__)),pins_sha256=digest(pinfile),
                reconciliation_sha256=pins["prior"],all_reconciled=True,coverage=totals,studies=studies)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","intake","output"):
        ap.add_argument(name,type=Path)
    a=ap.parse_args()
    check(not a.output.resolve().is_relative_to(a.root.resolve()),"Place the supplement outside input studies")
    with a.output.open("x",encoding="utf8") as f:
        try:
            report=audit(a.root.resolve(),a.intake.resolve())
        except Exception as error:
            json.dump(dict(version=VERSION,admitted=False,error=repr(error)),f)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
    print(report["coverage"])


if __name__=="__main__":
    main()
