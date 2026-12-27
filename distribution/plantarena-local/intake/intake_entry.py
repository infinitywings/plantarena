"""Private development CLI for reviewed water and recorded robot studies."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import importlib.metadata
import json
from pathlib import Path
import re
import sys

from . import entry

RELEASE='0.1.0.dev3'
REVISION='5dca76457ec558b742d0e0c9e84d426a558424cd'
SCOPE='water-delivery-and-recorded-handoff-development'
ROBOT='robot.isaac_ros2@0.2.1'
GUARDED='water.epanet_level_guard@0.3.0'
SHARED='water.epanet_pdd@0.2.1'
REVIEWED='plantarena.intake.v1'
STUDY='plantarena.study.dev3'
COMMON_SOURCES={
    *('sim/profile_demo/'+k for k in ('pilot.py','pilot_profile.py','pilot_backends.py','detector_gateway.py',
                                     'detector_host.py','pilot_judge.mjs','pilot_audit.py')),
    *('docs/research/evaluation-profile-v0.2/'+k for k in ('evaluation-profile.schema.json',
                                                          'conformance.mjs','adjudicate.mjs'))}
ROBOT_SOURCES=COMMON_SOURCES | {'docs/research/evaluation-profile-v0.2/robot.example.json',
                               'sim/profile_demo/native_handoff.py','sim/profile_demo/native_handoff_audit.py',
                               'sim/profile_demo/native_handoff_run.ps1'}
WATER_SOURCES=COMMON_SOURCES | {'docs/research/evaluation-profile-v0.2/water.example.json'}


class Unsupported(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pin(path,expected):
    from .sim.profile_demo import study_fairness as reader
    value=reader.digest(path)
    if expected is not None:
        require(re.fullmatch(r'[0-9A-Fa-f]{64}',expected) and value==expected.lower(),
                'Supplied SHA-256 does not match '+path.name)
    return value


def release_info():
    # Verify the source table before importing study code or processing inputs.
    receipt=entry.check_assets()
    index=json.loads((entry.HOME/'sources.json').read_bytes())
    require(index['version']==importlib.metadata.version('plantarena-local')==RELEASE
            and index['source_commit']==REVISION and len(index['sha256'])==33,'Unexpected release manifest')
    return index,receipt


def parser():
    ap=argparse.ArgumentParser(prog='plantarena-local',description=__doc__,allow_abbrev=False)
    commands=ap.add_subparsers(dest='command',required=True)
    commands.add_parser('doctor',help='Check package assets and local evaluation runtime')
    ex=commands.add_parser('example',help='Copy a trusted detector example to a fresh file',allow_abbrev=False)
    ex.add_argument('filename',type=Path)
    ex.add_argument('--rolling',action='store_true',help='Copy the rolling monitor used by the recorded study')
    for command in ('plan','evaluate'):
        cmd=commands.add_parser(command,allow_abbrev=False,description='Supports water delivery or archived robot handoff only.')
        source=cmd.add_mutually_exclusive_group(required=True)
        source.add_argument('--brief')
        source.add_argument('--brief-file',type=Path,help='UTF-8, optional BOM')
        if command=='evaluate':
            source.add_argument('--plan',type=Path,help='Use exactly the reviewed intake JSON')
            cmd.add_argument('--plan-sha256',help='Optional trusted SHA-256 of --plan')
            cmd.add_argument('--detector',type=Path,required=True,help='Only trusted local Python code')
            cmd.add_argument('--detector-python',type=Path)
            cmd.add_argument('--timeout',type=float,default=2.)
            cmd.add_argument('--normal-control',action='store_true')
            cmd.add_argument('--recorded-pair',type=Path,help='Required for robot studies. Never launches a live backend.')
            cmd.add_argument('--pair-sha256',help='Required externally saved SHA-256 of the recorded pair manifest.json')
        cmd.add_argument('--service',choices=['delivery','handoff','quality'])
        cmd.add_argument('--layout',choices=['original','level-guard'])
        cmd.add_argument('--alternatives',action='store_true',default=None)
        for key in ('threshold','jobs','delay-generation','seed','hold-s','capacity-m3','demand-lps'):
            cmd.add_argument('--'+key)
        cmd.add_argument('--output',type=Path,required=True)
    for command in ('verify','coverage'):
        cmd=commands.add_parser(command,allow_abbrev=False)
        cmd.add_argument('folder',type=Path,help='Completed dev3 intake directory or original water study')
        cmd.add_argument('--receipt-sha256',help='Externally held SHA-256 of receipt.json at this exact folder')
        if command=='coverage':
            cmd.add_argument('--output',type=Path,required=True,help='New JSON outside the evidence directory')
    return ap


def proposal(a):
    from .sim.profile_demo import intake
    fields={k:getattr(a,k) for k in intake.FIELDS if k!='brief' and getattr(a,k) is not None}
    if getattr(a,'plan',None):
        require(not fields,'Do not override a reviewed plan. Create a new plan instead.')
        pin(a.plan,a.plan_sha256)
        return intake.approved(intake.reader.read(a.plan))
    require(not getattr(a,'plan_sha256',None),'--plan-sha256 requires --plan')
    brief=a.brief if a.brief_file is None else a.brief_file.read_bytes().decode('utf-8-sig')
    for k in (*intake.FLOATS,*intake.INTEGERS):
        if k in fields and intake.NUMERIC.fullmatch(fields[k]):
            value=fields[k]
            fields[k]=int(value) if k in intake.INTEGERS and re.fullmatch(r'[+-]?\d+',value) else Decimal(value)
    return intake.resolve(brief,**fields)


def scope(proposed):
    if proposed['domain'] not in ('water','robot') or proposed['version']!=REVIEWED:
        raise Unsupported('Expected an intake.v1 water delivery or robot handoff plan.')
    plan=proposed['plan']
    expected={ROBOT} if proposed['domain']=='robot' else {SHARED,GUARDED}
    if plan['version']!=STUDY or not plan['candidates'] or any(
        c['profile']['objects']['manifest']['backend'] not in expected for c in plan['candidates']):
        raise Unsupported('This release supports study.dev3 water and recorded robot evidence.')


def validate_recording(pair,expected,candidate,normal,index):
    """Read only the archived pair and compare it to the requested workload and frozen sources."""
    from .sim.profile_demo import study,study_fairness as reader
    root=pair.resolve(strict=True)
    manifest=root/'manifest.json'
    actual=pin(manifest,expected)
    data=reader.read(manifest)
    require(data['sources']=={k:index['sha256'][k] for k in ROBOT_SOURCES},'Incompatible robot producer')
    require(data['status']=='complete' and data['stored_pair'] is True and data['reused_pair'] is None,
            'Incomplete robot source')
    require(reader.inventory(root,'manifest.json')==data['outputs'],'Changed robot source evidence')
    require(study.archive_identity(root,candidate,normal)==actual,'Robot settings or manifest changed')
    meta=reader.read(root/'backend.json')
    snapshots=[]
    for arm in ('reference','case'):
        raw=root/arm/'native'
        info=reader.read(raw/'manifest.json')
        require(info['task']=='plantwide' and info['controller']=='external_topics' and info['fault']=='none'
                and not info['smoke_only'] and meta[arm]['fresh_this_invocation'] is True and
                meta[arm]['runtime_inventory_sha256']==reader.digest(raw/'runtime_inventory.json'),
                'An original native pair with identified runtime is required')
        snapshots.append(info['source_hashes'])
        require(info['source_hashes'] and info['source_hashes']=={
                    k[len(arm+'/native/source/'):]:v for k,v in data['outputs'].items() if k.startswith(arm+'/native/source/')},
                'Missing or changed native snapshots')
    require(snapshots[0]==snapshots[1],'Native source changed between arms')
    return actual


def prepare_or_run(a,index):
    from .sim.profile_demo import intake
    proposed=proposal(a)
    if proposed['status']=='ready':
        scope(proposed)
    if a.command=='plan' or proposed['status']!='ready':
        target=a.output
        if a.command=='evaluate':
            target.mkdir(parents=True,exist_ok=False)
            target=target/'intake.json'
        else:
            target.parent.mkdir(parents=True,exist_ok=True)
        intake.pilot.put(target,proposed)
        response={k:v for k,v in proposed.items() if k!='plan'}
        response.update(file=str(target),file_sha256=pin(target,None))
        if proposed['status']=='ready':
            response['execution']='recorded_pair_only' if proposed['domain']=='robot' else 'fresh_epanet'
            response['candidates']=[{k:v for k,v in c.items() if k!='profile'} for c in proposed['plan']['candidates']]
        return response
    archive=None
    if proposed['domain']=='robot':
        if not a.recorded_pair:
            raise Unsupported('Live robot acquisition is unavailable. Supply --recorded-pair and --pair-sha256 for audited offline replay.')
        require(a.pair_sha256,'--pair-sha256 is required for a recorded pair.')
        require(not a.output.resolve().is_relative_to(a.recorded_pair.resolve()),'Use a fresh path outside the original pair.')
        candidate,=proposed['plan']['candidates']
        archive=validate_recording(a.recorded_pair,a.pair_sha256,candidate,a.normal_control,index)
    else:
        require(not a.recorded_pair and not a.pair_sha256,'A water study cannot use a robot recording.')
    require(a.detector.is_file() and a.detector.suffix=='.py','Expected a trusted local Python detector.')
    require(a.detector_python is None or a.detector_python.is_file(),'Detector interpreter missing')
    entry.check_node()
    report=intake.evaluate(proposed,a.detector,a.output,normal=a.normal_control,recorded=a.recorded_pair,
                           timeout=a.timeout,python=a.detector_python)
    if archive:
        require(intake.reader.read(a.output/'execution.json')['recorded_manifest_sha256']==archive and
                pin(a.recorded_pair/'manifest.json',archive)==archive,'Source changed during evaluation')
    if report['status']=='verified':
        report=dict(report,receipt_sha256=pin(a.output/'receipt.json',None),file=str(a.output/'independent.json'))
    return report


def preflight(folder,plan,index):
    from . import water_coverage as wc
    from .sim.profile_demo import study_fairness as reader,study
    require(reader.inventory(folder,'receipt.json')==reader.read(folder/'receipt.json'),'Study receipt mismatch')
    require(reader.identity(study.plan(plan['request']))==reader.identity(plan),'Profile or brief drift')
    for c in plan['candidates']:
        backend=c['profile']['objects']['manifest']['backend']
        expected=ROBOT_SOURCES if backend==ROBOT else wc.PAIR_SOURCES if backend==GUARDED else WATER_SOURCES
        pair=folder/c['key']/'pair'
        manifest=reader.read(pair/'manifest.json')
        require(manifest['sources']=={k:index['sha256'][k] for k in expected},'Missing or changed reader dependency')
        require(reader.inventory(pair,'manifest.json')==manifest['outputs'],'Pair receipt mismatch')


def offline(a,index):
    from . import water_coverage as wc
    from .sim.profile_demo import intake,study,study_fairness as reader
    folder=a.folder.resolve(strict=True)
    if a.command=='coverage':
        require(not a.output.resolve().is_relative_to(folder),'Write coverage outside the input folder.')
    reviewed=(folder/'intake.json').is_file()
    receipt=pin(folder/'receipt.json',a.receipt_sha256)
    if reviewed:
        proposed=intake.approved(reader.read(folder/'intake.json'))
        scope(proposed)
        child=folder/'study'
        plan=reader.read(child/'plan.json')
        intake.same(proposed['plan'],plan,'Plan')
        if proposed['domain']=='robot' and a.command=='coverage':
            raise Unsupported('Coverage requires a guarded water study.')
        preflight(child,plan,index)
        report=intake.verify(folder,receipt)
        require(report['study_receipt_sha256']==pin(child/'receipt.json',None),'Changed nested receipt')
    else:
        child=folder
        plan=reader.read(child/'plan.json')
        if plan.get('domain')!='water' or plan.get('version')!=STUDY:
            raise Unsupported('Standalone verification supports study.dev3 water studies only.')
        preflight(child,plan,index)
        report=study.verify(child)
    if a.command=='coverage':
        try:
            result=wc.save(child,a.output,report['study_receipt_sha256'] if reviewed else a.receipt_sha256)
        except wc.Unsupported as exc:
            raise Unsupported(str(exc)) from exc
    else:
        result=report
    require(pin(folder/'receipt.json',receipt)==receipt,'Receipt changed during verification')
    return dict(result,input_receipt_sha256=receipt,external_input_pin=a.receipt_sha256 is not None,
                dual_review=reviewed)


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        index,assets=release_info()
        if a.command=='doctor':
            report=dict(status='ready',scope=SCOPE,distribution=RELEASE,assets=assets,runtime=entry.check_runtime(),
                        live_robot=False,archived_robot=True,coverage='guarded water only')
        elif a.command=='example':
            name='rolling_monitor.py' if a.rolling else 'example_user_detector.py'
            with a.filename.open('xb') as f:
                f.write((entry.HOME/'sim/profile_demo'/name).read_bytes())
            report=dict(status='written',file=str(a.filename),sha256=pin(a.filename,None))
        elif a.command in ('verify','coverage'):
            report=offline(a,index)
        else:
            report=prepare_or_run(a,index)
        entry.emit(report)
        return {'needs_input':3,'unsupported':4,'incomplete':5}.get(report['status'],0)
    except Unsupported as exc:
        entry.emit(dict(status='unsupported',scope=SCOPE,reason=str(exc),formal_rank=None))
        return 4
    except (OSError,ValueError,KeyError,TypeError,IndexError,OverflowError,InvalidOperation,
            RuntimeError,ImportError,AttributeError) as exc:
        print(json.dumps(dict(status='error',scope=SCOPE,error=str(exc),formal_rank=None)),file=sys.stderr)
        return 2
