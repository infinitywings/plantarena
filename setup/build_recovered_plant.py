"""Compile an isolated wet plant with one physical recovery return and the existing 28 command inputs."""
from pathlib import Path
import json
import subprocess
import sys
import re
import argparse
import hashlib

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow.line_channels import thermal_line_spec
from sim.processnet.native_io import NativeIORegistry

POOL=ROOT/'outputs/plantarena_recovery_20261222'
SOURCE=POOL/'origin_preview/v1'
GENERATOR='16868615e8e555b0a5072f48d2648d27f1005877f4ca0c23c04546accf910db8'
PINNED={
    'setup/build_processnet.py':'b27ed07cb8ec5b6321bbe2b65c0d2262da37479fd418779c9813bfa705f30b0a',
    'models/materialflow/CPSWetRecovery.mo':'278a1214c4e479312f4e1c333d0fc845e129a4416ef7838e26cfcaced3e61f46',
    'models/materialflow/CPSRecoveredPlant.mo':'eff95b9b4c35f71a9e991c90f45204d17292e77f763af979323c11a07063dd74',
    'sim/materialflow/line_channels.py':'dad38cf125504c6fb6d80cc62c1dee65c1928659c67dbab9bdff7102d17d969a',
    'sim/processnet/native_io.py':'92f90848ed095b4be03ee26526973f7d8d374bb90e9a34eef02f9ee454b38fe7'}
TOP='CPSRecoveredPlant.Coupled'
LIB='/opt/cps-modelica/buildings-v14-pinned/Buildings 14.0.0/package.mo'


def check(value, msg):
    if not value:
        raise ValueError(msg)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def put(path,obj):
    with path.open('x') as out:
        json.dump(obj,out,allow_nan=False,indent=2)
        out.write('\n')


def contract(m):
    spec,hardware=thermal_line_spec(2,cip=True,filling=True,steady_local='SLT-HFIX')
    original=list(spec['read_channels'])
    public=hardware['public_controller_channels']+['hot.reservoirTemperature','cold.reservoirTemperature']
    fixed={'time',*spec['receipt'].values()}
    read={k:(k if k in fixed else 'wet.'+k) for k in original}
    spec['model']=TOP
    watch=['measuredStockKg','junctionKg','junctionJ','junctionT','bridgeTemperatureError',
           'netOrigin[1]','netOrigin[2]','junctionOrigin[1]','junctionOrigin[2]']
    rec=('stockPressure rawKg rawMarker bKg bMarker bJ bT bPPM evMarker evPPM evapKg evapP evapVol evapT '
         'condKg condP condVol condT evapTotal condTotal evapJ condJ condensateKg condensateJ rejectKg '
         'rejectJ rejectT acceptedKg acceptedJ acceptedT shaftJ hotJ coldJ bColdJ vaporKg evaporatedJ outH '
         'outPPM outT lineMarker lineJ feed product purge transfer accepted rejected mEv mCond mB analyzer '
         'bAnalyzer pipeAnalyzer mBT mOutletT mP divert trip extracting measuredCond steamDemand since')
    watch+=['rec.'+k for k in rec.split()]
    watch+=[f'rec.{k}[{i}]' for k in ('bOrigin','pumped','rejectOrigin','acceptedOrigin','lineOrigin','outOrigin')
            for i in (1,2)]
    watch+=['wet.'+k for k in m['evaluator_only']+m['thermal_only']]
    spec['read_channels']=list(dict.fromkeys([*read.values(),*watch]))
    check(len(original)==388 and len(public)==len(set(public))==20 and not set(watch)&set(read.values()),
          'Private and public overlap')
    return dict(spec=spec,aliases=read,public=public,private=watch,stores=hardware['nodes'],pumps=hardware['pumps'])


def validate(path,cfg):
    m=json.loads((path/'manifest.json').read_bytes())
    check(m['passed'] and m['model']==TOP and m['compiler']=='OpenModelica 1.27.1','Invalid compiler output')
    spec=cfg['spec']
    reg=NativeIORegistry(path/'runtime'/(TOP+'_init.xml'),spec['payload'],spec['epoch'],spec['commit'],spec['receipt'])
    missing=[]
    for channel in spec['read_channels']:
        try:
            reg.read_binding(channel)
        except (ValueError,KeyError) as err:
            missing.append([channel,str(err)])
    put(path/'registry.json',dict(readable=len(spec['read_channels'])-len(missing),missing=missing))
    check(not missing,'Missing native channels. Keep registry.json')


def build(path):
    check(sha(SOURCE/'origin_manifest.json')==GENERATOR and all(sha(ROOT/k)==v for k,v in PINNED.items()),'Changed inputs')
    m=json.loads((SOURCE/'origin_manifest.json').read_bytes())
    check(all(sha(SOURCE/k)==v for k,v in m['files'].items()) and
          sha(ROOT/'models/processnet/CPSProcess.mo')==m['files']['CPSProcess.mo'],'Overlay differs')
    cfg=contract(m)
    sources=[SOURCE/k for k in m['load_order'] if k!='CPSProcess.mo']+[
        ROOT/'models/materialflow'/k for k in ('CPSWetRecovery.mo','CPSRecoveredPlant.mo')]
    args=[sys.executable,'-I','-B',str(ROOT/'setup/build_processnet.py'),'--output',str(path),'--model',TOP,
          '--seconds','13000','--tolerance','1e-9','--build-native','--extra-library',LIB,
          '--compiler-options=--numProcs=2','--variable-filter',
          '|'.join(re.escape(n) for n in cfg['spec']['read_channels'])+'|rec[.](state|lot|scanNumber|entered)']
    for f in sources:
        args.extend(['--extra-source',str(f)])
    with path.with_suffix('.log').open('xb') as f:
        completed=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,cwd=ROOT,timeout=1200)
    check(completed.returncode==0,'Inspect build log')
    put(path/'contract.json',cfg)
    validate(path,cfg)
    put(path/'bundle.json',dict(source=sha(Path(__file__)),origin=GENERATOR,dependencies=PINNED,
        artifacts={k:sha(path/k) for k in ('manifest.json','contract.json','registry.json','build.mos','compiler.log')},
        live_admission=False,whole_testbed_qualified=False))
    print(path.name,sha(path/'bundle.json'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('name')
    opt=p.parse_args()
    check(re.fullmatch('coupledBuild[0-9]{2}',opt.name),'Use fresh build ID')
    build(POOL/opt.name)
