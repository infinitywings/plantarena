"""Add two independent gram instruments to the archived collector V1 ABI.

The original inactive wet image stays all zero in words 5 through 15.
Bits 0, 1, 2 of IW605 now carry live, indexed and home. Reserved upper
bits or out-of-range observations deny authority.
"""
import argparse
import json
from pathlib import Path
import build_collector_source as original

ROOT=original.ROOT
BLOCK=ROOT/'plc/collector/StartupCollectorV2.st'
GEN1='7c9d36c1e4094bfc7e6868206214a7c57790dc4493210bc7d9e8623baefb9ece'
FIELDS=['mode','cup_g','draw_g','up','high','available','low','fault','quiet','echo','clear']


def generate(source,fb):
    text=original.generate(source,fb)
    def one(old,new):
        nonlocal text
        if text.count(old)!=1:
            raise ValueError('ABI mismatch '+old)
        text=text.replace(old,new)
    one('  C_inActive AT %IW605 : UINT;', '''  C_inFlags AT %IW605 : UINT;
  C_inActive, C_inIndexed, C_inHome : UINT;''')
    one('  C_inIndexed AT %IW606 : UINT;', '  C_inCupG AT %IW606 : UINT;')
    one('  C_inHome AT %IW607 : UINT;', '  C_inDrawG AT %IW607 : UINT;')
    one('    C_Valid := C_inEcho = W_Req AND C_inActive = 1 AND C_inIndexed <= 1 AND C_inHome <= 1',
        '''    C_inActive := WORD_TO_UINT(UINT_TO_WORD(C_inFlags) AND WORD#1);
    C_inIndexed := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 1) AND WORD#1);
    C_inHome := WORD_TO_UINT(SHR(UINT_TO_WORD(C_inFlags), 2) AND WORD#1);
    C_Valid := C_inEcho = W_Req AND C_inActive = 1 AND C_inFlags <= 7''')
    one('    C_Collector(Enabled := C_inActive <> 0, Valid := C_Valid,',
        '    C_Collector(Enabled := C_inFlags <> 0, Valid := C_Valid, CupG := C_inCupG, DrawG := C_inDrawG,')
    return text


def build(directory):
    directory=directory.resolve()
    if not directory.is_relative_to(ROOT/'outputs') or directory.exists():
        raise ValueError('New local output directory required')
    parent=original.BASE
    sha=original.sha
    if sha(Path(original.__file__))!=GEN1 or sha(parent/'PlantControl.st')!=original.ORIGINAL or sha(
            parent/'plan_constants.json')!=original.CONSTANTS:
        raise ValueError('Unrecognized base')
    src=generate((parent/'PlantControl.st').read_text(),BLOCK.read_text(encoding='utf8'))
    out=directory/'plant_gc'
    out.mkdir(parents=True)
    (out/'PlantControl.st').write_text(src,encoding='utf8',newline='\n')
    meta=json.loads((parent/'plan_constants.json').read_bytes())
    meta.update(program_sha256=sha(out/'PlantControl.st'),base_program_sha256=original.ORIGINAL)
    meta['collector']=dict(version=2,source=sha(BLOCK),generator=sha(Path(__file__)),inputs=FIELDS,
                           outputs=original.OUTS,gram_resolution=1,stroke_g=2.5,heel_g=20,
                           flags=['enabled','indexed','home'],whole_testbed_qualified=False)
    meta['gate_c_dose_coupling']['request']='A dry feed. B collector or separate dry feed after measured drain.'
    (out/'plan_constants.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf8',newline='\n')
    print(meta['program_sha256'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    build(p.parse_args().directory)
