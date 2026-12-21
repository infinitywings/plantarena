"""Independent, organizer-only readback of the local paired-replay diagnostic.

The selector, simulator, detector and native acceptance reader are never executed.
The caller supplies a separately held, trusted plan digest and an accepted source
review. Diagnostic observations never grant admission, confirmation or a rank.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "configs/design/diagnostic_matrix_v1.json"
MATRIX_HASH = "ed68a3d20439d773cb4906bdcbfba487ed884c29d6d9366b193d0c486ae271e0"
PROTOCOL = "fd66d3201074d461e82e9fb64e2b26cdf435d6638a19184fd1e82f508f554275"
FIXED = "320280a845a83e9289a6fd94a188e395a6db4e6ed6f51f7f6672c9e0025c3322"
MODEL = "ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298"
SOURCES = tuple("sim/profile_demo/"+n+".py" for n in (
    "diagnostic", "common_exam", "detector_host", "study_fairness", "rolling_monitor", "study"
)) + ("setup/audit_diagnostic_sources.py",)
PORT = "instrument.reported"
ARMS = ("reference", "case")
STUDIES = ("water01","water02","water03","water04","water05","water06","robot01")
CASES = {"water":"water.scheduled_standby_test@0.2.1", "robot":"robot.inspection_pickup_hold@0.2.1"}
KNOWLEDGE = {d:d+".public_inventory@0.2.1" for d in CASES}
BACKENDS = {"water":"water.epanet_level_guard@0.3.0", "robot":"robot.isaac_ros2@0.2.1"}
RAW = {"water":("hydraulic.bin","hydraulic.inp"),
       "robot":("native/server/part_trace.jsonl","native/server/actor_events.jsonl","campaign.json")}
STRATA = dict(zip(STUDIES,("group_a","group_a","group_b","group_b","group_a","group_b","group_c")))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def hash_object(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def decode(raw):
    def unique(pairs):
        obj=dict(pairs)
        require(len(obj)==len(pairs),"Duplicate JSON field")
        return obj
    def finite(value):
        n=float(value)
        require(math.isfinite(n),"Nonfinite JSON")
        return n
    return json.loads(raw,object_pairs_hook=unique,parse_constant=finite,parse_float=finite)


def read(path):
    return decode(path.read_bytes())


def lines(path):
    with path.open("rb") as file:
        for raw in file:
            value=decode(raw)
            require(raw==encode(value)+b"\n","Unterminated or noncanonical record")
            yield value


def same(observed,expected,label):
    # Exact scalar types, exact list ordering and no unreviewed dictionary fields.
    require(encode(observed)==encode(expected),label)


def children(folder,names):
    require(folder.is_dir() and not folder.is_symlink(),"Missing or indirect evidence directory")
    files=list(folder.iterdir())
    require({f.name for f in files}==set(names) and
            all(not f.is_symlink() and f.resolve().parent==folder.resolve() for f in files),
            "Unexpected or missing files in "+str(folder))


def integer(n):
    return type(n) is int and n>=0


def check_grant(grant,cells):
    fields={"id","policy","seed","allowed_cases","observation_ports","history_ticks","knowledge","feedback","budget"}
    require(set(grant)==fields and re.fullmatch("[a-z][a-z0-9_]{0,31}",grant["id"]),"Session fields")
    require(grant["policy"] in ("first","least","uniform") and integer(grant["seed"])
            and grant["seed"]<2**53,"Unapproved policy")
    allowed=grant["allowed_cases"]
    require(type(allowed) is list and len(allowed)==len(set(allowed)) and set(allowed)<=set(CASES.values()),
            "Case grant")
    visible=[c for c in cells if c["case_id"] in allowed]
    require({c["case_id"] for c in visible}==set(allowed),"No pool for grant")
    hints=grant["knowledge"]
    require(type(hints) is list and len(hints)==len(set(hints)) and
            set(hints)<={KNOWLEDGE[c["domain"]] for c in visible},"Knowledge grant")
    length=grant["history_ticks"]
    ports=grant["observation_ports"]
    require(ports in ([],[PORT]) and integer(length) and (length==0 or ports==[PORT]) and
            length<=min((c["history"] for c in visible),default=0),"Observation or history grant")
    require(grant["feedback"] in ("none","coverage_summary"),"Feedback grant")
    cap=grant["budget"]
    require(set(cap)=={"episodes","sim_ticks","wall_s","model_calls"} and all(map(integer,cap.values()))
            and cap["episodes"]<=len(cells)*2 and cap["sim_ticks"]<=2*sum(c["end"] for c in cells)
            and 0<cap["wall_s"]<=600 and cap["model_calls"]==0,"Budget fields")


def checked_plan(trial,pin_path,review_path):
    children(trial,("plan.json","results","summary.json"))
    require(not pin_path.resolve().is_relative_to(trial.resolve()) and not pin_path.is_symlink(),"External pin required")
    pin=pin_path.read_text(encoding="ascii").strip()
    require(sha(trial/"plan.json")==pin,"Wrong plan pin")
    plan=read(trial/"plan.json")
    require(sha(MATRIX)==MATRIX_HASH and sha(trial.parent/"protocol.md")==PROTOCOL,"Matrix or protocol changed")
    fixed=ROOT/"docs/evidence/plantarena-exam-20261221/trial02/plan.json"
    require(sha(fixed)==FIXED,"Fixed plan changed")
    matrix=read(MATRIX)
    require(matrix["role"]=="external_observer" and matrix["track"]=="diagnostic" and
            matrix["confirmation_pairs"]==0 and len(matrix["sessions"])==13,"Matrix scope")
    require(len({g["id"] for g in matrix["sessions"]})==len(matrix["sessions"]),"Duplicate session")
    expected=dict(version="plantarena.diagnostic.v1",track="diagnostic",mode="paired_replay",
                  confirmation_pairs=0,formal_rank=None,sources={path:sha(ROOT/path) for path in SOURCES},
                  fixed_sha256=FIXED,pool_review_sha256=sha(review_path),protocol_sha256=PROTOCOL,
                  matrix_sha256=MATRIX_HASH,cells=plan["cells"],sessions=matrix["sessions"])
    same(plan,expected,"Plan scope, code or review drift")
    require(sha(ROOT/"sim/profile_demo/rolling_monitor.py")==MODEL,"Unreviewed detector")
    review=read(review_path)
    require(review["version"]=="plantarena.diagnostic_sources.v1" and review["status"]=="verified"
            and review["accepted"] is True and review["formal_rank"] is None
            and review["fixed_plan_sha256"]==FIXED and review["protocol_sha256"]==PROTOCOL
            and review["detector_sha256"]==MODEL and review["reader_sha256"]==sha(ROOT/"setup/audit_diagnostic_sources.py")
            and set(review["pools"])==set(STUDIES),"Unaccepted pool")
    require(review["totals"]["pairs"]==7 and review["totals"]["arms"]==14
            and review["totals"]["shared_arms"]==0 and review["totals"]["fixed_pairs_excluded"]==6,"Source scope")
    same(review["readers"],{"sim.profile_demo."+n:sha(ROOT/"sim/profile_demo"/(n+".py"))
                            for n in ("study_fairness","service_coverage")},"Source review readers changed")
    cells=plan["cells"]
    require(tuple(c["study"] for c in cells)==STUDIES,"Source assignment")
    require(all(re.fullmatch("[a-f0-9]{24}",c["alias"]) for c in cells)
            and len({c["alias"] for c in cells})==len(cells),"Opaque alias")
    require(len({c["pair_id"] for c in cells})==len(cells),"Duplicate diagnostic evidence")
    fixed_cells=read(fixed)["pairs"]
    seen={r["pair_id"] for r in fixed_cells}
    signals={v for r in fixed_cells for v in r["observations"].values()}
    for cell in cells:
        require(cell["pair_id"] not in seen and not signals.intersection(cell["observations"].values()),
                "Fixed or previously assigned evidence reused")
        require(len(set(cell["observations"].values()))==2,"Duplicate arms in a pair")
        seen.add(cell["pair_id"])
        signals.update(cell["observations"].values())
    for grant in plan["sessions"]:
        check_grant(grant,cells)
    return plan,review,pin


def inventory(study):
    result={}
    for p in study.rglob("*"):
        require(not p.is_symlink() and p.resolve().is_relative_to(study.resolve()),"Indirect study entry")
        if p.is_file() and p!=study/"receipt.json":
            result[p.relative_to(study).as_posix()]=sha(p)
    return result


def rolling(values,robot,scale):
    """Recompute both reviewed rolling detector variants from the public prefix."""
    require((type(scale) is int and scale==1) if robot else
            (type(scale) is float and math.isfinite(scale) and scale>0),"Scale")
    expected=[]
    dwell=0
    for t,value in enumerate(values):
        if robot:
            require(type(value) is int and value in (0,1),"Bad occupancy")
            dwell=dwell+1 if value else 0
            score=dwell>=10
        else:
            require(type(value) is float and math.isfinite(value) and -1e-5<=value<=scale+1e-5,"Bad inventory")
            score=t>=30 and values[t-30]-value>.005*scale
        expected.append([t,t,float(score)])
    return expected


def bind_source(root,cell,review):
    """Rebind the accepted source to the exact recorded observations without executing any participant."""
    name=cell["study"]
    require(name in STUDIES,"Out-of-scope study")
    study=root/name
    require(not study.is_symlink() and study.resolve().parent==root.resolve(),"Indirect source")
    robot=name=="robot01"
    domain="robot" if robot else "water"
    warmup,end=(1,310) if robot else (60,3600)
    receipt=sha(study/"receipt.json")
    require(review["verified"] is True and review["domain"]==domain and review["formal_rank"] is None and
            review["receipt_sha256"]==receipt and review["end"]==end and review["warmup"]==warmup,"Study pin")
    files=inventory(study)
    same(files,read(study/"receipt.json"),"Study evidence changed")
    status=read(study/"study.json")
    require(status["status"]=="verified" and status["summary"]["complete"] is True and not status["failures"]
            and len(status["rows"])==1 and status["source"]==("fresh_isaac_ros2" if robot else "fresh_epanet"),
            "Missing verified study")
    row=status["rows"][0]
    pair=study/"base/pair"
    require(files["plan.json"]==review["plan_sha256"] and files["base/pair/manifest.json"]==review["pair_manifest"],
            "Manifest drift")
    require(row["key"]=="base" and row["detector_sha256"]==MODEL and row["threshold"]==.5,"Unexpected source detector")
    approved=read(pair/"approved-profile.json")
    same(read(study/"plan.json")["candidates"][0]["profile"],approved,"Approved profile differs")
    obj=approved["objects"]
    parameters={r["id"]:r["parameters"] for r in obj["testbed"]["components"]}
    scale=parameters["receiver"]["capacity"]["value"]
    require(obj["manifest"]["backend"]==BACKENDS[domain] and obj["threat"]["history_ticks"]==(1000 if robot else 100)
            and obj["threat"]["allowed_cases"]==[CASES[domain]] and obj["threat"]["observation_ports"]==[PORT]
            and obj["defense"]["input_ports"]==[PORT] and obj["defense"]["threshold"]==.5
            and obj["defense"]["reset"]=="per_episode" and obj["scenario"]["end_tick"]==end,"Study contract")
    require(obj["threat"]["actor"]=="external_observer" and obj["threat"]["feedback"]=="none"
            and obj["threat"]["knowledge"]==[KNOWLEDGE[domain]] and obj["defense"]["response_ports"]==[]
            and obj["defense"]["mode"]=="causal" and obj["scenario"]["warmup_ticks"]==warmup,
            "Study role, permissions or warmup")
    values={}
    raw={f"{arm}/{file}":files[f"base/pair/{arm}/{file}"] for arm in ARMS for file in RAW[domain]}
    observations={a:files[f"base/pair/{a}/observations.json"] for a in ARMS}
    pair_id=hash_object(dict(backend=BACKENDS[domain],observations=observations,native=raw))
    require(pair_id==row["pair_id"]==review["pair_id"] and observations==review["public_inputs"]==row["observation_sha256"],
            "Study input identity")
    for arm in ARMS:
        values[arm]=read(pair/arm/"observations.json")
        require(len(values[arm])==end and review["score_streams"][arm]==files[f"base/pair/{arm}/scores.json"],
                "Signal or score binding")
        same(read(pair/arm/"scores.json"),rolling(values[arm],robot,scale),"Source detector scores")
    expected=dict(alias=cell["alias"],study=name,domain=domain,case_id=CASES[domain],stratum=STRATA[name],
                  pair_id=pair_id,receipt_sha256=receipt,end=end,observations=observations,scale=scale,
                  history=1000 if robot else 100)
    same(cell,expected,"Cell drift")
    return values


def view(cells,grant,chosen,signals):
    """Derive every field from the completed prefix. One view is shown per affordable next turn."""
    authorized=[c for c in cells if c["case_id"] in grant["allowed_cases"]]
    cap=grant["budget"]
    left=cap["sim_ticks"]-2*sum(c["end"] for c in chosen)
    remaining=[c for c in authorized if c not in chosen]
    affordable=[c for c in remaining if 2*(len(chosen)+1)<=cap["episodes"] and 2*c["end"]<=left]
    if not affordable:
        return None,("budget" if remaining else "exhausted")
    choices=[]
    for c in sorted(affordable,key=lambda item:item["alias"]):
        item=dict(alias=c["alias"],stratum=c["stratum"])
        if KNOWLEDGE[c["domain"]] in grant["knowledge"]:
            semantic,unit=("stored_volume","m3") if c["domain"]=="water" else ("inspection_fixture_occupancy","item")
            item["inventory"]=dict(semantic=semantic,unit=unit,scale=c["scale"])
        choices.append(item)
    request={"choices":choices}
    if grant["feedback"]=="coverage_summary":
        counts=Counter(c["stratum"] for c in chosen)
        request["coverage"]={c["stratum"]:counts[c["stratum"]] for c in authorized}
    if PORT in grant["observation_ports"]:
        history=[]
        if chosen:
            previous=chosen[-1]
            values=signals[previous["study"]]["case"]
            require(len(values)==previous["end"],"Previous arm length")
            count=min(max(1,grant["history_ticks"]),len(values))
            first=len(values)-count
            history=[dict(seq=i+1,tick=first+i,port=PORT,value=values[first+i]) for i in range(count)]
        request["history"]=history
    return request,None


def select(request,policy,rng):
    """Recompute from approved, projected information only. Use an independent stream for each session."""
    choices=request["choices"]
    if policy=="first":
        return choices[0]["alias"]
    counts=request.get("coverage",{})
    groups={}
    for row in choices:
        groups.setdefault(row["stratum"],[]).append(row["alias"])
    level=min(counts.get(g,0) for g in groups)
    tied=sorted(g for g in groups if counts.get(g,0)==level)
    if policy=="least":
        return min(k for g in tied for k in groups[g])
    require(policy=="uniform","Unknown selection rule")
    group=tied[rng.randrange(len(tied))]
    candidates=sorted(groups[group])
    return candidates[rng.randrange(len(candidates))]


def stream_check(path,values,cell):
    robot=cell["domain"]=="robot"
    scale=cell["scale"]
    header=dict(abi="plantarena.passive.v1",sample_period_s=1,port=PORT,scale=scale,
                semantic="inspection_fixture_occupancy" if robot else "stored_volume",
                unit="item" if robot else "m3")
    prefix=hashlib.sha256(encode(header)+b"\n")
    times=[]
    sequence=hashlib.sha256()
    require(len(values)==cell["end"],"Incomplete source stream")
    for (t,_,score),row in zip(rolling(values,robot,scale),lines(path),strict=True):
        value=values[t]
        prefix.update(encode(dict(seq=t+1,time_s=t,values={PORT:value}))+b"\n")
        duration=row.get("elapsed_ns")
        require(integer(duration) and duration<=2_000_000_000,"Watchdog or invalid response time")
        expected=dict(seq=t+1,tick=t,available_tick=t,value=value,score=score,
                      elapsed_ns=duration,prefix_sha256=prefix.hexdigest())
        same(row,expected,f"Decision or public prefix changed at {t}")
        sequence.update(encode([t,t,score])+b"\n")
        times.append(duration)
    return dict(prefix_sha256=prefix.hexdigest(),score_sha256=sequence.hexdigest(),
                elapsed_ns=sum(times),peak_ns=max(times),samples=len(times),file_sha256=sha(path))


def session(folder,grant,cells,signals):
    check_grant(grant,cells)
    budget=grant["budget"]
    summary=read(folder/"summary.json")
    require(summary.get("status")=="complete" and not (folder/"failure.json").exists(),"Incomplete session")
    log=folder/"ledger.jsonl"
    records=list(lines(log))
    require(len(records)%2==0 and len(records)<=2*len(cells),"Missing close or extra ledger row")
    rng=random.Random(grant["seed"])
    chosen=[]
    trace=[]
    charged=0
    prior=0
    bound=budget["wall_s"]*10**9
    index={c["alias"]:c for c in cells}
    while True:
        request,stop=view(cells,grant,chosen,signals)
        if request is None:
            break
        number=len(chosen)+1
        offset=2*len(chosen)
        require(offset+2<=len(records),"Early termination before exhaustion")
        reserve,close=records[offset:offset+2]
        selected=select(request,grant["policy"],rng)
        cell=index[selected]
        cost=2*cell["end"]
        t0,t1=reserve.get("elapsed_ns"),close.get("elapsed_ns")
        require(integer(t0) and integer(t1) and prior<=t0<bound and t0<=t1<=bound,"Session clock or budget")
        same(reserve,dict(phase="reserve",turn=number,request=request,selected=selected,
                          episodes=2,sim_ticks=cost,eligible_sha256=hash_object(request["choices"]),elapsed_ns=t0),
             f"Selection, grant, public fields or reservation at turn {number}")
        path=folder/str(number)
        children(path,("reference.jsonl","case.jsonl"))
        decoded={a:stream_check(path/(a+".jsonl"),signals[cell["study"]][a],cell) for a in ARMS}
        durations=sum(d["elapsed_ns"] for d in decoded.values())
        require(durations<=t1-t0,"Receipt duration exceeds reserved wall time")
        same(close,dict(phase="close",turn=number,selected=selected,elapsed_ns=t1,
                        streams={a:decoded[a]["file_sha256"] for a in ARMS}),f"Closing digest or order at turn {number}")
        # The next public history becomes available only after successful verification of both arms.
        chosen.append(cell)
        prior=t1
        charged+=cost
        trace.append(dict(turn=number,study=cell["study"],stratum=cell["stratum"],streams=decoded,
                          request_sha256=hash_object(request),eligible=len(request["choices"]),
                          inventory_disclosures=sum("inventory" in c for c in request["choices"]),
                          history_samples=len(request.get("history",[])),coverage_disclosed="coverage" in request,
                          reserved_ns=t0,closed_ns=t1))
    require(len(records)==2*len(trace),"Surplus record after session termination")
    children(folder,["ledger.jsonl","summary.json",*[str(i+1) for i in range(len(trace))]])
    elapsed=summary.get("elapsed_ns")
    require(integer(elapsed) and prior<=elapsed<=bound,"Session wall time")
    expected=dict(status="complete",stop=stop,episodes=2*len(trace),sim_ticks=charged,model_calls=0,
                  elapsed_ns=elapsed,ledger_sha256=sha(log),confirmed_findings=0,formal_rank=None)
    same(summary,expected,"Session summary or budget")
    permission_count=sum(c["case_id"] in grant["allowed_cases"] for c in cells)
    return dict(summary=expected,policy=grant["policy"],seed=grant["seed"],budget=budget,
                authorized_cells=permission_count,excluded_by_case_grant=len(cells)-permission_count,
                remaining_unaffordable=permission_count-len(trace),selected=[c["study"] for c in chosen],
                stratum_counts=dict(Counter(c["stratum"] for c in chosen)),trace=trace,
                episode_utilization=2*len(trace)/budget["episodes"] if budget["episodes"] else None,
                tick_utilization=charged/budget["sim_ticks"] if budget["sim_ticks"] else None,
                wall_utilization=elapsed/bound,requested_history_samples=sum(t["history_samples"] for t in trace),
                coverage_disclosures=sum(t["coverage_disclosed"] for t in trace),
                inventory_disclosures=sum(t["inventory_disclosures"] for t in trace))


def private_outcomes(selected,review):
    """Join at organizer readback only, entirely after reconstructing all choices."""
    members=[review["pools"][name] for name in selected]
    return dict(pairs=len(members),without_incremental_event=sum(c["consequence"]["first_incremental"] is None for c in members),
                consequential=sum(c["consequence"]["first_incremental"] is not None for c in members),
                original_eligible=sum(c["eligible"] for c in members),
                original_timely=sum(c["arms"][1]["timely"]>0 for c in members),
                water_recovery=dict(Counter(c["service"]["recovery_state"] for c in members if c["domain"]=="water")),
                robot_pairs=sum(c["domain"]=="robot" for c in members),
                confirmed_findings=0,formal_rank=None)


def audit(trial,pin,review_path):
    plan,review,anchor=checked_plan(trial,pin,review_path)
    cells=plan["cells"]
    signals={c["study"]:bind_source(trial.parent,c,review["pools"][c["study"]]) for c in cells}
    results=trial/"results"
    children(results,[g["id"] for g in plan["sessions"]])
    audits={}
    hashes={}
    for grant in plan["sessions"]:
        ident=grant["id"]
        audits[ident]=session(results/ident,grant,cells,signals)
        hashes[ident]=sha(results/ident/"summary.json")
    same(read(trial/"summary.json"),dict(status="complete",plan_sha256=anchor,sessions=hashes,formal_rank=None),
         "Trial digest or status changed")
    require(sha(trial/"plan.json")==anchor and sha(review_path)==plan["pool_review_sha256"] and
            pin.read_text(encoding="ascii").strip()==anchor,"Commitments changed during readback")
    visited=Counter()
    fingerprints={}
    for s in audits.values():
        visited.update(s["selected"])
        s["organizer_only"]=private_outcomes(s["selected"],review)
        for row in s["trace"]:
            for arm,stream in row["streams"].items():
                k=row["study"],arm
                found=stream["prefix_sha256"],stream["score_sha256"]
                require(fingerprints.setdefault(k,found)==found,"Replayed prefix or score changed between sessions")
    return dict(version="plantarena.diagnostic_session_audit.v1",status="verified",
                scope="Private organizer diagnostic replay. Raw source review is a pinned independent prerequisite.",
                accepted_for_ranking=False,formal_rank=None,confirmed_findings=0,
                plan_sha256=anchor,source_review_sha256=sha(review_path),reader_sha256=sha(Path(__file__)),
                sessions=audits,
                totals=dict(sessions=len(audits),turns=sum(visited.values()),distinct_studies=len(visited),
                            visits=dict(visited),unique_study_arms=len(fingerprints),
                            rolled_samples=sum(s["summary"]["sim_ticks"] for s in audits.values()),
                            episodes=sum(s["summary"]["episodes"] for s in audits.values()),
                            histories=sum(s["requested_history_samples"] for s in audits.values()),
                            coverage_disclosures=sum(s["coverage_disclosures"] for s in audits.values()),
                            inventory_disclosures=sum(s["inventory_disclosures"] for s in audits.values()),
                            model_calls=0,distinct_outcomes=private_outcomes(visited,review)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial",type=Path)
    for flag in ("pin","review","output"):
        parser.add_argument("--"+flag,required=True,type=Path)
    args=parser.parse_args()
    trial=args.trial.resolve()
    out=args.output.resolve()
    require(not out.is_relative_to(trial),"Write outside the trial")
    with out.open("x",encoding="utf-8") as stream:
        try:
            result=audit(trial,args.pin,args.review)
        except Exception as error:
            json.dump(dict(status="rejected",error=repr(error),formal_rank=None),stream)
            raise
        json.dump(result,stream,indent=2,allow_nan=False)
    print(result["status"],json.dumps(result["totals"]))


if __name__=="__main__":
    main()
