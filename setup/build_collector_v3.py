"""Generate the isolated V3 collector with planned-stop-compatible permission."""
from pathlib import Path
import argparse
import json
import build_collector_v2 as metered

ROOT=metered.ROOT
BLOCK=ROOT/'plc/collector/StartupCollectorV3.st'
C2='e202162cb73d2882ffdb489ea25faf7411d10ee88b2fb9061ed8d2bd3c757010'
PREVIOUS='c42fda5fe60c0a325a9052a238576184af3c4cea8f032f1995e30b1a1b3800c4'


def generate(source,block):
    text=metered.generate(source,block)
    def one(a,b):
        nonlocal text
        if text.count(a)!=1:
            raise ValueError('Dry/wet integration anchor '+a)
        text=text.replace(a,b)
    one('    C_Valid := C_inEcho = W_Req AND C_inActive = 1 AND C_inFlags <= 7',
        '    C_Valid := W_FaultCode = 0 AND NOT W_L1.Overflow AND NOT W_L2.Overflow AND C_inEcho = W_Req AND C_inActive = 1 AND C_inFlags <= 7')
    one('Held := W_PHold OR W_FaultCode <> 0,','Held := W_PHold,')
    one('    IF C_Dry THEN C_outDestination := 2; END_IF;',
        '''    (* Head state is observed after arbitration. A waiting request
       owns no liquid. Preserve a package destination while the valve settles.
       A separate identity witness must verify its actual physical support. *)
    IF C_Allow AND (W_GB2.State = 2 OR W_GB2.State = 4) THEN C_outDestination := 2; END_IF;''')
    return text


def build(directory):
    original=metered.original
    sha=original.sha
    if sha(Path(metered.__file__))!=C2 or sha(Path(original.__file__))!=metered.GEN1:
        raise ValueError('Generator drift')
    if not directory.resolve().is_relative_to(ROOT/'outputs') or directory.exists():
        raise ValueError('Supply a fresh build directory')
    parent=ROOT/'outputs/plantarena_plc_20261221/build02/plant_gc'
    if sha(parent/'PlantControl.st')!=PREVIOUS or sha(original.BASE/'PlantControl.st')!=original.ORIGINAL:
        raise ValueError('Unrecognized ST')
    old=(original.BASE/'PlantControl.st').read_text()
    if metered.generate(old,metered.BLOCK.read_text(encoding='utf8'))!=(parent/'PlantControl.st').read_text():
        raise ValueError('V2 source generation changed')
    text=generate(old,BLOCK.read_text(encoding='utf8'))
    metadata=json.loads((parent/'plan_constants.json').read_bytes())
    if sha(parent/'plan_constants.json')!='07d11b8a2ac9e88f452e3bc58fcc29f1a2f762ebab7acd15bee17c0be1d3757f' or metadata['program_sha256']!=PREVIOUS:
        raise ValueError('Prior constants')
    out=directory/'plant_gc'
    out.mkdir(parents=True)
    src=out/'PlantControl.st'
    src.write_text(text,encoding='utf8',newline='\n')
    metadata.update(program_sha256=sha(src),base_program_sha256=PREVIOUS)
    metadata['collector'].update(version=3,source=sha(BLOCK),generator=sha(Path(__file__)),
        permission='Parked and drained clearance. Dry W5 owns new admissions. Retain existing station work through stop.',
        original_v2_program=PREVIOUS)
    (out/'plan_constants.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf8',newline='\n')
    print(metadata['program_sha256'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    build(parser.parse_args().directory)
