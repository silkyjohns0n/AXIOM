#!/usr/bin/env python3
"""AUTOPSY 01 - INGEST. Pulls ALL recorded AXIOM data into one master table.
Quote-aware parsing. Tags every row by source/sigtype/quality. Nothing dropped."""
import csv, os
A = os.path.expanduser('~/axiom/AXIOM_2.0/')
OUT = os.path.expanduser('~/axiom/AXIOM_2.0/autopsy/')
os.makedirs(OUT, exist_ok=True)

master = []
manifest = {}

def add(source, sigtype, rows):
    manifest[source] = {'rows': len(rows), 'sigtype': sigtype}
    master.extend(rows)

def fget(d, *keys):
    for k in keys:
        v = d.get(k, '')
        if v not in ('', None): return v
    return ''

def fnum(d, *keys):
    v = fget(d, *keys)
    try: return float(v)
    except: return None

# OBI files (v4, v3): divergence schema
for fn, src in [('analysis/obi_research_v4.csv','obi_v4'),
                ('analysis/obi_research_v3.csv','obi_v3')]:
    path = A+fn
    if not os.path.exists(path): continue
    rows=[]
    with open(path) as f:
        for r in csv.DictReader(f):
            res = r.get('result','')
            if res not in ('yes','no'): continue
            dv = fnum(r,'divergence')
            side = 'yes' if (dv is not None and dv>0) else 'no'
            ya=fnum(r,'yes_ask'); na=fnum(r,'no_ask')
            entry = ya if side=='yes' else na
            rows.append({'source':src,'sigtype':'OBI','ticker':r.get('ticker',''),
                'asset':r.get('asset',''),'side':side,'entry':entry,
                'divergence':dv,'obi_score':fnum(r,'obi_score'),
                'regime':r.get('regime',''),'result':res,'side_won':int(res==side),
                'minutes_left':fnum(r,'minutes_left')})
    add(src,'OBI',rows)

# OBI v1: raw obi_score, no divergence
p=A+'analysis/obi_research.csv'
if os.path.exists(p):
    rows=[]
    with open(p) as f:
        for r in csv.DictReader(f):
            res=r.get('result','')
            if res not in ('yes','no'): continue
            rows.append({'source':'obi_v1','sigtype':'OBI_raw','ticker':r.get('ticker',''),
                'asset':r.get('asset',''),'side':'','entry':fnum(r,'yes_ask'),
                'obi_score':fnum(r,'obi_score'),'result':res,'side_won':None,
                'minutes_left':fnum(r,'minutes_left')})
    add('obi_v1','OBI_raw',rows)

# tradetime
p=A+'analysis/tradetime_research.csv'
if os.path.exists(p):
    rows=[]
    with open(p) as f:
        for r in csv.DictReader(f):
            res=r.get('result','')
            if res not in ('yes','no'): continue
            side=r.get('side','')
            rows.append({'source':'tradetime','sigtype':'OBI_tradetime','ticker':r.get('ticker',''),
                'asset':r.get('asset',''),'side':side,'entry':fnum(r,'entry_price'),
                'divergence':fnum(r,'divergence'),'obi_score':fnum(r,'obi_score'),
                'result':res,'side_won':int(res==side),'minutes_left':fnum(r,'minutes_left')})
    add('tradetime','OBI_tradetime',rows)

# axiom_3_matrix: feature matrix
p=A+'analysis/axiom_3_matrix.csv'
if os.path.exists(p):
    rows=[]
    with open(p) as f:
        for r in csv.DictReader(f):
            out=r.get('outcome','')
            if out not in ('win','loss'): continue
            side=r.get('side','')
            has_side = side in ('yes','no')
            rows.append({'source':'matrix','sigtype':'AXIOM3','ticker':r.get('ticker',''),
                'asset':r.get('asset',''),'side':side if has_side else '',
                'entry':fnum(r,'price'),'cluster_score':fnum(r,'cluster_score'),
                'regime':r.get('regime',''),'atr_15m':fnum(r,'atr_15m'),
                'vol_ratio':fnum(r,'vol_ratio'),'trend_velocity':fnum(r,'trend_velocity_bps'),
                'strike_dist':fnum(r,'strike_distance_bps'),'total_spread':fnum(r,'total_spread'),
                'ev_yes':fnum(r,'ev_yes_cents'),'ev_no':fnum(r,'ev_no_cents'),
                'fired':fnum(r,'fired'),'result':out,
                'side_won':(int(out=='win') if has_side else None),
                'has_side':int(has_side)})
    add('matrix','AXIOM3',rows)

# shadow_resolved: fractal/cluster, QUOTE-AWARE parse, first-occurrence of dup cols
p=A+'traders/shadow_resolved.csv'
if os.path.exists(p):
    rows=[]
    with open(p) as f:
        rdr=csv.reader(f)
        header=next(rdr)
        idx={}
        for i,h in enumerate(header):
            if h not in idx: idx[h]=i
        for parts in rdr:
            def g(name):
                i=idx.get(name)
                return parts[i] if (i is not None and i<len(parts)) else ''
            out=g('outcome')
            if out not in ('win','loss'): continue
            side=g('side'); sig=g('signals')
            def gf(name):
                v=g(name)
                try: return float(v)
                except: return None
            rows.append({'source':'shadow','sigtype':'CLUSTER_FRACTAL','ticker':g('ticker'),
                'asset':g('asset'),'side':side,'entry':gf('price'),
                'score':gf('score'),'clusters':gf('clusters'),
                'regime':g('regime'),'fractal':g('fractal'),
                'has_FRACTAL':int('FRACTAL:' in sig),'has_VWAP':int('VWAP:' in sig),
                'has_FUNDING':int('FUNDING' in sig),'has_VOLMIS':int('VOL MISPRICE' in sig),
                'result':out,'side_won':(int(out=='win') if side in ('yes','no') else None)})
    add('shadow','CLUSTER_FRACTAL',rows)

# write master + manifest
keys=set()
for r in master: keys.update(r.keys())
keys=sorted(keys)
with open(OUT+'master.csv','w',newline='') as f:
    w=csv.DictWriter(f, fieldnames=keys)
    w.writeheader()
    for r in master: w.writerow({k:r.get(k,'') for k in keys})

with open(OUT+'manifest.txt','w') as f:
    f.write("AUTOPSY MASTER INGEST MANIFEST\n"+"="*50+"\n")
    f.write(f"total rows: {len(master)}\n\n")
    for src,info in manifest.items():
        f.write(f"  {src:16} {info['sigtype']:18} {info['rows']:6} rows\n")

print("INGEST COMPLETE")
print(f"total master rows: {len(master)}")
for src,info in manifest.items():
    print(f"  {src:16} {info['sigtype']:18} {info['rows']:6} rows")
print(f"\nwritten: {OUT}master.csv")
