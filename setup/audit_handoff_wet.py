"""Check the wet gauges and delivery identities in a completed normal profile run."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import shutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo.native_handoff import HandoffSettings, project


def validate(directory, previous, hold_s):
    def read(path):
        return json.loads(path.read_text())
    def require(ok,reason):
        if not ok:
            raise ValueError(reason)
    native=directory
    server=native/'server'
    config=read(server/'coupling_config.json')
    require(config==read(previous/'campaign.json'),'Configuration changed')
    study=config['handoff_study']
    cfg=HandoffSettings(config['jobs'],study['delay_generation'],hold_s,config['plant_seed'])
    # The launcher accepts an arbitrary output name. Recreate only the file
    # layout expected by the profile reader without modifying either run.
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        arm=Path(tmp)
        shutil.copyfile(previous/'campaign.json',arm/'campaign.json')
        for rel in ('result.json','manifest.json','client/result.json','server/coupling_config.json',
                    'server/joint_commands.jsonl','server/part_trace.jsonl','server/resolved_cell_config.json',
                    'server/actor_events.jsonl','server/plant_final/jobs.jsonl'):
            dest=arm/'native'/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(native/rel,dest)
        scores,report=project(arm,False,settings=cfg)
    old_scores,old=project(previous,False,settings=cfg)
    require([v['items'] for v in old['receipts']]==[v['items'] for v in report['receipts']],'Different items')
    display=read(server/'wet_display.json')
    final=read(server/'plant_final/final_physical_state.json')
    require(display['queue_items']==len(final['queue_ids']),'Queue')
    measured=display['inventory_kg']
    ref={'water':final['water_kg'],'hot':final['hot_mass_kg'],'cold':final['cold_mass_kg'],'waste':final['cip']['waste'][0]}
    for lane in 'AB':
        values=final['lines'][lane]['inventory']
        for i,name in enumerate(('T101','T102','M201a','M201b','R301','B401','D402')):
            ref[lane+'_'+name]=values[i][0]
        if values[4][0]>1e-10:
            require(abs(display['reactor_c'][lane]-values[4][2]/values[4][0]/final['cp'])<1e-7,'Reactor heat')
    require(set(ref)==set(measured),'Gauge set')
    err=max(abs(ref[k]-measured[k]) for k in ref)
    require(err<1e-8,'Inventory')
    require(display['samples']>=cfg.end_tick,'Missing display updates')
    for filename in ('cell.usda','cell_final.usda'):
        stage=(server/filename).read_text()
        require('def Xform "WetLine"' in stage,'Missing wet skid')
    hashes=read(native/'manifest.json')['source_hashes']
    for relative in ('sim/robotcell/wet_display.py','sim/materialflow/wet_display.py','sim/robotcell/isaac_server.py'):
        require(hashes[relative]==hashlib.sha256((native/'source'/relative).read_bytes()).hexdigest(),'Source mismatch')
    require(hashes['sim/materialflow/wet_display.py']==display['shared_renderer_sha256'],'Display source changed during run')
    result={'passed':True,'seed':cfg.seed,'jobs':cfg.jobs,'wet_samples':display['samples'],'mass_channels':len(ref),
            'max_mass_error_kg':err,'queue_items':display['queue_items'],'cip_phase':display['cip_phase'],
            'receipts':report['receipts'],'reference':str(previous),'previous_receipts':old['receipts'],
            'different_observation_samples':sum(a!=b for a,b in zip(scores,old_scores)),
            'timing_difference_s':[v['physical_time_s']-prev['physical_time_s'] for v,prev in zip(report['receipts'],old['receipts'])],
            'claim':'One independent normal rerun. No claim of timing equivalence.'}
    (directory/'profile_audit.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('directory',type=Path)
    ap.add_argument('--previous',type=Path,required=True)
    ap.add_argument('--planned-hold-s',type=float,required=True)
    opt=ap.parse_args()
    validate(opt.directory,opt.previous,opt.planned_hold_s)
