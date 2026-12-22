#!/usr/bin/env python3
"""Catalogue single-pod chaos batch. Run from the project using Python 3.10+."""
import argparse, datetime as dt, fcntl, gzip, hashlib, json, os, random, re, signal, subprocess, sys, time, traceback, uuid
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[2]
K = ['kubectl', '--context', 'kind-sre-lab', '-n', 'sock-shop']
BASELINE, OBSERVE, TRIGGER, DURATION, COOLDOWN = 90, 270, 95, 480, 60
RATE, SLO = 50, .995
BASE = os.environ.get('BASE_URL', 'http://172.22.0.2:30001')
PROM = os.environ.get('K6_PROMETHEUS_RW_SERVER_URL', 'http://172.22.0.2:30090/api/v1/write')
PROM_BASE = PROM.removesuffix('/api/v1/write')
UTC = dt.timezone.utc

def stamp(): return dt.datetime.now(UTC).isoformat()
def epoch(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n')
def append(path, obj):
    with path.open('a') as f: f.write(json.dumps(obj, ensure_ascii=False) + '\n')
def note(d, event, **kw):
    append(d/'timeline.jsonl', dict(time=stamp(), event=event, **kw))
    print(f'{stamp()} {d.name} {event}', flush=True)

def cmd(d, args, check=True, timeout=45):
    t = stamp()
    try:
        p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        append(d/'commands.jsonl', dict(start=t, end=stamp(), argv=args, rc=p.returncode, stdout=p.stdout, stderr=p.stderr))
        if check and p.returncode: raise RuntimeError(f'Command failed: {args}; see commands.jsonl')
        return p.stdout if p.returncode == 0 else None
    except subprocess.TimeoutExpired as e:
        append(d/'commands.jsonl', dict(start=t, end=stamp(), argv=args, error=str(e)))
        if check: raise
        return None

def get(d, *args, check=True):
    out = cmd(d, K+['get', *args, '-o', 'json'], check=check)
    return json.loads(out) if out else None

def pods(d): return get(d, 'pods', '-l', 'name=catalogue')['items']
def ready(p):
    return not p['metadata'].get('deletionTimestamp') and any(c['type']=='Ready' and c['status']=='True' for c in p.get('status',{}).get('conditions',[]))
def uid(p): return p['metadata']['uid']
def name(p): return p['metadata']['name']
def podinfo(p):
    m, s = p['metadata'], p.get('status', {})
    return dict(name=m['name'], uid=m['uid'], created=m['creationTimestamp'], deletion=m.get('deletionTimestamp'), node=p['spec'].get('nodeName'), phase=s.get('phase'), ready=ready(p), conditions=s.get('conditions',[]), containers=s.get('containerStatuses',[]))
def host(d):
    data = {}
    for f in ('/proc/meminfo','/proc/vmstat','/proc/stat','/proc/pressure/memory','/proc/pressure/cpu','/proc/loadavg'):
        try:
            lines = Path(f).read_text().splitlines()
            if f.endswith('vmstat'): lines = [x for x in lines if x.startswith(('pswpin ','pswpout ','pgmajfault ','oom_kill '))]
            if f.endswith('/stat'): lines = lines[:1]
            data[f] = lines
        except OSError as e: data[f] = str(e)
    append(d/'host.jsonl', dict(time=stamp(), **data))

def healthy(d, count, timeout=90):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        pp=pods(d)
        if len(pp)==count and all(map(ready,pp)):
            try:
                r=requests.get(BASE+'/catalogue',timeout=5)
                if r.status_code==200 and isinstance(r.json(),list) and r.json(): return pp
            except (requests.RequestException, ValueError): pass
        time.sleep(3)
    raise RuntimeError('Expected replica count and valid catalogue response not reached')

def manifest(tool, rid):
    m={'name':rid,'namespace':'sock-shop'}
    if tool=='chaosmesh':
        return dict(apiVersion='chaos-mesh.org/v1alpha1',kind='PodChaos',metadata=m,spec=dict(action='pod-kill',mode='one',gracePeriod=0,selector=dict(namespaces=['sock-shop'],labelSelectors={'name':'catalogue'})))
    env=[dict(name=k,value=v) for k,v in [('TOTAL_CHAOS_DURATION','10'),('CHAOS_INTERVAL','10'),('PODS_AFFECTED_PERC','0'),('FORCE','true')]]
    return dict(apiVersion='litmuschaos.io/v1alpha1',kind='ChaosEngine',metadata=m,spec=dict(engineState='active',annotationCheck='false',appinfo=dict(appns='sock-shop',applabel='name=catalogue',appkind='deployment'),chaosServiceAccount='pod-delete-sa',jobCleanUpPolicy='retain',experiments=[dict(name='pod-delete',spec=dict(components=dict(env=env,statusCheckTimeouts=dict(delay=2,timeout=300))))]))

def mesh_injection(obj):
    records=obj.get('status',{}).get('experiment',{}).get('containerRecords',[])
    found=[]
    for r in records:
        for e in r.get('events',[]):
            if e.get('operation')=='Apply' and e.get('type')=='Succeeded': found.append((epoch(e['timestamp']),r['id'].split('/')[-1]))
    if len(found)==1 and sum(r.get('injectedCount',0) for r in records)==1: return found[0]
    return None

def litmus_logs(d, before_names):
    allp=get(d,'pods',check=False)
    if allp is None: return []
    found=[]
    for p in allp['items']:
        n=name(p)
        if n in before_names or not (n.startswith('pod-delete-') or n.startswith(d.name+'-runner')): continue
        out=cmd(d,K+['logs',n,'--all-containers=true'],check=False)
        if out is None: continue
        (d/f'{n}.log').write_text(out)
        for line in out.splitlines():
            if 'Killing the following pods' not in line: continue
            t=re.search(r'time="([^"]+)"',line)
            target=re.search(r'PodName="?([a-z0-9-]+)',line)
            if t and target: found.append((epoch(t.group(1)),target.group(1)))
    return found

def prom_export(d, start, end):
    rid=d.name
    qs={'sli':f'k6_service_success_rate{{testid="{rid}"}}','http_errors':f'k6_http_req_failed_rate{{testid="{rid}"}}','request_rate':f'rate(k6_http_reqs_total{{testid="{rid}"}}[30s])','p95':f'k6_http_req_duration_p95{{testid="{rid}"}}','replicas':'kube_deployment_status_replicas_available{namespace="sock-shop",deployment="catalogue"}','cpu':'rate(container_cpu_usage_seconds_total{namespace="sock-shop",container="catalogue"}[30s])','memory':'container_memory_working_set_bytes{namespace="sock-shop",container="catalogue"}'}
    result={}
    for key,q in qs.items():
        try:
            r=requests.get(PROM_BASE+'/api/v1/query_range',params=dict(query=q,start=start,end=end,step=5),timeout=15); r.raise_for_status(); result[key]={'query':q,'response':r.json()}
        except (requests.RequestException,ValueError) as e: result[key]={'query':q,'error':str(e)}
    write(d/'prometheus.json',result)

def summarize(d,t0):
    b=[]; a=[]; dropped=0; first=float('inf'); last=0; total=0; errors=0
    with gzip.open(d/'k6.json.gz','rt') as f:
        for line in f:
            x=json.loads(line)
            if x.get('type')!='Point': continue
            met=x.get('metric'); v=x['data']['value']
            if met=='dropped_iterations': dropped+=int(v)
            if met!='service_success': continue
            ts=epoch(x['data']['time']); total+=1; errors+=int(v==0); first=min(first,ts); last=max(last,ts)
            if t0-BASELINE<=ts<t0: b.append(v)
            elif t0<=ts<t0+OBSERVE: a.append(v)
    if first>t0-BASELINE or last<t0+OBSERVE or len(b)<.95*RATE*BASELINE or len(a)<.95*RATE*OBSERVE or dropped:
        raise RuntimeError(f'Incomplete observation or dropped iterations: baseline={len(b)}, post={len(a)}, dropped={dropped}')
    if sum(b)/len(b)<SLO: raise RuntimeError('Pre-injection SLI below SLO')
    bad=len(a)-int(sum(a))
    return dict(total_requests=total,total_errors=errors,baseline_requests=len(b),baseline_sli=sum(b)/len(b),post_requests=len(a),post_errors=bad,post_sli=sum(a)/len(a),dropped_iterations=dropped,monthly_budget_requests=648000,modeled_monthly_budget_used_pct=100*bad/648000)

def run(batch, idx, cfg, tool, rep):
    rid=f'sre-{cfg.lower()}-{tool}-{uuid.uuid4().hex[:10]}'
    d=batch/rid; d.mkdir(); count=3 if cfg=='C2' else 1
    meta=dict(run_id=rid,index=idx,config=cfg,tool=tool,rep=rep,service='catalogue',rate=RATE,baseline_s=BASELINE,observe_s=OBSERVE,duration_s=DURATION,cooldown_s=COOLDOWN,started=stamp(),status='running')
    write(d/'meta.json',meta); p=None; created=False; kind='podchaos' if tool=='chaosmesh' else 'chaosengine'
    try:
        note(d,'configure')
        cmd(d,['bash','scripts/deney/apply_config.sh',cfg],timeout=720)
        before=healthy(d,count); write(d/'pods-before.json',before)
        write(d/'deployment.json',get(d,'deployment','catalogue'))
        write(d/'pdb.json',get(d,'pdb'))
        write(d/'events-before.json',get(d,'events'))
        before_names={name(x) for x in get(d,'pods')['items']}
        env=os.environ.copy(); env.update(BASE_URL=BASE,K6_PROMETHEUS_RW_SERVER_URL=PROM,K6_PROMETHEUS_RW_TREND_STATS='avg,p(95),p(99),max',K6_PROMETHEUS_RW_STALE_MARKERS='true')
        write(d/'injection.json',manifest(tool,rid))
        cmd(d,K+['create','--dry-run=server','-f',str(d/'injection.json')])
        with (d/'k6.log').open('w') as log:
            p=subprocess.Popen(['k6','run','-e',f'RATE={RATE}','-e',f'DURATION={DURATION}s','--tag',f'testid={rid}','-o','experimental-prometheus-rw','--out',f'json={d}/k6.json.gz','load/k6.js'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            start=time.time(); mono=time.monotonic(); note(d,'load_started',epoch=start)
            last_poll=0; last_progress=0; injection=None; obj=None
            while p.poll() is None:
                elapsed=time.monotonic()-mono
                if elapsed>DURATION+60: raise RuntimeError('k6 timed out')
                if elapsed-last_progress>=30:
                    note(d,'progress',elapsed_s=round(elapsed,1)); last_progress=elapsed
                if elapsed>=TRIGGER and not created:
                    # Check that pre-injection pods are stable and the target set is unchanged.
                    current=pods(d)
                    if {uid(x) for x in current}!={uid(x) for x in before} or not all(map(ready,current)): raise RuntimeError('Target pods changed before injection')
                    meta['trigger_epoch']=time.time(); note(d,'trigger_requested',epoch=meta['trigger_epoch'])
                    created=True; cmd(d,K+['create','-f',str(d/'injection.json')])
                if elapsed-last_poll>=3 or last_poll==0:
                    pp=pods(d); append(d/'pods-timeline.jsonl',dict(time=stamp(),pods=[podinfo(x) for x in pp])); host(d); last_poll=elapsed
                    if created and injection is None:
                        if tool=='chaosmesh':
                            obj=get(d,kind,rid,check=False); injection=mesh_injection(obj) if obj else None
                        else:
                            hits=litmus_logs(d,before_names); injection=hits[0] if len(hits)==1 else None
                        if injection:
                            meta['injection_epoch'],meta['target_pod']=injection; note(d,'injection_confirmed',epoch=injection[0],target=injection[1]); write(d/'meta.json',meta)
                time.sleep(.4)
            if p.returncode: raise RuntimeError(f'k6 exit {p.returncode}')
        end=time.time(); note(d,'load_finished',epoch=end)
        if not created: raise RuntimeError('No injection requested')
        obj=get(d,kind,rid); write(d/'chaos-result.json' if tool=='chaosmesh' else d/'engine.json',obj)
        if tool=='chaosmesh': injection=mesh_injection(obj)
        else:
            hits=litmus_logs(d,before_names); injection=hits[0] if len(hits)==1 else None
            result=get(d,'chaosresult',rid+'-pod-delete'); write(d/'chaos-result.json',result)
            st=result.get('status',{}).get('experimentStatus',{})
            if st.get('phase')!='Completed' or st.get('verdict')!='Pass': raise RuntimeError(f'Litmus result: {st}')
        if not injection: raise RuntimeError('Exactly one successful injection could not be verified')
        t0,target=injection; meta.update(injection_epoch=t0,target_pod=target)
        after=healthy(d,count); write(d/'pods-after.json',after)
        old={uid(x):x for x in before}; new={uid(x):x for x in after}; lost=set(old)-set(new); added=set(new)-set(old)
        if len(lost)!=1 or len(added)!=1 or name(old[next(iter(lost))])!=target: raise RuntimeError('Not exactly one expected pod replacement')
        for u in set(old)&set(new):
            def restarts(x): return [c.get('restartCount',0) for c in x['status'].get('containerStatuses',[])]
            if restarts(old[u])!=restarts(new[u]): raise RuntimeError('Surviving pod restarted')
        replacement=new[next(iter(added))]; rt=next(c['lastTransitionTime'] for c in replacement['status']['conditions'] if c['type']=='Ready' and c['status']=='True')
        meta.update(replacement=name(replacement),pod_ready_time=rt,pod_recovery_s=epoch(rt)-t0)
        write(d/'events-after.json',get(d,'events')); meta.update(summarize(d,t0)); prom_export(d,start,end)
        meta['status']='valid'; note(d,'validated')
    except BaseException as e:
        meta.update(status='failed',error=str(e)); (d/'error.log').write_text(traceback.format_exc()); note(d,'failed',error=str(e)); raise
    finally:
        if p is not None and p.poll() is None:
            p.terminate()
            try: p.wait(timeout=10)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        if meta['status']!='valid':
            for fn,args in [('failure-pods.json',('pods','-l','name=catalogue')),('failure-events.json',('events',))]:
                try: write(d/fn,get(d,*args,check=False))
                except Exception: pass
            if created:
                try:
                    write(d/'failure-chaos.json',get(d,kind,rid,check=False))
                    if tool=='litmus':
                        litmus_logs(d,before_names)
                        write(d/'failure-result.json',get(d,'chaosresult',rid+'-pod-delete',check=False))
                except Exception: pass
        if created:
            try:
                if cmd(d,K+['delete',kind,rid,'--ignore-not-found','--timeout=90s'],check=False,timeout=100) is None: raise RuntimeError('Cleanup failed')
            except Exception as e: meta.update(status='failed',cleanup_error=str(e))
        meta['finished']=stamp(); write(d/'meta.json',meta); append(batch/'results.jsonl',meta)
    if meta['status']!='valid': raise RuntimeError('Run not valid; inspect logs')
    note(d,'cooldown'); time.sleep(COOLDOWN)

def main():
    a=argparse.ArgumentParser(); a.add_argument('--reps',type=int,default=1); a.add_argument('--seed',type=int,default=42); a.add_argument('--config',choices=['C0','C1','C2']); a.add_argument('--tool',choices=['chaosmesh','litmus']); a.add_argument('--batch',default='batch-'+dt.datetime.now().strftime('%Y%m%d-%H%M%S')); a.add_argument('--resume',action='store_true'); args=a.parse_args()
    if args.reps<1 or not re.fullmatch(r'[a-zA-Z0-9_-]+',args.batch): a.error('Invalid repetitions or batch name')
    parent=ROOT/'data'/'ham'/'series'; parent.mkdir(parents=True,exist_ok=True)
    with (parent/'.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        batch=parent/args.batch; batch.mkdir(exist_ok=args.resume)
        planfile=batch/'plan.json'
        if args.resume:
            plan=json.loads(planfile.read_text())['plan']
        else:
            rng=random.Random(args.seed); plan=[]
            for rep in range(1,args.reps+1):
                block=[dict(config=c,tool=t,rep=rep) for c in ([args.config] if args.config else ['C0','C1','C2']) for t in ([args.tool] if args.tool else ['chaosmesh','litmus'])]; rng.shuffle(block); plan.extend(block)
            write(planfile,dict(seed=args.seed,plan=plan,rate=RATE,baseline_s=BASELINE,observe_s=OBSERVE,duration_s=DURATION,cooldown_s=COOLDOWN))
        if not args.resume:
            sources=['scripts/deney/run_experiment.py','scripts/deney/apply_config.sh','load/k6.js','k8s/catalogue-db-fix.yaml']+[f'k8s/baseline/catalogue-{c}.json' for c in ['C0','C1','C2']]
            write(batch/'source-hashes.json',{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in sources})
            cmd(batch,K+['version','-o','json']); cmd(batch,['k6','version']); cmd(batch,['helm','list','-A','--kube-context','kind-sre-lab','-o','json']); cmd(batch,['kubectl','--context','kind-sre-lab','get','nodes','-o','wide'])
        else:
            hashes=json.loads((batch/'source-hashes.json').read_text())
            if any(hashlib.sha256((ROOT/f).read_bytes()).hexdigest()!=h for f,h in hashes.items()): raise RuntimeError('Source changed: use a new batch to preserve comparability')
        done=set()
        if args.resume:
            for f in batch.glob('sre-*/meta.json'):
                m=json.loads(f.read_text())
                if m.get('status')=='valid': done.add(m['index'])
        print(f'Batch {batch}: {len(plan)} runs; {len(done)} already valid',flush=True)
        for i,x in enumerate(plan,1):
            if i in done: continue
            print(f'[{i}/{len(plan)}] {x}',flush=True); run(batch,i,x['config'],x['tool'],x['rep'])

if __name__=='__main__':
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    main()
