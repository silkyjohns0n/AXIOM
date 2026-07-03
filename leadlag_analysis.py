#!/usr/bin/env python3
"""LEAD-LAG TEST: does Kalshi perp mark trail Coinbase spot?
Cross-correlates perp returns vs spot returns at frame offsets.
Peak at offset 0 = efficient. Peak at spot-leading offsets = structural lag."""
import csv, os, datetime, math

F = os.path.expanduser('~/axiom/AXIOM_2.0/perp/perp_frames.csv')
for TKR in ('KXBTCPERP','KXETHPERP'):
    marks, spots = [], []
    for r in csv.DictReader(open(F)):
        if r['ticker'] != TKR: continue
        try:
            m = float(r['mark']); s = float(r['spot'])
            if m > 0 and s > 0: marks.append(m); spots.append(s)
        except: continue
    n = len(marks)
    if n < 100:
        print(f"{TKR}: only {n} paired frames — insufficient"); continue
    # returns
    pr = [(marks[i]-marks[i-1])/marks[i-1] for i in range(1,n)]
    sr = [(spots[i]-spots[i-1])/spots[i-1] for i in range(1,n)]
    def corr(a,b):
        k=len(a); ma=sum(a)/k; mb=sum(b)/k
        cov=sum((a[i]-ma)*(b[i]-mb) for i in range(k))
        va=sum((x-ma)**2 for x in a); vb=sum((x-mb)**2 for x in b)
        return cov/math.sqrt(va*vb) if va>0 and vb>0 else 0
    print(f"\n{TKR}  ({n} paired frames, ~{n*30/3600:.1f}h)")
    print(f"  offset(frames)  corr(spot_ret[t-k], perp_ret[t])")
    best_k, best_c = 0, -2
    for k in range(0, 6):   # spot leading perp by k frames (k*30s)
        a = sr[:len(sr)-k] if k else sr
        b = pr[k:]
        c = corr(a, b)
        bar = '#'*int(abs(c)*40)
        print(f"    k={k} ({k*30:>3}s)   {c:+.3f}  {bar}")
        if c > best_c: best_c, best_k = c, k
    print(f"  peak at k={best_k} ({best_k*30}s)" + ("  <- ZERO = efficient at this cadence" if best_k==0 else "  <- SPOT LEADS: potential structural lag"))
