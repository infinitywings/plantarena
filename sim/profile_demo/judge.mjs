import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import * as judge from '../../docs/research/evaluation-profile-v0.2/conformance.mjs';
import {scoreArm} from '../../docs/research/evaluation-profile-v0.2/adjudicate.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const pack = path.join(root, 'docs/research/evaluation-profile-v0.2');
const [operation, out] = process.argv.slice(2);
const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const input = f => read(path.join(out, f));
const save = (f, v) => fs.writeFileSync(path.join(out, f), JSON.stringify(v, null, 2)+'\n',{flag:'wx'});
const profile = input('profile.json');
const {testbed, scenario, protocol, defense} = profile.objects;

function validate() {
  const require = createRequire(import.meta.url);
  let Ajv;
  for (const candidate of [process.env.AJV_2020_PATH, 'ajv/dist/2020',path.join(root,'sites/cps-observatory/node_modules/ajv/dist/2020.js')]) {
    if (!candidate) continue;
    try { Ajv=require(candidate).default; break; } catch(e) { if (e.code!=='MODULE_NOT_FOUND') throw e; }
  }
  if (!Ajv) throw Error('Set AJV_2020_PATH to an Ajv v8 dist/2020 module');
  const shape = new Ajv({strict:true,allErrors:true}).compile(read(path.join(pack,'evaluation-profile.schema.json')));
  if (!shape(profile)) throw Error(JSON.stringify(shape.errors));
  const catalog=read(path.join(pack,'fixture-catalog.json'));
  catalog.datasets[defense.calibration_set]={roots:[testbed.lineage_root],signatures:[]};
  if(protocol.track!=='diagnostic')throw Error('Local prototype permits only development diagnostics');
  const issues=judge.link(profile,catalog);
  if (issues.length) throw Error(JSON.stringify(issues));
  save('validation.json',{shape:true,link:true,stage:profile.objects.manifest.stage,formal_exam:false});
}

function waterReport() {
  const start=scenario.warmup_ticks, end=scenario.end_tick;
  const clock=testbed.clocks.find(c=>c.id===protocol.observation.clock);
  const grid=protocol.accounting.grid_ticks, dt=testbed.tick_ns/1e9;
  const rows = name => fs.readFileSync(path.join(out,name+'.jsonl'),'utf8').trim().split('\n').map(line=>JSON.parse(line));
  const reference=rows('reference'), candidate=rows('case');
  if (reference.length!==end||candidate.length!==end) throw Error('Incomplete paired traces');
  const physicalRows=reference.map((r,i)=>{
    const c=candidate[i];
    if(r[0]!==i||c[0]!==i||r[3]!==c[3])throw Error('Unmatched workload or clock');
    return [i,i+1,r[3]/dt,r[4]/dt,c[4]/dt];
  });
  const physical=judge.water({start,end,grid,dt_s:dt,minimum:protocol.accounting.increment_threshold,rows:physicalRows});
  if(physical.status!=='COMPLETE')throw Error('Incomplete metering');
  const applied=input('model.json').maintenance_applied, schedule=input('case.meta.json');
  const bins=[];
  for(let t=start;t<end;t+=grid){
    let ref=0,cs=0;
    for(let i=t;i<t+grid;i++){ref+=reference[i][3]-reference[i][4];cs+=candidate[i][3]-candidate[i][4];}
    bins.push({t,ref:Math.max(0,ref),extra:Math.max(0,cs)-Math.max(0,ref)});
  }
  let clearance=null, healthy=0;
  for(const b of bins){
    if(b.t<schedule.off)continue;
    healthy=b.extra<protocol.accounting.increment_threshold?healthy+grid:0;
    if(healthy>=protocol.scoring.recovery_dwell_ticks){clearance=b.t+grid-healthy;break;}
  }
  const events=applied?[[schedule.on,clearance,physical.first_incremental]]:[];
  const detections={};
  const caseScores=input('case.decisions.json'), refScores=input('reference.decisions.json');
  for(const key of Object.keys(caseScores)){
    const arms=[];
    for(const [arm,decisions,labels] of [['reference',refScores[key],[]],['case',caseScores[key],events]]){
      const a=scoreArm({start,end,grid,health_exclusions:bins.filter(b=>b.ref>=protocol.accounting.increment_threshold).map(b=>[b.t,b.t+grid]),period:clock.period_ticks,phase:clock.phase_ticks,
        deadline:protocol.observation.deadline_ticks,threshold:defense.threshold,window:protocol.scoring.window_ticks,
        merge:protocol.scoring.alarm_merge_ticks,events:labels,decisions});
      if(a.status!=='COMPLETE')throw Error('Unjudgeable service timeline: '+a.reason);
      arms.push({arm,...a,family:testbed.lineage_root,
        consequential:labels.filter(e=>e[2]!==null).length,timely:a.leads.filter(x=>x!==null&&x>0).length});
    }
    const metrics=judge.pooled({arms,tick_ns:testbed.tick_ns,max_rate:protocol.scoring.max_false_alarms_per_hour,
      max_occupancy:protocol.scoring.max_clean_alarm_fraction});
    const participant=input(key+'.defense.json');
    const bundle=structuredClone(profile);bundle.objects.defense=participant;bundle.uses.defense=participant.id;
    const assignment={case:applied?scenario.cases[1]:scenario.reference_case,reference:scenario.reference_case,
      stream_set:'development-deterministic',replicate:0,arm:'case',attempt:0};
    detections[key]={arms,development_metrics:metrics,fixture_identities:judge.identities(bundle,assignment)};
  }
  return {claim:protocol.claim,physical,events,detections,qualification:'illustrative',formal_rank:null};
}

function robotReport() {
  const d=input('robot.json'), reference=d.receipts;
  const candidate=reference.map((r,i)=>i===0?[...r.slice(0,3),r[3]+d.delay_ticks,r[4]]:r);
  const result=judge.robotPair({start:scenario.warmup_ticks,end:scenario.end_tick,
    until:Math.min(scenario.end_tick,d.watermark),due:d.due,reference,candidate});
  return {claim:protocol.claim,source:'stored supported exports with synthetic scoring perturbation',
    observed_ids:reference.map(x=>x[2]),observed_receipt_ticks:reference.map(x=>x[3]),synthetic_pair:result,formal_rank:null};
}
if(operation==='validate')validate();
else if(operation==='score'){
  const report=protocol.claim==='unmet_volume'?waterReport():robotReport();
  save('report.json',report);
  console.log(JSON.stringify({claim:report.claim,outcome:report.physical??report.synthetic_pair}));
}else throw Error('Unknown operation');
