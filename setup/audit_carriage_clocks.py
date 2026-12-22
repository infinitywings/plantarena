"""Offline clock and travel audit of the carriage solver crossover."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit_carriage_variants as prior
from audit_carriage_variants import baseline, check, digest, read, encode, ROOT

RESULTS = {
    'import_PGS_position':'6a32ca00e88ad9fffa5f45d869398717629c999fa519cbdd421d0838c887e93d',
    'fresh_PGS_position':'18316bb026307a5a5632f9e82be26646382bede8ce62b2362fc951d958ee7779',
    'fresh_TGS_position':'28546c2417020eacee2437781bddfd14920182a5770bfeea74395c56667ebdc5',
    'fresh_TGS_feedforward':'00719bfbf2f3f8aba373c3a7122ca138f164eb6b8747b533ab0e8561d0be3c33',
}
CLOCKS = {'fresh':'ba633b26e2f4d632aa717b7d79b31b226d2c8001d59880d9d0e4ddf52af45003',
          'import':'935a394598279ba1fcea035df0987acf38106a8462367d1ba0e3df3878bff1df'}
DRIVER = '5747d49909ff8fba93dedb0cb9e09cc01ca0acfa78af2ba44fc43e6b9fb56b70'
LAUNCHER = '6a4b5bf1600280f96cc271f13e9313f1a00d3da5e2a809b98e34d74d56a5e056'
READER = '65ec7eda50e8ed30f8e2b0dd874dd4012e245418a27b6d085d2614c3d79ce40c'


def clocks(rows, settings):
    check(set(settings)=={'reported_dt','scene_dts','author_hz'} and settings['author_hz']==120,
          'Authored step or metadata')
    dt,registry = settings['reported_dt'],settings['scene_dts']
    check(type(dt) is float and 0<dt<1 and type(registry) is list and len(registry)<=1
          and all(dt==v for v in registry),'Simulation manager step')
    elapsed = []
    clean = []
    for i,row in enumerate(rows):
        pre,post = row['pre_s'],row['post_s']
        check(pre==post==([prior.f32(dt)] if i else []),'Bad physics callbacks')
        if i:
            elapsed.append(pre[0])
        clean.append({k:v for k,v in row.items() if k not in ('pre_s','post_s')})
    check(len(elapsed)==2880,'Step count')
    seconds = math.fsum(elapsed)
    valid = len(registry)==1 and abs(dt-1/120)<1e-12 and abs(seconds-24.)<2e-6
    return clean,dict(registered_scenes=len(registry),manager_hz=1/dt,callback_s=elapsed[0],
                      callback_elapsed_s=seconds,clock_consistent=valid)


def one(path, cfg, original, stage, packets, fixed):
    name = path.name
    load,solver,mode = name.split('_')
    hashes = {n:digest(path/n) for n in ('result.json','scene.usda','frames.jsonl','clock.json','protocol.json')}
    check(hashes['result.json']==RESULTS[name] and hashes['clock.json']==CLOCKS[load],'Acquisition changed')
    expected = dict(variant=name,options=list(RESULTS),config=cfg,limits=prior.LIMITS,
                    driver=DRIVER,launcher=LAUNCHER,scene=prior.ORIGINAL_SCENE,original=prior.ORIGINAL_PROTOCOL)
    check(encode(read(path/'protocol.json'))==encode(expected),'Protocol drift')
    text = (path/'scene.usda').read_text(encoding='utf8')
    prior.hardware(text,stage,solver,fixed)
    raw,clock = clocks(baseline.lines(path/'frames.jsonl'),read(path/'clock.json'))
    projected,targets = prior.commands(raw,original,mode=='feedforward')
    metrics = baseline.trajectory(projected,packets,fixed)
    timing = prior.consistency(projected)
    check(metrics['velocity_consistent']==(timing['observed']['max_trapezoid_error_m']<=.002),
          'Trapezoidal disagreement')
    maxima = dict(speed=metrics['max_speed_m_s'],stopped_error=metrics['max_stopped_error_m'],
                  mirror_shift=metrics['peak_shift_m'])
    result = dict(status='complete',variant=name,whole_testbed_qualified=False,customer_release=False,
                  live_wet=False,closed_loop=False,physics_engine='physx',solver_attribute=solver,
                  frames=len(projected),contents=metrics['contents'],maximum=maxima,
                  frames_sha256=hashes['frames.jsonl'],scene_sha256=hashes['scene.usda'])
    check(encode(read(path/'result.json'))==encode(result),'Result fields')
    log = path.with_suffix('.log').read_bytes()
    log = log.decode('utf-16' if log.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    check('Simulation App Shutting Down' in log and
          [baseline.decode(line) for line in log.splitlines() if line.startswith('{"status":')]==[result],
          'Incomplete launch log')
    if name=='import_PGS_position':
        earlier = path.parent.parent/'variants01/PGS_position/frames.jsonl'
        check(digest(earlier)==read(earlier.parent/'result.json')['frames_sha256']
              and prior.INTAKE['PGS_position']==digest(earlier.parent/'result.json')
              and encode(raw)==encode(list(baseline.lines(earlier))),'Unreproduced import discrepancy')
    if name=='fresh_TGS_position':
        check(encode(projected)==encode(original),'Unreproduced original motion')
    return dict(hashes=hashes,clock=clock,command=targets,timing=timing,
                admissible_component=clock['clock_consistent'] and timing['velocity_passed'],
                motion={k:metrics[k] for k in ('max_mass_error_kg','max_stopped_error_m','max_speed_m_s',
                'max_moving_target_error_m','peak_shift_m','peak_inertial_demand_N','pose_peak_speed_m_s',
                'freeboard','gaps_m','final_measured_mass_kg','loaded_peak_either_acceleration_m_s2')})


def audit(folder):
    check(digest(Path(prior.__file__))==READER and digest(Path(baseline.__file__))==prior.PRIOR_READER
          and digest(ROOT/'setup/run_s1_carriage_clock.py')==DRIVER
          and digest(ROOT/'setup/launch_s1_carriage_clocks.ps1')==LAUNCHER,'Changed producer or review code')
    check({p.name for p in folder.iterdir()}==set(RESULTS)|{v+'.log' for v in RESULTS},'Scope')
    baseline.audit(prior.ORIGINAL)
    cfg = read(ROOT/baseline.CONFIG)
    packets,_ = baseline.source(cfg)
    fixed = baseline.station(cfg)
    original = list(baseline.lines(prior.ORIGINAL/'frames.jsonl'))
    stage = (prior.ORIGINAL/'scene.usda').read_text(encoding='utf8')
    reports = {k:one(folder/k,cfg,original,stage,packets,fixed) for k in RESULTS}
    check(len({v['command']['shared_trace_sha256'] for v in reports.values()})==1,'Changed frozen inputs')
    check(reports['fresh_PGS_position']['hashes']['scene.usda']==reports['import_PGS_position']['hashes']['scene.usda'],
          'Different authored PGS hardware')
    return dict(verified=True,reader=digest(Path(__file__)),runs=reports,
                accepted=[k for k,v in reports.items() if v['admissible_component']],
                rejected=[k for k,v in reports.items() if not v['admissible_component']],
                scope='Isolated prismatic drive with archived wet transfers. No live plant or global solver change.',
                whole_testbed_qualified=False,formal_rank=None)


if __name__=='__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--output',required=True,type=Path)
    args = ap.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        try:
            report = audit(args.folder)
        except Exception as error:
            json.dump(dict(verified=False,error=repr(error)),f)
            raise
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')
    print('Clock and velocity checks passed for',report['accepted'])
