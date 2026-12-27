"""Offline STOPPING regression of the complete S1 V2 and V3 generated programs.
No PLC owner, simulator, network connection, or external actuator.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
GROUP = ROOT/'outputs/plantarena_plc_20261221'
OUT = GROUP/'stop_checks'
QA = ROOT/'outputs/s1_release_20261221/trial01/short/run01/attempt_1'
PRIME = GROUP/'v2_matched01'
HEADERS = ROOT/'external/strucpp/src/runtime/include'
DRY = QA/'dry_plc_trace.jsonl.gz'
WET = QA/'native_line/wet_plc_trace.jsonl'
BOOT = PRIME/'native_line/wet_plc_trace.jsonl'
JOIN, LAST = 29318, 6792
PINS = {
    DRY: 'd0d55371e293669e1efa1d09992fcc8df89c2d749908a790b603780ff215bc18',
    WET: '3af046145967508566c66d8f2ea0a660b2804e4f0e9a89cca9ccb1f350391d43',
    BOOT: 'ec61ddc9425015f74984f9c708183ed5731ce76127c8970244d1726eb2f50269',
    QA/'native_line/join.json': '057fd015e5eef80312a2c55b56bac996ad5ad247abb98ca3ef557c1ed29860d5',
    QA/'filler_events.json': '9bc0bdd601c265bf80bd03d6b20c7197764aaa92ef26e5b23a75fb01becaf3bf',
    QA/'dry_plc_summary.json': 'baaad1f9ddeada51165b3af38f501be2c403dc9e3dfbe4d3fcf95751245aafb9',
    QA/'planned_stop_restart.json': '446c73be6e935567d117d5f974dbf5a92373db2f8fe0758eb89f1b89b00a1e71',
    QA/'liquid_transfer_events.json': '5f24ef06a8a68585cf355e7aa7604ffa6d29ba6d1a99e74a9d2b7f4b2763879d',
}
BUILDS = {
    '2': ('d6bbb9d63158fa3e33dff32f25e72cbb53f4249722d5143ef696fc3166fe7895',
          'dcff1e6ac52a4d9e7d2e796ef13e1d834be17d996652a883557cff7f8325c9eb'),
    '3': ('b172fe9abffc9d5763ab039a8a76fbb5eba47f518765dfe9b4fb9de03d120e55',
          '2f022816a513d952df714defbe10317df230466204bd254782c634cd53606a9c'),
}
HEADER = '6ae1e68c6b28c850f09bd5cce820e68de62154acd0e8662b777d2f74b8b9cc92'
HEADER_SET = '8e7b58d6d945a5de51c1508c90065ce2d7fcda1f32a804f730df7c2d222fb073'
# Stop in C sees state from prior S. Units are 100 ms.
STOPS = dict(idle=3900, clamp=3914, lower=3921, fill=4000, tail=4310,
             raise_nozzle=4329, unclamp=4335, done=4340)
NEGATIVES = ('home_lost','stale_echo','wrong_grams','receiver_wait','blocked_feed')
CASES = [*STOPS,*NEGATIVES]
FIELDS = ('case scan before phase item cmd done allow head valve route failure stop mask '
          'ext_a ext_b in_b fill_depart wet_hold dry_diff wet_diff ref_phase ref_item ref_cmd '
          'ref_done ref_head ref_valve in_item bits flow valve_position quiet raised clear').split()


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def read(path):
    return json.loads(path.read_bytes())


def verify(version):
    folder = GROUP/('build0'+version)
    gen = folder/'generated'
    receipt = folder/'build_receipt.json'
    check((sha(receipt),sha(gen/'generated.cpp')) == BUILDS[version]
          and sha(gen/'generated.hpp') == HEADER, 'Unpinned compiler output')
    meta = read(receipt)
    known = {x['path']:x['sha256'] for x in meta['files']}
    st = ROOT/f'plc/collector/StartupCollectorV{version}.st'
    compiler = gen/'compile_receipt.json'
    plan = folder/'plant_gc/plan_constants.json'
    merged = folder/'plant_gc/PlantControl.st'
    for p in (compiler, plan, merged):
        check(sha(p) == known[relative(p)], 'Archived source drift')
    check(sha(st) == read(plan)['collector']['source'] and merged.read_bytes().count(st.read_bytes()) == 1
          and sha(merged) == read(plan)['program_sha256'] == read(compiler)['source_sha256']
          and read(compiler)['compiler_revision'] == meta['compiler_revision'], 'ST binding')
    headers = {p.name:sha(p) for p in HEADERS.glob('*.hpp')}
    check(hashlib.sha256(json.dumps(headers,sort_keys=True,separators=(',',':')).encode()).hexdigest()
          == HEADER_SET, 'Changed compiler headers')
    return {relative(p):sha(p) for p in (receipt,st,merged,plan,compiler,gen/'generated.cpp',gen/'generated.hpp')}


LAYOUTS = {True: struct.Struct('<108H122H21q'), False: struct.Struct('<1104H372H162q')}


def image(row, wet):
    regs = row['written']
    seq = row['seq']
    check(seq == row['qw'][0] and not row.get('diff') and not row.get('mismatch'), 'PLC disagreement')
    if wet:
        check(seq == regs[0] == row['tick'] == row['ql'][0], 'Wet sequence')
    else:
        check(regs[0] == 0 and row['tick'] == row['ql'][0] and row['rebuilt_ok'], 'Dry sequence')
        regs = [seq, *regs[1:]]  # journal saved before request stamping
    return LAYOUTS[wet].pack(*regs,*row['qw'],*row['ql'])


def make_inputs(path):
    check(all(sha(p) == digest for p,digest in PINS.items()), 'Historical evidence changed')
    check(read(QA/'native_line/join.json')['join_tick'] == JOIN, 'Join offset')
    with BOOT.open('rb') as prime, WET.open('rb') as wet, gzip.open(DRY) as dry, path.open('xb') as f:
        for i in range(1, JOIN+420):
            record = json.loads(next(prime))
            check(record['tick'] == i, 'Prime grid')
            block = image(record,True)
            if i < JOIN:
                check(block == image(json.loads(next(wet)),True), 'Different pre-join image')
            f.write(block)
        for n in range(1, LAST+1):
            for j, k in enumerate(('K','C','K','C','S')):
                if k == 'S':
                    r = json.loads(next(wet))
                    check(r['tick'] == JOIN+n-1 and not any(r['written'][5:16]), 'Joined wet scan')
                    f.write(image(r,True))
                r = json.loads(next(dry))
                check(r['block'] == k and r['seq'] == 5*(n-1)+j+1 and
                      r['tick'] == 60*n-(30 if j < 2 else 0), 'K C K C W S order')
                f.write(image(r,False))
        check(not any(next(src,None) for src in (prime, wet, dry)), 'Trailing inputs')

# Compile the unmodified generated.cpp as a separate translation unit.
# No runtime shim. The generated located-variable table stays process-local.
DRIVER = r'''
#include "generated.hpp"
#include <cstdint>
#include <cmath>
#include <cstring>
#include <iostream>
#include <vector>
#include <stdexcept>
using namespace strucpp;
using U = uint16_t;
using L = int64_t;
constexpr int JOIN=29318, LAST=6792;
template<int N,int Q,int M>
struct Scan {
  U in[N], word[Q];
  L lng[M];
  void read(){
    if(!std::cin.read((char*)in,sizeof in) || !std::cin.read((char*)word,sizeof word)
        || !std::cin.read((char*)lng,sizeof lng)) throw std::runtime_error("Incomplete scan");
  }
};
using Wet=Scan<108,122,21>;
using Dry=Scan<1104,372,162>;
struct Macro { Dry dry[5]; Wet wet; };

struct Map {
  void *iw[616]{},*il[223]{},*qw[522]{},*ql[221]{};
  Map() {
    for(auto &v:locatedVars){
      bool in=v.area==LocatedArea::Input, word=v.size==LocatedSize::Word;
      auto a=in?(word?iw:il):(word?qw:ql);
      if(!v.pointer || a[v.byte_index]) throw std::runtime_error("Binding");
      a[v.byte_index]=v.pointer;
    }
  }
  template<class T> T get(void *src){
    T x=0;
    if(src) std::memcpy(&x,src,sizeof(x)); // unused reserved output
    return x;
  }
  template<class R> void load(const R &s, bool w){
    int nw=w?16:576, nl=w?23:132;
    for(int j=0;j<nw;j++) std::memcpy(iw[(w?600:0)+j],&s.in[j],2);
    for(int j=0;j<nl;j++){
      uint64_t x=0;
      for(int k=0;k<4;k++) x=x*65536+s.in[nw+4*j+k];
      std::memcpy(il[(w?200:0)+j],&x,8);
    }
  }
  template<class R> int compare(const R &s,bool w,bool skip_collector=false){
    int diff=0;
    for(unsigned j=0;j<sizeof(s.word)/2;j++){
      if(skip_collector && (j==15 || (27<=j && j<=31) || (43<=j && j<=47))) continue;
      diff+=get<U>(qw[(w?400:0)+j])!=s.word[j];
    }
    for(unsigned j=0;j<sizeof(s.lng)/8;j++) diff+=get<L>(ql[(w?200:0)+j])!=s.lng[j];
    return diff;
  }
};

int main(int argc,char **argv){
  if(argc<2) return 2;
  std::ios::sync_with_stdio(false);
  std::vector<Wet> boot(JOIN+420);
  std::vector<Macro> data(LAST+1);
  for(int i=1;i<JOIN+420;++i) boot[i].read();
  for(int n=1;n<=LAST;n++) {
    auto &d=data[n];
    for(int j=0;j<4;j++) d.dry[j].read();
    d.wet.read(); d.dry[4].read();
  }
  char extra;
  if(std::cin.get(extra)) return 3;
  STARTUPCOLLECTOR parked;
  {
    Program_PLANTCONTROL plc;
    Map map;
    for(int i=1;i<JOIN+420;++i) {
      map.load(boot[i],true); plc.run();
      if(map.compare(boot[i],true)) {std::cerr<<"Prime mismatch at "<<i;return 4;}
    }
    parked=plc.C_COLLECTOR;
    if(parked.PHASE!=6 || !parked.PERMIT || parked.CUPDOSES!=1) return 5;
  }
  for(int c=0;c<argc-1;c++) {
    Program_PLANTCONTROL plc;
    Map map;
    int stop=std::stoi(argv[c+1]);
    for(int i=1;i<JOIN;i++) {
      map.load(boot[i],true); plc.run();
      if(map.compare(boot[i],true)) return 6;
    }
    // Synthetic state splice. No transfer of the collector run's wet balances.
    plc.C_COLLECTOR=parked;
    int horizon=stop==4000?LAST:(stop<0?4002:4440);
    for(int n=1;n<=horizon;n++) {
      const auto &d=data[n];
      int drydiff=0;
      auto dry=[&](int j){
        map.load(d.dry[j],false);
        if((j==1 || j==3) && stop!=4000) {
          bool requested=stop>0 && n*60-(j==1?30:0)>=stop*60;
          plc.PSTOPSEQ_1=requested; plc.PSTOPCMD_1=requested;
        }
        plc.run();
        drydiff+=map.compare(d.dry[j],false);
      };
      for(int j=0;j<4;j++) dry(j);
      const auto &s=d.dry[4];
      auto before=plc.FB.STATE.get();
      map.load(d.wet,true);
      for(int k=5;k<16;k++) std::memcpy(map.iw[600+k],&boot.back().in[k],2);
      plc.C_INECHO=plc.W_REQ;
      // Previous S input at the wet interval's left edge.
      if(n>1) {
        const auto &prev=data[n-1].dry[4];
        plc.C_INUP=(prev.in[513]&32)!=0;
        plc.C_INCLEAR=prev.in[511]==0;
        // K and C have already replaced the located S inputs with zeros.
        auto kg=[&](int k){
          uint64_t bits=0;
          for(int j=0;j<4;j++) bits=bits*65536+prev.in[576+4*k+j];
          L value;
          std::memcpy(&value,&bits,8);
          return value/1099511627776.;
        };
        plc.C_INQUIET=std::abs(kg(127))<1e-6 && std::abs(kg(129))<1e-4;
      }
      if(n==4000){
        if(stop==-1) plc.C_INFLAGS=1;
        if(stop==-2) plc.C_INECHO=0;
        if(stop==-3) plc.C_INCUPG=45;
      }
      if(stop==-4 && n>=3925) plc.W_M2RECEIVER=1099511627776LL;
      plc.run();
      int wetdiff=map.compare(d.wet,true,true);
      if(stop==-5 && n==3924) {
        map.load(s,false);
        plc.FBITS_2=plc.FBITS_2.get() & ~4;
        plc.run();
        drydiff+=map.compare(s,false);
      } else dry(4);
      if(plc.SAFELATCHED_1 || plc.W_SAFELATCHED) {
        std::cerr<<"Controller latch "<<c<<" "<<n;
        return 7;
      }
      std::cout<<c<<' '<<n<<' '<<before<<' '<<plc.FSTATE_2.get()<<' '<<plc.FCITEM_2.get()
       <<' '<<plc.FCMD_2.get()<<' '<<plc.FNDONE_2.get()<<' '<<plc.C_OUTPERMIT.get()
       <<' '<<plc.W_S2BSTATE.get()<<' '<<plc.W_R11.get()<<' '<<plc.C_OUTDESTINATION.get()
       <<' '<<plc.C_OUTFAILURE.get()<<' '<<plc.PSTOPSTATE_1.get()<<' '<<plc.PSTOPINFLIGHT_1.get()
       <<' '<<plc.SPERMIT.at(9).get()<<' '<<plc.SPERMIT.at(25).get()<<' '<<plc.SPERMIT.at(26).get()
       <<' '<<plc.SPERMIT.at(27).get()<<' '<<plc.W_PQHOLD.get()<<' '<<drydiff<<' '<<wetdiff
       <<' '<<s.word[170]<<' '<<s.word[172]<<' '<<s.word[174]<<' '<<s.word[176]
       <<' '<<d.wet.word[91]<<' '<<d.wet.word[42]<<' '<<s.in[511]<<' '<<s.in[513]
       <<' '<<plc.FFLOW_2.get()<<' '<<plc.FVALVE_2.get()<<' '<<plc.C_INQUIET.get()
       <<' '<<plc.C_INUP.get()<<' '<<plc.C_INCLEAR.get()<<'\n';
    }
  }
}
'''

def command(argv):
    if os.name == 'nt':
        loc = '/mnt/'+ROOT.drive[0].lower()+ROOT.as_posix()[2:]
        return ['wsl.exe','-d','CPS-OpenModelica-1.27.1','--cd',loc,'--exec',*argv]
    return argv


def native(folder, version, data, source):
    pin = verify(version)
    gen = GROUP/('build0'+version)/'generated'
    dst = folder/('v'+version)
    dst.mkdir()
    exe = dst/'isolated'
    opts = ['/usr/bin/g++','-std=c++17','-O1','-DSTRUCPP_THREADED','-fno-gnu-unique',
            '-I',relative(gen),'-I',relative(HEADERS),relative(gen/'generated.cpp'),
            relative(source),'-o',relative(exe)]
    def call(name,args,stdin=None):
        with (dst/(name+'.stdout')).open('xb') as out, (dst/(name+'.stderr')).open('xb') as err:
            p = subprocess.run(command(args),cwd=ROOT,stdin=stdin or subprocess.DEVNULL,
                               stdout=out,stderr=err,timeout=180)
        check(p.returncode == 0, f'{name} exited {p.returncode}, see {relative(dst)}')
    call('version',['/usr/bin/g++','--version'])
    call('compile',opts)
    check(pin == verify(version) and source.read_bytes() == DRIVER.encode(), 'Source changed')
    args = [relative(exe), *map(str, STOPS.values()), *map(str,range(-1,-len(NEGATIVES)-1,-1))]
    with data.open('rb') as f:
        call('run',args,f)
    return dict(files=pin, compile=opts, argv=args, compiler=(dst/'version.stdout').read_text().splitlines()[0],
                binary_sha256=sha(exe), output_sha256=sha(dst/'run.stdout'))


def execute(folder):
    folder=folder.resolve()
    check(folder.parent==OUT.resolve() and folder.name.isidentifier() and not folder.exists(),'Fresh output required')
    folder.mkdir()
    data=folder/'images.bin'
    make_inputs(data)
    source=folder/'driver.cpp'
    source.write_bytes(DRIVER.encode())
    earlier=sha(data)
    report = dict(input_sha256=earlier, driver_sha256=sha(source), cases=CASES,
                  sources={relative(k):v for k,v in PINS.items()}, headers=HEADER_SET)
    for version in BUILDS:
        report[version]=native(folder,version,data,source)
        print('Native V'+version+' finished',flush=True)
    check(sha(data)==earlier,'Inputs changed')
    with (folder/'builds.json').open('x',encoding='utf8',newline='\n') as f:
        json.dump(report,f,indent=2)


def decode(folder, version):
    grouped={name:[] for name in CASES}
    last=-1
    with (folder/('v'+version)/'run.stdout').open('rb') as stream:
        for raw in stream:
            r=dict(zip(FIELDS,map(int,raw.split()),strict=True))
            k=r['case']
            check(k in (last,last+1) and 0<=k<len(CASES),'Reordered scenario')
            rows=grouped[CASES[k]]
            check(r['scan']==len(rows)+1,'Missing or repeated macro scan')
            if rows:
                prev=rows[-1]
                quiet=abs(prev['flow']/2**40)<1e-6 and abs(prev['valve_position']/2**40)<1e-4
                check(r['quiet']==int(quiet) and r['raised']==bool(prev['bits']&32)
                      and r['clear']==int(not prev['in_item']),'Stale previous S reading')
            rows.append(r)
            last=k
    for k,rows in grouped.items():
        check(len(rows)==(LAST if k=='fill' else 4002 if k in NEGATIVES else 4440),'Incomplete case')
    return grouped


def measure(name, rows, version):
    s=STOPS.get(name,4000)
    event=rows[s-1]
    window=rows[3799:4440]
    for r in rows:
        if r['stop'] in (1,2):
            check(not r['ext_a'] and not r['ext_b'] and r['wet_hold'],'New order during stop')
        if r['stop']==2:
            check(not r['mask'] and not r['in_b'] and not r['fill_depart'],'STOPPED scope')
    def differences(keys):
        return [r['scan'] for r in window if any(r[k]!=r['ref_'+k] for k in keys)]
    f=differences(['phase','item','cmd','done'])
    h=differences(['head','valve'])
    paths=('before','phase','item','cmd','allow','head','valve','route','failure','mask','stop')
    result=dict(scan=s, at_scan={k:event[k] for k in paths},
                first_filler_difference=f[0] if f else None, filler_difference_scans=len(f),
                first_head_difference=h[0] if h else None, head_difference_scans=len(h),
                end_at_window={k:window[-1][k] for k in ('scan','phase','done','mask')},
                stop_transitions=[[x['scan'],x['stop']] for i,x in enumerate(rows)
                                  if not i or rows[i-1]['stop']!=x['stop']])
    if name in STOPS:
        check(event['before']==list(STOPS).index(name)+1 and event['stop']==1,'Wrong stop phase')
        if version=='3':
            check(not f and not h and all(r['allow'] for r in rows),'V3 work interruption')
            check(all(r['route']==(2 if r['head'] in (2,4) else 0) for r in rows),'V3 route')
        else:
            check(not event['allow'] and not event['cmd'],'Loss of V2 negative control')
    if name=='fill':
        result.update(dry_difference_fields=sum(x['dry_diff'] for x in rows),
                      wet_difference_fields=sum(x['wet_diff'] for x in rows),
                      stop_samples=sum(x['stop']==2 for x in rows),
                      terminal_phase=rows[-1]['phase'],terminal_done=rows[-1]['done'],
                      first_mismatch=next((x['scan'] for x in rows if x['dry_diff'] or x['wet_diff']),None),
                      route2_tail_scans=sum(r['route']==2 and r['head']==4 for r in window))
        check(event['item']==2006 and event['ref_cmd']==23 and event['ref_head']==2,'Wrong historical B005')
        if version=='3':
            check(result['first_mismatch'] is None and result['stop_samples']==100,'Archive parity')
        else:
            check(result['first_mismatch']==4000 and event['head']==4,'V2 interruption missing')
    if name in ('home_lost','stale_echo','wrong_grams'):
        code={'home_lost':15,'stale_echo':2,'wrong_grams':21}[name]
        check(all(r['failure']==code and not any(r[k] for k in ('cmd','allow','valve','route'))
                  for r in rows[s-1:]),'Invalid station authorization')
    if name=='receiver_wait':
        check(all(r['head']==3 and r['valve']==0 and r['route']==(0 if version=='3' else 2)
                  for r in rows[3924:]),'Waiting grant')
    if name=='blocked_feed':
        result['withheld_cmd']=rows[3923]['cmd']
        result['next_wet_valve']=rows[3924]['valve']
        check(not (rows[3923]['cmd']&16) and not rows[3924]['valve'],'Missing clamp did not block feed')
    return result


def review(folder):
    meta=read(folder/'builds.json')
    check(meta['cases']==CASES and meta['input_sha256']==sha(folder/'images.bin')
          and meta['driver_sha256']==sha(folder/'driver.cpp')
          and (folder/'driver.cpp').read_bytes()==DRIVER.encode()
          and meta['headers']==HEADER_SET and meta['sources']=={relative(p):h for p,h in PINS.items()}
          and all(sha(p)==h for p,h in PINS.items()), 'Evidence binding')
    results={}
    for v in BUILDS:
        base=folder/('v'+v)
        check(verify(v)==meta[v]['files'] and sha(base/'isolated')==meta[v]['binary_sha256']
              and sha(base/'run.stdout')==meta[v]['output_sha256'], 'Binary or trace changed')
        results[v]={k:measure(k,rows,v) for k,rows in decode(folder,v).items()}
    packets=read(QA/'liquid_transfer_events.json')
    tail=[r for r in packets if r['actual_receiver']=='B005' and r['tick']>430*600]
    return dict(scope='Open-loop register replay with one synthetic collector state transplant. '
                      'No startup-to-package physical test, restart, transport runtime, or new qualification.',
                reader_sha256=sha(Path(__file__)),builds_sha256=sha(folder/'builds.json'),
                historical_packets=dict(after_request_kg=sum(x['body_received'][0] for x in tail),
                    from_432_4s_kg=sum(x['body_received'][0] for x in tail if x['tick']>=4324*60)),
                tick_s=.1, boot_wet_scans=JOIN+419, prefix_wet_scans=JOIN-1,
                original_schedule=dict(dry=5*LAST,wet=LAST),
                fields=FIELDS,versions=results,whole_testbed_qualified=False)


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--read-only',action='store_true',help='Print an existing evidence review')
    args=p.parse_args()
    if not args.read_only:
        execute(args.folder)
    report=review(args.folder)
    text=json.dumps(report,indent=2,allow_nan=False)
    if args.read_only:
        print(text)
    else:
        with (args.folder/'report.json').open('x',encoding='utf8',newline='\n') as f:
            f.write(text+'\n')

