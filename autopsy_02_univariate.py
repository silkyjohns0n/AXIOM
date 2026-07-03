#!/usr/bin/env python3
"""AUTOPSY 02 - UNIVARIATE LEAD SCAN.
For each feature, win-rate & EV vs outcome, bucketed, with price-band control.
Metric that matters: does the feature beat the price-calibrated baseline?
Output: univariate_results.csv + console lead summary."""
import csv, os, math
OUT = os.path.expanduser('~/axiom/AXIOM_2.0/autopsy/')

def wilson(w,n,z=1.96):
    if n==0: return (0,0,0)
    p=w/n; d=1+z*z/n
    c=(p+z*z/(2*n))/d
    m=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return p, c-m, c+m

def fee(P):
    if P is None: return 0
    return math.ceil(0.07*P*(1-P)*100)/100

def num(v):
    try: return float(v)
    except: return None

# load master
rows=[]
with open(OUT+'master.csv') as f:
    for r in csv.DictReader(f):
        rows.append(r)
print(f"loaded {len(rows)} master rows")

# split by sigtype
def subset(sigtype):
    return [r for r in rows if r.get('sigtype')==sigtype]

results=[]  # collected lead rows for CSV

def scan_numeric(data, feature, sigtype, buckets):
    """Bucket a numeric feature; report WR/EV/CI/n per bucket.
       Only uses rows with a real side (side_won populated)."""
    valid=[r for r in data if r.get('side_won') not in ('','None',None)
           and num(r.get(feature)) is not None]
    out=[]
    for lo,hi,lab in buckets:
        sub=[r for r in valid if lo<=num(r[feature])<hi]
        n=len(sub)
        if n<10: 
            out.append((lab,n,None,None,None,None)); continue
        w=sum(int(r['side_won']) for r in sub)
        p,clo,chi=wilson(w,n)
        # EV using entry price
        net=0.0
        for r in sub:
            e=num(r.get('entry'))
            if e is None: continue
            won=int(r['side_won'])
            net+=((1-e) if won else -e)-fee(e)
        ev=net/n
        out.append((lab,n,p,clo,chi,ev))
        results.append({'sigtype':sigtype,'feature':feature,'bucket':lab,'n':n,
            'win_rate':round(p,4),'ci_low':round(clo,4),'ci_high':round(chi,4),
            'ev':round(ev,4)})
    return out

def scan_categorical(data, feature, sigtype):
    valid=[r for r in data if r.get('side_won') not in ('','None',None)
           and r.get(feature) not in ('','None',None)]
    cats={}
    for r in valid: cats.setdefault(r[feature],[]).append(r)
    out=[]
    for cat,sub in sorted(cats.items()):
        n=len(sub)
        if n<10: 
            out.append((cat,n,None,None,None,None)); continue
        w=sum(int(r['side_won']) for r in sub)
        p,clo,chi=wilson(w,n)
        net=0.0
        for r in sub:
            e=num(r.get('entry'))
            if e is None: continue
            won=int(r['side_won'])
            net+=((1-e) if won else -e)-fee(e)
        ev=net/n
        out.append((cat,n,p,clo,chi,ev))
        results.append({'sigtype':sigtype,'feature':feature,'bucket':cat,'n':n,
            'win_rate':round(p,4),'ci_low':round(clo,4),'ci_high':round(chi,4),
            'ev':round(ev,4)})
    return out

def show(title, scan_out):
    print(f"\n  {title}")
    for row in scan_out:
        lab,n,p,clo,chi,ev=row
        if p is None:
            print(f"    {str(lab):14} n={n:4}  (too few, skipped)")
        else:
            flag=""
            if ev>0 and clo>0.5455: flag=" <-- LEAD"
            print(f"    {str(lab):14} n={n:4}  WR {100*p:4.1f}% (CI {100*clo:3.0f}-{100*chi:3.0f})  EV ${ev:+.4f}{flag}")

print("\n"+"="*64)
print("UNIVARIATE LEAD SCAN — metric: WR & EV, side-taken rows only")
print("="*64)

# ---- OBI signals (v4 + v3 combined) ----
obi=[r for r in rows if r.get('sigtype')=='OBI']
print(f"\n### OBI (divergence) — n={len(obi)} ###")
show("divergence magnitude", scan_numeric(obi,'divergence','OBI',
    [(-9,-0.5,'<-0.5'),(-0.5,-0.3,'-0.5..-0.3'),(-0.3,-0.2,'-0.3..-0.2'),
     (-0.2,0.2,'-0.2..0.2'),(0.2,0.3,'0.2..0.3'),(0.3,0.5,'0.3..0.5'),(0.5,9,'>0.5')]))
show("obi_score", scan_numeric(obi,'obi_score','OBI',
    [(-9,-0.3,'<-0.3'),(-0.3,-0.1,'-0.3..-0.1'),(-0.1,0.1,'-0.1..0.1'),
     (0.1,0.3,'0.1..0.3'),(0.3,9,'>0.3')]))

# ---- tradetime OBI ----
tt=[r for r in rows if r.get('sigtype')=='OBI_tradetime']
print(f"\n### OBI tradetime — n={len(tt)} ###")
show("divergence", scan_numeric(tt,'divergence','OBI_tradetime',
    [(-9,-0.3,'<-0.3'),(-0.3,-0.2,'-0.3..-0.2'),(-0.2,0.2,'mid'),
     (0.2,0.3,'0.2..0.3'),(0.3,9,'>0.3')]))

# ---- AXIOM3 matrix (side-taken rows) ----
mx=[r for r in rows if r.get('sigtype')=='AXIOM3' and r.get('has_side')=='1']
print(f"\n### AXIOM3 matrix (side-taken) — n={len(mx)} ###")
show("cluster_score", scan_numeric(mx,'cluster_score','AXIOM3',
    [(-9,1,'<1'),(1,2,'1'),(2,3,'2'),(3,4,'3'),(4,99,'4+')]))
show("regime", scan_categorical(mx,'regime','AXIOM3'))
show("atr_15m", scan_numeric(mx,'atr_15m','AXIOM3',
    [(0,30,'<30'),(30,50,'30-50'),(50,70,'50-70'),(70,9999,'70+')]))
show("vol_ratio", scan_numeric(mx,'vol_ratio','AXIOM3',
    [(0,0.8,'<0.8'),(0.8,1.0,'0.8-1.0'),(1.0,1.2,'1.0-1.2'),(1.2,99,'1.2+')]))
show("trend_velocity", scan_numeric(mx,'trend_velocity','AXIOM3',
    [(-9999,-20,'<-20'),(-20,0,'-20..0'),(0,20,'0..20'),(20,9999,'20+')]))

# ---- SHADOW cluster/fractal ----
sh=[r for r in rows if r.get('sigtype')=='CLUSTER_FRACTAL'
    and r.get('side_won') not in ('','None',None)]
print(f"\n### SHADOW cluster/fractal (side-taken) — n={len(sh)} ###")
show("score", scan_numeric(sh,'score','CLUSTER_FRACTAL',
    [(0,3,'<3'),(3,5,'3-4'),(5,7,'5-6'),(7,99,'7+')]))
show("clusters", scan_numeric(sh,'clusters','CLUSTER_FRACTAL',
    [(0,2,'<2'),(2,3,'2'),(3,4,'3'),(4,99,'4+')]))
show("fractal", scan_categorical(sh,'fractal','CLUSTER_FRACTAL'))
show("regime", scan_categorical(sh,'regime','CLUSTER_FRACTAL'))
show("has_FRACTAL flag", scan_categorical(sh,'has_FRACTAL','CLUSTER_FRACTAL'))
show("has_VWAP flag", scan_categorical(sh,'has_VWAP','CLUSTER_FRACTAL'))
show("has_FUNDING flag", scan_categorical(sh,'has_FUNDING','CLUSTER_FRACTAL'))
show("has_VOLMIS flag", scan_categorical(sh,'has_VOLMIS','CLUSTER_FRACTAL'))

# write results CSV
if results:
    keys=['sigtype','feature','bucket','n','win_rate','ci_low','ci_high','ev']
    with open(OUT+'univariate_results.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys); w.writeheader()
        for r in results: w.writerow(r)

# summary: count leads
leads=[r for r in results if r['ev']>0 and r['ci_low']>0.5455]
print("\n"+"="*64)
print(f"SCAN COMPLETE — {len(results)} buckets tested, {len(leads)} flagged as LEADS")
print("="*64)
for L in sorted(leads,key=lambda x:-x['ev']):
    print(f"  {L['sigtype']:16} {L['feature']:16} {L['bucket']:12} "
          f"n={L['n']:4} WR {100*L['win_rate']:.1f}% EV ${L['ev']:+.4f}")
print(f"\nNOTE: leads are CANDIDATES. None are validated until OOS-confirmed (autopsy_03).")
print(f"written: {OUT}univariate_results.csv")
