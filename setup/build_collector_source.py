"""Generate a dedicated S1 collector variant without touching earlier builds or archives."""
from pathlib import Path
import argparse
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'outputs/s1_release_20261221/trial01/short/build/plant_gc'
SOURCE = ROOT/'plc/collector/StartupCollector.st'
ORIGINAL = '9f6511b6bb9a935f3dec9c1c6a092af9f17e4ec922138ed746ae6b14b43312c3'
CONSTANTS = 'ab0e9aafd5992b1c273f80f4c354b0f6e16141a3ca4f048c4309c74dbb0ff0ed'
INS = ['Active','Indexed','Home','Up','High','Available','Low','Fault','Quiet','Echo','Clear']
OUTS = {15:'Phase',27:'Move',28:'Dose',29:'Drain',30:'Permit',31:'Failure',
        43:'Destination',44:'CupDoses',45:'Blocked',46:'Age',47:'Echo'}
CALL = """    C_Valid := C_inEcho = W_Req AND C_inActive = 1 AND C_inIndexed <= 1 AND C_inHome <= 1
        AND C_inUp <= 1 AND C_inHigh <= 1 AND C_inAvailable <= 1 AND C_inLow <= 1
        AND C_inFault <= 1 AND C_inQuiet <= 1 AND C_inClear <= 1;
    C_Collector(Enabled := C_inActive <> 0, Valid := C_Valid,
      AtFill := C_inIndexed = 1, AtHome := C_inHome = 1, Raised := C_inUp = 1,
      CupHigh := C_inHigh = 1, WasteFree := C_inAvailable = 1,
      CupLow := C_inLow = 1, PumpFault := C_inFault = 1,
      HeadQuiet := C_inQuiet = 1, StationFree := C_inClear = 1 AND NOT FB.CFeed AND NOT FB.CNozzle,
      ProductionOK := W_LineOpen1 AND W_LineOpen2 AND W_X[14] >= 1.99775 AND NOT W_L2.Overflow,
      Held := W_PHold OR W_FaultCode <> 0, HeadState := W_GB2.State, TotalKg := W_X[16]);
    C_Allow := C_Collector.Permit AND C_Valid AND C_inHome = 1 AND C_inIndexed = 0;
    C_Dry := FB.CFeed AND C_Allow;
    C_Fill := C_Dry OR C_Collector.Dose;
"""


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(text,fb):
    def one(a,b):
        nonlocal text
        if text.count(a)!=1:
            raise ValueError('Plant anchor changed '+a[:65])
        text=text.replace(a,b)
    fields=['  C_Collector : StartupCollector;', '  C_Valid, C_Allow, C_Dry, C_Fill : BOOL;']
    for off,name in enumerate(INS,605):
        fields.append(f'  C_in{name} AT %IW{off} : UINT;')
    packed=[]
    for offset,name in OUTS.items():
        fields.append(f'  C_out{name} AT %QW{400+offset} : UINT;')
        conv='BOOL_TO_UINT' if name in ('Dose','Drain','Permit') else 'INT_TO_UINT'
        value=f'{conv}(C_Collector.{name})' if name!='Echo' else 'C_inEcho'
        packed.append(f'    C_out{name} := {value};')
    token='PROGRAM PlantControl\nVAR\n'
    one(token,fb.rstrip()+'\n\n'+token+'\n'.join(fields)+'\n')
    # Hold upstream transfers as well as the filler while the cup owns the station.
    one('    FB.Step(Tick := Tick,','    IF C_Allow THEN\n    FB.Step(Tick := Tick,')
    one('    SPermit[27] := FB.CDeparture;', '''    END_IF;
    IF NOT C_Allow THEN
      SPermit[25] := FALSE; SPermit[26] := FALSE; SAvailArr[27] := FALSE;
    END_IF;
    SPermit[27] := C_Allow AND FB.CDeparture;''')
    key='  FCmd_2 := BOOL_TO_UINT(FB.CClamp)'
    one(key,'  IF C_Allow THEN\n  '+key.strip())
    one('  FFiltered_2 :=','  ELSE FCmd_2 := 0; END_IF;\n  FFiltered_2 :=')
    anchor='    W_GB2(Request := FB.CFeed,'
    one(anchor,CALL+'    W_GB2(Request := C_Fill,')
    one('      PStopWetHeld := W_PHeld1 <> 0 AND W_PHeld2 <> 0;',
        '''      PStopWetHeld := W_PHeld1 <> 0 AND W_PHeld2 <> 0 AND
        (C_Collector.Phase = 0 OR (C_inHome = 1 AND C_inQuiet = 1 AND NOT C_Collector.Drain
          AND (C_Collector.Phase = 6 OR C_Collector.Phase = 7)));''')
    one('  W_AllDone := BOOL_TO_UINT(W_DoneNow);','''  IF W_SafeLatched = 0 THEN
'''+ '\n'.join(packed) +'''
    IF C_Dry THEN C_outDestination := 2; END_IF;
  ELSE
    C_Allow := FALSE; C_outPhase := 9; C_outFailure := 16; C_outDestination := 0;
    C_outDose := 0; C_outDrain := 0; C_outPermit := 0; C_outMove := 0; C_outEcho := C_inEcho;
  END_IF;
  W_AllDone := BOOL_TO_UINT(W_DoneNow);''')
    for bank in ['IW','QW']:
        ids=re.findall(r'AT %'+bank+r'(\d+)\b',text)
        if len(ids)!=len(set(ids)):
            raise ValueError('Overlapping '+bank)
    return text


def build(directory):
    directory=directory.resolve()
    if not directory.is_relative_to(ROOT/'outputs') or directory.exists():
        raise ValueError('Fresh output under outputs required')
    if sha(BASE/'PlantControl.st')!=ORIGINAL or sha(BASE/'plan_constants.json')!=CONSTANTS:
        raise ValueError('Historical plant source or plan drift')
    source=generate((BASE/'PlantControl.st').read_text(),SOURCE.read_text(encoding='utf8'))
    out=directory/'plant_gc'
    out.mkdir(parents=True)
    (out/'PlantControl.st').write_text(source,encoding='utf8',newline='\n')
    doc=json.loads((BASE/'plan_constants.json').read_bytes())
    doc['program_sha256']=sha(out/'PlantControl.st')
    doc['base_program_sha256']=ORIGINAL
    doc['gate_c_dose_coupling']['request']='A dry feed, B mutually exclusive collector or parked and permitted package'
    doc['collector']=dict(version=1,source=sha(SOURCE),generator=sha(Path(__file__)),inputs=INS,outputs=OUTS,
                          historical_constants=CONSTANTS,whole_testbed_qualified=False)
    (out/'plan_constants.json').write_text(json.dumps(doc,indent=2)+'\n',encoding='utf8',newline='\n')
    print(doc['program_sha256'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    build(p.parse_args().directory)
