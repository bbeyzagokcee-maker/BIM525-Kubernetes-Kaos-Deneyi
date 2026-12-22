#!/usr/bin/env python3
"""Compare every CSV/XLSX sample with saved Prometheus responses, read-only."""
import argparse,csv,datetime as dt,itertools,json,math
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parents[2]; DATA=ROOT/'data/ham/series/series-180-v2'; OUT=ROOT/'outputs/orijinal_teslimler'
HEADER=['run_id','config','tool','rep','query_family','query','metric_name','timestamp_unix','timestamp_utc','elapsed_from_injection_s','value','labels_json']
def source():
 for line in (DATA/'results.jsonl').open():
  m=json.loads(line)
  if m.get('status')!='valid':continue
  doc=json.loads((DATA/m['run_id']/'prometheus.json').read_text())
  for family,x in doc.items():
   for s in x['response']['data']['result']:
    labels=s['metric']
    for ts,value in s.get('values',[]):
     yield [m['run_id'],m['config'],m['tool'],m['rep'],family,x['query'],labels.get('__name__',family),float(ts),dt.datetime.fromtimestamp(float(ts),dt.timezone.utc).isoformat(timespec='milliseconds'),round(float(ts)-m['injection_epoch'],3),float(value),labels]
def normalized(row):
 row=list(row); row[3]=int(row[3]); row[7]=float(row[7]); row[9]=float(row[9]); row[10]=float(row[10]); row[11]=json.loads(row[11]); return row
def main():
 p=argparse.ArgumentParser(); p.add_argument('--output',required=True); args=p.parse_args(); output=Path(args.output)
 if output.exists():raise SystemExit('Output already exists')
 f=(OUT/'Prometheus_Raw_180_Runs.csv').open(encoding='utf-8-sig',newline=''); reader=csv.reader(f); header=next(reader)
 w=openpyxl.load_workbook(OUT/'Prometheus_Raw_180_Runs.xlsx',read_only=True,data_only=True); sheet=w['Prometheus_Raw'].iter_rows(values_only=True); xheader=list(next(sheet)); counts={'source':0,'csv':0,'xlsx':0}; mismatches=[]; perfield={}; examples=[]
 if header!=HEADER or xheader!=HEADER: raise ValueError('Unexpected headers')
 for i,(s,c,x) in enumerate(itertools.zip_longest(source(),reader,sheet),2):
  for k,row in [('source',s),('csv',c),('xlsx',x)]:
   if row is not None:counts[k]+=1
  if s is None or c is None or x is None:
   if len(examples)<30:examples.append({'row':i,'error':'row count differs'})
   mismatches.append(i);continue
  try:
   for label,row in [('csv',normalized(c)),('xlsx',normalized(x))]:
    for j,(a,b) in enumerate(zip(s,row)):
     same=math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-9) if j in (7,9,10) else a==b
     if not same:
      key=label+':'+HEADER[j]; perfield[key]=perfield.get(key,0)+1
      if len(examples)<30:examples.append({'row':i,'field':key,'source':a,'actual':b})
      mismatches.append(i)
  except Exception as e:
   mismatches.append(i)
   if len(examples)<30:examples.append({'row':i,'error':str(e)})
 result={'sample_counts':counts,'mismatch_count':len(mismatches),'mismatch_fields':perfield,'examples':examples,'numeric_tolerance':'relative 1e-12; absolute 1e-9','coverage':'all rows and 12 columns, source vs CSV and XLSX in saved order'}
 output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n'); print(json.dumps(result,indent=2,ensure_ascii=False)); w.close();f.close()
if __name__=='__main__':main()
