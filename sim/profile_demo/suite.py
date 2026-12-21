"""Run the declared development suite once into a new directory and independently audit it."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .verify_suite import verify, ROOT


CASES = [
    ("water","Monitor clean-water delivery from a pump, filter and tank",[]),
    ("robot","Check original robot part deliveries at a dock",[]),
    ("neutral","Assess water delivery capacity",["--no-maintenance"]),
    ("capacity","Monitor water delivery from a 16 m3 tank",[]),
    ("replay","Monitor clean-water delivery from a pump, filter and tank",[]),
    ("water_single","Monitor water delivery",["--detector","silent"]),
    ("boundary","Check outlet water quality",[]),
    ("incomplete","Monitor a water pump and tank",[]),
    ("conflict","Monitor water delivery from an 8 m3 tank and a 16 m3 tank",[]),
]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    root=parser.parse_args().output.resolve()
    root.mkdir(parents=True,exist_ok=False)
    for name,brief,opts in CASES:
        subprocess.run([sys.executable,"-m","sim.profile_demo","--brief",brief,
                        "--output",str(root/name),*opts],cwd=ROOT,check=True)
    result=verify(root,"")
    (root/"readback.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps({"passed":result["passed"],"cases":len(result["cases"]),"output":str(root)}))


if __name__=="__main__":
    main()
