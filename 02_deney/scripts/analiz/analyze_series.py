#!/usr/bin/env python3
"""Create tables and figures from audited runs; never modifies evidence."""
import argparse, collections, csv, json, statistics, re, math, os, subprocess
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

ROOT=Path(__file__).resolve().parents[2]
def main():
 p=argparse.ArgumentParser(); p.add_argument('--audit',required=True); p.add_argument('--output',required=True); p.add_argument('--excel',action='store_true',help='also create analysis.xlsx using artifact-tool'); args=p.parse_args(); source=Path(args.audit); out=Path(args.output); out.mkdir(parents=True,exist_ok=False)
 with (source/'runs.csv').open() as f: rows=list(csv.DictReader(f))
 if not rows: raise SystemExit('No passing runs')
 for r in rows:
  d=ROOT/'data/ham/series/series-180-v2'/r['run_id']; log=(d/'k6.log').read_text()
  fail=re.search(r'http_req_failed\.+:\s*([\d.]+)%',log)
  latency=re.search(r'http_req_duration\.+:.*?p\(95\)=([\d.]+)(µs|ms|s)',log)
  r['http_fail_pct']=float(fail.group(1)) if fail else None
  r['p95_ms']=float(latency.group(1))*{'µs':.001,'ms':1,'s':1000}[latency.group(2)] if latency else None
 fields=['config','tool','n','post_sli_mean_pct','pod_recovery_mean_s','post_errors_mean','budget_used_mean_pct']
 groups=[]
 for c in ('C0','C1','C2'):
  for t in ('chaosmesh','litmus'):
   r=[x for x in rows if x['config']==c and x['tool']==t]
   if r: groups.append(dict(config=c,tool=t,n=len(r),post_sli_mean_pct=100*statistics.mean(float(x['post_sli']) for x in r),pod_recovery_mean_s=statistics.mean(float(x['pod_recovery_s']) for x in r),post_errors_mean=statistics.mean(int(x['post_errors']) for x in r),budget_used_mean_pct=statistics.mean(float(x['modeled_monthly_budget_used_pct']) for x in r)))
 with (out/'group-summary.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(groups)
 with PdfPages(out/'analysis.pdf') as pdf:
  for metric,title,ylabel in [('http_fail_pct','Tüm koşu HTTP hata oranı','Hata (%)'),('p95_ms','Tüm koşu p95 gecikme','Gecikme (ms)')]:
   values=[]
   for g in groups:
    vals=[r[metric] for r in rows if r['config']==g['config'] and r['tool']==g['tool'] and r[metric] is not None]; values.append(statistics.mean(vals) if vals else float('nan'))
   fig,ax=plt.subplots(figsize=(9,5)); ax.bar(range(len(groups)),values,color='#3579aa'); ax.set_xticks(range(len(groups)),[g['config']+'\n'+g['tool'] for g in groups]); ax.set_title(title+' (k6 özet logu)'); ax.set_ylabel(ylabel); fig.tight_layout(); fig.savefig(out/(metric+'.png'),dpi=160); pdf.savefig(fig); plt.close(fig)
  for metric,title,ylabel in [('sli','Prometheus servis başarı göstergesi','Oran'),('replicas','Kullanılabilir replikalar','Replika'),('cpu','Catalogue CPU kullanımı','CPU çekirdeği'),('memory','Catalogue bellek kullanımı','Bayt')]:
   fig,ax=plt.subplots(figsize=(9,5))
   for config in ('C0','C1','C2'):
    bins=collections.defaultdict(list)
    for r in rows:
     if r['config']!=config: continue
     d=ROOT/'data/ham/series/series-180-v2'/r['run_id']; m=json.loads((d/'meta.json').read_text()); obj=json.loads((d/'prometheus.json').read_text()); per=collections.defaultdict(list)
     for series in obj[metric]['response']['data']['result']:
      for t,v in series.get('values',[]):
       v=float(v)
       if math.isfinite(v): per[round((float(t)-m['injection_epoch'])/5)*5].append(v)
     for t,vals in per.items():
      if -90<=t<=270: bins[t].append(sum(vals) if metric in ('cpu','memory') else statistics.mean(vals))
    xx=sorted(bins); ax.plot(xx,[statistics.mean(bins[t]) for t in xx],label=config)
   ax.axvline(0,color='black',linestyle='--',linewidth=1); ax.set_title(title+' (5 s kovalar, grup ortalaması)'); ax.set_xlabel('Enjeksiyona göre süre (s)'); ax.set_ylabel(ylabel); ax.legend(); fig.tight_layout(); fig.savefig(out/(metric+'_timeline.png'),dpi=160); pdf.savefig(fig); plt.close(fig)
  for key,title,ylabel in [('post_sli_mean_pct','Post-enjeksiyon servis başarısı','Başarı (%)'),('pod_recovery_mean_s','Pod Ready toparlanması','Süre (s)'),('post_errors_mean','Post-enjeksiyon hatalı istek','Ortalama istek sayısı'),('budget_used_mean_pct','Modellenmiş aylık hata bütçesi kullanımı','Aylık bütçe (%)')]:
   fig,ax=plt.subplots(figsize=(9,5)); x=list(range(len(groups))); ax.bar(x,[g[key] for g in groups],color=['#3579aa' if g['tool']=='chaosmesh' else '#e19042' for g in groups]); ax.set_xticks(x,[g['config']+'\n'+g['tool'] for g in groups]); ax.set_title(title); ax.set_ylabel(ylabel); ax.grid(axis='y',alpha=.2); fig.tight_layout(); fig.savefig(out/(key+'.png'),dpi=160); pdf.savefig(fig); plt.close(fig)
 if args.excel:
  node=os.environ.get('CODEX_NODE','/home/babico/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
  subprocess.run([node,str(ROOT/'scripts/analiz/build_analysis_workbook.mjs'),str(source.resolve()),str(out.resolve()),str((out/'analysis.xlsx').resolve())],cwd=ROOT,check=True)
 print('Wrote',len(groups),'groups from',len(rows),'audited runs to',out)
if __name__=='__main__': main()
