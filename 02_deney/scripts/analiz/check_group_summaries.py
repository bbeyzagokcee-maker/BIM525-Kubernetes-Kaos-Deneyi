#!/usr/bin/env python3
"""Recalculate every numeric Group_Summary column from workbook run rows."""
import argparse,collections,json,math,statistics
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();out=Path(a.output)
if out.exists(): raise SystemExit('Output exists')
w=openpyxl.load_workbook(ROOT/'outputs/orijinal_teslimler/Chaos_Engineering_Analysis_180.xlsx',read_only=True,data_only=True)
def records(sheet):
 rows=iter(w[sheet].values); h=next(rows);return [dict(zip(h,r)) for r in rows if r[0] is not None]
runs=[r for r in records('Run_Results') if r['status']=='valid']; groups=records('Group_Summary'); errors=[]; columns=0
for g in groups:
 rr=[r for r in runs if r['config']==g['config'] and r['tool']==g['tool']]
 def vals(k,scale=1):return [float(r[k])*scale for r in rr]
 sli=vals('post_sli',100); rec=vals('pod_recovery_s')
 expected={'n':len(rr),'post_sli_mean_pct':statistics.mean(sli),'post_sli_sd_pct':statistics.stdev(sli),'post_sli_min_pct':min(sli),'post_sli_max_pct':max(sli),'post_errors_mean':statistics.mean(vals('post_errors')),'post_error_mean_pct':100-statistics.mean(sli),'recovery_mean_s':statistics.mean(rec),'recovery_sd_s':statistics.stdev(rec),'recovery_median_s':statistics.median(rec),'k6_http_fail_mean_pct':statistics.mean(vals('k6_http_fail_pct')),'k6_p95_mean_ms':statistics.mean(vals('k6_p95_latency_ms')),'k6_p95_median_ms':statistics.median(vals('k6_p95_latency_ms')),'k6_avg_latency_mean_ms':statistics.mean(vals('k6_avg_latency_ms')),'monthly_budget_used_mean_pct':statistics.mean(vals('modeled_monthly_budget_used_pct'))}
 for key,v in expected.items():
  columns+=1
  if not math.isclose(float(g[key]),v,rel_tol=1e-10,abs_tol=1e-10):errors.append({'config':g['config'],'tool':g['tool'],'field':key,'actual':g[key],'expected':v})
result={'run_rows':len(runs),'groups':len(groups),'group_values_checked':columns,'mismatches':errors,'scope':'Group_Summary vs Run_Results, sample standard deviation; run fields not all independently verified by this check'};out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2));w.close()
