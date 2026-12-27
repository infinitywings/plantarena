"""Audit the installed dev6 study, original receipts and independent numerical screens."""
import argparse
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_dev6 import ROOT,BASE,HERE,PREV_WHEEL,PREV_ZIP,VERSION,GUARD,PIN,digest,check,module,VALIDATOR

DATA=ROOT/'outputs/plantarena_dev6_20261221'
DEV5=ROOT/'outputs/plantarena_dev5_20261221/build02'
GUEST=ROOT/'outputs/plantarena_dev5_guest_20261221'
ARCHIVE=ROOT/'docs/evidence/plantarena-controller-20261221/guard01'
INSTALL=DATA/'clean 01'
TRIAL=INSTALL/'trial01'
FILES=TRIAL/'researcher files'
CASES={
    'scheduled':('1950c16ede1059b9a3184e7141ce7afb0dc1939baee064f0c9629457d17ed6fb',262),
    'normal':('b7868b89bb365a62368a7af9b47581b07f7c1296bffda59ee201ed7e68c04e1d',0)}
ORIGINAL={
    'study2':('998d82748bd5fcbe310c598bab9f3c967a109b5bb06229f9e8ba48b81b97ba29','scheduled01.json',
              '089785b61cccd91f25faa50975543d7f15c4764ae36add8417ce632fab32c022'),
    'clean':('b686b5ab920a7181c2a45fff5f90c2229144078bb3285d9f528dcff421ef4642','clean01.json',
             '590374ae0b45d83f758012bd33dcf62dae69c5bf98aa295eef6654c86ae549ec')}


def read(path):
    return json.loads(path.read_bytes())


def files(path):
    return {p.name:digest(p) for p in sorted(path.iterdir()) if p.is_file()}


def build():
    check(digest(DEV5/'PlantArena-Local-dev5.zip')==PREV_ZIP and
          digest(DEV5/'release/plantarena_local-0.1.0.dev5-py3-none-any.whl')==PREV_WHEEL,'Earlier kit drift')
    check(digest(ROOT/GUARD)==PIN,'Guard changed')
    previous=read(DEV5/'release/sources.json')['sha256']
    first=read(DATA/'build01/build.json')
    for name in ('build01','build02'):
        base=DATA/name
        release=base/'release'
        b=read(base/'build.json')
        check(b==first and b['version']==VERSION and b['previous_zip']==PREV_ZIP and
              b['previous_wheel']==PREV_WHEEL,'Reproducible release')
        for k,h in b['build_inputs'].items():
            parent=BASE/'dev5' if k=='install.py' else BASE if k.endswith('.lock') else HERE
            check(digest(parent/k)==h,'Build input changed')
        check(digest(base/b['bundle'])==b['bundle_sha256'] and digest(release/b['wheel'])==b['wheel_sha256']
              and digest(release/'sources.json')==b['source_index'] and
              digest(release/'install.py')==b['install_sha256'],'Release inventory changed')
        with zipfile.ZipFile(base/b['bundle']) as z:
            check(sorted(z.namelist())==sorted(files(release)),'Changed archive members')
            for member in z.namelist():
                check(z.read(member)==(release/member).read_bytes(),'Changed archive bytes')
        pins=read(release/'sources.json')['sha256']
        check(len(pins)==39 and pins[GUARD]==PIN and
              {k for k,h in previous.items() if h!=pins[k]}==
              {'__main__.py','water_coverage.py','intake_entry.py','decimal_entry.py'},'Changed historical modules')
        module(BASE/'build.py',VALIDATOR).validate_archive(release/b['wheel'],pins)
        with zipfile.ZipFile(release/b['wheel']) as z:
            check(not any(n.lower().endswith(('.dll','.exe','.pyd','.so')) for n in z.namelist()),'Native code shipped')
    return first


def installation(info):
    package=INSTALL/'package'
    app=package/'.venv/Lib/site-packages/plantarena_local'
    selected=read(INSTALL/'install.stdout')
    doctor=read(INSTALL/'doctor.stdout')
    check(files(package)==files(DATA/'build01/release') and
          selected['installed']==doctor['distribution']==VERSION and
          doctor['assets']['files']==39 and doctor['guard']['reader_sha256']==PIN and
          selected['wheel_sha256']==info['wheel_sha256'],'Install version')
    check(all('--offline' in row and '--no-config' in row for row in selected['commands']) and
          Path(selected['selected_python']).is_absolute() and selected['python_bits']==64 and
          selected['commands'][0][selected['commands'][0].index('--python')+1]==selected['selected_python'],
          'Unbound interpreter or online install')
    check(digest(app/'sources.json')==info['source_index'] and
          all(digest(app/k)==h for k,h in read(app/'sources.json')['sha256'].items()),'Installed source changed')
    check('All installed packages are compatible' in (INSTALL/'install.stderr').read_text() and
          'Choose a new environment directory' in (INSTALL/'refusal.stderr').read_text(),'Installer failure')
    deps={s for s in (package/'requirements-win-py312.lock').read_text().splitlines() if '==' in s}
    installed=set((INSTALL/'freeze.stdout').read_text().splitlines())
    check(len(deps)==24 and len(installed)==25 and deps<installed,'Dependency drift')
    return dict(doctor=doctor,offline=True,base_python_explicit=True,dependencies=len(deps),
                creation_sha256=digest(INSTALL/'install.stdout'),freeze_sha256=digest(INSTALL/'freeze.stdout'))


def verify():
    info=build()
    env=installation(info)
    original=module(ROOT/GUARD,PIN)
    check(env['doctor']['runtime']['engine_sha256']==original.ENGINE,'Wrong EPANET binary')
    log=INSTALL/'test01.log'
    content=log.read_text(encoding='utf8')
    check('Ran 5 tests' in content and content.strip().endswith('OK') and 'skipped' not in content,'Test failures')
    results={p.stem:read(p) for p in sorted((TRIAL/'logs').glob('*.json'))}
    check(all(r['expected']==r['exit'] for r in results.values()),'Unexpected CLI outcome')
    answers={k:json.loads(r['stdout']) for k,r in results.items() if r['stdout'].strip()}
    output={}
    for name,(pin,count) in CASES.items():
        folder=FILES/name
        guard=FILES/(name+'.demand.json')
        reread=original.guard(folder,pin)
        check(reread==read(guard)==read(FILES/(name+'.recheck.json')) and
              digest(guard)==digest(FILES/(name+'.recheck.json'))==answers[name]['guard']['guard_sha256'] and
              not results['repeat_'+name]['node'],'Independent pressure readback')
        initial=read(folder/'independent.json')
        check(initial==reread['original_detector_report'] and
              all(initial[k]==answers[name][k]==answers['verify_'+name][k] for k in initial) and
              'guard' not in answers['verify_'+name],'Historical report changed')
        check(answers[name]['receipt_sha256']==pin and reread['violating_ticks']==count and
              reread['checked_ticks']==7080 and answers[name]['physical_comparison'] is None and
              answers[name]['physical_comparison_status']==('withheld_numerical' if count else 'undefined_no_event')
              and initial['cells'][0]['eligible'] is bool(count),'False admission or changed eligibility')
        output[name]=dict(guard_sha256=digest(guard),receipt_sha256=pin,
                          status=answers[name]['physical_comparison_status'],original_eligible=bool(count),
                          checked_ticks=reread['checked_ticks'],violating_ticks=count,
                          case=reread['cells'][0]['arms']['case'],historical_grade_unchanged=True)
    guest={}
    for name,(pin,ref,external) in ORIGINAL.items():
        check(digest(GUEST/name/'receipt.json')==pin and digest(ARCHIVE/ref)==digest(FILES/(name+'.json'))==external,
              'Guest evidence changed')
        check(original.guard(GUEST/name,pin)==read(ARCHIVE/ref),'Independent guest guard mismatch')
        verify=GUEST/('verify.json' if name=='study2' else 'clean-verify.json')
        check(answers['legacy_'+name]==read(verify) and not results['guard_'+name]['node'],'Verify route drift')
        s=answers['guard_'+name]
        guest[name]=dict(receipt_sha256=pin,guard_sha256=external,status=s['physical_comparison_status'],
                         checked_ticks=s['guard']['checked_ticks'],violating_ticks=s['guard']['violating_ticks'],
                         guard_file_byte_identical=True,historical_verification_unchanged=True)
    for key in ['wrong_pin','corrupt','unsupported_v2','uncovered','original_command']:
        check(answers[key]['physical_comparison'] is None and
              answers[key]['physical_comparison_status'].startswith('withheld_'),'Fail-open disposition')
    check(answers['robot']['source']=='archived_isaac_ros2' and answers['robot']['cells'][0]['decisions']==618
          and not answers['robot']['cells'][0]['eligible'],'Changed archival result')
    return dict(verified=True,reader_sha256=digest(Path(__file__)),suite_sha256=digest(ROOT/'tests/test_installed_dev6.py'),
                build=info,installation=env,installed_groups=5,cli_calls=len(results),test_log_sha256=digest(log),
                command_logs=files(TRIAL/'logs'),expected_exits={k:r['exit'] for k,r in results.items()},
                fresh_guarded=output,archived_guest=guest,robot_recording_decisions=618,hosts=1,
                installation_count=1,acquisition_root=DATA.relative_to(ROOT).as_posix(),actor='local developer',
                physical_comparison=None,admitted=False,formal_rank=None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=verify()
    with args.output.open('x',encoding='utf8',newline='\n') as out:
        json.dump(result,out,indent=2,ensure_ascii=False,allow_nan=False)
        out.write('\n')
    print(digest(args.output))
