#!/usr/bin/env python3
"""Compare workbook run rows to independently audited metadata; requires openpyxl."""
import argparse,csv,json,math,re
from pathlib import Path
import openpyxl
p=argparse.ArgumentParser(); p.add_argument('--audit',required=True); p.add_argument('--output',required=True); a=p.parse_args()
root=Path(__file__).resolve().parents[2]; rows={x['run_id']:x for x in csv.DictReader(open(Path(a.audit)/'runs.csv'))}; wb=openpyxl.load_workbook(root/'outputs/orijinal_teslimler/Chaos_Engineering_Analysis_180.xlsx',read_only=True,data_only=True); sheet=wb['Run_Results']; vals=sheet.iter_rows(values_only=True); headers=next(vals); data=[dict(zip(headers,x)) for x in vals if x[1] in rows]; mismatches=[]
for d in data:
 r=rows[d['run_id']]
 for k in ('index','rep','baseline_sli','post_sli','post_errors','post_requests','pod_recovery_s','modeled_monthly_budget_used_pct'):
  if not math.isclose(float(d[k]),float(r[k]),rel_tol=1e-10,abs_tol=1e-10): mismatches.append([d['run_id'],k,d[k],r[k]])
 log=(root/'data/ham/series/series-180-v2'/d['run_id']/'k6.log').read_text()
 failed=re.search(r'http_req_failed\.+:\s*([\d.]+)%',log); latency=re.search(r'http_req_duration\.+:.*?p\(95\)=([\d.]+)(µs|ms|s)',log)
 if failed and latency:
  for k,v in [('k6_http_fail_pct',float(failed.group(1))),('k6_p95_latency_ms',float(latency.group(1))*{'µs':.001,'ms':1,'s':1000}[latency.group(2)])]:
   if not math.isclose(float(d[k]),v,rel_tol=1e-10,abs_tol=1e-10): mismatches.append([d['run_id'],k,d[k],v])
 else: mismatches.append([d['run_id'],'k6 summary missing'])
 meta=json.loads((root/'data/ham/series/series-180-v2'/d['run_id']/'meta.json').read_text())
 for k in ('status','started','finished','rate','baseline_s','observe_s','duration_s','cooldown_s','total_requests','total_errors','baseline_requests','post_requests','post_errors','dropped_iterations','monthly_budget_requests','target_pod','replacement','pod_ready_time','trigger_epoch','injection_epoch'):
  v=d[k]; x=meta.get(k)
  same=math.isclose(v,x,rel_tol=1e-12,abs_tol=1e-9) if isinstance(v,(float,int)) and isinstance(x,(float,int)) else v==x
  if not same: mismatches.append([d['run_id'],k,v,x])
 duration=re.search(r'http_req_duration\.+:\s*avg=([\d.]+)(µs|ms|s).*?med=([\d.]+)(µs|ms|s).*?max=([\d.]+)(µs|ms|s).*?p\(90\)=([\d.]+)(µs|ms|s)',log)
 if duration:
  for k,pos in [('k6_avg_latency_ms',1),('k6_median_latency_ms',3),('k6_max_latency_ms',5),('k6_p90_latency_ms',7)]:
   v=float(duration.group(pos))*{'µs':.001,'ms':1,'s':1000}[duration.group(pos+1)]
   if not math.isclose(float(d[k]),v,rel_tol=1e-10,abs_tol=1e-10): mismatches.append([d['run_id'],k,d[k],v])
 else: mismatches.append([d['run_id'],'duration summary missing'])
 for k in ('config','tool'):
  if str(d[k])!=r[k]: mismatches.append([d['run_id'],k,d[k],r[k]])
group_errors=[]
groups=list(wb['Group_Summary'].iter_rows(values_only=True)); group_header=groups[0]
for v in groups[1:]:
 g=dict(zip(group_header,v)); members=[r for r in rows.values() if r['config']==g['config'] and r['tool']==g['tool']]
 if not members: group_errors.append([g['config'],g['tool'],'missing group']); continue
 for workbook_key,row_key,scale in [('post_sli_mean_pct','post_sli',100),('recovery_mean_s','pod_recovery_s',1),('monthly_budget_used_mean_pct','modeled_monthly_budget_used_pct',1)]:
  expected=sum(float(r[row_key]) for r in members)/len(members)*scale
  if not math.isclose(float(g[workbook_key]),expected,rel_tol=1e-10,abs_tol=1e-10): group_errors.append([g['config'],g['tool'],workbook_key,g[workbook_key],expected])
result={'group_mismatches':group_errors,'audited_runs':len(rows),'matched_workbook_rows':len(data),'missing_workbook_runs':sorted(set(rows)-{x['run_id'] for x in data}),'mismatch_count':len(mismatches),'mismatches':mismatches,'scope':'Run_Results selected fields and three Group_Summary means only; not chart pixels or all workbook formulas.'}
Path(a.output).write_text(json.dumps(result,indent=2)+'\n'); print(json.dumps(result,indent=2)); wb.close()
