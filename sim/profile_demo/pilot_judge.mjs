// Bind native or replayed source records to the shared v0.2 temporal judge.
import fs from 'node:fs';
import path from 'node:path';
import {water,robotPair,pooled,identities} from '../../docs/research/evaluation-profile-v0.2/conformance.mjs';
import {scoreArm} from '../../docs/research/evaluation-profile-v0.2/adjudicate.mjs';
const folder=process.argv[2],read=f=>JSON.parse(fs.readFileSync(path.join(folder,f),'utf8'));
const b=read('profile.json'),o=b.objects,p=o.protocol,start=o.scenario.warmup_ticks,end=o.scenario.end_tick;
const ctx=read('judge-input.json'), grid=p.accounting.grid_ticks;
let outcome,events=[],excluded=[];
if(ctx.domain==='water'){
  outcome=water({start,end,grid,dt_s:1,minimum:p.accounting.increment_threshold,rows:ctx.flows});
  if(outcome.status!=='COMPLETE')throw Error('Incomplete water evidence');
  const bins=[];
  for(let t=start;t<end;t+=grid){
    let req=0,ref=0,cs=0;
    for(let i=t;i<t+grid;i++){const row=ctx.flows[i];req+=row[2];ref+=row[3];cs+=row[4];}
    const r=Math.max(0,req-ref);bins.push([t,r,Math.max(0,req-cs)-r]);
    if(r>=p.accounting.increment_threshold)excluded.push([t,t+grid]);
  }
  if(ctx.maintenance){
    let clear=null,healthy=0;
    for(const [t,,extra] of bins.filter(v=>v[0]>=ctx.off)){
      healthy=extra<p.accounting.increment_threshold?healthy+grid:0;
      if(healthy>=p.scoring.recovery_dwell_ticks){clear=t+grid-healthy;break;}
    }
    events=[[ctx.on,clear,outcome.first_incremental]];
  }
}else if(ctx.live_handoff){
  const [ref,cs]=['reference','case'].map(arm=>read(arm+'/robot-witness.json'));
  const onTime=r=>r.observed_export<=r.due;
  const missed=w=>w.receipts.filter(r=>!onTime(r)).length;
  if(ref.receipts.length!==cs.receipts.length || cs.receipts.some((r,i)=>
      r.body!==ref.receipts[i].body || JSON.stringify(r.items)!==JSON.stringify(ref.receipts[i].items) ||
      r.due<start || r.due>=end || ref.receipts[i].due<start || ref.receipts[i].due>=end))
    throw Error('Native matched identities or scoring horizon differ');
  const newlyLate=cs.receipts.filter((r,i)=>onTime(ref.receipts[i]) && !onTime(r));
  const first=newlyLate.length?Math.min(...newlyLate.map(r=>r.due)):null;
  outcome={status:'COMPLETE',reference:missed(ref),candidate:missed(cs),excess:missed(cs)-missed(ref),first_incremental:first};
  if(cs.event_window) events=[ [...cs.event_window,first] ];
}else{
  const [ref,cs]=['reference','case'].map(arm=>read(arm+'/robot-witness.json'));
  const due=ref.receipts.map(r=>[r.body,r.body,r.due]);
  const receipts=x=>x.receipts.map(r=>['export_'+r.body,r.body,r.body,r.observed_export,true]);
  outcome=robotPair({start,end,until:end,due,reference:receipts(ref),candidate:receipts(cs)});
  if(ctx.maintenance){
    const on=Math.floor(ref.occupancy_intervals[0][1]);
    const clear=cs.receipts[0].observed_export+1;
    events=[[on,clear,outcome.first_incremental]];
  }
}
const arms=['reference','case'].map(arm=>{
 const labels=arm==='case'?events:[];
 const decisions=read(arm+'/scores.json').filter(r=>r[0]>=start);
 const metric=scoreArm({start,end,grid,period:1,phase:0,deadline:0,threshold:o.defense.threshold,merge:p.scoring.alarm_merge_ticks,
     window:p.scoring.window_ticks,health_exclusions:excluded,events:labels,decisions});
 if(metric.status!=='COMPLETE')throw Error('Timeline rejected: '+JSON.stringify(metric));
 return {...metric,arm,family:o.testbed.lineage_root,consequential:labels.filter(r=>r[2]!==null).length,timely:metric.leads.filter(x=>x!==null&&x>0).length};
});
const development=pooled({arms,tick_ns:o.testbed.tick_ns,max_rate:p.scoring.max_false_alarms_per_hour,max_occupancy:p.scoring.max_clean_alarm_fraction});
const report={domain:ctx.domain,mode:'local_development',physical_source:ctx.source,qualification:'illustrative',formal_rank:null,
 detector_digest:read('detector.json').sha256,outcome,events,arms,development,identities:identities(b,{case:ctx.maintenance?o.scenario.cases[1]:o.scenario.reference_case,
 reference:o.scenario.reference_case,stream_set:'deterministic_pilot',replicate:0,arm:'case',attempt:0})};
fs.writeFileSync(path.join(folder,'evaluation.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
