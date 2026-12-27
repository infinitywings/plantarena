"""Generate isolated evaluator-only origin channels for the historical H-fix dual build.

Only the generated copies have nC=3. Load them in a fresh compiler process
without the original project packages. This tool never invokes a compiler.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Original dual_build_v2 manifest f7f86e2d63591464638d5136c82430d5556af38b0fc3af0b7e0199d91fce73ce.
# Dict order preserves that build's local load order after the external libraries.
PINS = {
    "CPSProcess.mo": "f1fabee387715e600de92665256181f6e57e23c1dbc6a4d3001b02117665e8c5",
    "CPSWetMaterial.mo": "306062a543a99f13e41916844a95651d4b893a6a75c41d696e94d12fda110917",
    "CPSTraceVessels.mo": "65084261d297e59c9bd0c8a30c55a9ac065abd2745e11e4efc8da7ff2a928996",
    "CPSTraceMachines.mo": "27b0f212a8ee4b77289ca9b9a2f450cf2b7b1ee4937f317cb832f37633d8f25b",
    "CPSWetPump.mo": "76158e680cabe36d449da014ccd8a582a4a9470f8aca8667b8ec9d4828033aeb",
    "CPSWetProduction.mo": "3b544a0a1dd6471cc0471ca4ec843a39bdd66c357ef9b4f4263b75edb0d85d48",
    "CPSWetBuildings.mo": "8200694e444078bd8491b7164362d6e1c9f776feb24807f4beae26ab28d665b1",
    "CPSNativeIO.mo": "959c766e310c69487dc7c27d1799e8a4f0a8ddb7e3f2303e04e446cf1f0a50a0",
    "CPSWetDiagnostics.mo": "518fa948052256b42005ca72baaf734ac5da489b7d1c00e7d41c57efe8f465e7",
    "CPSNativeLine.mo": "065d658f8897c0b70b9bbcdd728559854a62a793abc6f0925cb00e7c065f9b75",
    "CPSWetSmoothCheck.mo": "a727d7e04533ac35d6d1a7c14718f439a4d6c59a7d878466018d1008a51be9bb",
    "CPSWetThermal.mo": "5ae93936e2f8c5fe8ca733a3380718061bd539e28f855cc236c56c5a8d0781b8",
    "CPSWetSmoothFriction.mo": "f5e83dcd8da62e63efa09b8935849986f36c0e9d09e25aff2b6e190864cf9156",
    "CPSWetThermalSLM.mo": "8aa13ffa58558e753cf81d61852e096a50313fa7cce2e507a367b6a01f307e07",
    "CPSWetHFix.mo": "bdb721cceb185c7206a98b77be14678ff87900d2588bfe2d4d90d3693c007f4a"
}
SUPPLY = ('raw','suction','pump','header','bypass')
METERED = ('waterFeed','stockFeed','toReactor','toBuffer','toReceiver','toWaste','fillA','fillB')
LINE = ('mix1','mix2','suction','recirculation','circulation','equalizer','reactor','buffer','receiver','waste') + METERED
STORES = tuple(f'{s}.{x}' for s in ('water','stock') for x in SUPPLY) + tuple(
    f'line[{i}].{x}' for i in (1,2) for x in LINE)
OUTLETS = ('water.bypass','stock.bypass') + tuple(f'line[{i}].{x}' for i in (1,2) for x in METERED)
HEADS = tuple(x for x in OUTLETS if x.endswith(('.fillA','.fillB')))
TOP = 'CPSOriginHFix.mo'
MANIFEST = 'origin_manifest.json'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def path_for(name):
    if name == 'CPSProcess.mo':
        return Path('models/processnet')/name
    base = Path('models/materialflow')
    return (base/'vendor' if name.startswith('CPSTrace') else base)/name


def replace(text, old, new, expected=1):
    check(text.count(old) == expected, 'Unexpected anchor multiplicity for '+old)
    return text.replace(old, new)


def after(text, anchor, extra):
    return replace(text, anchor, anchor+'\n'+extra)


def meter(text):
    text = after(text, '    output Real mass=retained.mass,tracerMass=retained.tracerMass,energy=retained.energy;',
                 '''    output Real originMass[2](each unit="kg")=retained.originMass;
    output Real transferredOrigin[2](each unit="kg",each start=0,each fixed=true,each nominal=0.01);''')
    return after(text, '    der(transferredTracer)=noEvent(massFlow*actualStream(check.port_b.C_outflow[1]));',
                 '''    for j in 1:2 loop
      der(transferredOrigin[j])=noEvent(massFlow*actualStream(check.port_b.C_outflow[j+1]));
    end for;''')


def production(text):
    text = meter(text)
    text = after(text, '    output Real mass=stock.m,tracerMass=stock.mC[1],energy=stock.U;',
                 '    output Real originMass[2](each unit="kg")=stock.mC[2:3];')
    text = after(text, '    Modelica.Blocks.Interfaces.RealOutput tracerMass=sum(pipe.mCs[:,1]);',
                 '    Modelica.Blocks.Interfaces.RealOutput originMass[2](each unit="kg")={sum(pipe.mCs[:,j]) for j in 2:3};')
    text = after(text, '        pipe.Cs[i,1]=initialFraction;', '        pipe.Cs[i,2:3]=zeros(2);')
    # The suction volume is conditional. Mirror the existing connector pattern
    # instead of directly referencing the absent component when disabled.
    text = after(text, '    output Real mass=observed[1],tracerMass=observed[2],energy=observed[3],mechanicalExchange=observed[4];',
                 '    output Real originMass[2](each unit="kg")=observed[5:6];')
    text = replace(text, 'RealOutput observed[4];', 'RealOutput observed[6];')
    text = replace(text, 'Constant absent[4]', 'Constant absent[6]')
    text = replace(text, '    for i in 1:4 loop\n      connect(absent[i].y,observed[i]);',
                   '    connect(stored.originMass,observed[5:6]);\n    for i in 1:6 loop\n      connect(absent[i].y,observed[i]);')
    text = after(text, '    output Real mass=pump.m,tracerMass=pump.mC[1],energy=pump.U;',
                 '    output Real originMass[2](each unit="kg")=pump.mC[2:3];')
    # Zero-length array keeps every pre-existing instance at two raw ports.
    text = after(text, '  model SharedSupply', '''    parameter Integer nRecovery(min=0,max=1)=0 "Additional measured liquid inlet";
    Modelica.Fluid.Interfaces.FluidPort_a recovery[nRecovery](redeclare each package Medium=Medium);''')
    text = replace(text, '    Inventory raw(nPorts=2,', '    Inventory raw(nPorts=2+nRecovery,')
    return after(text, '    connect(bypass.outlet,raw.ports[2]);bypass.command=1;', '''    for j in 1:nRecovery loop
      connect(recovery[j],raw.ports[2+j]);
    end for;''')


def thermal(text):
    text = replace(text, 'each C={0},each nPorts=1', 'each C={0,0,0},each nPorts=1')
    text = after(text, '    parameter Integer nLines(min=1,max=2)=1;',
                 '    parameter Boolean recoveryLoads=false "Enable only on RecoveryDual" annotation(Evaluate=true);')
    text = replace(text, 'ThermalCircuit cold(exposeLoads=true,',
                   'ThermalCircuit cold(nBranches=if recoveryLoads then 5 else 3,exposeLoads=true,')
    idle = '''    for k in nLines+1:3 loop
      // Unused third utility branch (and second when one line): valve shut, no load wetted.
      hot.branchCommand[k]=0;cold.branchCommand[k]=0;hot.wettedFraction[k]=0;cold.wettedFraction[k]=0;
      connect(hot.loadPort[k],idleHot[k].port);connect(cold.loadPort[k],idleCold[k].port);
    end for;
    hot.loadTemperature=fill(298.15,3);cold.loadTemperature=fill(298.15,3);'''
    # Keep the nested component connections in the same equation scope.
    return replace(text, idle, '''    for k in nLines+1:(if recoveryLoads then 2 else 3) loop
      hot.branchCommand[k]=0;cold.branchCommand[k]=0;hot.wettedFraction[k]=0;cold.wettedFraction[k]=0;
      connect(hot.loadPort[k],idleHot[k].port);connect(cold.loadPort[k],idleCold[k].port);
    end for;
    hot.loadTemperature=fill(298.15,3);cold.loadTemperature=fill(298.15,cold.nBranches);''')


def shadow(name, raw):
    check(sha(raw)==PINS[name], 'Original bytes changed: '+name)
    crlf = b'\r\n' in raw
    s = raw.decode('utf-8').replace('\r\n','\n')
    initializers = {'CPSWetMaterial.mo':2, 'CPSWetProduction.mo':3, 'CPSWetBuildings.mo':1, 'CPSWetSmoothCheck.mo':1}
    if name in initializers:
        s = replace(s, 'C_start={initialFraction}', 'C_start={initialFraction,0,0}', initializers[name])
    if name == 'CPSWetMaterial.mo':
        s = replace(s, 'extraPropertiesNames={"passive_T"}, C_nominal={1e-6}',
                    'extraPropertiesNames={"passive_T","origin_1","origin_2"}, C_nominal={1e-6,1,1}')
        s = after(s,'    output Real tracerMass(unit="kg")=stock.mC[1];',
                  '    output Real originMass[2](each unit="kg")=stock.mC[2:3];')
        s = after(s,'    output Real tracerMass(unit="kg")=sum(pipe.mCs[:,1]);',
                  '    output Real originMass[2](each unit="kg")={sum(pipe.mCs[:,j]) for j in 2:3};')
    if name == 'CPSWetProduction.mo':
        s = production(s)
    if name == 'CPSWetThermal.mo':
        s = thermal(s)
    if name == 'CPSWetDiagnostics.mo':
        for original in ('0','2e-6'):
            s = replace(s,'C={'+original+'});','C={'+original+',0,0});')
    if name == 'CPSWetBuildings.mo':
        s = replace(s, 'final C_nominal={1e-6}', 'final C_nominal={1e-6,1,1}')
        s = after(s, '    output Real storedMass=vol.m,storedTracer=vol.mC[1],storedEnergy=vol.U;',
                  '    output Real storedOrigin[2](each unit="kg")=vol.mC[2:3];')
    if name in ('CPSWetBuildings.mo','CPSWetSmoothCheck.mo'):
        s = after(s, '    output Real mass=mover.storedMass,tracerMass=mover.storedTracer,energy=mover.storedEnergy;',
                  '    output Real originMass[2](each unit="kg")=mover.storedOrigin;')
    if name == 'CPSWetSmoothCheck.mo':
        s = meter(s)
    if name == 'CPSWetPump.mo':
        # Non-H-fix diagnostic pump still publishes a vector on the same fluid ports.
        s = after(s,'    output Real mass=m,tracerMass=mC,energy=U;',
                  '    output Real originMass[2](each unit="kg",each start=0,each fixed=true);')
        s = replace(s,'    inlet.C_outflow={mC/m};outlet.C_outflow={mC/m};',
                    '''    inlet.C_outflow={mC/m,originMass[1]/m,originMass[2]/m};
    outlet.C_outflow={mC/m,originMass[1]/m,originMass[2]/m};
    for j in 1:2 loop
      der(originMass[j])=noEvent(inlet.m_flow*actualStream(inlet.C_outflow[j+1])
        +outlet.m_flow*actualStream(outlet.C_outflow[j+1]));
    end for;''')
        s = after(s, '    output Real mass=core.mass,tracerMass=core.tracerMass,energy=core.energy,work=core.work;',
                  '    output Real originMass[2](each unit="kg")=core.originMass;')
    return (s.replace('\n','\r\n') if crlf else s).encode('utf-8')

def harness():
    stock = '+\n        '.join(k+'.originMass[j]' for k in STORES)
    heads = '+\n        '.join(k+'.transferredOrigin[j]' for k in HEADS)
    return ('''within ;
package CPSOriginHFix "Isolated H-fix shadow. All origin reports are private evaluator data."
  partial model Accounting
    extends CPSWetHFix.DualFillingLineInputSLT(stock(final nRecovery=1));
    output Real storedOrigin[2](each unit="kg");
    output Real exportedOrigin[2](each unit="kg");
    output Real originResidual[2](each unit="kg");
    output Real admittedOrigin[2](each unit="kg",each start=0,each fixed=true,each nominal=0.01);
    output Real admittedMass(unit="kg",start=0,fixed=true);
    output Real admittedTracer(unit="kg",start=0,fixed=true,nominal=1e-6);
    output Real admittedEnthalpy(unit="J",start=0,fixed=true,nominal=1e5);
    output Real reverseMass(unit="kg",start=0,fixed=true);
    output Real admissionFlow(unit="kg/s")=stock.recovery[1].m_flow;
  equation
    der(admittedMass)=admissionFlow;
    der(reverseMass)=noEvent(max(-admissionFlow,0));
    der(admittedTracer)=noEvent(admissionFlow*actualStream(stock.recovery[1].C_outflow[1]));
    der(admittedEnthalpy)=noEvent(admissionFlow*actualStream(stock.recovery[1].h_outflow));
    for j in 1:2 loop
      der(admittedOrigin[j])=noEvent(admissionFlow*actualStream(stock.recovery[1].C_outflow[j+1]));
      storedOrigin[j]=
        '''+stock+''';
      exportedOrigin[j]=
        '''+heads+''';
      originResidual[j]=storedOrigin[j]+exportedOrigin[j]-admittedOrigin[j];
    end for;
  end Accounting;

  model OpenDual "Connect a finite recovery line at recovery. Positive into S102."
    extends Accounting;
    Modelica.Fluid.Interfaces.FluidPort_a recovery(redeclare package Medium=CPSWetMaterial.Medium);
  equation
    connect(recovery,stock.recovery[1]);
  end OpenDual;

  model ClosedDual "Zero inflow through the third S102 port, with both origin inventories initially zero"
    extends Accounting(final recoveryLoads=false);
    Modelica.Fluid.Sources.MassFlowSource_T seal(redeclare package Medium=CPSWetMaterial.Medium,
      nPorts=1,m_flow=0,T=298.15,C={0,0,0});
  equation
    connect(seal.ports[1],stock.recovery[1]);
  end ClosedDual;

  model RecoveryDual "Valve command and physical wet contact fraction in E300, C301, B302 order"
    extends OpenDual(final recoveryLoads=true);
    Modelica.Thermal.HeatTransfer.Interfaces.HeatPort_b evaporatorHeat,condenserHeat,receiverHeat;
    input Real recoveryValve[3](each min=0,each max=1,each start=0);
    input Real recoveryWet[3](each min=0,each max=1,each start=0);
    output Real recoveryHeat[3](each unit="J")={hot.deliveredHeat[3],cold.deliveredHeat[3],cold.deliveredHeat[5]};
    output Real recoveryFlow[3](each unit="kg/s")={hot.branchFlow[3],cold.branchFlow[3],cold.branchFlow[5]};
  equation
    connect(hot.loadPort[3],evaporatorHeat);
    connect(cold.loadPort[3],condenserHeat);
    connect(cold.loadPort[5],receiverHeat);
    connect(cold.loadPort[4],idleCold[3].port);
    hot.branchCommand[3]=recoveryValve[1];
    cold.branchCommand[3]=recoveryValve[2];
    cold.branchCommand[4]=0;
    cold.branchCommand[5]=recoveryValve[3];
    hot.wettedFraction[3]=recoveryWet[1];
    cold.wettedFraction[3]=recoveryWet[2];
    cold.wettedFraction[4]=0;
    cold.wettedFraction[5]=recoveryWet[3];
  end RecoveryDual;
  annotation(uses(Modelica(version="4.1.0"),Buildings(version="14.0.0")));
end CPSOriginHFix;
''').encode('utf-8')


def filter_channels():
    arrays = [node+'.originMass' for node in STORES] + [path+'.transferredOrigin' for path in OUTLETS]
    arrays += ['storedOrigin','exportedOrigin','admittedOrigin','originResidual']
    return [k+'['+str(j)+']' for k in arrays for j in (1,2)] + [
        'admissionFlow','admittedMass','admittedTracer','admittedEnthalpy','reverseMass']


def generate(root=ROOT):
    inputs, copies, changed = {}, {}, []
    for name, expected in PINS.items():
        original = root/path_for(name)
        check(original.is_file() and not original.is_symlink(), 'Missing or indirect source '+name)
        raw = original.read_bytes()
        copies[name] = shadow(name, raw)
        inputs[path_for(name).as_posix()] = expected
        if copies[name] != raw:
            changed.append(name)
    copies[TOP] = harness()
    manifest = dict(version='hfix.origin.shadow.v1', source_sha256=inputs, changed=changed,
                    generator_sha256=sha(Path(__file__).read_bytes()),
                    files={k:sha(v) for k,v in copies.items()}, load_order=list(copies),
                    prerequisites=['Modelica 4.1.0','Buildings 14.0.0'],
                    isolation='Load this one source set only. Do not mix package names with the unmodified project.',
                    primary='CPSOriginHFix.OpenDual', sealed='CPSOriginHFix.ClosedDual',
                    thermal='CPSOriginHFix.RecoveryDual', origin_C_indices=[2,3],
                    stores=list(STORES), metered=list(OUTLETS), exported=list(HEADS),
                    evaluator_only=filter_channels(),
                    thermal_only=[k+'['+str(i)+']' for k in ('recoveryHeat','recoveryFlow') for i in (1,2,3)],
                    branch_order=['hot[3] E300','cold[3] C301','cold[5] B302'],
                    valve_inputs='recoveryValve[1:3]', wet_contact_inputs='recoveryWet[1:3]',
                    boundary='stock.recovery[1] positive inward, all four nozzles signed outward. '
                             'CIP, bypass, feed meters and pipe hold-up are internal. Recovery rig is external.',
                    existing_commands=28, controller_origin_grants=[], integrated_origin_unit='kg',
                    scope='Generated source only. No compilation, simulation, qualification or admission.',
                    admitted=False, formal_rank=None)
    copies[MANIFEST] = (json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    return copies


def verify(folder, root=ROOT):
    expected = generate(root)
    check(folder.is_dir() and not folder.is_symlink(), 'Expected independent output directory')
    check({p.name for p in folder.iterdir()} == set(expected), 'Missing or extra generated files')
    for name, data in expected.items():
        path = folder/name
        check(path.is_file() and not path.is_symlink() and path.read_bytes()==data, 'Changed generated file '+name)
    return sha(expected[MANIFEST])


def write(folder, root=ROOT):
    expected = generate(root)
    check(not folder.resolve().is_relative_to((root/'models').resolve()), 'Keep generated sources outside models')
    folder.mkdir(parents=True,exist_ok=False)
    for name,data in expected.items():
        with (folder/name).open('xb') as stream:
            stream.write(data)
    return verify(folder, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output',type=Path)
    group.add_argument('--verify',type=Path)
    args = parser.parse_args()
    print(write(args.output) if args.output else verify(args.verify))


if __name__ == '__main__':
    main()
