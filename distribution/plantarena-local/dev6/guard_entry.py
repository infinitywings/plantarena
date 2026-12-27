"""PlantArena Local dev6 numerical notice and signed-input guard."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import decimal_entry as decimal, intake_entry as legacy, entry

VERSION='0.1.0.dev6'
V3='plantarena.intake.water.v3'
ADAPTER='water.epanet_level_guard@0.3.0'
GUARD='setup/check_guarded_demand.py'
PIN='bb49d41c45be1907c2acda923f0d4362ed06485c1281a99830105a410840cb7b'
WARNING=('Water delivery estimates from EPANET 2.2 may be physically invalid. '
         'A verified detector report alone cannot establish water loss. '
         'This model does not assess chemistry or water quality.')
NOTICES={
    'withheld':'Pressure and delivered flow disagree. Withhold physical comparisons.',
    'within_tolerance':'The pressure check passed. Physical qualification still requires separate evidence.',
    'unsupported':'No applicable numerical screen. Withhold physical comparisons.',
    'invalid_evidence':'The numerical check could not verify this evidence. Withhold physical comparisons.',
    'unavailable':'Evaluation did not produce a complete study. No physical comparison is available.',
}


def notice(state,**fields):
    status={'withheld':'withheld_numerical','unsupported':'withheld_unsupported',
            'invalid_evidence':'withheld_invalid','unavailable':'unavailable',
            'within_tolerance':'requires_separate_physical_review'}[state]
    return dict(physical_comparison_status=status,physical_comparison=None,warning=NOTICES[state]+' '+WARNING,
                **fields)


def release_info():
    index,assets=legacy.release_info()
    legacy.require(index['version']==VERSION and index['sha256'].get(GUARD)==PIN,
                   'Unexpected installed release or numerical reader')
    return index,assets


def doctor():
    _,assets=release_info()
    return dict(warning=WARNING,status='ready',distribution=VERSION,scope=legacy.SCOPE,assets=assets,
                runtime=entry.check_runtime(),live_robot=False,archived_robot=True,
                coverage='historical guarded water studies only',
                guard=dict(version='plantarena.dev5.guarded_demand.v1',reader_sha256=PIN,
                           command='guard STUDY --receipt-sha256 PIN --output NEW_FILE',
                           automatically_screened='decimal evaluate with the guarded v3 profile',
                           tolerance_m3_s=1e-6,physical_comparison=None,
                           verify_scope='Original software result only. Run guard for pressure consistency.'))


def invalid(reason):
    return dict(status='invalid_evidence',verified_original=False,admitted=False,formal_rank=None,
                physical_comparison=None,detail=str(reason))


def write(path,report):
    with path.open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,indent=2,allow_nan=False)
        f.write('\n')


def screen(folder,pin,target,external):
    from .sim.profile_demo import study_fairness as reader
    folder=folder.resolve(strict=True)
    target=target.resolve()
    legacy.require(not target.is_relative_to(folder) and not target.exists() and target.parent.is_dir(),
                   'Write the guard to a fresh file outside the input directory.')
    try:
        receipt=legacy.pin(folder/'receipt.json',pin)
        header=reader.read(folder/'intake.json')
        if header.get('version')!=V3 or header.get('layout')!='level-guard':
            state='unsupported'
            result=dict(status=state,scope='Requires decimal water v3 on the level-guard layout.',
                        verified_original=False,receipt_sha256=receipt,physical_comparison=None,
                        admitted=False,formal_rank=None)
            write(target,result)
            code=4
        else:
            # Run the byte-identical checkout reader under a fresh isolated
            # interpreter. It resolves its pinned sim/ imports inside the wheel.
            cmd=[sys.executable,'-I','-B',str(entry.HOME/GUARD),str(folder),'--receipt-sha256',receipt,
                 '--output',str(target)]
            cp=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=300)
            code=cp.returncode
            legacy.require(code in (0,2,5) and target.is_file(),'External numerical reader did not complete.')
            result=reader.read(target)
            state={0:'within_tolerance',2:'invalid_evidence',5:'withheld'}[code]
            if code==2:
                legacy.require(result['status']==state and result['verified_original'] is False,
                               'Invalid refusal')
            else:
                legacy.require(result['reader_sha256']==PIN and result['numerical_status']==state and
                               result['receipt_sha256']==receipt and result['verified_original'] is True and
                               result['physical_comparison'] is None and result['admitted'] is False and
                               result['formal_rank'] is None and (result['violating_ticks']==0)==(code==0) and
                               result['original_report_sha256']==legacy.pin(folder/'independent.json',None) and
                               reader.identity(result['original_detector_report'])==
                               reader.identity(reader.read(folder/'independent.json')),
                               'Guard did not preserve the original evidence.')
        legacy.pin(folder/'receipt.json',receipt)
    except Exception as error:
        if target.exists():
            raise
        result=invalid(error)
        write(target,result)
        state,code='invalid_evidence',2
    numerical=dict(status=state,guard_file=str(target),guard_sha256=legacy.pin(target,None),
                   receipt_source='external' if external else 'fresh_local_run',
                   verified_original=result['verified_original'],checked_ticks=result.get('checked_ticks'),
                   violating_ticks=result.get('violating_ticks'),details=result.get('detail'),
                   event_recall=None,formal_rank=None,admitted=False)
    if state=='within_tolerance' and all(not row['original_event'] for row in result['cells']):
        numerical['event_status']='undefined_no_event'
        info=notice(state,guard=numerical)
        info['physical_comparison_status']='undefined_no_event'
        return info,code
    return notice(state,guard=numerical),code


def run_guard(argv):
    parser=argparse.ArgumentParser(prog='plantarena-local guard',allow_abbrev=False,
                                   description='Offline check for decimal water v3 guarded evidence. '+WARNING)
    parser.add_argument('study',type=Path)
    parser.add_argument('--receipt-sha256',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    release_info()
    response,code=screen(args.study,args.receipt_sha256,args.output,True)
    response.update(status=response['guard']['status'],formal_rank=None,admitted=False)
    return response,code


def evaluate(argv):
    is_decimal=argv[0]=='decimal'
    args=decimal.cli(argv[1:]) if is_decimal else legacy.parser().parse_args(argv)
    index,_=release_info()
    target=args.output.resolve()
    sidecar=target.with_name(target.name+'.demand.json')
    if is_decimal:
        legacy.require(not sidecar.exists() and not sidecar.is_symlink(),
                       'A guard report already exists. Choose a new study path.')
        report=decimal.dispatch(args)
    else:
        report=legacy.prepare_or_run(args,index)
    code={'needs_input':3,'unsupported':4,'incomplete':5}.get(report['status'],0)
    if report.get('domain')=='robot' or report.get('source')=='archived_isaac_ros2':
        return report,code
    if code:
        return {**notice('unavailable'),**report},code
    legacy.require(report['status']=='verified','Unexpected acquisition status')
    if not is_decimal:
        return {**notice('unsupported'),**report},code
    info,guard_code=screen(target,report['receipt_sha256'],sidecar,False)
    # Preserve the existing detector response and its historical grade. A
    # separate exit code differentiates a numerical refusal from an error.
    return {**info,**report},guard_code


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv in (['-h'],['--help']):
        print(WARNING)
        print('For an independent numerical screen use plantarena-local guard --help.\n')
    try:
        if argv==['doctor']:
            result,code=doctor(),0
        elif argv[:1]==['guard']:
            result,code=run_guard(argv[1:])
        elif argv[:1]==['evaluate'] or argv[:2]==['decimal','evaluate']:
            result,code=evaluate(argv)
        else:
            # Original verify, coverage, plan and example dispatch remain intact.
            return decimal.main(argv)
        entry.emit(result)
        return code
    except legacy.Unsupported as error:
        entry.emit(dict(status='unsupported',reason=str(error),physical_comparison=None,formal_rank=None))
        return 4
    except (ValueError,KeyError,TypeError,OSError,RuntimeError,OverflowError,ArithmeticError,
            IndexError,ImportError,AttributeError,subprocess.SubprocessError) as error:
        print(json.dumps(dict(**notice('invalid_evidence'),status='error',error=str(error),
                              formal_rank=None,admitted=False)),file=sys.stderr)
        return 2
