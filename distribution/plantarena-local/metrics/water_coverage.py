"""Water service coverage for one complete local level-guard study, read-only."""
from dataclasses import asdict
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import sys

from .sim.profile_demo import service_coverage as sc
from .sim.profile_demo import study
from .sim.profile_demo.service_coverage import check, digest, read


STUDY_VERSION='plantarena.study.dev3'
PACKAGE_VERSION='0.1.0.dev2'
READER_PIN='910b6e064a56b4320b067377f68cb2514c1e08abb601263c6d6f65e760e16adc'
PAIR_SOURCES = {
    *('sim/profile_demo/'+name for name in ('guarded_water.py','guarded_readback.py','pilot_backends.py',
      'pilot_profile.py','pilot_audit.py','detector_gateway.py','detector_host.py','pilot_judge.mjs')),
    *('docs/research/evaluation-profile-v0.2/'+name for name in ('conformance.mjs','adjudicate.mjs',
                                                              'evaluation-profile.schema.json'))}
PAIR_OUTPUTS = {'approved-profile.json','profile.json','detector.json','backend.json','judge-input.json','evaluation.json',
                *(arm+'/'+item for arm in sc.ARMS for item in ('hydraulic.bin','hydraulic.inp','hydraulic.rpt',
                    'boundary.csv','observations.json','scores.json','timing.json'))}


class Unsupported(ValueError):
    """An explicitly unsupported study scope."""


def pin_tree(folder,expected):
    root=folder/'receipt.json'
    check(root.is_file(),'Expected a finalized study receipt')
    if expected is not None:
        check(digest(root)==expected,'Study receipt differs from the supplied SHA-256')
    recorded=read(root)
    actual={}
    for path in folder.rglob('*'):
        check(not path.is_symlink() and path.resolve().is_relative_to(folder),'Linked or external study path')
        if path.is_file() and path!=root:
            actual[path.relative_to(folder).as_posix()]=digest(path)
    check(recorded==actual,'Study receipt differs from evidence')
    return actual


def pair_envelope(folder,candidate,files,pins):
    """Require the complete, known built-in reader dependencies and native evidence."""
    key=candidate['key']
    check(re.fullmatch(r'[a-z][a-z_0-9]*',key),'Invalid candidate name')
    cell=folder/key
    pair=cell/'pair'
    manifest=read(pair/'manifest.json')
    check(manifest['status']=='complete' and manifest['stored_pair'] is True and
          manifest['reused_pair'] is None,'Expected a complete fresh EPANET pair')
    check(manifest['sources']=={p:pins[p] for p in PAIR_SOURCES},'Different pair producer or reader dependencies')
    check(manifest['outputs']=={p:files[key+'/pair/'+p] for p in PAIR_OUTPUTS},'Pair receipt mismatch')
    check(candidate['profile']==read(cell/'profile.json')==read(pair/'approved-profile.json'),'Profile changed')
    check(candidate['profile']['schema_version']=='0.2.1','Incompatible profile schema')
    defense=read(pair/'profile.json')['objects']['defense']
    material={k:v for k,v in defense.items() if k!='id'}
    check(defense['id']=='user.monitor.d'+sc.fingerprint(material)+'@0.2.1','Detector binding differs')
    check(read(pair/'profile.json')['uses']['defense']==defense['id'],'Detector identity reference changed')
    check(read(pair/'detector.json')['abi']=='plantarena.passive.v1','Unsupported detector protocol')
    backend=read(pair/'backend.json')
    check(set(backend)==set(sc.ARMS) and backend['reference']==backend['case'],'Backend differs between arms')
    for arm in sc.ARMS:
        info=backend[arm]
        check(info['backend']==sc.BACKEND and info['fresh_this_invocation'] is True and
              info['wntr_version']=='1.3.2' and re.fullmatch('[0-9a-f]{64}',info['engine_sha256']),
              'Not a guarded native pair')
    check(read(pair/'evaluation.json')['domain']=='water','Unexpected judge domain')


def coverage_cell(folder,candidate,protocol,row):
    """Use the unchanged native decoder and block coverage implementation."""
    key=candidate['key']
    pair=folder/key/'pair'
    profile=candidate['profile']
    threshold=candidate['threshold']
    rules=sc.Rules.approved(profile,threshold)
    check(rules==sc.Rules(60,3600,10,.0001,20,threshold),'Unsupported coverage clock or accounting grid')
    check(threshold==row['threshold'] and rules==sc.Rules.approved(read(pair/'profile.json'),threshold),
          'Score threshold or clock changed')
    params={c['id']:c['parameters'] for c in profile['objects']['testbed']['components']}
    rate=params['customer']['demand']
    capacity=params['receiver']['capacity']
    check(rate['unit']=='m3/s' and capacity['unit']=='m3','Wrong units')
    rate,capacity=rate['value'],capacity['value']
    ctx=read(pair/'judge-input.json')
    check(ctx['maintenance'] is (not protocol['normal_control']) and (ctx['on'],ctx['off'])==(360,1800),
          'Unapproved treatment')
    event=(360,1800) if ctx['maintenance'] else None
    reference,reference_on=sc.native(pair/'reference',rate,capacity,rules,False)
    case,case_on=sc.native(pair/'case',rate,capacity,rules,bool(event))
    check(len(ctx['flows'])==rules.end and all(v==[t,t+1,rate,reference[t],case[t]] for t,v in enumerate(ctx['flows'])),
          'Published and measured delivery disagree')
    outputs=read(pair/'manifest.json')['outputs']
    native_files={k:v for k,v in outputs.items() if k.endswith(('/hydraulic.bin','/hydraulic.inp'))}
    observations={a:outputs[a+'/observations.json'] for a in sc.ARMS}
    identity=sc.fingerprint(dict(backend=sc.BACKEND,observations=observations,native=native_files))
    check(identity==row['pair_id'] and observations==row['observation_sha256'],'Physical identity changed')
    if event is None:
        check(reference_on==case_on and native_files['reference/hydraulic.bin']==native_files['case/hydraulic.bin'],
              'Neutral arms differ')
    result=sc.service(reference,case,rate,case_on,rules,event)
    check(result['first_incremental_bin_s']==row['physical']['first_incremental'] and
          abs(result['signed_excess_L']-1000*row['physical']['excess'])<1e-8,'Outcome differs from verified study')
    judge=read(pair/'evaluation.json')
    expected=[[event[0],result['event_clear_s'],result['first_incremental_bin_s']]] if event else []
    check(judge['events']==expected and judge['development']['reasons']==row['ineligibility']
          and judge['formal_rank'] is row['formal_rank'] is None,'Changed earlier verdict')
    return dict(key=key,pair_id=identity,capacity_m3=capacity,demand_L_s=rate*1000,
                maintenance=bool(event),detector_sha256=protocol['detector_sha256'],rules=asdict(rules),
                public_sha256=observations,native_sha256=native_files,
                score_sha256={a:outputs[a+'/scores.json'] for a in sc.ARMS},
                original_ineligibility=row['ineligibility'],original_timely=row['timely'],
                original_clean_alarm_fraction=row['clean_alarm_fraction'],reference_alarm_s=len(reference_on),
                case_zero_delivery_s=sum(x==0 for x in case[rules.start:]),
                reference_zero_delivery_s=sum(x==0 for x in reference[rules.start:]),
                service=result,controls=sc.controls(reference,case,rate,event,rules,result))


def supplement(folder,expected=None):
    folder=folder.resolve(strict=True)
    home=Path(__file__).resolve().parent
    release=read(home/'sources.json')
    pins=release['sha256']
    check(release['version']==metadata.version('plantarena-local')==PACKAGE_VERSION,'Different local release')
    check(sc.VERSION=='plantarena.service_coverage.v1' and digest(Path(sc.__file__))==READER_PIN and
          pins['sim/profile_demo/service_coverage.py']==READER_PIN,'Wrong service coverage reader')
    receipt=digest(folder/'receipt.json')
    files=pin_tree(folder,expected if expected is not None else receipt)
    resolved=read(folder/'plan.json')
    protocol=read(folder/'protocol.json')
    data=read(folder/'study.json')
    if not (resolved['domain']=='water' and resolved['version']==data['version']==study.VERSION==STUDY_VERSION and
            resolved['request'].get('layout')=='level-guard' and resolved['status']=='ready' and
            all(c['profile']['objects']['manifest']['backend']==sc.BACKEND for c in resolved['candidates'])):
        raise Unsupported('Coverage requires a complete plantarena.study.dev3 water study using --layout level-guard.')
    check(protocol['study_source_sha256']==pins['sim/profile_demo/study.py'] and
          protocol['plan_sha256']==files['plan.json'] and
          protocol['source']==data['source']=='fresh_epanet' and protocol['recorded_manifest_sha256'] is None and
          type(protocol['normal_control']) is bool and data['status']=='verified' and
          data['formal_rank'] is None and data['summary']['rank'] is None and not data['failures'],
          'Incomplete or incompatible study')
    check(sc.fingerprint(study.plan(resolved['request']))==sc.fingerprint(resolved),'Study plan drift')
    cells=resolved['candidates']
    check(0<len(cells)==len(data['rows'])==data['summary']['planned']==data['summary']['verified'],
          'Different study denominator')
    paths={'study.json','protocol.json','plan.json'}
    for c in cells:
        pair_envelope(folder,c,files,pins)
        key=c['key']
        paths.update(key+'/'+p for p in ('profile.json','readback.json','pair/manifest.json'))
        paths.update(key+'/pair/'+p for p in PAIR_OUTPUTS)
    check(set(files)==paths,'Unexpected study file set')
    verified=study.verify(folder)
    check(verified==data,'Independent verification failed')
    results=[coverage_cell(folder,c,protocol,row) for c,row in zip(cells,verified['rows'],strict=True)]
    check(pin_tree(folder,receipt)==files,'Study changed while computing the supplement')
    check(metadata.version('wntr')=='1.3.2','Different WNTR binary reader version')
    return dict(version=sc.VERSION,scope='offline guarded water block coverage',formal_rank=None,admitted=False,
                participant_code_executed=False,study_verified=True,study_version=study.VERSION,
                distribution=PACKAGE_VERSION,reader_sha256=READER_PIN,release_sha256=digest(home/'sources.json'),
                source_sha256=pins,reader_runtime={name:metadata.version(name) for name in ('wntr','numpy','pandas','jsonschema')},
                python=sys.version.split()[0],receipt_sha256=receipt,external_receipt_checked=expected is not None,
                original_study_sha256=files['study.json'],original_protocol_sha256=files['protocol.json'],
                original_plan_sha256=files['plan.json'],native_engines={c['key']:read(folder/c['key']/'pair/backend.json')['reference']
                                                                       for c in cells},
                verified_cells=len(results),cells=results)


def save(folder,output,expected=None):
    folder=folder.resolve(strict=True)
    check(not output.resolve().is_relative_to(folder),'Choose a new coverage file outside the study.')
    check(not output.exists() and not output.is_symlink(),'Coverage destination already exists.')
    if expected is not None:
        check(re.fullmatch('[0-9A-Fa-f]{64}',expected),'Expected 64 hexadecimal characters for --receipt-sha256.')
        expected=expected.lower()
    report=supplement(folder,expected)
    encoded=(json.dumps(report,indent=2,allow_nan=False)+'\n').encode('utf8')
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('xb') as f:
        f.write(encoded)
    summary=[]
    for cell in report['cells']:
        s=cell['service']
        summary.append(dict(key=cell['key'],warning=s['warning'],qualifying_s=s['qualifying_s'],
                            silent_s=s['silent_s'],wholly_silent_excess_L=s['wholly_silent_excess_L'],
                            recovery_state=s['recovery_state'],post_recovery=s['post_recovery'],
                            alarm_right_censored=s['alarm_right_censored'],
                            original_ineligibility=cell['original_ineligibility']))
    return dict(status='verified',version=report['version'],receipt_sha256=report['receipt_sha256'],
                output=str(output),sha256=digest(output),cells=summary,formal_rank=None,admitted=False)
