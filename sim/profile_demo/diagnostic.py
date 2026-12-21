"""Offline interactive diagnostics for a reviewed pool of matched local simulations.

The organizer freezes a development overlay separately from the fixed exam. Only
built-in scheduling methods receive a projection. No action changes a trace.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import random
import re
import secrets
import time

from . import common_exam as exam, study_fairness as reader

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT/'sim/profile_demo'
MATRIX = ROOT/'configs/design/diagnostic_matrix_v1.json'
FIXED = ROOT/'docs/evidence/plantarena-exam-20261221/trial02/plan.json'
FIXED_PIN = '320280a845a83e9289a6fd94a188e395a6db4e6ed6f51f7f6672c9e0025c3322'
MONITOR = HERE/'rolling_monitor.py'
PORT = 'instrument.reported'
SOURCES = [HERE/n for n in ('diagnostic.py', 'common_exam.py', 'detector_host.py',
                           'study_fairness.py', 'rolling_monitor.py', 'study.py')] + [
    ROOT/'setup/audit_diagnostic_sources.py']
GROUPS = dict(water01='group_a', water02='group_a', water03='group_b', water04='group_b',
              water05='group_a', water06='group_b', robot01='group_c')
VERSION = 'plantarena.diagnostic.v1'
KNOWLEDGE = {d:d+'.public_inventory@0.2.1' for d in exam.PERMISSIONS}
read, sha, check = reader.read, reader.digest, reader.check


def write(path, obj):
    with path.open('xb') as f:
        f.write(exam.canonical(obj)+b'\n')
        f.flush()
        os.fsync(f.fileno())


def names(values, allowed, error):
    check(type(values) is list and all(type(k) is str and k in allowed for k in values)
          and len(set(values)) == len(values), error)


def validate_matrix(matrix, cells):
    check(set(matrix) == {'version','role','track','feedback_options','confirmation_pairs','sessions'}
          and matrix['version'] == 'plantarena.diagnostic_matrix.v1'
          and matrix['role'] == 'external_observer' and matrix['track'] == 'diagnostic'
          and type(matrix['confirmation_pairs']) is int and matrix['confirmation_pairs'] == 0
          and matrix['feedback_options'] == ['none','coverage_summary'], 'Wrong development overlay')
    sessions = matrix['sessions']
    check(type(sessions) is list and 1 <= len(sessions) <= 32, 'Session count')
    seen = set()
    for spec in sessions:
        check(set(spec)=={'id','policy','seed','allowed_cases','observation_ports','knowledge',
                          'history_ticks','feedback','budget'}, 'Unknown session field')
        tag = spec['id']
        check(type(tag) is str and re.fullmatch('[a-z][a-z0-9_]{0,31}',tag) and tag not in seen, 'Session identity')
        seen.add(tag)
        check(spec['policy'] in ('first','least','uniform') and type(spec['seed']) is int
              and 0 <= spec['seed'] < 2**53, 'Unreviewed policy or seed')
        names(spec['allowed_cases'], {c['case_id'] for c in cells}, 'Case denied')
        names(spec['observation_ports'], {PORT}, 'View denied')
        names(spec['knowledge'], set(KNOWLEDGE.values()), 'Knowledge denied')
        check(spec['feedback'] in matrix['feedback_options'], 'Feedback denied')
        allowed = [c for c in cells if c['case_id'] in spec['allowed_cases']]
        limit = min((c['history'] for c in allowed), default=0) if spec['observation_ports'] else 0
        check(type(spec['history_ticks']) is int and 0 <= spec['history_ticks'] <= limit, 'History denied')
        budget = spec['budget']
        check(set(budget)=={'episodes','sim_ticks','wall_s','model_calls'}
              and all(type(v) is int and v >= 0 for v in budget.values())
              and budget['episodes'] <= 2*len(cells) and budget['sim_ticks'] <= 2*sum(c['end'] for c in cells)
              and 1 <= budget['wall_s'] <= 600 and budget['model_calls']==0, 'Invalid diagnostic budget')
    return sessions


def catalog(pool, review, aliases):
    check(sha(FIXED)==FIXED_PIN and review['accepted'] is True and review['status']=='verified'
          and review['formal_rank'] is None and set(review['pools'])==set(GROUPS)
          and review['version']=='plantarena.diagnostic_sources.v1'
          and review['fixed_plan_sha256']==FIXED_PIN and review['detector_sha256']==sha(MONITOR)
          and review['reader_sha256']==sha(ROOT/'setup/audit_diagnostic_sources.py')
          and review['protocol_sha256']==sha(pool/'protocol.md')
          and review['readers']=={'sim.profile_demo.'+n:sha(HERE/(n+'.py'))
                                  for n in ('study_fairness','service_coverage')}, 'Pool not admitted')
    previous = read(FIXED)['pairs']
    used_ids = {e['pair_id'] for e in previous}
    prior_observations = {v for e in previous for v in e['observations'].values()}
    check(len(aliases)==len(set(aliases))==len(GROUPS)
          and all(re.fullmatch('[a-f0-9]{24}', a) for a in aliases), 'Bad aliases')
    cells = []
    for (name, group), alias in zip(GROUPS.items(), aliases, strict=True):
        root = pool/name
        check(root.resolve().parent == pool and not root.is_symlink(), 'Unexpected source location')
        proof = review['pools'][name]
        check(proof['verified'] is True and proof['formal_rank'] is None and
              sha(root/'receipt.json') == proof['receipt_sha256'] and
              reader.inventory(root,'receipt.json') == read(root/'receipt.json'), 'Pool inventory changed')
        study = read(root/'study.json')
        check(study['status']=='verified' and study['summary']['complete'] and not study['failures']
              and len(study['rows'])==1 and study['formal_rank'] is None, 'Incomplete source study')
        raw = study['rows'][0]
        domain = 'water' if name.startswith('water') else 'robot'
        source = 'fresh_epanet' if domain=='water' else 'fresh_isaac_ros2'
        check(raw['key']=='base' and raw['domain']==domain==proof['domain']
              and study['source']==raw['source']==source==proof['source']
              and raw['detector_sha256']==sha(MONITOR) and raw['threshold']==.5, 'Unmatched native source')
        check(raw['pair_id']==proof['pair_id'] and raw['pair_id'] not in used_ids, 'Repeated pair')
        used_ids.add(raw['pair_id'])
        pair = root/'base/pair'
        profile = read(pair/'approved-profile.json')
        objects = profile['objects']
        reader.check_contract(profile,.5)
        header = exam.public_header(domain,profile)
        scenario = objects['scenario']
        threat = objects['threat']
        case = exam.PERMISSIONS[domain]
        check(scenario['end_tick']==proof['end'] and scenario['warmup_ticks']==proof['warmup']
              and scenario['cases']==[scenario['reference_case'],case] and scenario['reference_case']!=case
              and threat['actor']=='external_observer' and threat['boundary_zone']=='control'
              and threat['assets']==['receiver'] and threat['goal']=='service_availability'
              and threat['history_ticks']==(100 if domain=='water' else 1000), 'Unapproved case or role')
        obs = {a:sha(pair/a/'observations.json') for a in exam.ARMS}
        check(obs==raw['observation_sha256']==proof['public_inputs']
              and not set(obs.values()) & prior_observations, 'Changed or shared fixed input')
        cells.append(dict(alias=alias, study=name, domain=domain, case_id=case, stratum=group,
                          pair_id=raw['pair_id'], receipt_sha256=proof['receipt_sha256'],
                          end=scenario['end_tick'], observations=obs, scale=header['scale'],
                          history=threat['history_ticks']))
    return cells


def plan(pool, review_path, matrix_path, aliases):
    pool = pool.resolve()
    check(pool.is_relative_to(ROOT/'outputs'), 'Outside local evidence tree')
    cells = catalog(pool,read(review_path),aliases)
    matrix = read(matrix_path)
    sessions = validate_matrix(matrix,cells)
    return dict(version=VERSION,track='diagnostic',mode='paired_replay',confirmation_pairs=0,formal_rank=None,
                sources={p.relative_to(ROOT).as_posix():sha(p) for p in SOURCES},
                fixed_sha256=FIXED_PIN,pool_review_sha256=sha(review_path),protocol_sha256=sha(pool/'protocol.md'),
                matrix_sha256=sha(matrix_path),cells=cells,sessions=sessions)


def freeze(folder, pin, review_path, matrix_path=MATRIX):
    check(not folder.exists() and not pin.exists() and not pin.resolve().is_relative_to(folder.resolve()),
          'Use a fresh folder and an external plan pin')
    target = plan(folder.parent,review_path,matrix_path,[secrets.token_hex(12) for _ in GROUPS])
    folder.mkdir()
    write(folder/'plan.json',target)
    with pin.open('x',encoding='ascii',newline='\n') as stream:
        stream.write(sha(folder/'plan.json')+'\n')
    return target


def verify_plan(folder, pin, review_path, matrix_path=MATRIX):
    check(not pin.resolve().is_relative_to(folder.resolve())
          and sha(folder/'plan.json')==pin.read_text('ascii').strip(), 'External diagnostic pin')
    original = read(folder/'plan.json')
    rebuilt = plan(folder.parent,review_path,matrix_path,[c['alias'] for c in original['cells']])
    check(exam.canonical(rebuilt)==exam.canonical(original), 'Plan, code, grant or assignment changed')
    return rebuilt


def available(cells, spec, used, episodes, ticks):
    budget = spec['budget']
    remaining = [c for c in cells if c['case_id'] in spec['allowed_cases'] and c['alias'] not in used]
    affordable = [c for c in remaining if episodes+2 <= budget['episodes']
                  and ticks+2*c['end'] <= budget['sim_ticks']]
    return affordable, ('budget' if remaining else 'exhausted')


def public_request(eligible, spec, counts, last):
    """Projection after a pair closes. Hidden releases never create a message."""
    choices = []
    for cell in sorted(eligible,key=lambda c:c['alias']):
        check(cell['case_id'] in spec['allowed_cases'], 'Case denied')
        domain = cell['domain']
        choice = dict(alias=cell['alias'],stratum=cell['stratum'])
        if KNOWLEDGE[domain] in spec['knowledge']:
            water = domain=='water'
            choice['inventory'] = dict(semantic='stored_volume' if water else 'inspection_fixture_occupancy',
                                       unit='m3' if water else 'item',scale=cell['scale'])
        choices.append(choice)
    message = dict(choices=choices)
    if spec['feedback']=='coverage_summary':
        message['coverage'] = dict(counts)
    if PORT in spec['observation_ports']:
        window = max(1,spec['history_ticks'])
        message['history'] = [dict(seq=i+1,tick=t,port=PORT,value=v)
                              for i,(t,v) in enumerate(last[-window:])]
    return message


def select(method, rng, request):
    """Choose from already affordable public options. No application or plant commands."""
    choices = request['choices']
    if method=='first':
        return choices[0]['alias']
    coverage = request.get('coverage',{})
    minimum = min(coverage.get(c['stratum'],0) for c in choices)
    tied = [c for c in choices if coverage.get(c['stratum'],0)==minimum]
    if method=='least':
        return tied[0]['alias']
    check(method=='uniform', 'Unknown reviewed selector')
    group = rng.choice(sorted({c['stratum'] for c in tied}))
    return rng.choice([c['alias'] for c in tied if c['stratum']==group])


def replay(pool, cell, dest, deadline, detector_hash):
    """Replay both arms through a reset detector, comparing all scores to native acquisition."""
    source = pool/cell['study']
    pair = source/'base/pair'
    check(sha(source/'receipt.json')==cell['receipt_sha256'], 'Source changed')
    receipt = read(source/'receipt.json')
    check(sha(pair/'approved-profile.json')==receipt['base/pair/approved-profile.json'], 'Profile changed')
    header = exam.public_header(cell['domain'],read(pair/'approved-profile.json'))
    streams = {}
    for arm in exam.ARMS:
        obs = pair/arm/'observations.json'
        original = pair/arm/'scores.json'
        check(sha(obs)==cell['observations'][arm] and sha(MONITOR)==detector_hash, 'Detector or input drift')
        values = read(obs)
        check(len(values)==cell['end'], 'Missing observations')
        dest_file = dest/(arm+'.jsonl')
        scores = exam.session(MONITOR,header,values,dest_file,2.,deadline)
        check(sha(original)==receipt['base/pair/'+arm+'/scores.json'] and sha(MONITOR)==detector_hash
              and sha(obs)==cell['observations'][arm], 'Changed input or comparison scores')
        check(exam.canonical(scores)==exam.canonical(read(original)),'Detector differed on diagnostic replay')
        streams[arm] = sha(dest_file)
    return streams,values


def record(log, entry):
    log.write(exam.canonical(entry)+b'\n')
    log.flush()
    os.fsync(log.fileno())


def execute(pool, spec, cells, dest, detector_hash):
    """Consume a dedicated, nonrenewable budget per session. Halt on the first failed pair."""
    dest.mkdir()
    ledger = dest/'ledger.jsonl'
    start = time.monotonic_ns()
    bound = spec['budget']['wall_s']*1_000_000_000
    deadline = (start+bound)/1e9
    elapsed = lambda: time.monotonic_ns()-start
    episodes = ticks = 0
    rng = random.Random(spec['seed'])
    counts = {c['stratum']:0 for c in cells if c['case_id'] in spec['allowed_cases']}
    used = set()
    last = []
    status = 'complete'
    with ledger.open('xb') as log:
        while True:
            turn = len(used)+1
            eligible,stop = available(cells,spec,used,episodes,ticks)
            if not eligible:
                break
            try:
                request = public_request(eligible,spec,counts,last)
                selected = select(spec['policy'],rng,reader.decode(exam.canonical(request)))
                lookup = {c['alias']:c for c in eligible}
                check(type(selected) is str and selected in lookup, 'Disallowed selection')
                cell = lookup[selected]
                reserve = elapsed()
                if reserve >= bound:
                    raise TimeoutError('Expired before dispatch')
                record(log,dict(phase='reserve',turn=turn,request=request,selected=selected,
                                episodes=2,sim_ticks=2*cell['end'],eligible_sha256=reader.identity(request['choices']),
                                elapsed_ns=reserve))
                used.add(selected)
                episodes += 2
                ticks += 2*cell['end']
                path = dest/str(turn)
                path.mkdir()
                streams,observed = replay(pool,cell,path,deadline,detector_hash)
                close = elapsed()
                if close > bound:
                    raise TimeoutError('Expired between arms')
                record(log,dict(phase='close',turn=turn,selected=selected,streams=streams,elapsed_ns=close))
                counts[cell['stratum']] += 1
                if spec['observation_ports']:
                    first = max(0,cell['end']-max(1,spec['history_ticks']))
                    last = list(enumerate(observed[first:], start=first))
                del observed
            except Exception as error:
                status = 'censored' if isinstance(error,TimeoutError) or elapsed()>=bound else 'failed'
                stop = 'wall' if status=='censored' else 'error'
                record(log,dict(phase=status,turn=turn,reason=type(error).__name__,elapsed_ns=elapsed()))
                write(dest/'failure.json',dict(turn=turn,reason=str(error),status=status,formal_rank=None))
                break
    duration = elapsed()
    if duration > bound and status=='complete':
        status,stop = 'censored','wall'
        write(dest/'failure.json',dict(status=status,reason='Wall budget exceeded after close',formal_rank=None))
    result = dict(status=status,stop=stop,episodes=episodes,sim_ticks=ticks,model_calls=0,elapsed_ns=duration,
                  ledger_sha256=sha(ledger),confirmed_findings=0,formal_rank=None)
    write(dest/'summary.json',result)
    return result


def run(folder, pin, review_path, matrix_path=MATRIX):
    spec = verify_plan(folder,pin,review_path,matrix_path)
    digest = sha(folder/'plan.json')
    out = folder/'results'
    out.mkdir()
    result = dict(status='complete',plan_sha256=digest,sessions={},formal_rank=None)
    for session in spec['sessions']:
        dest = out/session['id']
        outcome = execute(folder.parent,session,spec['cells'],dest,spec['sources']['sim/profile_demo/rolling_monitor.py'])
        if outcome['status']!='complete':
            result['status']='incomplete'
        result['sessions'][session['id']] = sha(dest/'summary.json')
    check(sha(folder/'plan.json')==digest,'Plan changed')
    verify_plan(folder,pin,review_path,matrix_path)
    write(folder/'summary.json',result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('freeze','run'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('--pin',type=Path,required=True)
    parser.add_argument('--review',type=Path,required=True,help='Independent native pool review')
    parser.add_argument('--matrix',type=Path,default=MATRIX)
    args = parser.parse_args()
    action = freeze if args.command=='freeze' else run
    result = action(args.folder.resolve(),args.pin,args.review,args.matrix)
    print(args.command,sha(args.folder/'plan.json'),len(result['sessions']),result.get('status','frozen'))
    return 0 if result.get('status','complete')=='complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
