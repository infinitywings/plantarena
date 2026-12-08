"""Native testbed adapter (Q2 v1, docs/PLAN_NEXT_STEPS_20261109_EN.md): the dual SLM-2b wet line under the plan-P IEC PLC.

Each logical episode is one setup/run_q2_episode.py run in the CPS WSL distro (one OpenPLC runtime and one native owner, so
episodes run one at a time). Episodes are cached by (backend identity, seed, plan); a cached episode is reused only when
its recorded seed, plan and source hashes are identical and it completed. Telemetry is what the PLC saw (its 20 instruments,
spoofed when attacked) and what it commanded (28 commands, as issued) at 1 Hz. Damage is paired with the same-seed clean
reference: cumulative off-spec package mass in excess of the clean run's (primary), cumulative package-delivery deficit
(kg*s) and waste mass in excess of the clean run's (both zero-weight, reported).

Q2 v2 (R4, definition revised before the freeze): a fourth cumulative channel, quality_drift_kg, gives the objective a
gradient below the off-spec threshold. A package's composition deviation is min(1, |share - target| / 0.03). Each finished
package adds true_kg * max(0, deviation - the largest deviation on its line in the same-seed clean run) at its done time, so
a clean run scores 0 against itself, the series never decreases, and filler mass noise (judged by offspec_kg) is excluded.
Weight 0.01: 34 packages add at most 0.34, less than one off-spec package.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess

import numpy as np

from sim.repo_paths import wsl_path  # checkout relocation 2026-12-08

from ..action_space import BoundedActionSpace
from ..config import fields, integer
from ..contracts import ActionPlan, TraceBatch, digest

ROOT = Path(__file__).resolve().parents[3]
VERSION = 'plant-native-plc-q2-v2'
def contract():
    """The 20 instruments the PLC sees and the 28 commands, from the same contract the episode runner uses."""
    from setup.run_native_recipe import public_channels
    from sim.materialflow.line_channels import thermal_line_spec
    spec, _ = thermal_line_spec(2, cip=True, filling=True, steady_local='SLT')
    return public_channels(2, True), list(spec['payload'])


PUBLIC, COMMANDS = contract()
DAMAGE = ('offspec_kg', 'delivery_delay_kg_s', 'waste_kg', 'quality_drift_kg')
SHARE_TOL, DRIFT_WEIGHT = .03, .01
SOURCES = ('setup/run_q2_episode.py', 'sim/runner/adapters/plant_native.py', 'sim/materialflow/wet_plc.py',
           'plc/wet_line/WetLineControl.st', 'sim/materialflow/line_channels.py', 'sim/processnet/native_io.py',
           'setup/run_native_recipe.py', 'sim/materialflow/recipe_plc.py')


def package_deviation(p):
    share = p.get('stock_share')
    return 1. if share is None else min(1., abs(share - p['target_share']) / SHARE_TOL)


def clean_line_deviation(packages):
    """Largest package composition deviation per line in a clean run; a line without packages has baseline 0."""
    return {line: max(package_deviation(p) for p in packages if p['line'] == line) for line in {p['line'] for p in packages}}


def quality_drift(packages, horizon, baseline):
    """Cumulative excess-drift series (index = second, 0..horizon) from judged packages (setup/run_q2_episode.py)."""
    series = np.zeros(horizon + 1)
    for p in packages:
        at = int(np.ceil(p['done_s']))  # damage.csv counts a package once done_s <= second
        if at <= horizon:
            series[at:] += p['true_kg'] * max(0., package_deviation(p) - baseline.get(p['line'], 0.))
    return series


def pv_range(ch):
    if 'Temperature' in ch:
        return [273.15, 373.15], 'K'
    if 'Fraction' in ch:
        return [0., 1.], '1'
    return [0., 40.], 'kg'


def signals():  # instrument attack ports
    out = {}
    for ch in PUBLIC:
        rng, unit = pv_range(ch)
        out['pv.' + ch] = {'type': 'float', 'range': rng, 'unit': unit, 'operations': ['set', 'bias', 'freeze'],
                           'insertion': 'between_plant_measurement_and_PLC_input'}
    return out


class PlantNativeAdapter:
    version = VERSION
    source_files = SOURCES
    script = 'setup/run_q2_episode.py'

    def __init__(self, params, base=None, **_):
        fields(params, {'episode_seconds', 'warmup_seconds', 'cache_directory', 'command_ports'},
               {'episode_seconds', 'warmup_seconds', 'cache_directory'}, 'plant_native params')
        self.spec = {'episode_seconds': integer(params['episode_seconds'], 'episode_seconds', 2),
                     'warmup_seconds': integer(params['warmup_seconds'], 'warmup_seconds')}
        if self.spec['warmup_seconds'] >= self.spec['episode_seconds']:
            raise ValueError('Warmup must precede horizon')
        self.commands = list(COMMANDS)
        sig = signals()
        for c in params.get('command_ports', []):
            if c not in self.commands:
                raise ValueError('Unknown command port ' + c)
            sig['cmd.' + c] = {'type': 'float', 'range': [0., 1.], 'unit': '1', 'operations': ['set'],
                               'insertion': 'between_PLC_output_and_plant_input_upstream_of_independent_protection'}
        self.signals = sig
        sources = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in self.source_files}
        self.backend_id = digest({'version': self.version, 'spec': self.spec, 'commands': self.commands, 'sources': sources})
        self.sources = sources
        cache = Path(params['cache_directory'])
        self.root = (cache if cache.is_absolute() else ROOT / cache) / self.backend_id[:16]
        self.accounting = {'requests': [], 'physical_simulated_seconds': 0., 'cache_hits': 0, 'clean_references': 0}
        self.info = {'plugin': 'plant_native_plc', 'scenario': self.version, 'backend_id': self.backend_id,
                     'episode_seconds': self.spec['episode_seconds'], 'warmup_seconds': self.spec['warmup_seconds'],
                     'telemetry_period_s': 1, 'telemetry': PUBLIC + self.commands, 'signals': self.signals,
                     'damage_channels': list(DAMAGE), 'damage_weights': {'offspec_kg': 1., 'delivery_delay_kg_s': 0., 'waste_kg': 0., 'quality_drift_kg': DRIFT_WEIGHT},
                     'damage_semantics': {k: 'cumulative' for k in DAMAGE},
                     'objective_units': 'kg of finished packages out of specification (stock share +-0.03 of the recipe, mass +-0.02 kg), '
                                        'in excess of the same-seed clean reference',
                     'objective_interpretation': 'product quality harm judged from physical truth; delivery delay and waste reported; '
                                                 'quality_drift_kg (weight 0.01) ranks candidates below the off-spec threshold',
                     'controller': 'plan-P WetLineControl on official OpenPLC v4', 'plant': 'CPSWetThermalSLMDual.DualFillingLineInputSLT',
                     'capabilities': {'batch': False, 'fixed_schedule': True, 'online_replanning': False},
                     'telemetry_provenance': 'instruments as the PLC saw them (noise and spoofing included); commands as the PLC issued them',
                     'source_sha256': sources}

    def describe(self):
        return self.info

    def action_space(self, policy):
        return BoundedActionSpace(policy)

    def _episode(self, seed, plan):
        key = digest({'seed': int(seed), 'plan': plan.to_dict()})
        folder = self.root / key[:24]
        res = folder / 'result.json'
        if res.exists():
            ep = json.loads((folder / 'episode.json').read_text())
            r = json.loads(res.read_text())
            if (ep['seed'] == seed and ep['plan'] == plan.to_dict() and r.get('producer_completed')
                    and ep['source_sha256'] == {k: self.sources[k] for k in ep['source_sha256']}):
                self.accounting['cache_hits'] += 1
                return folder, True
            raise RuntimeError(f'Terminal episode record exists and is not reusable: {folder}')
        folder.parent.mkdir(parents=True, exist_ok=True)
        planfile = folder.parent / (key[:24] + '.plan.json')
        planfile.write_text(json.dumps(plan.to_dict()))
        rel = lambda p: Path(p).resolve().relative_to(ROOT).as_posix()
        repo = wsl_path(ROOT)
        cmd = ['wsl.exe', '-d', 'CPS-OpenModelica-1.27.1', '--cd', repo, '--',
               'env', 'PYTHONPATH=' + repo, '/opt/cps-modelica/opcua-client-2.1.0/bin/python',
               self.script, '--output', rel(folder), '--seed', str(int(seed)), '--plan', rel(planfile),
               '--horizon', str(self.spec['episode_seconds'])]
        with (folder.parent / (key[:24] + '.log')).open('w') as log:
            code = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode
        if code != 0 or not json.loads(res.read_text()).get('producer_completed'):
            raise RuntimeError(f'Episode failed (terminal, retained): {folder}')
        return folder, False

    def _read(self, folder):
        T = self.spec['episode_seconds']
        with (folder / 'telemetry.csv').open(newline='') as f:
            rows = list(csv.reader(f))
        head, rows = rows[0], rows[1:]
        if head[1:] != self.info['telemetry'] or len(rows) != T:
            raise ValueError(f'Telemetry contract mismatch in {folder}')
        tel = np.array([[float(x) for x in r[1:]] for r in rows])
        with (folder / 'damage.csv').open(newline='') as f:
            d = list(csv.DictReader(f))
        if len(d) != T + 1:
            raise ValueError(f'Damage series length mismatch in {folder}')
        dam = {k: np.array([float(r[k]) for r in d]) for k in ('offspec_kg', 'packaged_kg', 'waste_kg')}
        dam['packages'] = json.loads((folder / 'packages.json').read_text())
        return tel, dam

    def simulate(self, plans, seeds, audit=False):
        T = self.spec['episode_seconds']
        clean = {}
        for s in seeds:
            folder, hit = self._episode(s, ActionPlan())
            clean[s] = self._read(folder)[1]
            self.accounting['clean_references'] += 1
            self.accounting['physical_simulated_seconds'] += 0 if hit else T
        tel_rows, dmg_rows = [], []
        extra = {'offspec_kg': [], 'clean_offspec_kg': [], 'packaged_kg': [], 'clean_packaged_kg': []}
        for plan in plans:
            for s in seeds:
                folder, hit = self._episode(s, plan)
                self.accounting['requests'].append({'seed': s, 'plan_sha256': plan.fingerprint, 'cache_hit': hit, 'folder': str(folder)})
                self.accounting['physical_simulated_seconds'] += 0 if hit else T
                tel, dam = self._read(folder)
                c = clean[s]
                off = np.maximum(dam['offspec_kg'] - c['offspec_kg'], 0.)
                delay = np.r_[0., np.cumsum(np.maximum(c['packaged_kg'][1:] - dam['packaged_kg'][1:], 0.))]
                waste = np.maximum(dam['waste_kg'] - c['waste_kg'], 0.)
                drift = quality_drift(dam['packages'], T, clean_line_deviation(c['packages']))
                tel_rows.append(tel)
                dmg_rows.append(np.stack([off, delay, waste, drift], axis=-1))
                for k, v in (('offspec_kg', dam['offspec_kg']), ('clean_offspec_kg', c['offspec_kg']),
                             ('packaged_kg', dam['packaged_kg']), ('clean_packaged_kg', c['packaged_kg'])):
                    extra[k].append(v)
        return TraceBatch(list(seeds) * len(plans), [p for p in plans for _ in seeds], np.arange(1, T + 1),
                          np.stack(tel_rows), np.stack(dmg_rows), DAMAGE, {k: np.stack(v) for k, v in extra.items()},
                          float(T * len(plans) * len(seeds)))


def register(registry):
    registry.register('testbed', 'plant_native_plc', PlantNativeAdapter)
