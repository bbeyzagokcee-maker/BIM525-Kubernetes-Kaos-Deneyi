#!/usr/bin/env python3
"""Export a Prometheus query_range result to CSV, preserving series labels."""
import argparse, csv, datetime as dt, json, sys, urllib.parse, urllib.request
from pathlib import Path

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://127.0.0.1:9090")
    p.add_argument("--query", required=True)
    p.add_argument("--start", required=True, help="RFC3339 or Unix timestamp")
    p.add_argument("--end", required=True, help="RFC3339 or Unix timestamp")
    p.add_argument("--step", default="5s")
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=int, default=90)
    a = p.parse_args()
    params = urllib.parse.urlencode({"query":a.query,"start":a.start,"end":a.end,"step":a.step})
    url = a.url.rstrip("/") + "/api/v1/query_range?" + params
    try:
        with urllib.request.urlopen(url, timeout=a.timeout) as r:
            payload = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"Prometheus request failed: {e}", file=sys.stderr); return 2
    if payload.get("status") != "success":
        print(json.dumps(payload, ensure_ascii=False), file=sys.stderr); return 2
    data = payload.get("data", {})
    if data.get("resultType") != "matrix":
        print(f"Expected matrix, got {data.get('resultType')!r}", file=sys.stderr); return 2
    rows, label_cols = [], set()
    for series in data.get("result", []):
        labels = series.get("metric", {})
        label_cols.update("label_"+k for k in labels if k != "__name__")
        for ts, value in series.get("values", []):
            unix = float(ts)
            row = {
                "timestamp_utc": dt.datetime.fromtimestamp(unix, dt.timezone.utc).isoformat(),
                "timestamp_unix": unix,
                "metric_name": labels.get("__name__", ""),
                "value": value,
            }
            row.update({"label_"+k:v for k,v in labels.items() if k != "__name__"})
            rows.append(row)
    columns = ["timestamp_utc","timestamp_unix","metric_name","value"] + sorted(label_cols)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    print(f"Exported {len(rows)} samples from {len(data.get('result', []))} series to {out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
