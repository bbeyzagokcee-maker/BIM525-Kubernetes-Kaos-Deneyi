#!/usr/bin/env python3
"""Read-only audit of a series. Outputs are created in a new directory."""
import argparse, collections, csv, datetime as dt, gzip, hashlib, json, math, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
BATCH=ROOT/'data/ham/series/series-180-v2'
FAMILIES=('sli','http_errors','request_rate','p95','replicas','cpu','memory')
def epoch(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def read(p): return json.loads(p.read_text())
def inspect(m, plan):
 d=BATCH/m['run_id']; errors=[]; warnings=[]
 def check(cond,msg):
  if not cond: errors.append(msg)
 try:
  i=m['index']; check(1<=i<=len(plan) and all(m[k]==plan[i-1][k] for k in ('config','tool','rep')), 'plan mismatch')
  check(read(d/'meta.json')==m,'meta differs from results')
  t=m['injection_epoch']; before=read(d/'pods-before.json'); after=read(d/'pods-after.json')
  old={x['metadata']['uid']:x for x in before}; new={x['metadata']['uid']:x for x in after}; lost=set(old)-set(new); added=set(new)-set(old)
  check(len(lost)==len(added)==1 and old[next(iter(lost))]['metadata']['name']==m['target_pod'] and new[next(iter(added))]['metadata']['name']==m['replacement'],'pod replacement mismatch')
  if len(added)==1:
   p=new[next(iter(added))]; ready=next((x['lastTransitionTime'] for x in p['status'].get('conditions',[]) if x['type']=='Ready' and x['status']=='True'),None)
   check(ready is not None and abs(epoch(ready)-t-m['pod_recovery_s'])<.001,'ready time mismatch')
  check(len(before)==len(after)==(3 if m['config']=='C2' else 1),'replica count mismatch')
  for u in old.keys() & new.keys():
   def rs(p): return [c.get('restartCount',0) for c in p['status'].get('containerStatuses',[])]
   check(rs(old[u])==rs(new[u]),'survivor restarted')
  result=read(d/'chaos-result.json')
  if m['tool']=='chaosmesh':
   rec=result.get('status',{}).get('experiment',{}).get('containerRecords',[])
   hits=[(epoch(e['timestamp']),r['id'].split('/')[-1]) for r in rec for e in r.get('events',[]) if e.get('operation')=='Apply' and e.get('type')=='Succeeded']
   check(hits==[(t,m['target_pod'])] and sum(r.get('injectedCount',0) for r in rec)==1,'mesh injection mismatch')
  else:
   st=result.get('status',{}).get('experimentStatus',{}); check(st.get('phase')=='Completed' and st.get('verdict')=='Pass','litmus verdict mismatch')
   hits=[]
   for f in list(d.glob('pod-delete-*.log'))+list(d.glob(m['run_id']+'-runner.log')):
    for line in f.read_text().splitlines():
     if 'Killing the following pods' in line:
      a=re.search(r'time="([^"]+)"',line); b=re.search(r'PodName="?([a-z0-9-]+)',line)
      if a and b: hits.append((epoch(a.group(1)),b.group(1)))
   check(hits==[(t,m['target_pod'])],'litmus injection log mismatch')
  b=[]; a=[]; dropped=0; first=float('inf'); last=0; total=0; badtotal=0
  with gzip.open(d/'k6.json.gz','rt') as f:
   for line in f:
    x=json.loads(line)
    if x.get('type')!='Point': continue
    metric=x.get('metric'); v=x['data']['value']
    if metric=='dropped_iterations': dropped+=int(v)
    if metric!='service_success': continue
    ts=epoch(x['data']['time']); first=min(first,ts); last=max(last,ts); total+=1; badtotal+=int(v==0)
    if t-m['baseline_s']<=ts<t: b.append(v)
    elif t<=ts<t+m['observe_s']: a.append(v)
  check(first<=t-m['baseline_s'] and last>=t+m['observe_s'],'k6 window incomplete')
  check(len(b)>=.95*m['rate']*m['baseline_s'] and len(a)>=.95*m['rate']*m['observe_s'],'k6 sample count incomplete')
  check(dropped==0 and dropped==m['dropped_iterations'],'dropped iterations')
  check(len(b)==m['baseline_requests'] and len(a)==m['post_requests'] and total==m['total_requests'] and badtotal==m['total_errors'],'k6 counts mismatch')
  if b and a:
   check(abs(sum(b)/len(b)-m['baseline_sli'])<1e-10 and abs(sum(a)/len(a)-m['post_sli'])<1e-10 and len(a)-sum(a)==m['post_errors'],'k6 SLI mismatch')
   check(sum(b)/len(b)>=.995,'baseline below SLO')
  check(abs(m['modeled_monthly_budget_used_pct']-100*m['post_errors']/648000)<1e-9,'budget mismatch')
  prom=read(d/'prometheus.json'); coverage={}
  for k in FAMILIES:
   v=prom.get(k,{}).get('response',{}); series=v.get('data',{}).get('result',[]); vals=[(float(ts),val) for s in series for ts,val in s.get('values',[]) if math.isfinite(float(val))]
   check(v.get('status')=='success' and bool(vals),'prometheus missing '+k)
   if vals:
    lo=min(x[0] for x in vals); hi=max(x[0] for x in vals); coverage[k]=[round(lo-t,1),round(hi-t,1),len(vals)]
    if lo>t or hi<t+m['observe_s']: warnings.append('prometheus partial window '+k)
 except Exception as e: errors.append(type(e).__name__+': '+str(e)); coverage={}
 return {'index':m['index'],'run_id':m['run_id'],'config':m['config'],'tool':m['tool'],'rep':m['rep'],'status':'PASS' if not errors else 'FAIL','errors':' | '.join(errors),'warnings':' | '.join(warnings),'prometheus_coverage':json.dumps(coverage,sort_keys=True)}
def main():
 p=argparse.ArgumentParser(); p.add_argument('--output',required=True,help='new output directory'); args=p.parse_args(); out=Path(args.output); out.mkdir(parents=True,exist_ok=False)
 plan=read(BATCH/'plan.json')['plan']; rows=[json.loads(x) for x in (BATCH/'results.jsonl').read_text().splitlines() if x]; valid=[x for x in rows if x.get('status')=='valid']; by=collections.Counter(x['index'] for x in valid)
 audit=[]
 for n,m in enumerate(valid,1):
  x=inspect(m,plan)
  if by[m['index']]!=1: x['status']='FAIL'; x['errors']+=' | duplicate index'
  audit.append(x); print(f'{n}/{len(valid)} {x["status"]} {m["run_id"]}',flush=True)
 with (out/'audit.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(audit[0])); w.writeheader(); w.writerows(audit)
 with (out/'runs.csv').open('w',newline='') as f:
  fields=['index','run_id','config','tool','rep','baseline_sli','post_sli','post_errors','post_requests','pod_recovery_s','modeled_monthly_budget_used_pct']; w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(x for x in valid if next(a['status'] for a in audit if a['run_id']==x['run_id'])=='PASS')
 missing=sorted(set(range(1,len(plan)+1))-set(by)); hashes=read(BATCH/'source-hashes.json'); changed=[p for p,h in hashes.items() if not (ROOT/p).is_file() or hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
 summary={'planned':len(plan),'valid_records':len(valid),'failed_records':sum(x.get('status')=='failed' for x in rows),'audit_pass':sum(x['status']=='PASS' for x in audit),'audit_fail':sum(x['status']=='FAIL' for x in audit),'runs_with_warnings':sum(bool(x['warnings']) for x in audit),'missing_indices':missing,'changed_sources':changed,'groups':dict(collections.Counter(x['config']+'/'+x['tool'] for x in valid))}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n'); print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__': main()
