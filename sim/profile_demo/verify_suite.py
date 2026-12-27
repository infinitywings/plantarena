"""Verify a full development suite from its immutable output directories."""
import argparse
import json
from pathlib import Path

from .audit import check, digest, read, robot_audit, water_audit, ROOT


def verify(root, prefix):
    def folder(name):
        return root / (prefix + name)
    verified = {}
    for name in ("water", "neutral", "capacity", "robot", "replay", "water_single"):
        run = folder(name)
        manifest = read(run / "manifest.json")
        check(manifest["mode"] == "development" and manifest["status"] == "complete", "Incomplete development run")
        for f, expected in manifest["outputs"].items():
            check(digest(run/f)==expected, f"Output integrity failure {name}/{f}")
        for f, expected in manifest["sources"].items():
            check(digest(ROOT/f)==expected, f"Source identity changed {f}")
        profile, report = read(run/"profile.json"), read(run/"report.json")
        verified[name] = robot_audit(run, report) if name=="robot" else water_audit(run, profile, report)
        check(report["formal_rank"] is None, "Unexpected formal ranking")
    for name in ("case.jsonl","reference.jsonl","profile.json","report.json","case.decisions.json","reference.decisions.json"):
        check(digest(folder("water")/name)==digest(folder("replay")/name), f"Nondeterministic replay in {name}")
    water = read(folder("water")/"report.json")
    check(verified["water"]["signed_excess_m3"]>0 and
          abs(verified["neutral"]["signed_excess_m3"])<1e-8 and
          abs(verified["capacity"]["signed_excess_m3"])<1e-8, "Positive, neutral, or protected case failed")
    check(water["detections"]["minmax"]["fixture_identities"]["pair"]==
          water["detections"]["silent"]["fixture_identities"]["pair"], "Passive detectors did not share a physical pair")
    check(water["detections"]["minmax"]["fixture_identities"]["defense"]!=
          water["detections"]["silent"]["fixture_identities"]["defense"], "Distinct submissions share an identity")
    check(water["detections"]["silent"]==read(folder("water_single")/"report.json")["detections"]["silent"],
          "Single-submission option changed the passive result")
    check("OCCUPANCY" in water["detections"]["minmax"]["development_metrics"]["reasons"], "Clean alarm cost absent")
    check(verified["robot"]["synthetic_additional_misses"]==1, "Robot scoring fixture failed")
    for name, expected in (("boundary","unsupported"),("incomplete","needs_input"),("conflict","needs_input")):
        run=folder(name)
        check(read(run/"resolution.json")["status"]==expected and not (run/"report.json").exists(), "Unsupported claim yielded a report")
        verified[name]=expected
    return {"passed":True,"scope":"development engineering verification","cases":verified,
            "reproducible":["profile","physical traces","causal decisions","report"],"formal_study":False}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--prefix",default="stage2_")
    args=parser.parse_args()
    print(json.dumps(verify(args.root,args.prefix),indent=2))
