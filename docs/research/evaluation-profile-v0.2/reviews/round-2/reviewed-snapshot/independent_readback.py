"""Independent verification of published fixture preimages (fixture number domain only)."""
from pathlib import Path
import json, hashlib, math
from fractions import Fraction as F

root=Path("D:/CPS/docs/research/evaluation-profile-v0.2")
load=lambda name: json.loads((root/name).read_text(encoding="utf8"))
def wire(v):
    # This second implementation is restricted to the ASCII keys and exact finite numbers in the fixtures.
    if isinstance(v, list): return "["+",".join(map(wire,v))+"]"
    if isinstance(v, dict): return "{"+",".join(wire(k)+":"+wire(v[k]) for k in sorted(v))+"}"
    if isinstance(v,float) and v.is_integer(): return str(int(v))
    return json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def digest(tag,x):
    return hashlib.sha256(wire(["plantarena/0.2",tag,x]).encode()).hexdigest()
sort=lambda v:sorted(v,key=wire)
V=load("acceptance-vectors.json"); golden=load("identity-vectors.json")
for domain in ("water","robot"):
    b=load(domain+".example.json")["objects"]
    plant,sc,df,th,pr,m=[b[k] for k in ("testbed","scenario","defense","threat","protocol","manifest")]
    components={v["id"]:v for v in plant["components"]}
    ports={v["id"]:v for v in plant["ports"]}
    clocks={v["id"]:v for v in plant["clocks"]}
    def endpoint(i):
        z=ports[i];return components[z["component"]]["structural_slot"]+"/"+z["slot"]
    edges=plant["edges"]; phys=[p for p in ports.values() if p["category"] in ("material","object")]
    owners={p["component"] for p in phys}
    family=digest("family",[plant["domain_pack"],sort([[c["structural_slot"],c["role"],c["interface_revision"]] for c in components.values() if c["id"] in owners]),sort([[endpoint(p["id"]),p["category"],p["direction"],p["type"],p["unit"],p["semantic_key"]] for p in phys]),sort([[endpoint(e["from"]),endpoint(e["to"])] for e in edges if ports[e["from"]]["category"] in ("material","object")]),sort([components[i]["structural_slot"] for i in plant["boundary"]])])
    chans=[]
    for i in df["input_ports"]:
        p=ports[i]; c=clocks[p["clock"]];chans.append([endpoint(i),p["semantic_key"],p["type"],p["unit"],c["period_ticks"],c["phase_ticks"]])
    observation=digest("view",sort(chans))
    def sets(o,*fields):return o|{f:sort(o[f]) for f in fields}
    nt=sets(plant,"zones","clocks","components","ports","edges","boundary");ass=[]
    for a in plant["assumptions"]:
        prefix,num,tail=a["path"].split("/",3)[1:];assert prefix=="components"
        ass.append(sets(a,"affects")|{"path":"/componentById/"+plant["components"][int(num)]["id"]+"/"+tail})
    nt["assumptions"]=sort(ass)
    locks=m["locks"]
    physical=digest("physical",[{k:v for k,v in nt.items() if k!="lineage_root"},m["backend"],m["interface"],sort(m["capabilities"]),m["envelope"],sort([sets(s,"components") for s in m["subsystems"]]),sort(locks["physical"])])
    defn=sets(df,"input_ports","response_ports")
    public={k:defn[k] for k in ("mode","input_ports","output","response_ports","calibration_set","reset")}
    cohort=digest("cohort",[physical,sets(sc,"cases"),sets(th,"assets","knowledge","observation_ports","allowed_cases"),sets(pr,"inputs"),public,observation,sort(locks["exam"])])
    defense=digest("defense",[defn,sort(locks["submission"])])
    q=V["assignment"]
    pair=digest("physical-pair",[physical,sets(sc,"cases"),q["case"],q["reference"],q["stream_set"],q["replicate"]])
    run=digest("run",[pair,cohort,defense,q["arm"],q["attempt"]])
    actual=dict(family=family,observation=observation,physical=physical,cohort=cohort,defense=defense,pair=pair,run=run)
    assert actual==golden[domain],(domain,[k for k in actual if actual[k]!=golden[domain][k]])
    print(domain, "7 of 7 golden digests")
for r in V["runs"]:
    if r["kind"]!="water" or r["expect"]["status"]!="COMPLETE":continue
    x=r["input"]; out=[F(0),F(0)]
    for left in range(x["start"],x["end"],x["grid"]):
        terms=[F(0),F(0),F(0)]
        for lo,hi,*rates in x["rows"]:
            width=max(0,min(left+x["grid"],hi)-max(left,lo))*F(str(x["dt_s"]))
            for i in range(3): terms[i]+=F(str(rates[i]))*width
        for i in range(2):out[i]+=max(0,terms[0]-terms[i+1])
    assert out[1]-out[0]==F(str(r["expect"]["excess"]))
    print(r["name"], "exact signed excess", str(out[1]-out[0]))
