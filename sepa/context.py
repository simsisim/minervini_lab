"""
Filter columns for the screener panel — simple per-ticker numbers on one
date, from the same OHLCV matrices as the qualifier.

Formulas ported from dashboard-screener (src/indicators.py,
src/focus/volume_adx.py) so a filter means the same thing in both projects:

  pct_vs_10ema / 21ema / 50sma / 200sma   (close / MA - 1) * 100
  pct_from_52w_high                       (close / 52w high of Close - 1) * 100
  gain_5d / 1m / 3m / 6m                  ROC over 5 / 21 / 63 / 126 bars
  adr20_pct                               SMA20(high - low) / close * 100
  atr14_pct                               Wilder ATR(14) / close * 100
  avg_volume50                            SMA50(volume), shares
  adv50_dollar                            SMA50(close * volume)
  rsi14                                   Wilder RSI(14)
  vroc25                                  volume vs 25 bars ago, %
  mfi14                                   Money Flow Index(14)
  adx13                                   Wilder ADX, Rabil 13/13/8
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from sepa import indicators as ind  # noqa: E402


def _rma(x: pd.DataFrame, n: int) -> pd.DataFrame:
    """Wilder smoothing (ewm form)."""
    return x.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def _true_range(high, low, close) -> pd.DataFrame:
    h, l, c = (x.to_numpy(dtype=float) for x in (high, low, close))
    prev_c = np.vstack([np.full((1, c.shape[1]), np.nan), c[:-1]])
    tr = np.fmax(np.fmax(h - l, np.abs(h - prev_c)), np.abs(l - prev_c))
    return pd.DataFrame(tr, index=high.index, columns=high.columns)


def rsi(close: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / n, adjust=False).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1.0 / n, adjust=False).mean()
    out = 100.0 - 100.0 / (1.0 + gain / loss.replace(0, np.nan))
    return out.where(loss != 0, 100.0)


def adx(high, low, close, atr_len=13, di_len=13, adx_len=8) -> pd.DataFrame:
    up = high - high.shift(1)
    down = low.shift(1) - low
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    prev_close = close.shift(1)
    a = high - low
    tr = pd.DataFrame(np.fmax(np.fmax(a.values, (high - prev_close).abs().fillna(0).values),
                              (low - prev_close).abs().fillna(0).values),
                      index=high.index, columns=high.columns).where(prev_close.notna(), a)
    atr = _rma(tr, atr_len)
    plus_di = 100.0 * _rma(plus_dm, di_len) / atr
    minus_di = 100.0 * _rma(minus_dm, di_len) / atr
    s = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / s.where(s != 0)
    return _rma(dx, adx_len)


def mfi(high, low, close, volume, n: int = 14) -> pd.DataFrame:
    tp = (high + low + close) / 3.0
    flow = tp * volume
    pos = flow.where(tp > tp.shift(1), 0.0).rolling(n, min_periods=n).sum()
    neg = flow.where(tp < tp.shift(1), 0.0).rolling(n, min_periods=n).sum()
    return 100.0 - 100.0 / (1.0 + pos / neg.replace(0, np.nan))


def evaluate(d: dict, date) -> pd.DataFrame:
    """Filter columns for every ticker on `date` (matrices may run past it;
    everything is computed on bars <= date)."""
    date = pd.Timestamp(date)
    o, h, l, c, v = (d[k].loc[:date] for k in ('open', 'high', 'low', 'close', 'volume'))
    last = lambda f: f.iloc[-1]                                   # noqa: E731
    pct = lambda a, b: ((a / b - 1.0) * 100.0)                     # noqa: E731

    out = pd.DataFrame(index=c.columns)
    out.index.name = 'ticker'
    cl = last(c)
    out['pct_vs_10ema'] = pct(cl, last(c.ewm(span=10, adjust=False).mean()))
    out['pct_vs_21ema'] = pct(cl, last(c.ewm(span=21, adjust=False).mean()))
    out['pct_vs_50sma'] = pct(cl, last(ind.sma(c, 50)))
    out['pct_vs_200sma'] = pct(cl, last(ind.sma(c, 200)))
    out['pct_from_52w_high'] = pct(cl, last(ind.rolling_high(c, config.BARS_52W)))
    for name, n in (('gain_5d', 5), ('gain_1m', 21), ('gain_3m', 63), ('gain_6m', 126)):
        out[name] = last(ind.roc(c, n))
    rng = pd.DataFrame(h.to_numpy(float) - l.to_numpy(float), index=h.index, columns=h.columns)
    out['adr20_pct'] = last(rng.rolling(20, min_periods=20).mean()) / cl * 100.0
    out['atr14_pct'] = last(_rma(_true_range(h, l, c), 14)) / cl * 100.0
    out['avg_volume50'] = last(v.rolling(50, min_periods=50).mean())
    out['adv50_dollar'] = last((c * v).rolling(50, min_periods=50).mean())
    out['rsi14'] = last(rsi(c, 14))
    base = v.shift(25)
    out['vroc25'] = (last(v) - last(base)) / last(base).replace(0, np.nan) * 100.0
    out['mfi14'] = last(mfi(h, l, c, v, 14))
    out['adx13'] = last(adx(h, l, c))
    # a ticker without a bar on `date` gets nothing (no stale values)
    return out.where(cl.notna(), np.nan).round(3)
