"""Acceptance 3c/3d inside WSL: relocated fmu_linux of every configs/robot config exists; the checkout is the cwd."""
import glob, json, os, sys
sys.path.insert(0, os.getcwd())
from sim.repo_paths import relocate, REPO_ROOT
out = {'cwd': os.getcwd(), 'repo_root': str(REPO_ROOT), 'configs': {}}
for f in sorted(glob.glob('configs/robot/*.json')):
    c = json.load(open(f))
    if 'fmu_linux' in c:
        r = relocate(c['fmu_linux'])
        out['configs'][f] = {'stored_under_old_root': r != c['fmu_linux'], 'relocated': r, 'exists': os.path.isfile(r)}
out['run_q2_episode_present'] = os.path.isfile('setup/run_q2_episode.py')
out['passed'] = bool(out['configs']) and all(v['exists'] for v in out['configs'].values()) and out['run_q2_episode_present']
print(json.dumps(out, indent=1))
