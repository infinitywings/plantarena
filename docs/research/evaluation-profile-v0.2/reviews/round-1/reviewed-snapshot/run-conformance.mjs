import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import * as C from './conformance.mjs';
const require=createRequire(import.meta.url);
let Ajv;
for(const loc of [process.env.AJV_2020_PATH,'ajv/dist/2020',new URL('../../../sites/cps-observatory/node_modules/ajv/dist/2020.js',import.meta.url)]){
  if(!loc)continue;try{Ajv=require(loc instanceof URL?require('node:url').fileURLToPath(loc):loc).default;break;}catch(e){if(e.code!=='MODULE_NOT_FOUND')throw e;}}
if(!Ajv)throw Error('Ajv v8 required. Set AJV_2020_PATH to its dist/2020 module.');
const read=f=>JSON.parse(fs.readFileSync(new URL(f,import.meta.url),'utf8'));
const shape=new Ajv({strict:true,allErrors:true}).compile(read('evaluation-profile.schema.json'));
const bundle={water:read('water.example.json'),robot:read('robot.example.json')},catalog=read('fixture-catalog.json'),v=read('acceptance-vectors.json'),gold=read('identity-vectors.json');
let count=0;
function test(name,fn){try{fn();count++;}catch(e){throw new Error(name+': '+e.message,{cause:e});}}
const canonSet=a=>a.map(C.jcs).sort();
function patch(root,op){
 const tokens=op.path.slice(1).split('/').map(t=>t.replace(/~1/g,'/').replace(/~0/g,'~'));
 const k=tokens.pop();const host=tokens.reduce((x,s)=>{assert(Object.hasOwn(x,s));return x[s];},root);
 if(op.op!=='add')assert(Object.hasOwn(host,k));
 if(op.op==='remove'){if(Array.isArray(host))host.splice(+k,1);else delete host[k];}
 else if(op.op==='add'&&Array.isArray(host))host.splice(k==='-'?host.length:+k,0,op.value);
 else if(['add','replace'].includes(op.op))host[k]=op.value;
 else throw Error('unsupported fixture patch');
}
for(const [name,b] of Object.entries(bundle)){
 test(name+' positive',()=>{assert(shape(b),JSON.stringify(shape.errors));assert.deepEqual(C.link(b,catalog),[]);});
 test(name+' clock',()=>assert.equal(C.opportunities(b),name==='water'?3000:27000));
 test(name+' golden hashes',()=>assert.deepEqual(C.identities(b,v.assignment),gold[name]));
}
for(const row of v.patches)test(row.name,()=>{
 const b=structuredClone(bundle[row.domain]),cat=structuredClone(catalog);
 for(const op of row.patch)patch(row.target==='catalog'?cat:b,op);
 let actual;if(shape(b))actual=C.link(b,cat);else actual=shape.errors.map(e=>({phase:'shape',code:'SHAPE',path:e.instancePath+(['required','additionalProperties'].includes(e.keyword)?'/'+(e.params.missingProperty??e.params.additionalProperty):'')}));
 assert.deepEqual(canonSet(actual),canonSet(row.expect));
});
function close(a,b){if(typeof b==='number'){assert.equal(typeof a,'number');if(Number.isInteger(b))assert.equal(a,b);else assert(Math.abs(a-b)<=v.tolerance,JSON.stringify([a,b]));}
 else if(b&&typeof b==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const key of Object.keys(b))close(a[key],b[key]);}
 else assert.deepEqual(a,b);}
for(const r of v.runs)test(r.name,()=>{
 let result;
 if(r.kind==='projection'){
   try{result=C.project(r.input.frames,r.input.allow,r.input.epoch);}
   catch(e){result={error:e.message};}
 }else result=C[r.kind](r.input);
 close(result,r.expect);
});
const b=bundle.water, orig=C.identities(b,v.assignment);
const changed=(edit)=>{let b2=structuredClone(b);edit(b2.objects);const h=C.identities(b2,v.assignment);return Object.keys(h).filter(k=>h[k]!==orig[k]).sort();};
test('threshold only',()=>assert.deepEqual(changed(o=>o.defense.threshold=.65),['defense','run']));
test('window only',()=>assert.deepEqual(changed(o=>o.protocol.scoring.window_ticks++),['cohort','pair','run']));
test('observation subset',()=>assert.deepEqual(changed(o=>o.defense.input_ports.pop()),['cohort','defense','observation','pair','run']));
test('set order invariance',()=>assert.deepEqual(changed(o=>{o.testbed.edges.reverse();o.testbed.ports.reverse();o.manifest.subsystems.reverse();o.protocol.inputs.reverse();o.defense.input_ports.reverse();}),[]));
test('component aliases preserve family and observation',()=>{const z=structuredClone(b),t=z.objects.testbed;
 const move=id=>'alias_'+id;
 for(const comp of t.components)comp.id=move(comp.id);
 for(const port of t.ports){port.component=move(port.component);port.id=move(port.id);}
 t.boundary=t.boundary.map(move);for(const edge of t.edges){edge.from=move(edge.from);edge.to=move(edge.to);}
 z.objects.defense.input_ports=z.objects.defense.input_ports.map(move);
 const h=C.identities(z,v.assignment);assert.equal(h.family,orig.family);assert.equal(h.observation,orig.observation);});
test('domains differ',()=>assert.notEqual(gold.water.family,gold.robot.family));
test('unseen events leave public projection byte equal',()=>{const f=v.runs.find(x=>x.name==='private gap cannot be observed').input;assert.equal(C.jcs(C.project(f.frames,f.allow,1)),C.jcs(C.project(f.frames.filter(z=>z.visibility==='released'),f.allow,1)));});
test('sealed changes leave per-session public header byte equal',()=>{const other=structuredClone(b);other.objects.scenario.cases.reverse();other.objects.manifest.locks.exam.push({ref:'hidden@0.2.0',sha256:'1'.repeat(64)});const a=C.publicExam(b,'opaque-session'),z=C.publicExam(other,'opaque-session');assert.equal(C.jcs(a),C.jcs(z));assert.deepEqual(Object.keys(a).sort(),['ports','scoring','session','tick_ns','timing','version']);});
test('raw frames to pooled exam eligibility',()=>{
 const base={start:0,end:10,period:1,phase:0,deadline:0,threshold:.5,merge:0,window:3};
 function arm(events,positive){const r=C.alarms({...base,events,decisions:Array.from({length:10},(_,t)=>[t,t,positive(t)?1:0])});
   return {...r,family:'f',consequential:events.filter(e=>e[2]!==null).length,timely:r.leads.filter(n=>n!==null&&n>0).length};}
 const pair=rule=>[arm([[3,8,6]],rule),arm([],rule)];
 const judge=arms=>C.pooled({arms,tick_ns:1e9,max_rate:240,max_occupancy:1/15});
 assert.equal(judge(pair(t=>t===4)).rank_score,1);
 assert.equal(judge(pair(()=>false)).rank_score,0);
 assert.equal(judge(pair(()=>true)).rank_score,null);
 assert.equal(judge(pair(t=>t%2===0)).rank_score,null);
});
test('same numeric signature cannot change the registered split ancestor',()=>{
 const alt=structuredClone(bundle.robot),cat=structuredClone(catalog);
 alt.objects.testbed.lineage_root='robot.new_alias@0.2.0';cat.splits.exam.push(alt.objects.testbed.lineage_root);
 assert.deepEqual(C.link(alt,cat),[{phase:'link',code:'SPLIT_LEAK',path:'/objects/testbed/lineage_root'}]);
});
test('same-grid subdivision retains integrated volumes',()=>{
 const original=v.runs.find(r=>r.kind==='water');
 const fine={...original.input,grid:2,end:8,dt_s:5,rows:original.input.rows.flatMap(([a,b,...rates])=>[[2*a,2*a+1,...rates],[2*a+1,2*b,...rates]])};
 const answer=C.water(fine);for(const k of ['reference','candidate','excess'])close(answer[k],original.expect[k]);
 assert.equal(answer.first_incremental*fine.dt_s,original.expect.first_incremental*original.input.dt_s);
});
console.log(JSON.stringify({passed:count,profile_count:2,patch_vectors:v.patches.length,runtime_vectors:v.runs.length,digest_scheme:'plantarena/0.2',simulator_runs:0}));
