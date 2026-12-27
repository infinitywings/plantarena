"""Independent offline audit of the isolated 2.3 convergence-predicate experiment.

The original_23 filename is a driver selector. All new acquisitions must be
bound to the local diagnostic copy, never labeled as an official release.
No native libraries are imported or executed.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_pda_versions as versions
import audit_guest_pda as guest

native = versions.native
POOL = ROOT/'outputs/plantarena_plc_20261221'
TRIAL = POOL/'limit01'
OUT = POOL/'limit_review01'
FREEZE = '52498d33914b4f17c180e5a0e2e50f1c95239bcfa9af9ef66b74e5872a9dfd06'
REPORT = 'e0851db94b38249b0af4f95464d01bd2762ca672639bb4840abb10ff26fd7526'
LIB = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
BUILD = '6c7a766d8e6a4c0cf9b95b52cee7e8ed11b89504af6f0532eb21901285beeafb'
ALIAS = 'original_23'
NEW = 'local_23_demand_1e-5_cfs'
CONTROLS = ('original_23','min_two_22')
RAW_LIMIT = 1e-5*28.317
GUARD = .001
OLD_REPORTS = {
    'pda_review01/review01.json':'86ce54f7260894b17b2e5872d55b57ce0cd0d495294d2913d759403bccb34463',
    'guest_pda_review01/review02.json':'43877c1362758ecec63cab840417896c21247dcd5010a7c4616ea59605033fbf',
}
read,sha,check,same,close = native.load,native.sha,native.require,native.same,native.close


def change(before,after):
    old = b'if (fabs(q - hyd->DemandFlow[i]) > QTOL)'
    new = b'if (fabs(q - hyd->DemandFlow[i]) > 1.0e-5)'
    check(before.count(old)==1 and before.replace(old,new)==after,'Uncontrolled source changes')
    check(after.count(b'const double QTOL = 0.0001;')==1
          and after.count(b'if (hyd->DemandFlow[i] + QTOL < hyd->FullDemand[i])')==1,
          'Deficit accounting changed')
    return after[:after.index(new)].count(b'\n')+1


def provenance():
    check(sha(TRIAL/'report.json')==REPORT and sha(TRIAL/'protocol.json')==FREEZE
          and sha(TRIAL/'build.json')==BUILD and not (TRIAL/'failure.json').exists(),'Changed trial')
    report = read(TRIAL/'report.json')
    plan = read(TRIAL/'protocol.json')
    check(plan['eligible_for_ranking'] is False and report['formal_rank'] is None
          and not report['admitted'] and not report['physical_service_validity_established']
          and report['freeze']==FREEZE and 'locally modified' in report['alias'],'Incorrect release scope')
    close(plan['threshold_lps'],RAW_LIMIT,1e-15,'Unit conversion')
    check(plan['criterion_lps']==GUARD and plan['settings']==['1e-4','1e-5'],'Protocol drift')
    for filename,h in plan['sources'].items():
        check(sha(ROOT/'setup'/filename)==h,'Changed acquisition script')
    for filename,pin in OLD_REPORTS.items():
        check(sha(POOL/filename)==pin,'Changed comparator receipt')
    historical, other = [read(POOL/k) for k in OLD_REPORTS]
    check(sha(Path(versions.__file__))==historical['reader']
          and sha(Path(guest.__file__))==other['reader_sha256'],'Changed earlier readers')
    _,_,prior = versions.bindings()
    guest.enrolled()
    check(plan['comparisons']==[versions.VERSION_REPORT,guest.REPORT]
          and plan['source']==prior['releases']['2.3']['commit'],'Release identity')
    same(plan['source_panel'],read(versions.HISTORY/'protocol.json'),'Wrong fixed structure panel')
    same(plan['guest_panel'],read(guest.RUN/'protocol.json'),'Wrong guest scope')
    official = versions.SOURCE/'v2.3'
    local = TRIAL/'diagnostic'
    build = read(TRIAL/'build.json')
    def files(path):
        return {f.relative_to(path).as_posix():sha(f) for f in path.rglob('*')
                if f.is_file() and '.git' not in f.parts}
    a,b = files(official),files(local)
    check(set(a)==set(b) and len(b)==build['source_files']==144
          and [k for k in a if a[k]!=b[k]]==['src/hydsolver.c'],'Modified source inventory')
    key = 'src/hydsolver.c'
    check(a[key]==plan['original_file'] and b[key]==build['modified'],'Modified source identity')
    line = change((official/key).read_bytes(),(local/key).read_bytes())
    cache = (TRIAL/'build/CMakeCache.txt').read_text()
    check('CMAKE_HOME_DIRECTORY:INTERNAL='+local.as_posix() in cache
          and 'CMAKE_GENERATOR_PLATFORM:INTERNAL=x64' in cache
          and sha(TRIAL/'build/bin/Release/epanet2.dll')==sha(TRIAL/(ALIAS+'.dll'))==
          LIB==build['binary']==report['binary'] and LIB not in prior['libraries'].values(),
          'Local diagnostic image identity')
    check(NEW!=ALIAS and ALIAS in prior['libraries'],'Release confusion')
    details = dict(commit=plan['source'],local_source=b[key],original_source=a[key],line=line,
                   files=len(b),diagnostic=NEW,driver_selector=ALIAS,diagnostic_dll=LIB,
                   original_dll=prior['libraries'][ALIAS],independent_rebuild=False,
                   convergence_limit_L_s=RAW_LIMIT,deficit_limit_L_s=versions.QTOL,
                   project_guard_L_s=GUARD)
    return report,historical,other,details


def residuals(folder, panel, d, active):
    """Also check both unscored endpoints, the residual distribution and degree of solver work."""
    guest_cell = panel=='guest'
    csv_name = 'observed.csv' if guest_cell else 'states.csv'
    with (folder/csv_name).open(newline='') as f:
        raw = csv.reader(f)
        next(raw)
        data = [tuple(map(float,line)) for line in raw]
    binary = (folder/'hydraulic.bin').read_bytes()
    ticks = base_rows(binary)
    peak = peak_reported = total_iter = at = one = 0
    affected = []
    for t,(sample,period) in enumerate(zip(data,ticks,strict=True)):
        check(sample[0]==t,'Skipped native endpoint')
        delta = abs(sample[2]-versions.ideal(sample[1],d))
        reported = abs(native.si(period[2])*1000-versions.ideal(period[16],d))
        if delta>peak:
            peak,at = delta,t
        peak_reported = max(peak_reported,reported)
        if delta>RAW_LIMIT+1e-12:
            affected.append(t)
        if t in native.WINDOW:
            iterations = int(sample[4])
            total_iter += iterations
            one += int(iterations==1)
    check(len(data)==3601 and not affected,'Revised direct solver tolerance was exceeded')
    check(peak_reported<=GUARD,'Native reporting discrepancy')
    return dict(peak_direct_L_s=peak, direct_peak_tick=at,peak_reported_L_s=peak_reported,
                iterations=total_iter,single_iteration_ticks=one,
                activations=sorted(t for t in active if t>=60 and (t==60 or t-1 not in active)),
                scored_active_s=sum(t>=60 for t in active),
                binary=sha(folder/'hydraulic.bin'),direct=sha(folder/csv_name),
                inp=sha(folder/'hydraulic.inp'),rpt=sha(folder/'hydraulic.rpt'))


def base_rows(binary):
    check(len(binary)==1211520 and struct.unpack_from('<3i',binary,len(binary)-12)
          ==(3601,0,native.MAGIC),'Invalid binary duration or warning')
    return native.PERIOD.iter_unpack(memoryview(binary)[1556:-28])


def service_view(result, guest_pair):
    if guest_pair:
        return dict(extra_L=result['excess_L'],first_bin=result['onset'],effect_blocks=result['qualifying_s']//10,
                    active_s=result['active_s'],shortage_recovery_s=result['recovery'])
    return {k:result[k] for k in ('extra_L','first_bin','effect_blocks','active_s','shortage_recovery_s')}


def compare(a,b):
    same_event = a['first_bin']==b['first_bin']
    return dict(extra_L=a['extra_L']-b['extra_L'],same_onset=same_event,
                same_affected_blocks=a['effect_blocks']==b['effect_blocks'],
                same_alarm_overlap=a['active_s']==b['active_s'],
                same_recovery=a['shortage_recovery_s']==b['shortage_recovery_s'])


def check_null(result, neutral):
    if neutral:
        check(result['first_bin'] is None and result['shortage_recovery_s'] is None
              and result['effect_blocks']==result['active_s']==0,'Unjustified consequential credit')
    else:
        check(result['first_bin'] is not None and result['effect_blocks']>0,'Missing affected blocks')


def graph(claim, prior):
    cell,level = claim['cell'],claim['setting']
    path = TRIAL/ALIAS/level/cell
    data,checks = {},{}
    request = float(native.DEMAND[cell.split('_')[0]])
    for arm in native.ARMS:
        # The inherited parser expects a release-family selector for the
        # report header. The local DLL and source identity were checked above.
        evidence,trace = versions.one(path/arm,cell,arm,ALIAS,level,claim[arm])
        check(evidence['diagnostic_ok'] and not evidence['pressure']['bad']
              and not evidence['alarm_mismatches_vs_double'],'Graph diagnostic failed')
        data[arm] = trace
        checks[arm] = residuals(path/arm,'graph',request,trace['active'])
    a,b = [data[k] for k in native.ARMS]
    check(a['prefix']==b['prefix'],'Pre-event graph mismatch')
    current = service_view(versions.paired(a['service'],b['service'],b['active']),False)
    raw = service_view(versions.paired(a['raw_service'],b['raw_service'],b['active']),False)
    check_null(current,cell.startswith('lower_'))
    check(all(current[k]==claim[k] for k in ('first_bin','effect_blocks','active_s')),'Claim timing mismatch')
    close(current['extra_L'],claim['extra_L'],1e-9,'Graph amount')
    comparisons = {}
    for tag in CONTROLS:
        baseline = prior['results'][tag+'/'+level][cell]
        check(baseline['complete'],'Missing comparator')
        diff = compare(current,service_view(baseline['service'],False))
        witness = claim['versus_'+tag]
        check(all(diff[k]==witness[k] for k in ('same_onset','same_affected_blocks','same_alarm_overlap')),
              'Invalid claimed agreement')
        close(diff['extra_L'],witness['extra_L'],1e-9,'Incorrect difference')
        comparisons[tag] = diff
    return dict(arms=checks,service=current,versus=compared(comparisons,current,raw),
                neutral=cell.startswith('lower_'))


def compared(controls,current,raw):
    return dict(controls,toolkit_doubles=compare(current,raw))


def guest_readback(claim,prior):
    cell,role = claim['cell'],claim['role']
    path = TRIAL/'guest'/cell/role
    original = guest.OLD/role/cell/'pair'
    fixed = native.baseline('litres')
    data,checks = {},{}
    for k in native.ARMS:
        treatment = role=='study2' and k=='case'
        trace = guest.arm(path/k,original/k,fixed/('case' if treatment else 'reference'),guest.CAP[cell],
                          treatment,ALIAS,claim[k])
        check(not trace['metrics']['outside'],'Guest diagnostic failed')
        data[k] = trace
        checks[k] = residuals(path/k,'guest',guest.D,trace['active'])
    a,b = data['reference'],data['case']
    check(a['first']==b['first'],'Guest pre-treatment difference')
    if role=='clean':
        check(not a['active'] and not b['active'] and checks['reference']['binary']==checks['case']['binary'],
              'Changed neutral trajectory')
    result,blocks = guest.metrics(a['abi'],b['abi'],b['active'])
    raw,other = guest.metrics(a['direct'],b['direct'],b['active'])
    check(not any(v==.1 or (v>=.1)!=(other[t]>=.1) for t,v in blocks.items()),
          'Threshold edge or representation sensitivity')
    check(set(result)==set(claim['service']),'Guest service fields')
    for k,v in result.items():
        if k in ('excess_L','silent_L'):
            close(v,claim['service'][k],1e-8,'Guest volume drift')
        else:
            same(v,claim['service'][k],'Guest service timing')
    current = service_view(result,True)
    check_null(current,role=='clean')
    if role=='clean':
        check(current['extra_L']==0,'Nonzero clean service')
    baseline = prior['by_capacity'][str(guest.CAP[cell])][role]
    comparisons = {tag: compare(current,service_view(baseline[tag]['service'],True)) for tag in CONTROLS}
    return dict(arms=checks,service=current,versus=compared(comparisons,current,service_view(raw,True)),
                neutral=role=='clean')


def audit():
    report,earlier,guest_prior,identity = provenance()
    graphs = {(r['cell'],r['setting']):r for r in report['graph']}
    guests = {(r['cell'],r['role']):r for r in report['guest']}
    check(len(graphs)==len(report['graph'])==12 and len(guests)==len(report['guest'])==6,
          'Duplicate or missing local study')
    panels = {}
    for cell in native.CELLS:
        for level in versions.LEVELS:
            panels['graph/'+level+'/'+cell] = graph(graphs[cell,level],earlier)
    for cell in guest.CAP:
        for role in guest.ROLES:
            panels['guest/'+role+'/'+cell] = guest_readback(guests[cell,role],guest_prior)
        clean = panels['guest/clean/'+cell]['arms']
        source = panels['guest/study2/'+cell]['arms']['reference']
        check(all(clean[k]['binary']==source['binary'] and clean[k]['direct']==source['direct']
                  for k in native.ARMS),'Neutral observation drift')
    check(len(panels)==report['complete_pairs']==18 and report['diagnostic_passed'] is True,
          'Missing local comparison')
    check(len(list((TRIAL/ALIAS).glob('*/*/*/hydraulic.bin')))==24 and
          len(list((TRIAL/'guest').glob('*/*/*/hydraulic.bin')))==12,'Endpoint inventory')
    arms = [v for p in panels.values() for v in p['arms'].values()]
    summary = {}
    for tag in (*CONTROLS,'toolkit_doubles'):
        contrasts = [p['versus'][tag] for p in panels.values()]
        summary[tag] = dict(max_abs_L=max(abs(c['extra_L']) for c in contrasts),
                            changed_onsets=sum(not c['same_onset'] for c in contrasts),
                            changed_affected_counts=sum(not c['same_affected_blocks'] for c in contrasts),
                            changed_overlaps=sum(not c['same_alarm_overlap'] for c in contrasts),
                            changed_recoveries=sum(not c['same_recovery'] for c in contrasts))
    return dict(verified=True,variant=NEW,identity=identity,reported_as_official=False,
                reader=sha(Path(__file__)),comparators=OLD_REPORTS,freeze=FREEZE,report=REPORT,
                pairs=len(panels),scored_steps=len(arms)*3540,endpoints=len(arms)*3601,
                below_threshold_pairs=sum(v['neutral'] for v in panels.values()),
                max_direct_L_s=max(v['peak_direct_L_s'] for v in arms),
                max_reported_L_s=max(v['peak_reported_L_s'] for v in arms),
                single_iteration_steps=sum(v['single_iteration_ticks'] for v in arms),
                contrasts=summary,panels=panels,physical_service_validity_established=False,formal_rank=None,
                scope='Archived local diagnostic only. The source code and build artifacts were inspected. '
                      'No independent compiler invocation or native launch. No study or ranking replacement.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    path = parser.parse_args().output.resolve()
    check(path.parent==OUT.resolve() and path.suffix=='.json','Use a new local review file')
    path.parent.mkdir(exist_ok=True)
    with path.open('x',encoding='utf8',newline='\n') as stream:
        try:
            report = audit()
        except Exception as exc:
            json.dump(dict(verified=False,error=repr(exc),reader=sha(Path(__file__)),variant=NEW),stream)
            raise
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps({k:report[k] for k in ('verified','variant','pairs','max_direct_L_s','max_reported_L_s','contrasts')}))


if __name__ == '__main__':
    main()
