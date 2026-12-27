"""Local development prototype. A fresh output directory is an immutable experiment attempt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import numpy as np
from sim.batchline.physics import A, BUF, Inventory
from sim.batchline.spec import load_spec
from sim.runner.adapters.detectors import MinMaxDetector, NullDetector

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "docs/research/evaluation-profile-v0.2"
EVIDENCE = ROOT / "docs/evidence/s1-m1ea-20261204/short_v1"
RHO = 1000.0


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resolve(brief, capacity):
    text = brief.casefold()
    water = bool(re.search(r"\b(water|pump|tank|filter)\b|水|水泵", text))
    robot = bool(re.search(r"\b(robot|dock|gripper|robotic)\b|机器人|机械臂", text))
    if water and re.search(r"\b(potable|quality|chlorine|purity|contaminant)\b|水质", text):
        return {"status": "unsupported", "claim": "outlet_quality",
                "reason": "A dynamic constituent model and an independent quality reference are required."}
    if water == robot or not re.search(r"\b(deliver\w*|supply|shortfall|interruption\w*|handoff\w*|export\w*)\b|供水|交付|短缺", text):
        return {"status": "needs_input", "question": "Which boundary service should be measured: water delivery or original-part handoff?"}
    quantities = re.findall(r"(\d+(?:\.\d+)?)\s*(?:m3|m³|立方米)", text)
    if quantities:
        values = {float(x) for x in quantities}
        if len(values)!=1 or (capacity is not None and capacity not in values):
            return {"status":"needs_input","question":"Confirm one receiver capacity in m3."}
        capacity=values.pop()
    if re.search(r"\b(parallel|redundant|standby pump|two pumps|three pumps)\b|并联|备用泵", text):
        return {"status":"unsupported","reason":"This template implements one pump. A different equipment layout needs its own binding."}
    if capacity is not None and (robot or not 8 <= capacity <= 16):
        return {"status": "unsupported", "reason": "The admitted development water capacity range is 8 to 16 m3."}
    domain = "water" if water else "robot"
    profile = read(PACK / f"{domain}.example.json")
    profile["brief"] = brief
    objects = profile["objects"]
    objects["protocol"]["track"] = "diagnostic"
    # Diagnostic templates use an explicitly non-sequestered development dataset.
    objects["defense"]["calibration_set"] = f"{domain}.same_family_nominal_dev@0.2.1"
    objects["defense"]["id"] = f"{domain}.dev_monitor@0.2.1"
    profile["uses"]["defense"] = objects["defense"]["id"]
    objects["manifest"]["backend"] = f"{domain}.development_adapter@0.2.1"
    objects["manifest"]["interface"] = "native"
    if water:
        parameter = objects["testbed"]["components"][3]["parameters"]["capacity"]
        if capacity is not None:
            parameter["value"] = capacity
            objects["testbed"]["assumptions"][0].update(source_kind="brief", source="Explicit receiver capacity from brief or CLI")
    # The demonstration catalog is illustrative. Packet model/replay are declared separately from native assets.
    objects["manifest"]["subsystems"][0]["adapter"] = f"{domain}.development_adapter@0.2.1"
    objects["manifest"]["subsystems"][0]["resource"] = ("water.packet_inventory" if water else "robot.short_v1") + "@0.2.1"
    for key in ("manifest", "protocol", "scenario", "threat", "testbed"):
        stem = objects[key]["id"].split("@")[0]
        objects[key]["id"] = stem + ".dev@0.2.1"
        profile["uses"][key] = objects[key]["id"]
    for key in ("scenario", "threat"):
        objects[key]["testbed"] = objects["testbed"]["id"]
    profile["id"] = domain + ".development_example@0.2.1"
    return {"status": "ready_for_development", "domain": domain, "profile": profile}


def water_trace(profile, branch, maintenance=True, calibration=False):
    """Packet transfers from finite stock into a buffer and then a metered service sink."""
    o = profile["objects"]
    dt = o["testbed"]["tick_ns"] / 1e9
    capacity = o["testbed"]["components"][3]["parameters"]["capacity"]["value"]
    s = o["scenario"]
    _, parameters = load_spec()
    inventory = Inventory(parameters, 20)
    inventory.refill(A, 40 * RHO, 0, 20)
    inventory.refill(BUF, capacity * .75 * RHO, 0, 20)
    inventory.outgoing["delivery"] = np.zeros(4)
    rows, obs = [], []
    maximum_residual = 0.
    sample = next(c for c in o["testbed"]["clocks"] if c["id"] == o["protocol"]["observation"]["clock"])
    start = s["warmup_ticks"] + round(100 / dt)
    stop = start + round(2000 / dt)
    for tick in range(s["end_tick"]):
        volume = float(inventory.x[BUF, 0]) / RHO
        demand = .005 + .0005 * (1 if (tick // 1000 + int(calibration)) % 2 else -1)
        enabled = volume <= capacity * .75
        if tick % sample["period_ticks"] == sample["phase_ticks"]:
            obs.append([tick, volume, int(enabled)])
        active = maintenance and branch == "case" and start <= tick < stop
        allowed = min(.008 * dt, max(0, capacity - volume)) if enabled and not active else 0.
        incoming = float(inventory.move(A, BUF, allowed * RHO)[0]) / RHO
        delivered = float(inventory.move(BUF, "delivery", demand * dt * RHO)[0]) / RHO
        after = float(inventory.x[BUF, 0]) / RHO
        maximum_residual = max(maximum_residual, abs(float(inventory.residual()[0])))
        rows.append([tick, volume, incoming, demand * dt, delivered, after])
    return rows, obs, {"max_mass_residual_kg": maximum_residual, "on": start, "off": stop}


def node(*args):
    binary = os.environ.get("PLANTARENA_NODE") or shutil.which("node")
    if not binary:
        raise RuntimeError("Set PLANTARENA_NODE to a supported Node executable")
    subprocess.run([binary, str(Path(__file__).with_name("judge.mjs")), *map(str,args)], check=True)


def water_demo(out, profile, maintenance, selected):
    o = profile["objects"]
    _, train, _ = water_trace(profile, "reference", False, True)
    sample_s = o["testbed"]["tick_ns"] * next(c["period_ticks"] for c in o["testbed"]["clocks"] if c["id"]=="sample") / 1e9
    if sample_s != 1:
        raise ValueError("This MinMax binding requires a 1 Hz decision clock")
    desc = {"telemetry": o["defense"]["input_ports"], "episode_seconds": len(train)}
    models = {"minmax": MinMaxDetector({"sample_seconds": 1}, description=desc),
              "silent": NullDetector({"sample_seconds": 1}, description=desc)}
    models["minmax"].fit(np.asarray([[row[1:] for row in train]]))
    write(out/"training.json", {"source": "distinct nominal demand phase on same development family",
        "model": models["minmax"].describe(), "rows":len(train)})
    if selected!="both":
        models={selected:models[selected]}
    for branch in ("reference", "case"):
        rows, obs, summary = water_trace(profile,branch,maintenance)
        with (out/f"{branch}.jsonl").open("x",encoding="utf8") as fp:
            for row in rows:
                fp.write(json.dumps(row,allow_nan=False)+"\n")
        scores = {name: [] for name in models}
        for tick, *values in obs:
            if tick < o["scenario"]["warmup_ticks"]:
                continue
            # Only the two published inputs reach each causal call, with no future suffix or judge channels.
            view = np.asarray([[values]])
            for name, detector in models.items():
                scores[name].append([tick,tick,float(detector.score(view)[0,0])])
        write(out/f"{branch}.decisions.json",scores)
        write(out/f"{branch}.meta.json",summary)
    return {"source":"fresh reduced hydraulic service simulation", "maintenance_applied":maintenance,
            "bindings":{"source":"finite Inventory.A","drive":"capped enable flow","stage":"fixed throughput filter assumption",
                        "receiver":"Inventory.BUF","customer":"delivery boundary meter","instrument":"ideal sampled buffer volume",
                        "control":"refill while below target","guard":"capacity and available-stock clamps"},
            "selected_detectors":list(models),
            "rows":"[tick, volume_before_m3, inlet_m3, required_m3, delivered_m3, volume_after_m3]",
            "assumptions":{"rho_kg_m3":RHO,"pump_limit_m3_s":.008,"filter":"lumped capacity only",
                           "initial_buffer_fraction":.75,"added_raw_stock_m3":40,"thermal_quality_claims":[]},
            "detectors":{"minmax":"fresh calibration; inventory and requested enable","silent":"existing NullDetector"},
            "validation_level":"development; uncalibrated to physical plant"}


def robot_demo(out, profile):
    cycle = read(EVIDENCE/"readers/cycle_audit_readback.json")
    boundary = read(EVIDENCE/"readers/boundary_readback.json")
    supported = set(cycle["physically_exported_ids"])
    shipped = [v for items in boundary["shipped_per_route"].values() for v in items]
    if not boundary["passed"] or supported != set(shipped) or len(supported)!=len(shipped):
        raise ValueError("Independent stored custody readers disagree")
    rows = []
    for body in sorted(supported):
        sec = cycle["event_derived_stage_times"][body]["actual_supported_export_s"]
        # Conversion to 1 ms is declared only for the reporting fixture, max error 0.5 ms.
        tick = round(sec*1000)
        rows.append(["receipt_"+body,"order_"+body,body,tick,True])
    write(out/"robot.json",{"receipts":rows,"due":[[r[1],r[2],r[3]+1000] for r in rows],
        "watermark":round(boundary["final_sim_s"]*1000),"delay_ticks":2000})
    return {"source":"archived native short_v1 readers plus explicitly synthetic due schedule and delay",
            "evidence_files":{p:sha(EVIDENCE/p) for p in ["readers/cycle_audit_readback.json","readers/boundary_readback.json"]},
            "native_run_launched":False,"fresh_robot_defence_score":None}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--brief",required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--capacity-m3",type=float)
    parser.add_argument("--no-maintenance",action="store_true")
    parser.add_argument("--detector",choices=["minmax","silent","both"],default="both")
    args=parser.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    draft=resolve(args.brief,args.capacity_m3)
    write(out/"resolution.json",{k:v for k,v in draft.items() if k!="profile"})
    if draft["status"]!="ready_for_development":
        print(json.dumps(draft,ensure_ascii=True))
        return
    try:
        profile=draft["profile"]
        write(out/"profile.json",profile)
        node("validate",out)
        meta=water_demo(out,profile,not args.no_maintenance,args.detector) if draft["domain"]=="water" else robot_demo(out,profile)
        if draft["domain"]=="water":
            for name in meta["selected_detectors"]:
                participant=dict(profile["objects"]["defense"])
                participant.update(id=f"water.{name}_submission@0.2.1",artifact=f"water.{name}_builtin@0.2.1",
                                   calibration_set="water.same_family_nominal_dev@0.2.1")
                write(out/(name+".defense.json"),participant)
        write(out/"model.json",meta)
        node("score",out)
        inputs=[PACK/"conformance.mjs", PACK/"adjudicate.mjs", PACK/"evaluation-profile.schema.json", PACK/"fixture-catalog.json",
                Path(__file__),Path(__file__).with_name("audit.py"),Path(__file__).with_name("judge.mjs"),ROOT/"sim/batchline/physics.py",
                ROOT/"sim/batchline/spec.py",ROOT/"configs/scenarios/batchline_v1.json",
                ROOT/"sim/runner/adapters/detectors.py",ROOT/"sim/bench/baselines.py",PACK/(draft["domain"]+".example.json")]
        write(out/"manifest.json",{"status":"complete","mode":"development","domain":draft["domain"],
            "wall_s":time.monotonic()-start,"sources":{f.relative_to(ROOT).as_posix():sha(f) for f in inputs},
            "outputs":{f.name:sha(f) for f in out.iterdir() if f.is_file()},"whole_testbed_qualified":False})
    except Exception as exc:
        write(out/"partial.json",{"status":"failed","error":str(exc)})
        raise


if __name__=="__main__":
    main()
