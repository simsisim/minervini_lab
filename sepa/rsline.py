"""
RS line (O'Neil / Minervini): stock close ÷ benchmark close, day by day.

Not the RS *percentile* of step 1 (a cross-sectional rank) — the RS line
compares one stock with the index over time. Minervini: the RS line should
trend up, and ideally hit a new high as (or before) the stock leaves its
base — an "RS line new high before price".

    rs           close / benchmark close (raw ratio; the chart rescales it)
    rs_high      highest rs of the last `window` bars
    rs_new_high  rs >= rs_high (a new `window`-bar high today)
    px_new_high  close >= highest close of the last `window` bars
    rs_lead      rs_new_high and not px_new_high (RS ahead of price)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from sepa import data  # noqa: E402


def benchmark_frame(symbol: str = config.RS_BENCHMARK) -> pd.DataFrame | None:
    """Benchmark daily OHLCV + its 50 / 200-day SMAs (chart panel)."""
    df = data.load_daily(symbol)
    if df is None:
        return None
    df = df.copy()
    df['sma50'] = df['Close'].rolling(50, min_periods=50).mean()
    df['sma200'] = df['Close'].rolling(200, min_periods=200).mean()
    return df


def benchmark_close(symbol: str = config.RS_BENCHMARK) -> pd.Series | None:
    df = data.load_daily(symbol)
    return None if df is None else df['Close']


def rs_frame(close: pd.Series, bench: pd.Series, window: int = config.BARS_52W) -> pd.DataFrame:
    """RS line columns for one stock (index = the stock's dates; benchmark
    aligned on the same dates, no forward-fill)."""
    b = bench.reindex(close.index)
    rs = close / b
    out = pd.DataFrame({'rs': rs})
    out['rs_high'] = rs.rolling(window, min_periods=window).max()
    out['rs_new_high'] = rs >= out['rs_high']
    px_high = close.rolling(window, min_periods=window).max()
    out['px_new_high'] = close >= px_high
    out['rs_lead'] = out['rs_new_high'] & ~out['px_new_high']
    out['rs_sma50'] = rs.rolling(50, min_periods=50).mean()
    out['pct_from_rs_high'] = (rs / out['rs_high'] - 1) * 100
    out['pct_from_px_high'] = (close / px_high - 1) * 100
    return out


def summary(f: pd.DataFrame) -> dict:
    """Facts for the last row of an rs_frame (the evaluation date)."""
    f = f.dropna(subset=['rs'])
    if f.empty:
        return {}
    last = f.iloc[-1]
    hi = f.index[f['rs_new_high']]
    lead = f.index[f['rs_lead']]
    chg = lambda n: (last['rs'] / f['rs'].iloc[-1 - n] - 1) * 100 if len(f) > n else None  # noqa: E731
    return {
        'new_high_today': bool(last['rs_new_high']),
        'lead_today': bool(last['rs_lead']),
        'last_new_high': hi[-1] if len(hi) else None,
        'bars_since_new_high': (len(f) - 1 - f.index.get_loc(hi[-1])) if len(hi) else None,
        'last_lead': lead[-1] if len(lead) else None,
        'pct_from_rs_high': last['pct_from_rs_high'],
        'pct_from_px_high': last['pct_from_px_high'],
        'chg_1m': chg(21), 'chg_3m': chg(63),
        'above_sma50': bool(last['rs'] > last['rs_sma50']) if pd.notna(last['rs_sma50']) else None,
        'new_highs_63': int(f['rs_new_high'].iloc[-63:].sum()),
    }
