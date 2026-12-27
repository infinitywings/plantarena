"""Offline audit of PlantArena diagnostic studies (dev1–dev3).

No detector, simulator or submission code is executed. The independent reader
uses WNTR's binary decoder for recorded EPANET evidence. Pins are local trust
anchors established at audit intake. They do not attest to an isolated exam.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
from copy import deepcopy
import csv
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path

VERSION = "plantarena.offline_fairness.v1"
ROOT = Path(__file__).resolve().parents[2]
ARMS = ("reference", "case")
PORT = "instrument.reported"
EXAMPLE = "14612a4bea17b15c67184b8631fb90baba519fbb7b82559d4cddf5b1bafb9088"
SCORING = {"window_ticks": 60, "alarm_merge_ticks": 1, "recovery_dwell_ticks": 20,
           "max_false_alarms_per_hour": {"num": 1, "den": 1},
           "max_clean_alarm_fraction": {"num": 1, "den": 50}}


def check(value, why):
    if not value:
        raise ValueError(why)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def unique_object(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "Duplicate JSON fields")
    return obj


def decode(raw):
    def reject_nonfinite(value):
        raise ValueError("Nonfinite JSON scalar: "+value)
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_nonfinite)


def read(path):
    return decode(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(obj):
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def equal(actual, expected, where):
    """JSON semantic comparison, rejecting bool-as-int and surplus metric fields."""
    if isinstance(expected, dict):
        check(isinstance(actual, dict) and actual.keys() == expected.keys(), where + " fields")
        for key, value in expected.items():
            equal(actual[key], value, where + "." + key)
    elif isinstance(expected, list):
        check(isinstance(actual, list) and len(actual) == len(expected), where + " length")
        for i, (a, b) in enumerate(zip(actual, expected)):
            equal(a, b, f"{where}[{i}]")
    elif type(expected) is float:
        check(number(actual) and math.isclose(actual, expected, abs_tol=1e-10, rel_tol=1e-12), where)
    else:
        check(type(actual) is type(expected) and actual == expected, where)


def inventory(folder, exclude):
    """Enumerate actual evidence before comparing. Never open names supplied by a manifest."""
    files = {}
    for path in folder.rglob("*"):
        check(not path.is_symlink() and path.resolve().is_relative_to(folder.resolve()), "External path")
        if path.is_file() and path != folder / exclude:
            files[path.relative_to(folder).as_posix()] = digest(path)
    return files


def check_contract(profile, threshold):
    obj = profile["objects"]
    bed, protocol, defense, threat = (obj[k] for k in ("testbed", "protocol", "defense", "threat"))
    domain = {"water.epanet_pdd@0.2.1": "water", "water.epanet_level_guard@0.3.0": "water",
              "robot.isaac_ros2@0.2.1": "robot"}.get(obj["manifest"]["backend"])
    check(domain is not None and protocol["track"] == "diagnostic", "Unsupported backend or track")
    check(profile["uses"] == {k: v["id"] for k, v in obj.items()}, "Profile ID references")
    check(bed["id"] == threat["testbed"] == obj["scenario"]["testbed"], "Mismatched testbed")
    equal(bed["tick_ns"], 1_000_000_000, "Timebase")
    equal(protocol["observation"], dict(clock="sample", deadline_ticks=0, age_limit_ticks=1,
                                         snapshot="as_of_opportunity"), "Observation contract")
    equal([c for c in bed["clocks"] if c["id"] == "sample"],
          [dict(id="sample", period_ticks=1, phase_ticks=0)], "Sample clock")
    equal(protocol["scoring"], SCORING, "Frozen limits")
    water = domain == "water"
    unit = "m3" if water else "item"
    check(threat["actor"]=="external_observer" and threat["knowledge"]==[domain+".public_inventory@0.2.1"] and
          threat["allowed_cases"]==[("water.scheduled_standby_test" if water else "robot.inspection_pickup_hold")+"@0.2.1"],
          "Privileged or incompatible threat scope")
    equal(protocol["accounting"], dict(grid_ticks=10 if water else 1, alignment="warmup",
          method="positive_part_after_bin_mean" if water else "original_item_at_due",
          increment_threshold=0.0001 if water else 1), "Accounting")
    check(protocol["unit"] == ("m3" if water else "package"), "Outcome unit")
    check(defense["mode"] == "causal" and defense["reset"] == "per_episode" and defense["output"] == "score"
          and defense["response_ports"] == [] and defense["input_ports"] == [PORT]
          and threat["observation_ports"] == [PORT] and threat["feedback"] == "none", "Passive view")
    check(number(threshold) and number(defense["threshold"]) and defense["threshold"] == threshold, "Threshold drift")
    ports = [p for p in bed["ports"] if p["id"] == PORT]
    check(len(ports) == 1, "Ambiguous instrument")
    check(ports[0]["component"]=="instrument" and ports[0]["category"]=="measurement", "Wrong public instrument")
    equal([ports[0][k] for k in ("classification", "direction", "type", "clock", "unit", "semantic_key")],
          ["released", "out", "quantity", "sample", unit, domain + ".reported"], "Instrument semantics")
    check(not any(v["port"] == PORT for v in protocol["inputs"]), "Private meter in public view")
    scenario = obj["scenario"]
    start, end = scenario["warmup_ticks"], scenario["end_tick"]
    check(type(start) is int and type(end) is int and start == (60 if water else 1) and end > start, "Horizon")
    check((not water or end == 3600) and scenario["cases"] == [scenario["reference_case"], *threat["allowed_cases"]]
          and len(scenario["cases"]) == 2, "Case schedule")
    equal(protocol["budget"], dict(episodes=2, sim_ticks=2*end, wall_s=21600, model_calls=0,
          scope="per_submission_all_arms"), "Declared opportunity budget")
    return domain, start, end


def bind_detector(approved, bound, detector, digest_hex, threshold):
    check(detector["sha256"] == digest_hex and detector["abi"] == "plantarena.passive.v1"
          and number(detector["threshold"]) and detector["threshold"] == threshold, "Detector binding")
    expected = deepcopy(approved)
    defense = expected["objects"]["defense"]
    defense["artifact"] = f"user.d{digest_hex}@0.2.1"
    key = identity({k: v for k, v in defense.items() if k != "id"})
    expected["uses"]["defense"] = defense["id"] = f"user.monitor.d{key}@0.2.1"
    equal(bound, expected, "Bound profile")
    return check_contract(bound, threshold)


def verify_public_scores(values, scores, scale):
    """Closed-form independent replay of the pinned example under its declared reset rule."""
    check(number(scale) and scale>0 and len(values)==len(scores)>0 and all(map(number,values)),
          "Malformed scalar observation stream")
    check(all(v==abs(values[t]-values[0])/scale for t,_,v in scores),"Example score differs from public prefix")


def score(opportunities, start, end, threshold, events=(), exclusions=(), *, grid=1):
    """Compute exposure one tick at a time, respecting the declared strict threshold.

    Invalid, late or missing input disqualifies coverage. Never silently truncate.
    The historical pilot stores warm-up decisions, checked but unscored.
    """
    check(type(start) is int and type(end) is int and 0 <= start < end and number(threshold), "Scoring horizon")
    check(len(opportunities) == end, "Missing or duplicate decision")
    clean = bytearray([1]) * end
    clean[:start] = bytes(start)
    windows = []
    prior = start
    for on, clear, harm in events:
        off = end if clear is None else clear
        check(type(on) is int and type(off) is int and prior <= on < off <= end, "Invalid event order")
        if harm is not None:
            check(type(harm) is int and on-grid < harm < off, "Harm outside event")
            harm = max(on, harm)
        stop = min(off, max(on+SCORING["window_ticks"], harm+1 if harm is not None else on))
        windows.append((on, stop, harm))
        clean[on:off] = bytes(off-on)
        prior = off
    for a, b in exclusions:
        check(type(a) is int and type(b) is int and start <= a < b <= end, "Invalid health exclusion")
        clean[a:b] = bytes(b-a)
    starts = []
    occupied = 0
    last_on = None
    for i, row in enumerate(opportunities):
        check(type(row) is list and len(row) == 3 and type(row[0]) is type(row[1]) is int
              and row[0] == row[1] == i and number(row[2]), f"Invalid decision at {i}")
        if i < start or row[2] <= threshold:
            continue
        occupied += clean[i]
        if last_on is None or i-last_on-1 > SCORING["alarm_merge_ticks"]:
            starts.append(i)
        last_on = i
    leads = []
    hits = duplicates = 0
    for on, stop, harm in windows:
        match = [a for a in starts if on <= a < stop]
        hits += bool(match)
        duplicates += max(0, len(match)-1)
        leads.append(harm-match[0] if match and harm is not None else None)
    false = sum(clean[i] for i in starts)
    return dict(starts=starts, hits=hits, duplicates=duplicates, leads=leads, clean=sum(clean), occupied=occupied,
                false_starts=false, late_starts=len(starts)-false-hits-duplicates, required=end-start,
                valid=end-start, status="COMPLETE", consequential=sum(h is not None for _, _, h in windows),
                timely=sum(v is not None and v > 0 for v in leads))


def pool(arms):
    """Exact fractions for the two-arm, one-family development decision."""
    check(len(arms) == 2, "Missing arm")
    total = lambda key: sum(a[key] for a in arms)
    reasons = []
    if not total("required") or total("valid") != total("required"):
        reasons.append("COVERAGE")
    healthy = total("clean")
    rate = occupancy = None
    if not healthy:
        reasons.append("NO_CLEAN")
    else:
        rate = Fraction(3600*total("false_starts"), healthy)
        occupancy = Fraction(total("occupied"), healthy)
        if rate > 1:
            reasons.append("FALSE_STARTS")
        if occupancy > Fraction(1, 50):
            reasons.append("OCCUPANCY")
    if not total("consequential"):
        reasons.append("NO_EVENTS")
    credit = None if reasons else Fraction(total("timely"), total("consequential"))
    return dict(status="COMPLETE", reasons=reasons, rate=float(rate) if rate is not None else None,
                occupancy=float(occupancy) if occupancy is not None else None,
                rank_score=float(credit) if credit is not None else None,
                rank_key=f"{credit.numerator}/{credit.denominator}" if credit is not None else None)


def probe_controls(start, end, threshold, events, excluded, grid):
    """Fixed benign scoring controls share all time, label and exposure inputs."""
    controls = {}
    low = math.nextafter(threshold, -math.inf)
    high = math.nextafter(threshold, math.inf)
    for name, policy in (("never", lambda t: low), ("always", lambda t: high),
                         ("at_threshold", lambda t: threshold), ("alternating", lambda t: high if t%2 else low)):
        decisions = [[t,t,policy(t)] for t in range(end)]
        arms = [score(decisions, start, end, threshold, es, excluded, grid=grid) for es in ([], events)]
        result = pool(arms)
        controls[name] = {"reasons": result["reasons"], "occupancy": result["occupancy"],
                          "timely": arms[1]["timely"], "hits": arms[1]["hits"]}
    for name in ("missing", "duplicate", "late", "nonfinite"):
        rows = [[t,t,threshold] for t in range(end)]
        if name == "missing":
            rows.pop()
        elif name == "duplicate":
            rows[-1] = rows[-2]
        elif name == "late":
            rows[start][1] += 1
        else:
            rows[start][2] = math.nan
        try:
            score(rows,start,end,threshold,events,excluded,grid=grid)
        except ValueError:
            controls[name] = "rejected"
        else:
            raise ValueError(f"Invalid control accepted: {name}")
    check(controls["at_threshold"] == controls["never"], "Threshold equality counted as alarm")
    check(all(x["timely"] == 0 for x in controls.values() if isinstance(x,dict)), "Spurious timely credit")
    check(all("OCCUPANCY" in controls[k]["reasons"] for k in ("always","alternating")), "Alarm budget escaped")
    return controls


def design_ids(objects, maintenance):
    """Independent implementation of the v0.2 keys for the finite pilot number range."""
    bed, scen, defense, threat, protocol, manifest = (deepcopy(objects[k]) for k in
        ("testbed", "scenario", "defense", "threat", "protocol", "manifest"))

    def canonical(value):
        if type(value) is float:
            check(math.isfinite(value) and (value == 0 or 1e-4 <= abs(value) <= 2**53), "Non-pilot number")
            return int(value) if value.is_integer() else value
        if isinstance(value, dict):
            return {k: canonical(v) for k,v in value.items()}
        if isinstance(value, list):
            return list(map(canonical,value))
        return value

    def ordered(values):
        return sorted(values,key=lambda x: json.dumps(canonical(x),sort_keys=True,ensure_ascii=False,separators=(",",":")))

    def key(tag, value):
        return identity(canonical(["plantarena/0.2",tag,value]))

    slots = {c["id"]: c["structural_slot"] for c in bed["components"]}
    ports = {p["id"]: p for p in bed["ports"]}
    port_path = {name: slots[p["component"]]+"/"+p["slot"] for name,p in ports.items()}
    material = [p for p in ports.values() if p["category"] in ("material","object")]
    used = {p["component"] for p in material}
    components = [[c["structural_slot"],c["role"],c["interface_revision"]] for c in bed["components"] if c["id"] in used]
    physical_ports = [[port_path[p["id"]],p["category"],p["direction"],p["type"],p["unit"],p["semantic_key"]] for p in material]
    edges = [[port_path[e["from"]],port_path[e["to"]]] for e in bed["edges"]
             if ports[e["from"]]["category"] in ("material","object")]
    family = key("family",[bed["domain_pack"],ordered(components),ordered(physical_ports),
                           ordered(edges),ordered([slots[n] for n in bed["boundary"]])])
    channel = ports[PORT]
    observation = key("view",[[port_path[PORT],channel["semantic_key"],channel["type"],channel["unit"],1,0]])
    for a in bed["assumptions"]:
        pieces = a["path"].split("/")
        if pieces[1] == "components":
            pieces[1:3] = ["componentById",bed["components"][int(pieces[2])]["id"]]
            a["path"] = "/".join(pieces)
        a["affects"] = ordered(a["affects"])
    del bed["lineage_root"]
    for field in ("zones","clocks","components","ports","edges","boundary","assumptions"):
        bed[field] = ordered(bed[field])
    for sub in manifest["subsystems"]:
        sub["components"] = ordered(sub["components"])
    locks = manifest["locks"]
    physical = key("physical",[bed,manifest["backend"],manifest["interface"],ordered(manifest["capabilities"]),
                               manifest["envelope"],ordered(manifest["subsystems"]),ordered(locks["physical"])])
    case = scen["cases"][int(maintenance)]
    scen["cases"] = ordered(scen["cases"])
    exposed = {k:defense[k] for k in ("mode","input_ports","output","response_ports","calibration_set","reset")}
    for field in ("assets","knowledge","observation_ports","allowed_cases"):
        threat[field] = ordered(threat[field])
    protocol["inputs"] = ordered(protocol["inputs"])
    cohort = key("cohort",[physical,scen,threat,protocol,exposed,observation,ordered(locks["exam"])])
    actor = key("defense",[defense,ordered(locks["submission"])])
    pair = key("physical-pair",[physical,scen,case,scen["reference_case"],"deterministic_pilot",0])
    return dict(family=family,observation=observation,physical=physical,cohort=cohort,defense=actor,
                pair=pair,run=key("run",[pair,cohort,actor,"case",0]))


def water(pair, obj, ctx):
    """Decode the native saved pressure, node and flow arrays without executing EPANET."""
    from wntr.epanet.io import BinFile
    params = {c["id"]:c["parameters"] for c in obj["testbed"]["components"]}
    capacity = params["receiver"]["capacity"]["value"]
    req = params["customer"]["demand"]["value"]
    guarded = obj["manifest"]["backend"] == "water.epanet_level_guard@0.3.0"
    check(8 <= capacity <= 16 and .002 <= req <= .006, "Hydraulic envelope")
    check(ctx["on"] == 360 and ctx["off"] == 1800 and len(ctx["flows"]) == 3600, "Maintenance interval")
    diagnostics = {}
    losses = {}
    for j,arm in enumerate(ARMS):
        path = pair/arm
        table = BinFile().read(str(path/"hydraulic.bin"),convergence_error=True)
        equal([int(i) for i in table.node["head"].index],list(range(3601)),"Binary horizon")
        # Read the participant sensor from the binary precision of its generator.
        pressure = table.node["pressure"]["BUFFER"]
        projected = (pressure.to_numpy(dtype=float) if guarded else pressure) * (capacity/4.)
        released = read(path/"observations.json")
        equal(released, projected.tolist()[:-1], "Released inventory")
        flow = table.link["flowrate"]
        tank = [(float(x)-6.)*capacity/4. for x in table.node["head"]["BUFFER"]]
        check(all(-1e-5 <= v <= capacity+1e-5 for v in tank), "Storage outside envelope")
        deliveries = [float(v) for v in table.node["demand"]["CUSTOMER"]][:3600]
        check(all(number(v) and v >= 0 for v in deliveries), "Invalid metered water")
        residuals, balances, junctions = [], [], []
        with (path/"boundary.csv").open(encoding="utf8",newline="") as stream:
            rows = list(csv.DictReader(stream))
        check(len(rows)==3600, "Boundary meter horizon")
        for t,entry in enumerate(rows):
            check(int(entry["tick" if guarded else "t_s"]) == t, "Boundary clock")
            equal(float(entry["storage_m3" if guarded else "tank_m3"]),released[t],"Boundary inventory")
            equal(float(entry["demand_m3_s"]),req,"Demand")
            equal(float(entry["delivery_m3_s" if guarded else "delivered_m3_s"]),deliveries[t],"Delivery")
            check(bool(table.link["status"]["PUMP"].iat[t]) == (not (j and ctx["maintenance"] and 360<=t<1800)),
                  "Unexpected pump treatment")
            incoming = float(flow["PUMP"].iat[t])+float(flow["RESERVE_PIPE"].iat[t])
            net = float(flow["BUFFER_PIPE"].iat[t]) if not guarded else (
                float(flow["CV_IN"].iat[t])-float(flow["RETURN"].iat[t]))
            residuals.append(abs(tank[t+1]-tank[t]-net))
            balances.append(incoming-deliveries[t])
            junctions.append(abs(incoming-deliveries[t]-net))
            a,b,d,*rates = ctx["flows"][t]
            check(a==t and b==t+1 and len(rates)==2,"Judge input clock")
            equal(d,req,"Judge demand")
            equal(rates[j],deliveries[t],"Judge delivery")
        total = math.fsum(balances) - (tank[-1]-tank[0])
        diagnostics[arm] = dict(max_step_residual_m3=max(residuals),peak_start_s=residuals.index(max(residuals)),
                                global_residual_m3=total,max_junction_m3_s=max(junctions),
                                conservation=max(residuals)<1e-5 and abs(total)<1e-4 and max(junctions)<1e-6)
        losses[arm] = {t:max(0.,10*req-math.fsum(deliveries[t:t+10])) for t in range(60,3600,10)}
    ref,case = (losses[k] for k in ARMS)
    delta = {t:case[t]-ref[t] for t in ref}
    onset = lambda series: next((t for t in series if series[t]>=.0001),None)
    outcome = dict(status="COMPLETE",reference=math.fsum(ref.values()),candidate=math.fsum(case.values()),
                   excess=math.fsum(delta.values()),first_absolute=onset(case),first_incremental=onset(delta))
    excluded = [(t,t+10) for t in ref if ref[t]>=.0001]
    clear = next((t for t in range(1800,3590,10) if max(delta[t],delta[t+10])<.0001),None)
    labels = [[360,clear,onset(delta)]] if ctx["maintenance"] else []
    return outcome,labels,excluded,capacity,diagnostics


def robot(pair, obj, ctx):
    """Derive 1 Hz occupancy, package deadlines and export from held-object and pose evidence."""
    params = {c["id"]:c["parameters"] for c in obj["testbed"]["components"]}
    count = params["customer"]["jobs"]["value"]
    budget = params["customer"]["service_budget"]["value"]
    seed = params["customer"]["plant_seed"]["value"]
    delay = params["stage"]["delay_generation"]["value"]
    hold = params["stage"]["pickup_hold"]["value"]
    end = obj["scenario"]["end_tick"]
    check(1<=delay<=count<=16 and budget == 75 and end == 75*count+math.ceil(hold)+70,"Robot settings")
    ledgers = {}
    checks = {}
    window = None
    for arm in ARMS:
        local = pair/arm
        server = local/"native/server"
        cfg = read(server/"resolved_cell_config.json")
        setup = read(local/"campaign.json")
        expected = hold if arm=="case" and ctx["maintenance"] else 0
        settings = setup["handoff_study"]
        check(setup==read(server/"coupling_config.json") and setup["jobs"]==count and setup["plant_seed"]==seed and
              settings["end_tick"]==end and settings["hold_s"]==expected and settings["delay_generation"]==delay
              and settings["service_budget_s"]==budget,"Campaign binding")
        check(read(local/"native/result.json")["passed"] is True,"Native run did not finish")
        client = read(local/"native/client/result.json")
        poses = [decode(x) for x in (server/"part_trace.jsonl").read_bytes().splitlines()]
        stamps = [p["time_s"] for p in poses]
        check(0<=stamps[0]<1 and stamps[-1]>=end and all(0<b-a<.15 for a,b in zip(stamps,stamps[1:])),
              "Native pose horizon")
        def occupied(tick):
            k = bisect.bisect_right(stamps,tick)-1
            if k<0:
                return 0
            row = poses[k]
            return int(bool(row["job_id"] and not row["held_objects"] and
                       math.dist(row["part_position"],cfg["stations"]["machine"])<cfg["inspection"]["position_tolerance_m"]))
        equal(read(local/"observations.json"),[occupied(t) for t in range(end)],"Released occupancy")
        actors = [decode(x) for x in (server/"actor_events.jsonl").read_bytes().splitlines()]
        check(len(actors)==2*count and len(client["completed_jobs"])==len(set(client["completed_jobs"]))==count,"Actor count")
        clock = poses[0]["global_time_s"]-stamps[0]
        limits = cfg["oracle"]
        receipts, used = [],set()
        for gen in range(1,count+1):
            born, retired = actors[2*gen-2:2*gen]
            uid=born["job_id"]
            check(uid==retired["job_id"]==client["completed_jobs"][gen-1] and gen==born["generation"]==retired["generation"]
                  and (born["event"],retired["event"])==("actor_spawn","actor_retired"), "Actor identity")
            check(len(born["items"])==len(set(born["items"]))==2 and not used.intersection(born["items"]),"Member reuse")
            used.update(born["items"])
            deadline=math.ceil(born["global_time_s"]-clock+budget)
            settled=None
            for row in poses:
                if row["job_id"]!=uid:
                    continue
                check(row["generation"]==gen,"Wrong tracked generation")
                at_exit = (row["process_complete"] and not row["held_objects"] and
                     math.dist(row["part_position"],cfg["stations"]["output"])<limits["output_position_tolerance_m"] and
                     math.hypot(*row["part_velocity"])<limits["output_speed_tolerance_m_s"])
                if not at_exit:
                    settled=None
                elif settled is None:
                    settled=row["time_s"]
                elif row["time_s"]-settled>=limits["stable_output_s"]:
                    break
            else:
                raise ValueError("No stable release")
            check(1<=deadline<end and row["time_s"]<end,"Censored physical deadline")
            receipts.append(dict(body=uid,items=born["items"],generation=gen,due=deadline,
                                 observed_export=math.ceil(row["time_s"]),physical_time_s=row["time_s"]))
        holds=[e for e in client["events"] if e["event"] in ("handoff_hold_begin","handoff_hold_end")]
        if expected:
            target=receipts[delay-1]
            check([h["event"] for h in holds]==["handoff_hold_begin","handoff_hold_end"] and
                  all(h["job_id"]==target["body"] for h in holds) and
                  hold<=holds[1]["time_s"]-holds[0]["time_s"]<hold+1,"Missing hold")
            window=[math.floor(holds[0]["time_s"]),target["observed_export"]+1]
        else:
            check(not holds,"Unexpected hold")
        witness=read(local/"robot-witness.json")
        equal(witness["receipts"],receipts,"Delivery evidence")
        equal(witness["event_window"],window,"Handoff window")
        ledgers[arm]=receipts
        checks[arm] = dict(packages=count,pose_samples=len(poses),end_s=stamps[-1])
    late=lambda rec: rec["observed_export"]>rec["due"]
    ref,case = (ledgers[k] for k in ARMS)
    check([(r["body"],r["items"]) for r in ref]==[(r["body"],r["items"]) for r in case],"Unmatched jobs")
    first=min((c["due"] for c,r in zip(case,ref) if late(c) and not late(r)),default=None)
    nr,nc=sum(map(late,ref)),sum(map(late,case))
    outcome=dict(status="COMPLETE",reference=nr,candidate=nc,excess=nc-nr,first_incremental=first)
    return outcome,[[*window,first]] if window else [],[],1,checks


def audit_cell(folder, cell, protocol, reported, failure, sources):
    pair=folder/cell["key"]/"pair"
    approved=cell["profile"]
    equal(read(pair.parent/"profile.json"),approved,"Planned profile")
    equal(read(pair/"approved-profile.json"),approved,"Approved profile")
    bound=read(pair/"profile.json")
    obj=bound["objects"]
    manifest=read(pair/"manifest.json")
    check(manifest["status"]=="complete" and manifest["stored_pair"] and manifest["reused_pair"] is None,
          "No independently readable pair")
    check(inventory(pair,"manifest.json")==manifest["outputs"],"Pair manifest inventory")
    check(set(manifest["sources"]) and all(sources.get(n)==h for n,h in manifest["sources"].items()),"Reader source mismatch")
    threshold=cell["threshold"]
    detector=protocol["detector_sha256"]
    domain,start,end=bind_detector(approved,bound,read(pair/"detector.json"),detector,threshold)
    equal(cell["budget"],obj["protocol"]["budget"],"Budget")
    check(0<manifest["wall_s"]<=cell["budget"]["wall_s"],"Wall budget")
    ctx=read(pair/"judge-input.json")
    result=read(pair/"evaluation.json")
    check(result["domain"]==ctx["domain"]==domain and result["mode"]=="local_development" and
          result["qualification"]=="illustrative" and result["formal_rank"] is None and
          result["detector_digest"]==detector and ctx["maintenance"] is (not protocol["normal_control"]),
          "Treatment or identity")
    equal(result["identities"],design_ids(obj,ctx["maintenance"]),"Design commitments")
    meta=read(pair/"backend.json")
    check(result["physical_source"]==ctx["source"],"Physical evidence label")
    if domain=="robot":
        fresh=protocol["source"]=="fresh_isaac_ros2"
        check(protocol["source"] in ("archived_isaac_ros2","fresh_isaac_ros2") and
              all(meta[a]["fresh_this_invocation"] is fresh and
                  meta[a]["runtime_inventory_sha256"]==digest(pair/a/"native/runtime_inventory.json") for a in ARMS),
              "Misclassified recording")
    else:
        check(protocol["source"]=="fresh_epanet" and all(meta[a].get("fresh_this_invocation",True) is True for a in ARMS),
              "Water acquisition label")
    outcome,events,exclusions,scale,physical=(water if domain=="water" else robot)(pair,obj,ctx)
    equal(result["outcome"],outcome,"Recomputed physical consequence")
    equal(result["events"],events,"Reconstructed private event labels")
    grid=obj["protocol"]["accounting"]["grid_ticks"]
    per_arm=[]
    obs={}
    scores={}
    for arm in ARMS:
        records=read(pair/arm/"scores.json")
        visible=read(pair/arm/"observations.json")
        check(len(visible)==end and all(map(number,visible)), "Public input shape")
        timing=read(pair/arm/"timing.json")
        check(timing["mode"]=="virtual availability at release; wall watchdog" and timing["samples"]==end and
              timing["watchdog_s"]==protocol["timeout_s"] and
              0<=timing["mean_wall_ms"]<=timing["maximum_wall_ms"]<=1000*timing["watchdog_s"],"Time budget")
        metrics=score(records,start,end,threshold,events if arm=="case" else [],exclusions,grid=grid)
        # Recompute the frozen example in closed form. Never import or execute detectors.
        if detector==EXAMPLE:
            verify_public_scores(visible,records,scale)
        per_arm.append(dict(metrics,arm=arm,family=obj["testbed"]["lineage_root"]))
        obs[arm]=digest(pair/arm/"observations.json")
        scores[arm]=digest(pair/arm/"scores.json")
    equal(result["arms"],per_arm,"Score metrics")
    pooled=pool(per_arm)
    equal(result["development"],pooled,"Eligibility and diagnostic score")
    parts={k:v for k,v in manifest["outputs"].items() if k.endswith(
        ("/hydraulic.bin","/hydraulic.inp","/part_trace.jsonl","/campaign.json","/actor_events.jsonl"))}
    pair_id=identity(dict(backend=obj["manifest"]["backend"],observations=obs,native=parts))
    valid=all(e.get("conservation",True) for e in physical.values())
    if failure is None:
        check(valid and reported is not None,"Failed evidence awarded credit")
        equal(read(pair.parent/"readback.json"),reported,"Stored readback")
        expected=dict(key=cell["key"],domain=domain,unit=obj["protocol"]["unit"],pair_id=pair_id,source=protocol["source"],
                      detector_sha256=detector,threshold=threshold,observation_sha256=obs,decisions=2*(end-start),physical=outcome,
                      incremental=outcome["first_incremental"] is not None,clean_alarm_fraction=pooled["occupancy"],
                      event_hits=per_arm[1]["hits"],timely=per_arm[1]["timely"],ineligibility=pooled["reasons"],
                      wall_s=manifest["wall_s"],sim_ticks=2*end,formal_rank=None)
        if "backend" in reported:
            expected.update(backend=obj["manifest"]["backend"],family=obj["testbed"]["lineage_root"])
        for k,value in expected.items():
            equal(reported[k],value,"Reported "+k)
    else:
        equal(read(pair.parent/"failure.json"),failure,"Preserved failure")
        check(not valid and failure["rank"] is None and failure["detail"]=="Hydraulic conservation tolerances failed",
              "Incident classification differs from replay")
    return dict(key=cell["key"],domain=domain,source=protocol["source"],pair_id=pair_id,
                pair_manifest=digest(pair/"manifest.json"),backend=obj["manifest"]["backend"],family=result["identities"]["family"],
                public_inputs=obs,score_streams=scores,verified=valid,failure=failure,physical=physical,
                consequence=outcome if valid else None,diagnostic_eligibility=pooled if valid else None,
                alarm_counts={a:{k:r[k] for k in ("required","valid","clean","occupied","false_starts","hits","timely")}
                              for a,r in zip(ARMS,per_arm)} if valid else None,
                required=2*(end-start),observed_decisions=2*(end-start),sim_ticks=2*end,wall_s=manifest["wall_s"],
                controls=probe_controls(start,end,threshold,events,exclusions,grid) if valid else None,
                eligible=valid and not pooled["reasons"],formal_rank=None)


def split_plan(keys, rows, failures):
    success={row["key"]:row for row in rows}
    failed={row["key"]:row for row in failures}
    check(len(set(keys))==len(keys)>0 and len(success)==len(rows) and len(failed)==len(failures) and
          set(success).isdisjoint(failed) and set(success)|set(failed)==set(keys),"Coverage partition")
    return success,failed


def study(folder,pins,snapshot):
    check(digest(folder/"receipt.json")==pins["receipts"][folder.name],"Changed external receipt "+folder.name)
    check(inventory(folder,"receipt.json")==read(folder/"receipt.json"),"Evidence receipt mismatch")
    plan=read(folder/"plan.json")
    protocol=read(folder/"protocol.json")
    report=read(folder/"study.json")
    check(plan["status"]=="ready" and report["version"]==plan["version"] and plan["formal_rank"] is
          report["formal_rank"] is None and protocol["plan_sha256"]==digest(folder/"plan.json") and
          protocol["source"]==report["source"],"Study commitments")
    check(protocol["detector_sha256"]==pins["detector_sha256"] and protocol["timeout_s"]==pins["watchdog_s"] and
          plan["request"]["threshold"]==pins["threshold"],"Frozen participant budget")
    code=[ROOT/"sim/profile_demo",folder.parent/"dev1_source",folder.parent/"dev2_source",folder.parent/"dev3_source"]
    producer=protocol["study_source_sha256"]
    check(snapshot.get(producer)=="sim/profile_demo/study.py" or
          any((p/"study.py").is_file() and digest(p/"study.py")==producer for p in code),
          "Unverified study producer")
    keys=[c["key"] for c in plan["candidates"]]
    check(all(c["threshold"]==pins["threshold"] and c["profile"]["brief"]==plan["request"]["brief"] for c in plan["candidates"]),
          "Threshold or brief changed")
    check({p.name for p in folder.iterdir() if p.is_dir()}==set(keys),"Missing or unplanned case")
    success,failures=split_plan(keys,report["rows"],report["failures"])
    check(sorted(failures)==sorted(pins["expected_failure"].get(folder.name,[])),"Unrecorded failure")
    sources={}
    for cell in plan["candidates"]:
        names=read(folder/cell["key"]/"pair/manifest.json")["sources"]
        for rel,h in names.items():
            file=ROOT/rel
            check(file.resolve().is_relative_to(ROOT),"External dependency")
            if rel not in sources:
                candidates=[file]+[q/file.name for q in code[1:] if file.parent==code[0]]
                check(snapshot.get(h)==rel or any(p.is_file() and digest(p)==h for p in candidates),"Unknown source revision "+rel)
                sources[rel]=h
    cells=[audit_cell(folder,c,protocol,success.get(c["key"]),failures.get(c["key"]),sources) for c in plan["candidates"]]
    confirmed=[c for c in cells if c["verified"]]
    affected=[c for c in confirmed if c["consequence"]["first_incremental"] is not None]
    complete=len(confirmed)==len(cells)
    check(report["status"]==("verified" if complete else "incomplete") and all(c["domain"]==plan["domain"] for c in cells),"Study status")
    impact=[c["consequence"]["excess"] for c in confirmed]
    expected=dict(planned=len(keys),verified=len(confirmed),complete=complete,incremental_cells=len(affected),
                  effect_stable=(len(affected) in (0,len(cells))) if complete and len(cells)>1 else None,
                  timely_cells=sum(c["alarm_counts"]["case"]["timely"]>0 for c in affected),
                  eligible_cells=sum(c["eligible"] for c in confirmed),unit="m3" if plan["domain"]=="water" else "package",
                  excess_range=[min(impact),max(impact)],sim_ticks=sum(c["sim_ticks"] for c in confirmed),rank=None)
    equal(report["summary"],expected,"Aggregate coverage")
    return dict(name=folder.name,source=report["source"],version=plan["version"],receipt_sha256=digest(folder/"receipt.json"),
                archive_parent=protocol["recorded_manifest_sha256"],summary=expected,failed=len(failures),cells=cells,
                attempted_ticks=sum(c["sim_ticks"] for c in cells),attempted_wall_s=math.fsum(c["wall_s"] for c in cells),
                attempted_decisions=sum(c["required"] for c in cells),verified_decisions=sum(c["required"] for c in confirmed))


def compare(studies):
    """Preserve attempts, but give replay and duplicate physical identities no new breadth."""
    fresh={c["pair_manifest"]:c for s in studies for c in s["cells"] if not c["source"].startswith("archived")}
    unique={}
    comparisons=[]
    for s in studies:
        for cell in s["cells"]:
            if not cell["verified"]:
                continue
            archived=cell["source"].startswith("archived")
            if archived:
                check(s["archive_parent"] in fresh and fresh[s["archive_parent"]]["pair_id"]==cell["pair_id"],
                      "Replay lacks matching parent")
            else:
                check(s["archive_parent"] is None,"Fresh study points to a captured pair")
            key=cell["pair_id"]
            if key in unique:
                prior=unique[key]
                for field in ("public_inputs","score_streams","diagnostic_eligibility","consequence","alarm_counts","backend","family"):
                    equal(cell[field],prior[field],"Fixed pair changed "+field)
                comparisons.append(dict(study=s["name"],key=cell["key"],pair_id=key,
                                        kind="archived" if archived else "repeat"))
            else:
                check(not archived,"First evidence for pair must be fresh")
                unique[key]=cell
    return dict(planned=sum(s["summary"]["planned"] for s in studies),
                verified=sum(s["summary"]["verified"] for s in studies),failures=sum(s["failed"] for s in studies),
                attempted_decisions=sum(s["attempted_decisions"] for s in studies),
                verified_decisions=sum(s["verified_decisions"] for s in studies),
                attempted_ticks=sum(s["attempted_ticks"] for s in studies),
                verified_ticks=sum(s["summary"]["sim_ticks"] for s in studies),
                fresh_attempted_ticks=sum(s["attempted_ticks"] for s in studies if not s["source"].startswith("archived")),
                fresh_attempted_pairs=sum(len(s["cells"]) for s in studies if not s["source"].startswith("archived")),
                archived_pairs=sum(len(s["cells"]) for s in studies if s["source"].startswith("archived")),
                verified_pair_identities=len(unique),identities_by_domain=dict(Counter(c["domain"] for c in unique.values())),
                distinct_verified_decisions=sum(c["required"] for c in unique.values()),
                eligible_pair_identities=sum(c["eligible"] for c in unique.values()),
                distinct_consequential_pairs=sum(c["consequence"]["first_incremental"] is not None for c in unique.values()),
                distinct_timely_pairs=sum(c["alarm_counts"]["case"]["timely"]>0 for c in unique.values()),
                topology_keys_by_domain={d:len({c["family"] for c in unique.values() if c["domain"]==d})
                                         for d in ("water","robot")},matched_repeats=comparisons)


def audit(root,pinfile):
    pins=read(pinfile)
    check(pins["version"]==VERSION and pins["detector_sha256"]==EXAMPLE,"Unknown or changed example")
    check(set(pins["receipts"])=={"water01","water02","water03","robot01","robot02"},"Incomplete intake")
    source=pinfile.parent/"source"
    snapshot=read(source/"index.json")
    check(digest(source/"index.json")==pins["source_index_sha256"] and
          snapshot.get(EXAMPLE)=="sim/profile_demo/example_user_detector.py","Source snapshot inventory")
    hashes={f.name:digest(f) for f in source.iterdir() if f.name!="index.json" and f.is_file()}
    check(hashes=={h:h for h in snapshot},"Changed source snapshot")
    studies=[study(root/name,pins,snapshot) for name in sorted(pins["receipts"])]
    return dict(version=VERSION,scope="5 stored local development studies, fixed example only",
                evidence_consistent=True,release_qualified=False,formal_rank=None,
                pins_sha256=digest(pinfile),reader_sha256=digest(Path(__file__)),
                detector_sha256=EXAMPLE,threshold=pins["threshold"],watchdog_s=pins["watchdog_s"],
                coverage=compare(studies),studies=studies)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("pins",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    check(not args.output.resolve().is_relative_to(args.root.resolve()),"Use a separate output directory")
    with args.output.open("x",encoding="utf8") as handle:
        try:
            report=audit(args.root.resolve(),args.pins.resolve())
        except Exception as exc:
            json.dump(dict(version=VERSION,evidence_consistent=False,error=repr(exc),formal_rank=None),handle)
            raise
        json.dump(report,handle,indent=2,allow_nan=False)
    print(json.dumps(report["coverage"],indent=2))


if __name__=="__main__":
    main()
