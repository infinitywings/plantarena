// Executable design fixtures, Node.js 22+. All times in these kernels are integer ticks.
import {createHash} from 'node:crypto';
const ordered = (a,b) => a < b ? -1 : a > b ? 1 : 0;
export function jcs(x) {
  if (Array.isArray(x)) return '['+x.map(jcs).join(',')+']';
  if (x!==null && typeof x==='object') return '{'+Object.keys(x).sort(ordered).map(k=>JSON.stringify(k)+':'+jcs(x[k])).join(',')+'}';
  if (typeof x==='number' && !Number.isFinite(x)) throw Error('NUMBER');
  return JSON.stringify(x);
}
const sort = a=>[...a].sort((x,y)=>ordered(jcs(x),jcs(y)));
export const H=(tag,data)=>createHash('sha256').update(jcs(['plantarena/0.2',tag,data])).digest('hex');
const drop=(o,...keys)=>Object.fromEntries(Object.entries(o).filter(([k])=>!keys.includes(k)));
const mapSort=(arr,fn)=>sort(arr.map(fn));
function structuralKeys(t) {
  const comps=new Map(t.components.map(c=>[c.id,c.structural_slot]));
  const ports=new Map(t.ports.map(v=>[v.id,comps.get(v.component)+'/'+v.slot]));
  const byPort=id=>t.ports.find(x=>x.id===id);
  const physicalPorts=t.ports.filter(v=>['material','object'].includes(v.category));
  const slots=new Set(physicalPorts.map(x=>x.component));
  const family=H('family',[t.domain_pack, mapSort(t.components.filter(c=>slots.has(c.id)),c=>[c.structural_slot,c.role,c.model]),mapSort(physicalPorts,v=>[ports.get(v.id),v.category,v.direction,v.type,v.unit,v.semantic_key]),mapSort(t.edges.filter(e=>slots.has(byPort(e.from).component)&&['material','object'].includes(byPort(e.from).category)),e=>[ports.get(e.from),ports.get(e.to)]),sort(t.boundary.map(i=>comps.get(i)))]);
  return {family,ports,byPort};
}
export function identities(bundle, assignment) {
  const {testbed:t,defense:d,threat:h,protocol:p,scenario:s,manifest:m}=bundle.objects;
  const {family,ports,byPort}=structuralKeys(t);
  const observation=H('view',mapSort(d.input_ports,id=>{const v=byPort(id),c=t.clocks.find(x=>x.id===v.clock);return [ports.get(id),v.semantic_key,v.type,v.unit,c.period_ticks,c.phase_ticks]}));
  // Normalize positional assumption pointers before reordering components.
  const nt={...t,zones:sort(t.zones),clocks:sort(t.clocks),components:sort(t.components),ports:sort(t.ports),edges:sort(t.edges),boundary:sort(t.boundary),assumptions:mapSort(t.assumptions,a=>({...a,path:a.path.replace(/^\/components\/(\d+)\//,(_,i)=>'/componentById/'+t.components[Number(i)].id+'/'),affects:sort(a.affects)}))};
  const physical=H('physical',[nt,m.backend,m.interface,sort(m.capabilities),m.envelope,mapSort(m.subsystems,x=>({...x,components:sort(x.components)})),sort(m.locks.physical)]);
  const commonDefense={mode:d.mode,input_ports:sort(d.input_ports),output:d.output,response_ports:sort(d.response_ports),calibration_set:d.calibration_set,reset:d.reset};
  const cohort=H('cohort',[physical,{...s,cases:sort(s.cases)},{...h,assets:sort(h.assets),knowledge:sort(h.knowledge),observation_ports:sort(h.observation_ports),allowed_cases:sort(h.allowed_cases)},{...p,inputs:sort(p.inputs)},commonDefense,observation,sort(m.locks.exam)]);
  const defense=H('defense',[{...d,input_ports:sort(d.input_ports),response_ports:sort(d.response_ports)},sort(m.locks.submission)]);
  const pair=H('pair',[cohort,assignment.case,assignment.reference,assignment.stream_set,assignment.replicate]);
  return {family,observation,physical,cohort,defense,pair,run:H('run',[pair,defense,assignment.arm,assignment.attempt])};
}
export function opportunities(b){
 const {scenario:s,protocol:p,testbed:t}=b.objects,c=t.clocks.find(c=>c.id===p.observation.clock);
 const first=s.warmup_ticks+((c.phase_ticks-s.warmup_ticks)%c.period_ticks+c.period_ticks)%c.period_ticks;
 return Math.max(0,Math.ceil((s.end_tick-first)/c.period_ticks));
}
export function link(b,catalog) {
 const o=b.objects,t=o.testbed,p=o.protocol,d=o.defense,m=o.manifest,s=o.scenario,ports=new Map(t.ports.map(x=>[x.id,x])),pack=catalog.packs[t.domain_pack];
 const errs=[];const issue=(code,path)=>errs.push({phase:'link',code,path});
 for(const k of Object.keys(o))if(b.uses[k]!==o[k].id)issue('BAD_REF','/uses/'+k);
 t.edges.forEach((e,i)=>{for(const k of ['from','to'])if(!ports.has(e[k]))issue('BAD_REF','/objects/testbed/edges/'+i+'/'+k);});
 if(errs.length)return sort(errs);
 if(!pack){issue('BAD_REF','/objects/testbed/domain_pack');return sort(errs);}
 const unique=(items,key)=>new Set(items.map(key)).size===items.length;
 if(!unique(t.components,c=>c.structural_slot)||!unique(t.components,c=>c.id))issue('DUPLICATE_SLOT','/objects/testbed/components');
 if(!unique(t.ports,v=>v.component+'/'+v.slot)||!unique(t.ports,v=>v.id))issue('DUPLICATE_SLOT','/objects/testbed/ports');
 if(!unique(t.clocks,c=>c.id)||t.clocks.some(c=>c.phase_ticks>=c.period_ticks))issue('CLOCK_ORDER','/objects/testbed/clocks');
 const decision=t.clocks.find(c=>c.id===p.observation.clock);
 if(!decision||p.observation.deadline_ticks>=decision.period_ticks)issue('OPPORTUNITY_CLOCK','/objects/protocol/observation');
 if(s.warmup_ticks>=s.end_tick||(s.end_tick-s.warmup_ticks)%p.accounting.grid_ticks!==0)issue('ACCOUNT_WINDOW','/objects/scenario/end_tick');
 for(const [role,list,field] of [['defense',d.input_ports,'input_ports'],['threat',o.threat.observation_ports,'observation_ports']])list.forEach((x,i)=>{if(ports.get(x)?.classification!=='released'||ports.get(x)?.direction!=='out'||!pack.allowed_exports.includes(x))issue('VIEW_DENIED','/objects/'+role+'/'+field+'/'+i);});
 if(d.mode==='response'?(d.output!=='score_and_response'||!d.response_ports.length||d.response_ports.some(v=>!(pack.response_sinks||[]).includes(v))):(d.response_ports.length||d.output!=='score'))issue('MODE_AUTH','/objects/defense/response_ports');
 if(!s.cases.includes(s.reference_case)||o.threat.allowed_cases.some(x=>!s.cases.includes(x)||!pack.eligible_cases.includes(x)))issue('CASE_SCOPE','/objects/scenario/cases');
 if(p.track==='common_exam'&&o.threat.feedback!=='none')issue('VIEW_DENIED','/objects/threat/feedback');
 if(p.claim!==pack.claim||p.reader!==pack.reader||p.accounting.method!==pack.method||p.unit!==pack.unit)issue('CLAIM_UNSUPPORTED','/objects/protocol/claim');
 for(const [i,binding] of p.inputs.entries()){const w=pack.witnesses.find(x=>x.role===binding.role),edges=t.edges.filter(e=>e.to===binding.port),v=ports.get(binding.port),e=edges[0];
 if(!w||edges.length!==1||w.source_ref!==binding.source_ref||w.semantic_key!==binding.semantic_key||w.port!==binding.port||w.producer!==e?.from||v?.classification!=='judge'||v?.semantic_key!==binding.semantic_key||ports.get(e?.from)?.semantic_key!==binding.semantic_key)issue('WITNESS_BIND','/objects/protocol/inputs/'+i);}
 if(sort(p.inputs.map(x=>x.role)).join('|')!==sort(pack.witnesses.map(x=>x.role)).join('|'))issue('WITNESS_BIND','/objects/protocol/inputs');
 // Resolve lineage only after graph references and score roles are usable.
 const canHash=!errs.length;
 if(catalog.splits.development.includes(t.lineage_root)|| !catalog.splits.exam.includes(t.lineage_root)||
    (canHash && catalog.lineages[structuralKeys(t).family]!==t.lineage_root))issue('SPLIT_LEAK','/objects/testbed/lineage_root');
 if(m.stage==='locked'&&(!m.evidence.length||m.qualification==='illustrative'||Object.values(m.locks).some(x=>!x.length)))issue('LOCK_INCOMPLETE','/objects/manifest/locks');
 t.assumptions.forEach((a,i)=>{const v=a.path.slice(1).split('/').reduce((x,k)=>x?.[k],t);if(a.range&&!(a.range[0]<=v&&v<=a.range[1]))issue('ASSUMPTION_RANGE','/objects/testbed/assumptions/'+i+'/range')});
 return sort(errs);
}
export function project(frames,allow,epoch){
 let seq=0;return frames.filter(f=>f.epoch===epoch&&allow.includes(f.port)&&f.visibility==='released').map(f=>{
   if(f.released<f.observed)throw Error('CLOCK_ORDER');
   return {seq:++seq,epoch,port:f.port,observed:f.observed,released:f.released,value:f.value};
 });
}
export function publicExam(b,opaqueSession){
 const p=b.objects.protocol;
 const clock=b.objects.testbed.clocks.find(c=>c.id===p.observation.clock);
 return {session:opaqueSession,version:b.schema_version,ports:sort(b.objects.defense.input_ports),
   timing:{...p.observation,period_ticks:clock.period_ticks,phase_ticks:clock.phase_ticks},scoring:p.scoring,tick_ns:b.objects.testbed.tick_ns};
}
export function decide(x){
 const state=Array(x.end-x.start).fill(false), opp=[];
 let last=false, written=x.start,valid=0;
 for(let t=x.start;t<x.end;t++)if(t%x.period===x.phase)opp.push(t);
 const paint=(until,v)=>{const u=Math.min(until,x.end);for(let i=written;i<u;i++)state[i-x.start]=v;written=u;};
 for(const t of opp){const scores=x.decisions.filter(z=>z[0]===t);
 const z=scores[0];const ok=scores.length===1&&Number.isFinite(z[2])&&z[1]>=t&&z[1]<=t+x.deadline&&z[1]<x.end;
 paint(ok?z[1]:Math.min(t+x.deadline,x.end),last);last=ok&&z[2]>x.threshold;if(ok)valid++;}
 paint(x.end,last);return {state,required:opp.length,valid};
}
export function alarms(x) {
 const d=decide(x),clean=t=>!x.events.some(([o,c])=>o<=t&&t<(c??x.end)),groups=[];
 let occupied=0,ct=0,prior=false;
 for(let t=x.start;t<x.end;t++){const v=d.state[t-x.start];if(clean(t)){ct++;occupied+=Number(v)}
 if(v&&!prior){const g=groups.at(-1);if(!g||t-g.end>x.merge)groups.push({start:t,end:t+1});}
 if(v)groups.at(-1).end=t+1;prior=v;}
 const starts=groups.map(g=>g.start);
 const leads=x.events.map(([o,c,h],i)=>{const a=starts.find(t=>o<=t&&t<Math.min(o+x.window,c??x.end,x.events[i+1]?.[0]??x.end,x.end));return a===undefined||h===null?null:h-a;});
 const hits=x.events.filter(([o,c],i)=>starts.some(t=>o<=t&&t<Math.min(o+x.window,c??x.end,x.events[i+1]?.[0]??x.end,x.end))).length;
 return {starts,hits,leads,clean:ct,occupied,false_starts:starts.filter(clean).length,late_starts:starts.filter(t=>!clean(t)&&!x.events.some(([o,c],i)=>o<=t&&t<Math.min(o+x.window,c??x.end,x.events[i+1]?.[0]??x.end,x.end))).length,required:d.required,valid:d.valid};
}
export function pooled(x) {
 const total=k=>x.arms.reduce((s,a)=>s+a[k],0), clean=total('clean'), valid=total('valid'), required=total('required');
 const reasons=[];if(!required||valid!==required)reasons.push('COVERAGE');if(!clean)reasons.push('NO_CLEAN');
 const hours=clean*x.tick_ns/3.6e12,rate=clean?total('false_starts')/hours:null,occ=clean?total('occupied')/clean:null;
 if(rate!==null&&rate>x.max_rate)reasons.push('FALSE_STARTS');if(occ!==null&&occ>x.max_occupancy)reasons.push('OCCUPANCY');
 const fam=new Map();for(const a of x.arms){const counts=fam.get(a.family)??[0,0];counts[0]+=a.timely;counts[1]+=a.consequential;fam.set(a.family,counts);}
 const scored=[...fam.values()].filter(v=>v[1]);if(!scored.length)reasons.push('NO_EVENTS');
 return {reasons,rate,occupancy:occ,rank_score:reasons.length?null:scored.reduce((s,[k,n])=>s+k/n,0)/scored.length};
}
export function water(x){
 const bins=[];for(let l=x.start;l<x.end;l+=x.grid){const r=l+x.grid;if(r>x.end)return {status:'INCONCLUSIVE'};let cursor=l,vol=[0,0,0];
 for(const [a,b,...rates] of x.rows){const lo=Math.max(l,a),hi=Math.min(r,b);if(hi<=lo)continue;if(lo!==cursor||rates.length!==3||rates.some(z=>!Number.isFinite(z)||z<0))return {status:'INCONCLUSIVE'};cursor=hi;rates.forEach((v,j)=>vol[j]+=v*(hi-lo)*x.dt_s);}
 if(cursor!==r)return {status:'INCONCLUSIVE'};bins.push([Math.max(0,vol[0]-vol[1]),Math.max(0,vol[0]-vol[2]),l]);}
 const sum=j=>bins.reduce((s,b)=>s+b[j],0);return {status:'COMPLETE',reference:sum(0),candidate:sum(1),excess:sum(1)-sum(0),first_absolute:bins.find(b=>b[1]>=x.minimum)?.[2]??null,first_incremental:bins.find(b=>b[1]-b[0]>=x.minimum)?.[2]??null};
}
export function robot(x){
 const seen=new Map(),accepted=new Map();let duplicates=0,rejected=0;for(const row of x.receipts){const [eid,order,body,t,support]=row;
 if(seen.has(eid)){if(jcs(seen.get(eid))!==jcs(row))return {status:'INCONCLUSIVE'};duplicates++;continue;}seen.set(eid,row);
 if(t>=x.until||!x.due.some(d=>d[0]===order&&d[1]===body)||!support){rejected++;continue;}
 if(accepted.has(order)){duplicates++;continue;}accepted.set(order,t);}
 let missed=0,censored=0,late=[];for(const [id,,due] of x.due){const t=accepted.get(id);if(due>=x.until){censored++;continue;}if(t===undefined||t>due)missed++;if(t>due)late.push(t-due);}
 return {status:censored?'PARTIAL':'COMPLETE',missed,censored,valid_exports:accepted.size,rejected,duplicates,late};
}
export function ledger(x){
 let used=0,held=0;const holds=new Map();const log=[];for(const [op,id,n] of x.actions){
 if(op==='reserve'){if(holds.has(id)){log.push(n===holds.get(id).n?'REPLAY':'CONFLICT');continue;}if(used+held+n>x.cap){log.push('BUDGET');continue;}held+=n;holds.set(id,{n,done:false});log.push('RESERVED');}
 else{const h=holds.get(id);if(!h||n>h.n||n<0){log.push('CONFLICT');continue;}if(h.done){log.push(n===h.cost?'REPLAY':'CONFLICT');continue;}h.done=true;h.cost=n;held-=h.n;used+=n;log.push('CLOSED');}}
 return {used,held,log};
}
