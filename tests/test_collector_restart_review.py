"""Offline V2 replay conformance suite. No runtime launch, RPC or source modification.

Run with pytest or execute this file with --output <fresh JSON under restart/>.
The declared V2 trials contain no dry channel. Historical dry ordering is
evaluated on its own original S1 evidence, never injected into the V2 replay.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from setup import collector_restart_review as review
from sim.materialflow.plc_restart import run_order

v1 = review.v1
J,STOP,X = review.J,review.STOP,review.EXCHANGE
check = review.check
OUT = review.D/'restart'
READER = '771a4895528f61419c9b552614212a1a90240b2469ac05886616b814106a556e'
HISTORY = '446c73be6e935567d117d5f974dbf5a92373db2f8fe0758eb89f1b89b00a1e71'
DATA = ('written','qw','ql')
SPLITS = [J,J+18,J+20,J+50,J+51,J+139,J+140,J+141,J+163,J+200,J+230,J+233,
          J+245,X-1,X,X+1,J+300,J+310,J+325,J+388,STOP-1]


def canonical(record):
    return json.dumps(record,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def seal(record):
    return sha256(canonical(record)).hexdigest()


def observations(data):
    return [v1.decode(row) for row in data[J-1:]]


def legacy_comparison(arm,joined):
    """Recreate the historical wet input builder, with the same row and SimTick."""
    folder = review.D/review.ARMS[arm]
    cfg = v1.wire.config(dict(n_lines=2,lines=review.read(
        ROOT/'configs/design/robot_packaging_native_line_hfix_s1_v4.json')['native_line']['lines']))
    altered = Counter()
    sample = []
    with (folder/'native_line/line_res.csv').open('rb') as f:
        header = next(f).decode().strip().split(',')
        index = {k:header.index(k) for k in v1.wire.input_names()}
        for n,(row,raw) in enumerate(zip(joined,islice(f,J,STOP),strict=True)):
            values = raw.split(b',')
            instruments = {k:float(values[i]) for k,i in index.items()}
            rebuilt = v1.wire.input_image(row['seq'],J+n,cfg,instruments)
            changed = [i for i,(a,b) in enumerate(zip(rebuilt,row['written'],strict=True)) if a!=b]
            check(5 in changed and 14 in changed and set(changed)<=set(range(5,16)),
                  'unexpected legacy discrepancy')
            altered.update(changed)
            if n in (0,294,295,296):
                sample.append(dict(tick=J+n,old=rebuilt[5:16],actual=row['written'][5:16]))
    return dict(affected_scans=len(joined),first_tick=J,omitted_word_counts=dict(altered),
                examples=sample,legacy_accepts_exact_input=False,
                reason='The original run_order builder leaves IW605 through IW615 zero. Its planned-stop image equality check would reject these changed wet words. The existing isolated V2 archive has no dry journal.')


def checkpoint(arm,data,k):
    """Record the last committed boundary, never an unacknowledged request."""
    check(1<k<len(data)+1,'internal split only')
    row = v1.decode(data[k-2])
    return dict(arm=arm,prefix_rows=k-1,last_tick=row['tick'],last_sequence=row['seq'],
                input=row['written'],qw=row['qw'],ql=row['ql'],next_tick=k,
                next_sequence=review.next_seq(row['seq']),previous_record_sha256=seal(row),
                next_record_sha256=seal(v1.decode(data[k-1])),v2_review=review.RECEIPTS[arm])


def reconnect(arm,data,k,snapshot,ack,first):
    """Both retained state and first fresh observation must match an anchored prefix."""
    check(review.exact(snapshot,checkpoint(arm,data,k)),'different paused state')
    check(review.exact(ack,dict(qw=snapshot['qw'],ql=snapshot['ql'])),'stale or mismatched completed image')
    check(ack['qw'][0]==snapshot['last_sequence'] and ack['ql'][0]==snapshot['last_tick'],'stale epoch')
    review.check_sequence(first,snapshot['next_tick'],snapshot['last_sequence'])
    check(seal(first)==snapshot['next_record_sha256'],'changed next observation')
    return snapshot['next_sequence']


def pause_test(arm,data,k):
    # Simulate serialization across a disconnect. Retained registers below
    # are archived assertions only. A separate run must read back the PLC.
    state = v1.decode(canonical(checkpoint(arm,data,k)))
    ack = dict(qw=state['qw'],ql=state['ql'])
    old = v1.decode(data[k-2])
    new = v1.decode(data[k-1])
    nxt = reconnect(arm,data,k,state,ack,new)
    check(nxt==k and old['tick']==k-1 and new['tick']==k,'wrong split continuation')
    return dict(first_after=k,prior_ack=state['last_sequence'],next_request=nxt,
                prefix=k-1,suffix=len(data)-k+1,checkpoint_sha256=seal(state),
                prior_collector=old['written'][5:16],next_collector=new['written'][5:16],
                prior_phase=old['qw'][15],next_phase=new['qw'][15],
                prior_pump=old['qw'][29],next_pump=new['qw'][29])


def split_exchange(arm):
    """Use the exported iterator on both sides of exchange, including the new request."""
    h = []
    for k in (X,X+1):
        first,second = review.split_records(arm,k)
        chain = sha256()
        sizes = [0,0]
        for part,rows in enumerate((first,second)):
            for rec in rows:
                check(rec['tick']==sum(sizes)+1,'dropped or duplicated scan')
                sizes[part]+=1
                chain.update(canonical(rec)+b'\n')
        check(sizes==[k-1,STOP-k],'incorrect prefix length')
        h.append(chain.hexdigest())
    check(h[0]==h[1],'pause changed transcript')
    return h[0]


def wrap_scenario():
    """No wrap occurred in V2. Generate *clock-only* vectors for the boundary."""
    report = []
    seq = 65533
    for tick in range(65534,65539):
        expected = (tick-1)%65535+1
        row = synth(tick,expected)
        seq = review.check_sequence(row,tick,seq)
        report.append([tick,seq])
    check([s for _,s in report]==[65534,65535,1,2,3],'sequence wrap')
    return dict(synthetic=True,sequence_pairs=report,
                duplicate_risk='Sequence 1 is ambiguous without an absolute tick and bound arm. No live wrap occurred.')


def synth(t,seq):
    row = dict(tick=t,seq=seq,written=[0]*108,qw=[0]*122,ql=[0]*21)
    row['written'][0] = row['qw'][0] = seq
    row['written'][5] = 5
    row['written'][14] = row['qw'][47] = seq
    row['written'][16:20] = [(t>>s)&65535 for s in (48,32,16,0)]
    row['ql'][0] = t
    return row


def dry_conformance():
    """Historical two-channel journal only. No dry command is inferred for the V2 cell."""
    directory = review.QA_ATTEMPT
    stop = directory/'planned_stop_restart.json'
    for path,value in ((directory/'dry_plc_journal.jsonl',review.DRY_HASH),
                       (directory/review.WET,v1.FIXED[v1.QA_WET]),(stop,HISTORY),
                       (directory/'manifest.json',v1.FIXED[v1.QA/'preflight/manifest.json']),
                       (ROOT/'sim/materialflow/plc_restart.py',review.LEGACY)):
        check(review.sha(path)==value,'unknown historical input '+path.name)
    meta = review.read(stop)
    final_frame = meta['frame']
    check(meta['state_before']==2,'historical restart requires the stopped state')
    done = meta['before']
    check(meta['after']==dict(done,connected=True) and done['connected'] is False,'reconnect evidence')
    dry_total = wet_total = 0
    blocks = Counter()
    order = []
    for channel,seq,regs,qw,ql in run_order(directory,final_frame):
        if channel=='wet':
            wet_total+=1
            check(regs[0]==qw[0]==seq==(wet_total-1)%65535+1 and ql[0]==wet_total,'wet order')
            if wet_total<J:
                check(dry_total==0,'unexpected dry at startup')
                continue
            order.append('W')
        else:
            dry_total+=1
            sub = (dry_total-1)%5
            expected_tick = ((dry_total-1)//5+1)*60-(30 if sub<2 else 0)
            check(regs[0]==seq==qw[0]==(dry_total-1)%65535+1 and
                  regs[1]==qw[1]==(2,1,2,1,3)[sub] and ql[0]==expected_tick and
                  sum(regs[576+i]<<s for i,s in enumerate((48,32,16,0)))==expected_tick,'dry clock')
            block = ('','C','K','S')[regs[1]]
            blocks[block]+=1
            order.append(block)
            if block=='S':
                check(order==['K','C','K','C','W','S'] and
                      wet_total==J-1+blocks['S'],'wrong macro phase order')
                order = []
    report = meta['restored']['redrive']
    check(not order and done['tick']==wet_total+1 and done['seq']==wet_total and
          report['mismatches']==0 and report['re_driven']==dict(dry=dry_total,wet=wet_total),
          'wrong historical stop boundary')
    return dict(artifact=directory.relative_to(ROOT).as_posix(),dry_source_sha256=review.DRY_HASH,
                stop_sha256=HISTORY,historical_only=True,frame=final_frame,macro_order=['K','C','K','C','wet','S'],
                prior_dry_scans=dry_total,prior_wet_scans=wet_total,blocks=dict(blocks),
                next_wet=review.next_seq(done['seq']),next_dry=review.next_seq(dry_total),
                v2_dry_evidence=False)


def report():
    check(review.sha(Path(review.__file__))==READER,'different restart reader')
    results = {}
    for arm in review.ARMS:
        data,summary = review.validated_data(arm,full=True)
        joined = observations(data)
        results[arm] = dict(summary,legacy_gap=legacy_comparison(arm,joined),
                            split_checks=[pause_test(arm,data,t) for t in SPLITS],
                            canonical_recombined_sha256=split_exchange(arm))
    return dict(verified=True,passed=True,scope='offline verification of stored V2 wet images only',
                archived_arms=results,wrap=wrap_scenario(),historical_dry=dry_conformance(),
                tool_sha256=READER,suite_sha256=review.sha(Path(__file__)),
                whole_testbed_qualified=False,live_restart_run=False,
                limitations=['The saved prefix plus verified timestamps prevent state ambiguity in this offline comparison. No hot-retention or lost in-flight command guarantee.',
                             'The V2 collector trials only used the wet channel. The historical S1 dry interleaving is checked on a different, earlier archive.',
                             'Receiver swap is a physical custody record in simulation. Replaying a PLC observation must never repeat that material transfer.'])

@pytest.fixture(scope='module')
def recovery():
    if not (review.D/review.ARMS['recovery']/review.WET).exists():
        pytest.skip('V2 native archive unavailable')
    return review.validated_data('recovery')[0]


@pytest.mark.parametrize('s,expected',[(0,1),(1,2),(65534,65535),(65535,1)])
def test_modulo(s,expected):
    assert review.next_seq(s)==expected


@pytest.mark.parametrize('s',[-1,65536,None,False,1.0])
def test_invalid_identifiers(s):
    with pytest.raises(ValueError):
        review.next_seq(s)


def test_wrap_requires_timestamp():
    assert wrap_scenario()['sequence_pairs'][2]==[65536,1]
    with pytest.raises(ValueError):
        review.check_sequence(synth(1,1),65536,65535)
    with pytest.raises(ValueError):
        review.check_sequence(synth(65536,0),65536,65535)


@pytest.mark.parametrize('name,index',[('written',0),('written',5),('written',14),('written',18),
    ('qw',0),('qw',47),('ql',0)])
def test_bad_wrap_or_reconnect_echo(name,index):
    row = synth(65536,1)
    row[name][index] = 0
    with pytest.raises(ValueError):
        review.check_sequence(row,65536,65535)


@pytest.mark.parametrize('k',SPLITS)
def test_boundaries(recovery,k):
    out = pause_test('recovery',recovery,k)
    assert out['next_request']==k and out['prefix']+out['suffix']==29737


def test_exchange_exactly_once(recovery):
    a,b = (pause_test('recovery',recovery,k) for k in (X,X+1))
    assert a['prior_phase']==7 and a['next_phase']==b['prior_phase']==5
    assert a['prior_pump']==0 and a['next_pump']==b['prior_pump']==1
    assert a['prior_collector'][5]==0 and a['next_collector'][5]==1
    assert a['prior_collector'][1:3]==a['next_collector'][1:3]==[226,30]
    assert b['next_collector'][1:3]==[223,32]


@pytest.mark.parametrize('bank,index',[('written',i) for i in range(5,16)]+
    [('qw',i) for i in (15,27,28,29,30,31,42,43,44,45,46,47,91)]+[('ql',k) for k in (0,17,18)])
def test_self_rehashed_suffix_cannot_replace_bound_input(recovery,bank,index):
    state = checkpoint('recovery',recovery,X)
    ack = dict(qw=state['qw'],ql=state['ql'])
    altered = v1.decode(recovery[X-1])
    altered[bank][index]^=1
    state['next_record_sha256'] = seal(altered)
    # A replacement self-checksum cannot change the separately pinned source.
    with pytest.raises(ValueError,match='paused'):
        reconnect('recovery',recovery,X,state,ack,altered)


@pytest.mark.parametrize('bank,index',[('input',k) for k in range(5,16)]+[('qw',0),('ql',0),('qw',29)])
def test_rehashed_prefix_does_not_change_acknowledgement(recovery,bank,index):
    state = checkpoint('recovery',recovery,X)
    state[bank][index]^=1
    bad = v1.decode(recovery[X-2])
    bad['written'],bad['qw'],bad['ql']=state['input'],state['qw'],state['ql']
    state['previous_record_sha256'] = seal(bad)
    with pytest.raises(ValueError,match='paused'):
        reconnect('recovery',recovery,X,state,dict(qw=bad['qw'],ql=bad['ql']),v1.decode(recovery[X-1]))


def test_untrusted_ledger_rehash_refused(recovery,monkeypatch):
    """In-memory tampering, no archive or temporary file writes."""
    rows = list(recovery)
    fake = v1.decode(rows[X-1])
    fake['written'][6]+=1
    rows[X-1]=canonical(fake)
    raw = b'\n'.join(rows)+b'\n'
    forged = sha256(raw).hexdigest()
    original = read_target = review.D/review.ARMS['recovery']/review.WET
    old = Path.read_bytes
    monkeypatch.setattr(Path,'read_bytes',lambda path:raw if path==read_target else old(path))
    assert review.ledger_bytes(original,forged)[X-1]==rows[X-1]
    with pytest.raises(ValueError,match='unbound'):
        review.validated_data('recovery')


def test_recomputed_hashes_do_not_hide_meter_mismatch(recovery):
    rows = list(recovery)
    fake = v1.decode(rows[X-1])
    fake['written'][7]+=1
    rows[X-1] = canonical(fake)
    with pytest.raises(ValueError,match='collector observation'):
        review.validate_joined('recovery',review.D/review.ARMS['recovery'],rows)


def test_wrong_channel_and_repeated_scan(recovery):
    k=X
    state = checkpoint('recovery',recovery,k)
    ack = dict(qw=state['qw'],ql=state['ql'])
    for sample in (k-1,k+1):
        with pytest.raises(ValueError):
            reconnect('recovery',recovery,k,state,ack,v1.decode(recovery[sample-1]))
    with pytest.raises(ValueError):
        reconnect('matched',recovery,k,state,ack,v1.decode(recovery[k-1]))
    bad = deepcopy(ack)
    bad['ql'][0]-=65535
    with pytest.raises(ValueError,match='stale'):
        reconnect('recovery',recovery,k,state,bad,v1.decode(recovery[k-1]))


@pytest.mark.parametrize('k',[None,0,1,2.0,STOP,STOP+1])
def test_invalid_partition(k):
    with pytest.raises(ValueError):
        review.split_records('recovery',k)


def test_old_rebuild_drops_v2_words(recovery):
    report = legacy_comparison('recovery',observations(recovery))
    assert report['omitted_word_counts'][5]==report['omitted_word_counts'][14]==420
    assert report['examples'][2]['actual'][1:3]==[226,30]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    args = p.parse_args()
    check(args.output.resolve().parent==OUT.resolve(),'use a new report in restart/')
    OUT.mkdir(exist_ok=True)
    with args.output.open('x',encoding='utf8',newline='\n') as file:
        try:
            result = report()
        except Exception as error:
            json.dump(dict(verified=False,passed=False,reason=repr(error),reader=READER),file)
            raise
        json.dump(result,file,allow_nan=False,indent=2)
        file.write('\n')
    print(result['verified'],result['historical_dry'])


if __name__=='__main__':
    main()
