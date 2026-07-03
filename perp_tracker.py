#!/usr/bin/env python3
"""PERP TRACKER — stateful continuous structure recorder for Kalshi perps.
Reads REAL production perp data (BTC + ETH). 30s loop. Dual memory:
  - structure buffer: recent frames, for context-relative signals
  - open hypotheticals: simulated positions tracked forward (drift/MAE/MFE/funding)
Logs forward trajectories. DESCRIPTIVE self-eval only. ZERO real orders."""
import os, sys, csv, time, json, datetime
from collections import deque

# reuse the PROVEN production signer
sys.path.insert(0, os.path.expanduser('~/polymarket-kalshi-btc-arbitrage-bot/backend'))
from kalshi_trader import get_headers, BASE_URL
import requests
from candle_signals import fetch_candles, compute_fractal, compute_regime

# Pass 2: candle-based slow signals. Throttled cache (candles are 15m bars).
CANDLE_PRODUCT = {'KXBTCPERP':'BTC-USD', 'KXETHPERP':'ETH-USD'}
_candle_cache = {}   # ticker -> {'fractal':..,'regime':..,'cycle':N}
CANDLE_REFRESH_CYCLES = 10   # refresh ~every 5 min at 30s loop

PERPS      = ['KXBTCPERP', 'KXETHPERP']
LOOP_SEC   = 30
BUFFER_MAX = 120          # 120 frames * 30s = 1hr of structure memory
OUT_DIR    = os.path.expanduser('~/axiom/AXIOM_2.0/perp/')
FRAME_LOG  = OUT_DIR + 'perp_frames.csv'      # every cycle, every perp
TRAJ_LOG   = OUT_DIR + 'perp_trajectories.csv' # completed hypotheticals
os.makedirs(OUT_DIR, exist_ok=True)

from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:
    Retry = None

# persistent session w/ connection pooling — cuts connection-reset errors
_session = requests.Session()
_adapter = HTTPAdapter(
    pool_connections=4, pool_maxsize=8,
    max_retries=(Retry(total=2, backoff_factor=0.3,
                       status_forcelist=[500,502,503,504],
                       allowed_methods=['GET']) if Retry else 3))
_session.mount('https://', _adapter)

def api_get(path):
    # fast retry on transient connection drops instead of stalling the cycle
    for attempt in range(3):
        try:
            r = _session.get(BASE_URL + path, headers=get_headers('GET', path), timeout=6)
            if r.status_code == 200:
                return r.json()
            return None
        except Exception as e:
            if attempt == 2:
                print(f"  api error {path}: {e}")
                return None
            import time as _t; _t.sleep(0.4)
    return None

def read_market(ticker, markets):
    """Pull mark price, book, liquidation level for one perp.
       markets: pre-fetched /margin/markets list (shared across tickers per cycle)."""
    mk = next((x for x in markets if x.get('ticker') == ticker), None)
    if not mk: return None
    ob = api_get(f'/margin/markets/{ticker}/orderbook')
    book = ob.get('orderbook', {}) if ob else {}
    return {
        'ticker': ticker,
        'mark': float(mk.get('price', 0) or 0),
        'bid': float(mk.get('bid', 0) or 0),
        'ask': float(mk.get('ask', 0) or 0),
        'liq_price': float((mk.get('liquidation_mark_price') or {}).get('price', 0) or 0),
        'bids': book.get('bids', []),
        'asks': book.get('asks', []),
    }

def read_funding(ticker):
    d = api_get(f'/margin/funding_rates/estimate?ticker={ticker}')
    if not d: return 0.0
    try:
        return float(d.get('funding_rate', 0) or 0)
    except:
        return 0.0

def compute_obi(bids, asks):
    """Depth-weighted order book imbalance from real perp book.
       bids/asks are [[price, size], ...]. Returns (bid_val, ask_val, obi)."""
    try:
        bid_val = sum(float(p) * float(s) for p, s in bids)
        ask_val = sum(float(p) * float(s) for p, s in asks)
        tot = bid_val + ask_val
        if tot == 0: return 0.0, 0.0, 0.0
        return bid_val, ask_val, (bid_val - ask_val) / tot
    except Exception:
        return 0.0, 0.0, 0.0

def spread_bps(bid, ask):
    if bid <= 0 or ask <= 0: return None
    mid = (bid + ask) / 2
    return (ask - bid) / mid * 10000 if mid else None

def get_spot(ticker):
    """Coinbase spot ticker — current spot price for lead-lag measurement."""
    prod = CANDLE_PRODUCT.get(ticker)
    if not prod: return None
    try:
        r = requests.get(f'https://api.exchange.coinbase.com/products/{prod}/ticker', timeout=5)
        if r.status_code == 200:
            return float(r.json().get('price', 0) or 0)
    except Exception:
        pass
    return None

def get_candle_signals(ticker, cycle):
    """Cached fractal+regime read. Refreshes every CANDLE_REFRESH_CYCLES."""
    cached = _candle_cache.get(ticker)
    if cached and (cycle - cached['cycle']) < CANDLE_REFRESH_CYCLES:
        return cached['fractal'], cached['regime']
    prod = CANDLE_PRODUCT.get(ticker)
    if not prod:
        return 'NA', 'NA'
    candles = fetch_candles(prod)
    fractal = compute_fractal(candles)
    regime = compute_regime(candles)
    _candle_cache[ticker] = {'fractal':fractal,'regime':regime,'cycle':cycle}
    return fractal, regime

class StructureMemory:
    """Rolling buffer of recent frames per ticker. Enables context-relative
       signals: 'is OBI elevated vs the last hour' and rate-of-change."""
    def __init__(self, maxlen=BUFFER_MAX):
        self.buf = {}  # ticker -> deque of frames
        self.maxlen = maxlen
    def push(self, ticker, frame):
        self.buf.setdefault(ticker, deque(maxlen=self.maxlen)).append(frame)
    def history(self, ticker):
        return list(self.buf.get(ticker, []))
    def mark_n_ago(self, ticker, n):
        h = self.history(ticker)
        return h[-n]['mark'] if len(h) >= n else None
    def obi_zscore(self, ticker, current_obi):
        """How many std devs is current OBI vs recent history?"""
        h = self.history(ticker)
        if len(h) < 10: return None
        vals = [f['obi'] for f in h]
        mean = sum(vals)/len(vals)
        var = sum((v-mean)**2 for v in vals)/len(vals)
        sd = var**0.5
        return (current_obi - mean)/sd if sd > 0 else 0.0
    def realized_vol(self, ticker, n=20):
        """Realized vol of mark over last n frames (stdev of returns)."""
        h = self.history(ticker)
        if len(h) < n+1: return None
        marks = [f['mark'] for f in h[-(n+1):]]
        rets = [(marks[i]-marks[i-1])/marks[i-1] for i in range(1,len(marks)) if marks[i-1]]
        if not rets: return None
        m = sum(rets)/len(rets)
        return (sum((r-m)**2 for r in rets)/len(rets))**0.5
    def drift_velocity(self, ticker, n=10):
        """Recent price drift rate: % change over last n frames."""
        h = self.history(ticker)
        if len(h) < n: return None
        old = h[-n]['mark']; new = h[-1]['mark']
        return (new-old)/old if old else None

class Hypothetical:
    """A simulated position tracked FORWARD across cycles. No real order.
       Records full trajectory: drift, max-adverse/favorable excursion, funding."""
    def __init__(self, ticker, signal_name, direction, entry_mark, funding_rate, ts, horizon_sec):
        self.ticker = ticker
        self.signal = signal_name          # which theory opened this
        self.direction = direction         # +1 long, -1 short
        self.entry_mark = entry_mark
        self.entry_ts = ts
        self.horizon_sec = horizon_sec
        self.funding_at_entry = funding_rate
        self.mae = 0.0   # max adverse excursion (worst drawdown, signed favorable-frame)
        self.mfe = 0.0   # max favorable excursion (best gain)
        self.funding_accrued = 0.0
        self.closed = False
    def update(self, mark, funding_rate, ts, dt_sec):
        """Called each cycle. Returns trajectory dict if horizon complete."""
        ret = self.direction * (mark - self.entry_mark) / self.entry_mark
        if ret > self.mfe: self.mfe = ret
        if ret < self.mae: self.mae = ret
        # funding: charged every 8h; accrue pro-rata. Long pays positive funding.
        self.funding_accrued += -self.direction * funding_rate * (dt_sec / (8*3600))
        elapsed = ts - self.entry_ts
        if elapsed >= self.horizon_sec:
            self.closed = True
            return {
                'ticker': self.ticker, 'signal': self.signal,
                'direction': self.direction, 'entry_mark': self.entry_mark,
                'exit_mark': mark, 'entry_ts': self.entry_ts, 'exit_ts': ts,
                'horizon_sec': self.horizon_sec, 'raw_return': ret,
                'mae': self.mae, 'mfe': self.mfe,
                'funding_accrued': self.funding_accrued,
                'net_return': ret + self.funding_accrued,
            }
        return None

# horizons the SLOW-signal thesis needs (seconds)
HORIZONS = {'15m': 900, '30m': 1800, '1h': 3600, '4h': 14400}

def traj_row(d):
    new = not os.path.exists(TRAJ_LOG)
    fields = ['ticker','signal','horizon','direction','entry_mark','exit_mark',
              'entry_ts','exit_ts','raw_return','mae','mfe','funding_accrued','net_return']
    with open(TRAJ_LOG,'a',newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new: w.writeheader()
        w.writerow({k:d.get(k,'') for k in fields})

def frame_row(d):
    new = not os.path.exists(FRAME_LOG)
    fields = ['ts','ticker','mark','bid','ask','spread_bps','obi','obi_z',
              'realized_vol','drift_vel','funding','liq_price','fractal','regime','spot']
    with open(FRAME_LOG,'a',newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new: w.writeheader()
        w.writerow({k:d.get(k,'') for k in fields})

def main():
    print("="*60)
    print("PERP TRACKER — stateful, forward-honest, PAPER ONLY")
    print(f"perps: {PERPS} | loop {LOOP_SEC}s | memory {BUFFER_MAX} frames")
    print("ZERO real orders. Logging structure + hypothetical trajectories.")
    print("="*60)
    mem = StructureMemory()
    open_hypos = []          # list of Hypothetical objects being tracked forward
    last_ts = {}             # ticker -> last cycle ts (for funding dt)
    cycle = 0

    while True:
        try:
            now = time.time()
            cycle += 1
            mdata = api_get('/margin/markets')
            markets = mdata.get('markets', []) if mdata else []
            if not markets:
                time.sleep(LOOP_SEC); continue
            for ticker in PERPS:
                mk = read_market(ticker, markets)
                if not mk or mk['mark'] <= 0:
                    continue
                fr = read_funding(ticker)
                bid_val, ask_val, obi = compute_obi(mk['bids'], mk['asks'])
                spr = spread_bps(mk['bid'], mk['ask'])

                # build frame
                frame = {'ts': now, 'ticker': ticker, 'mark': mk['mark'],
                         'bid': mk['bid'], 'ask': mk['ask'], 'obi': obi}
                mem.push(ticker, frame)

                # context-relative signals (need memory)
                obi_z = mem.obi_zscore(ticker, obi)
                rvol  = mem.realized_vol(ticker)
                dvel  = mem.drift_velocity(ticker)
                fractal, regime = get_candle_signals(ticker, cycle)
                spot = get_spot(ticker)

                # log the frame (the continuous structure record)
                frame_row({'ts': datetime.datetime.fromtimestamp(now, datetime.timezone.utc).isoformat(),
                    'ticker': ticker, 'mark': mk['mark'], 'bid': mk['bid'], 'ask': mk['ask'],
                    'spread_bps': round(spr,2) if spr is not None else '',
                    'obi': round(obi,5),
                    'obi_z': round(obi_z,3) if obi_z is not None else '',
                    'realized_vol': round(rvol,6) if rvol is not None else '',
                    'drift_vel': round(dvel,6) if dvel is not None else '',
                    'funding': fr, 'liq_price': mk['liq_price'],
                    'fractal': fractal, 'regime': regime,
                    'spot': spot if spot is not None else ''})

                # ---- SIGNAL FIRES (open hypotheticals across all horizons) ----
                # PRE-COMMITTED signals. Descriptive tracking only — no rule changes.
                signals = {}
                if obi_z is not None and abs(obi_z) >= 2.0:
                    signals['obi_extreme'] = 1 if obi_z > 0 else -1
                if dvel is not None and abs(dvel) >= 0.001:
                    signals['drift_momentum'] = 1 if dvel > 0 else -1
                if fractal in ('FULL_BULLISH','LEANING_BULLISH'):
                    signals['fractal_bull'] = 1
                elif fractal in ('FULL_BEARISH','LEANING_BEARISH'):
                    signals['fractal_bear'] = -1

                dt = now - last_ts.get(ticker, now)
                last_ts[ticker] = now

                for sname, sdir in signals.items():
                    for hname, hsec in HORIZONS.items():
                        open_hypos.append(Hypothetical(ticker, f"{sname}_{hname}",
                            sdir, mk['mark'], fr, now, hsec))

                # ---- UPDATE all open hypotheticals for this ticker ----
                still_open = []
                for h in open_hypos:
                    if h.ticker != ticker:
                        still_open.append(h); continue
                    result = h.update(mk['mark'], fr, now, dt)
                    if result:
                        # horizon complete -> log full trajectory
                        hz = h.signal.rsplit('_',1)[-1]
                        result['horizon'] = hz
                        result['signal'] = h.signal.rsplit('_',1)[0]
                        traj_row(result)
                    else:
                        still_open.append(h)
                open_hypos = still_open

            # ---- DESCRIPTIVE self-eval every 20 cycles (~10 min) ----
            if cycle % 20 == 0:
                print(f"[cycle {cycle}] {datetime.datetime.now().strftime('%H:%M:%S')} "
                      f"open hypos: {len(open_hypos)} | "
                      f"frames buffered: {sum(len(mem.history(t)) for t in PERPS)}")

        except KeyboardInterrupt:
            print("\nstopped by user.")
            break
        except Exception as e:
            print(f"  loop error: {e}")
        time.sleep(LOOP_SEC)

if __name__ == '__main__':
    main()
