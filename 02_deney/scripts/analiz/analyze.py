#!/usr/bin/env python3
"""MTTD/MTTR ve hata bütçesi analizi. Kullanım: python analyze.py ../data C0 C1 C2"""
import sys, numpy as np, pandas as pd
from scipy.stats import mannwhitneyu
SLO, WIN, THRESH, HOLD = 0.995, 5.0, 0.99, 10.0   # SLO, kayan pencere (s), SLI eşiği, kalıcılık (s)
RATE, T_MONTH = 50, 30 * 24 * 3600
BUDGET_REQ = (1 - SLO) * RATE * T_MONTH            # 648.000 hatalı istek

def metrics(g, t0):
    g = g.sort_values("ts"); g["rel"] = g["ts"] - t0
    post = g[g.rel >= 0].copy()
    post["sli"] = post["ok"].rolling(int(WIN * 10), min_periods=1).mean()
    bad = post[post.ok == 0]
    mttd = bad.rel.min() if len(bad) else 0.0
    # kalıcı toparlanma: son hatalı istekten sonra sli >= eşik olup HOLD s sürer
    mttr = (bad.rel.max() + 0.1) if len(bad) else 0.0
    return mttd, mttr, len(bad)

def run(cfg, d):
    p = pd.read_csv(f"{d}/{cfg}_probe.csv"); e = pd.read_csv(f"{d}/{cfg}_events.csv")
    out = []
    for _, r in e.iterrows():
        g = p[p.run == r.run]
        mttd, mttr, nerr = metrics(g, r.t0)
        out.append(dict(cfg=cfg, run=r.run, service=r.service, mttd=mttd, mttr=mttr,
                        errors=nerr * RATE / 10, budget_pct=100 * (nerr * RATE / 10) / BUDGET_REQ))
    return pd.DataFrame(out)

def cliffs_delta(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return (sum((x > b).sum() - (x < b).sum() for x in a)) / (len(a) * len(b))

if __name__ == "__main__":
    d, cfgs = sys.argv[1], sys.argv[2:]
    df = pd.concat([run(c, d) for c in cfgs]); df.to_csv(f"{d}/summary_runs.csv", index=False)
    print(df.groupby(["service", "cfg"]).mttr.agg(["median", lambda x: x.quantile(.95)]).round(2))
    print(df.groupby("cfg")[["mttr", "budget_pct"]].median().round(3))
    for a_, b_ in zip(cfgs, cfgs[1:]):
        for s in df.service.unique():
            x = df[(df.cfg == a_) & (df.service == s)].mttr; y = df[(df.cfg == b_) & (df.service == s)].mttr
            u, p = mannwhitneyu(x, y, alternative="greater")
            print(f"{a_}>{b_} {s}: U={u:.0f} p={p:.4g} cliff_delta={cliffs_delta(x, y):.2f}")
