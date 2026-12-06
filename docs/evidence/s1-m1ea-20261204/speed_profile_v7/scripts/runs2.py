import json,sys,glob,os,ast,time
roots=sys.argv[1:]
def args_of(log):
    try:
        with open(log,encoding='utf-8',errors='replace') as f:
            for i,line in enumerate(f):
                if line.startswith('Passing the following args'):return ast.literal_eval(line.split(':',1)[1].strip())
                if i>400:break
    except FileNotFoundError:pass
    return []
FLAGS=['--record-period-s','--cell-control','--dose-coupling','--robot-jobs','--robot-control','--boundary-supply','--grip-hold-lock','--surface-rest-off',
       '--scrap-tray-exchange','--grip-load-instruments','--order-count','--unload-profile','--drop-recovery','--boundary-backpressure-hold-s']
def opt(a,k):
    if k in a:
        i=a.index(k);v=a[i+1] if i+1<len(a) and not a[i+1].startswith('--') else True
        return str(v).replace('\\','/').split('/')[-1]
    return None
out=[]
for root in roots:
    for ck in glob.glob(root+'/**/clock_driver_checks.json',recursive=True):
        d=os.path.dirname(ck);pg=os.path.join(d,'progress.json')
        if not os.path.exists(pg):continue
        try:sim=json.load(open(pg))['sim_s']
        except Exception:continue
        wall=os.path.getmtime(pg)-os.path.getmtime(ck)
        if sim<20 or wall<=0:continue
        a=args_of(d+'.log')
        nbody=None
        try:
            m=json.load(open(os.path.join(d,'manifest.json')));nbody=len(m.get('initial_locations',{}))
        except Exception:pass
        out.append((os.path.getmtime(ck),d.replace('\\','/').split('outputs/')[-1],sim,wall/(sim*120)*1e3,nbody,{k[2:]:opt(a,k) for k in FLAGS if opt(a,k) is not None},opt(a,'--plan')))
for t,d,sim,ms,nb,f,plan in sorted(out):
    print(time.strftime('%m-%d',time.localtime(t)),f'{d[:58]:58s} sim{sim:7.0f} ms/fr{ms:6.1f} bodies={nb} plan={plan} {f}')
