// Design-level judge boundary, shared by the prototype and the challenge vectors.
import {alarms, pooled, rank, H, link, identities} from './conformance.mjs';

export function adjudicate(input) {
  let previousEnd = input.start;
  const events = [];
  for (const [on, clear, harm] of input.events) {
    const stop = clear ?? input.end;
    if (!Number.isSafeInteger(on) || !Number.isSafeInteger(stop) || on < previousEnd ||
        stop <= on || stop > input.end) return {status:'ARM_INVALID', reason:'EVENT_ORDER'};
    let effective = harm;
    if (harm !== null) {
      if (!Number.isSafeInteger(harm) || harm >= stop || harm < on && on >= harm + input.grid)
        return {status:'ARM_INVALID', reason:'HARM_OUTSIDE_EVENT'};
      effective = Math.max(on,harm);
    }
    events.push([on,clear,effective]);
    previousEnd=stop;
  }
  const additional=input.health_exclusions??[];
  if(additional.some(([a,b])=>!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a>=b||a<input.start||b>input.end))
    return {status:'ARM_INVALID',reason:'HEALTH_INTERVAL'};
  return {status:'COMPLETE',events,health_exclusions:additional};
}

export function scoreArm(x) {
  const j=adjudicate(x);
  if(j.status!=='COMPLETE')return j;
  return {...alarms({...x,events:j.events,health_exclusions:j.health_exclusions}),status:'COMPLETE'};
}

export function wholeExam(judgeArms, submissions, settings) {
  const ids=Object.keys(judgeArms).sort();
  if(!ids.length || ids.some(id=>judgeArms[id]!=='COMPLETE'))
    return {status:'EXAM_INVALID',ranks:submissions.map(()=>null)};
  const metrics=submissions.map(records=>{
    if(Object.keys(records).sort().join('\0')!==ids.join('\0'))return {rank_key:null,reasons:['SUBMISSION_INCOMPLETE']};
    return pooled({...settings,arms:ids.map(id=>({...records[id],status:'COMPLETE'}))});
  });
  return {status:'COMPLETE',metrics,ranks:rank(metrics.map(x=>x.rank_key))};
}

export function validateLineage(calibration, parents, knownRoots, forbidden) {
  const seen=new Set(), pending=new Set();
  function walk(id){
    if(pending.has(id))return 'UNVERIFIED_LINEAGE';
    if(seen.has(id))return null;
    if(forbidden.has(id))return 'SPLIT_LEAK';
    if(!knownRoots.has(id)&&!Object.hasOwn(parents,id))return 'UNVERIFIED_LINEAGE';
    if(!knownRoots.has(id)&&!parents[id].length)return 'UNVERIFIED_LINEAGE';
    pending.add(id);
    for(const parent of parents[id]??[]){const error=walk(parent);if(error)return error;}
    pending.delete(id);seen.add(id);return null;
  }
  if(!calibration?.length)return 'UNVERIFIED_LINEAGE';
  for(const id of calibration){const error=walk(id);if(error)return error;}
  return null;
}

// Only the trusted organizer supplies suite, catalog, assignment and token mapping.
// The participant provides an immutable defence descriptor and its own locks.
export function composeExam(envelope, suite, catalog, opaqueToken, assignment) {
  if(Object.keys(envelope).sort().join(',')!=='defense,locks,token'||envelope.token!==opaqueToken)
    return {status:'REJECTED',reason:'SUBMISSION_FIELDS'};
  const b=structuredClone(suite), original=identities(b,assignment);
  b.objects.defense=structuredClone(envelope.defense);b.uses.defense=b.objects.defense.id;
  b.objects.manifest.locks.submission=structuredClone(envelope.locks);
  const errors=link(b,catalog);if(errors.length)return {status:'REJECTED',reason:errors[0].code};
  const dataset=catalog.datasets[b.objects.defense.calibration_set], split=catalog.suites[b.objects.protocol.split];
  const failure=validateLineage(dataset.roots,catalog.parents,new Set(catalog.splits.development),new Set(split.exam));
  if(failure)return {status:'REJECTED',reason:failure};
  if(identities(b,assignment).cohort!==original.cohort)return {status:'REJECTED',reason:'EXAM_PIN'};
  return {status:'FIXTURE_COMPATIBLE',defense_key:H('submission-descriptor',b.objects.defense)};
}
