"""PlantArena local water delivery. Only run Python detectors you trust."""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

HOME = Path(__file__).resolve().parent
SCOPE = 'water-delivery-development'
SUPPORTED = {'water.epanet_pdd@0.2.1', 'water.epanet_level_guard@0.3.0'}


def emit(obj):
    print(json.dumps(obj, ensure_ascii=True, allow_nan=False, indent=2))


def check_assets():
    index = HOME/'sources.json'
    if not index.is_file():
        raise ValueError('Missing package manifest sources.json. Reinstall the wheel.')
    claims = json.loads(index.read_bytes())['sha256']
    if not claims:
        raise ValueError('Empty package manifest.')
    for name, digest in claims.items():
        path = HOME/name
        if not path.is_file() or not path.resolve().is_relative_to(HOME):
            raise ValueError(f'Missing package asset {name}. Reinstall the wheel.')
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Package asset changed {name}. Reinstall the wheel.')
    return dict(files=len(claims), manifest_sha256=sha256(index.read_bytes()).hexdigest())


def check_node():
    requested = os.environ.get('PLANTARENA_NODE') or 'node'
    node = shutil.which(requested)
    if not node:
        raise ValueError('Node.js 22+ is required. Set PLANTARENA_NODE to an executable file.')
    try:
        reply = subprocess.run([node, '--version'], check=True, text=True, capture_output=True, timeout=15)
        release = reply.stdout.strip()
        if int(release.removeprefix('v').split('.')[0]) < 22:
            raise ValueError('Node.js 22+ is required. Found '+release+'. Set PLANTARENA_NODE.')
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Cannot start Node.js 22+. Check PLANTARENA_NODE.') from exc
    os.environ['PLANTARENA_NODE'] = str(Path(node).resolve())
    return release


def check_runtime():
    node = check_node()
    import wntr
    from wntr.epanet.toolkit import ENepanet
    engine = ENepanet(version=2.2)
    binary = Path(engine.ENlib._name)
    return dict(python=sys.version.split()[0], node=node, wntr=wntr.__version__,
                epanet='2.2', engine_sha256=sha256(binary.read_bytes()).hexdigest(),
                jsonschema=version('jsonschema'), numpy=version('numpy'), pandas=version('pandas'))


def unsupported(reason):
    emit(dict(status='unsupported', reason=reason, scope=SCOPE, formal_rank=None))
    return 4


def args_for(argv):
    parser = argparse.ArgumentParser(prog='plantarena-local', description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('doctor', help='Check required assets, Python dependencies, EPANET and Node.js')
    commands.add_parser('example', help='Write a detector stub for local use').add_argument('filename', type=Path)
    commands.add_parser('verify', help='Recompute an intact local water study').add_argument('folder', type=Path)
    for name in ('plan', 'evaluate'):
        cmd = commands.add_parser(name, allow_abbrev=False)
        group = cmd.add_mutually_exclusive_group(required=True)
        group.add_argument('--brief')
        group.add_argument('--brief-file', type=Path)
        cmd.add_argument('--service', choices=('delivery', 'quality', 'handoff'))
        cmd.add_argument('--capacity-m3', type=float)
        cmd.add_argument('--demand-lps', type=float)
        cmd.add_argument('--layout', choices=('original','level-guard'), default='original')
        cmd.add_argument('--threshold', type=float, default=.5)
        cmd.add_argument('--alternatives', action='store_true')
        cmd.add_argument('--output', type=Path, required=True)
        if name == 'evaluate':
            cmd.add_argument('--detector', type=Path, required=True, help='Trusted local Python module')
            cmd.add_argument('--detector-python', type=Path)
            cmd.add_argument('--timeout', type=float, default=2.)
            cmd.add_argument('--normal-control', action='store_true')
    return parser.parse_args(argv)


def validate_scope(resolved):
    if resolved.get('status') != 'ready' or resolved.get('domain') != 'water':
        return False
    cells = resolved['candidates']
    return bool(cells) and all(c['profile']['objects']['manifest']['backend'] in SUPPORTED for c in cells)


def dispatch(a):
    receipt = check_assets()
    if a.command == 'doctor':
        emit(dict(status='ready', scope=SCOPE, assets=receipt, runtime=check_runtime()))
        return 0
    if a.command == 'example':
        with a.filename.open('xb') as f:
            f.write((HOME/'sim/profile_demo/example_user_detector.py').read_bytes())
        emit(dict(status='written', file=str(a.filename)))
        return 0

    from .sim.profile_demo import study
    if a.command == 'verify':
        folder = a.folder.resolve()
        approved = study.load(folder/'plan.json')
        if not validate_scope(approved):
            return unsupported('Verification requires a completed water-delivery study.')
        report = study.verify(folder)
    else:
        brief = a.brief if a.brief_file is None else a.brief_file.read_text(encoding='utf-8-sig').rstrip('\r\n')
        if a.service in ('quality','handoff') or study.ROBOT.search(study.normalize(brief)):
            return unsupported('This distribution supports water delivery only. Robot and quality models are unavailable.')
        req = dict(brief=brief, service=a.service, capacity_m3=a.capacity_m3, demand_lps=a.demand_lps,
                   jobs=None, delay_generation=None, hold_s=None, seed=None, threshold=a.threshold,
                   alternatives=a.alternatives, layout=a.layout)
        if not all(x is None or math.isfinite(x) for x in (a.capacity_m3, a.demand_lps, a.threshold)):
            raise ValueError('Enter only finite numbers.')
        plan = study.plan(req)
        if plan['status'] == 'ready' and not validate_scope(plan):
            return unsupported('Unsupported backend.')
        if plan['status'] == 'needs_input' and 'choices' in plan:
            plan = dict(plan, question='Do you want to evaluate water delivery? Use --service delivery.',
                        choices=['delivery'])
        if a.command == 'plan' or plan['status'] != 'ready':
            filename = a.output
            if a.command == 'evaluate':
                filename.mkdir(parents=True, exist_ok=False)
                filename = filename/'plan.json'
            else:
                filename.parent.mkdir(parents=True, exist_ok=True)
            study.put(filename, plan)
            report = {k:v for k,v in plan.items() if k not in ('request','candidates')}
            report['file'] = str(filename)
            if plan['status'] == 'ready':
                report['candidates'] = [{k:v for k,v in cell.items() if k!='profile'} for cell in plan['candidates']]
        else:
            check_runtime()
            if a.detector_python is not None and not a.detector_python.is_file():
                raise ValueError('The requested detector interpreter does not exist.')
            report = study.evaluate(req, a.detector, a.output, normal=a.normal_control,
                                    timeout=a.timeout, python=a.detector_python)
    emit(report)
    return {'needs_input':3, 'unsupported':4, 'incomplete':5}.get(report['status'], 0)


def main(argv=None):
    args = args_for(argv)
    try:
        return dispatch(args)
    except (OSError, ValueError, RuntimeError, ImportError, TypeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(status='error', error=str(exc), scope=SCOPE), ensure_ascii=True), file=sys.stderr)
        return 2
