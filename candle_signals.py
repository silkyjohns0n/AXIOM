#!/usr/bin/env python3
"""Pass 2 signals: fractal direction + regime, computed from OHLC candles.
Pulled from Coinbase. These are the SLOW structural signals the thesis rests on."""
import requests

def fetch_candles(product='BTC-USD', granularity=900, limit=60):
    """Recent OHLC candles. Returns newest-first list of dicts."""
    try:
        r = requests.get(f'https://api.exchange.coinbase.com/products/{product}/candles',
                         params={'granularity': granularity}, timeout=10)
        if r.status_code != 200: return []
        raw = r.json()[:limit]   # newest-first
        return [{'t':c[0],'low':c[1],'high':c[2],'open':c[3],'close':c[4],'vol':c[5]} for c in raw]
    except Exception:
        return []

def compute_fractal(candles):
    """Swing-structure fractal read. Uses recent swing highs/lows to classify
       directional lean. candles newest-first. Returns label."""
    if len(candles) < 10: return 'INSUFFICIENT'
    c = list(reversed(candles[:20]))   # oldest->newest, last 20
    closes = [x['close'] for x in c]
    highs  = [x['high'] for x in c]
    lows   = [x['low'] for x in c]
    # higher-highs / higher-lows structure over the window
    n = len(c); mid = n//2
    recent_hi = max(highs[mid:]); older_hi = max(highs[:mid])
    recent_lo = min(lows[mid:]);  older_lo = min(lows[:mid])
    hh = recent_hi > older_hi      # higher high
    hl = recent_lo > older_lo      # higher low
    lh = recent_hi < older_hi      # lower high
    ll = recent_lo < older_lo      # lower low
    if hh and hl: return 'FULL_BULLISH'
    if ll and lh: return 'FULL_BEARISH'
    if hh or hl:  return 'LEANING_BULLISH'
    if ll or lh:  return 'LEANING_BEARISH'
    return 'MIXED'

def compute_regime(candles):
    """Classify market regime from candle structure: choppy / trending / volatile."""
    if len(candles) < 10: return 'INSUFFICIENT'
    c = list(reversed(candles[:20]))
    closes = [x['close'] for x in c]
    # directional travel vs total path (efficiency ratio)
    net = abs(closes[-1] - closes[0])
    path = sum(abs(closes[i]-closes[i-1]) for i in range(1,len(closes)))
    if path == 0: return 'FLAT'
    er = net / path                       # 1=pure trend, ~0=pure chop
    # realized volatility of returns
    rets = [(closes[i]-closes[i-1])/closes[i-1] for i in range(1,len(closes)) if closes[i-1]]
    vol = (sum(r*r for r in rets)/len(rets))**0.5 if rets else 0
    hivol = vol > 0.004                   # ~0.4% per-candle stdev threshold
    if er > 0.4:  return 'high_volatility' if hivol else 'trending'
    if er < 0.2:  return 'choppy'
    return 'low_volatility'

if __name__ == '__main__':
    for prod in ['BTC-USD','ETH-USD']:
        cs = fetch_candles(prod)
        print(f"{prod}: {len(cs)} candles | fractal={compute_fractal(cs)} | regime={compute_regime(cs)}")
        if cs: print(f"   newest close: {cs[0]['close']}")
