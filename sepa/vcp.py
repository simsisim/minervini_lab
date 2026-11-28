"""
VCP contraction detector — spec: notes/vcp.md §C.

1. Swings: percentage zig-zag on daily highs / lows. A swing high is
   confirmed once price falls `zz_pct` % below it; a swing low once price
   rises `zz_pct` % above it. The last, still-running swing is kept as a
   tentative pivot (marked `confirmed=False`).
2. Base: starts at a swing high that no later high exceeds by more than
   `ceiling_tol` % (a right side poking slightly above the left side does not
   restart the base). Every such swing high within `max_weeks` is one reading
   of the chart; the best fit is kept: if several pass every check, the
   longest base; otherwise the one passing the most checks.
3. Contractions: each swing high after the base start -> the following swing
   low; depth % = (high - low) / high. Volume = average daily volume from the
   high to the low.
4. Tests (preset): count, first / max / last depth, each depth <= ratio x the
   previous, base length, volume dry-up (last vs first contraction), close
   not below the last low and not too far below the pivot.
5. Pivot = the high that starts the last contraction (Minervini: the high of
   the last, tightest contraction) — or, with `pivot_rule: base_high` (tight
   flag), the highest high since the base start (the top of the flag).
6. Tight flag only: a strong move into the base (volume on the base-start
   bar, or the gain before it).

Footprint as Minervini writes it: `13W 25/3 4T` = 13 weeks, deepest 25%,
last 3%, 4 contractions.

This is a translation of Minervini's description into rules, not his code.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402


@dataclass
class Pivot:
    i: int                 # bar position
    date: pd.Timestamp
    price: float
    kind: str              # 'H' swing high, 'L' swing low
    confirmed: bool = True


@dataclass
class Contraction:
    high: Pivot
    low: Pivot
    depth: float           # %
    avg_volume: float


@dataclass
class VCPResult:
    found: bool
    preset: str
    checks: list = field(default_factory=list)        # (name, passed, detail)
    pivots: list = field(default_factory=list)        # all zig-zag pivots in the window
    base_start: Pivot | None = None
    contractions: list = field(default_factory=list)
    pivot: float | None = None
    close: float | None = None
    weeks: float | None = None
    vol_ratio: float | None = None

    @property
    def footprint(self) -> str:
        if not self.contractions:
            return '—'
        d = [c.depth for c in self.contractions]
        return f'{self.weeks:.0f}W {max(d):.0f}/{d[-1]:.0f} {len(d)}T'

    @property
    def pct_to_pivot(self) -> float | None:
        if self.pivot is None or self.close is None:
            return None
        return (self.close / self.pivot - 1) * 100


# ------------------------------------------------------------- zig-zag ----
def zigzag(high: np.ndarray, low: np.ndarray, pct: float) -> list:
    """Alternating swing highs / lows as (bar index, price, 'H'/'L', confirmed).

    trend +1: tracking the highest high since the last swing low; a fall of
    `pct` % below it confirms it as a swing high. trend -1: the mirror image.
    The swing still running at the end is returned unconfirmed."""
    th = pct / 100.0
    piv = []
    trend = 0
    hi, hi_i, lo, lo_i = high[0], 0, low[0], 0
    for i in range(1, len(high)):
        h, l = high[i], low[i]
        if np.isnan(h) or np.isnan(l):
            continue
        if trend >= 0 and h > hi:
            hi, hi_i = h, i
        if trend <= 0 and l < lo:
            lo, lo_i = l, i
        if trend == 0:
            if h >= lo * (1 + th) and lo_i < i:
                piv.append((lo_i, lo, 'L', True))
                trend, hi, hi_i = 1, h, i
            elif l <= hi * (1 - th) and hi_i < i:
                piv.append((hi_i, hi, 'H', True))
                trend, lo, lo_i = -1, l, i
        elif trend == 1 and l <= hi * (1 - th):
            piv.append((hi_i, hi, 'H', True))
            trend, lo, lo_i = -1, l, i
        elif trend == -1 and h >= lo * (1 + th):
            piv.append((lo_i, lo, 'L', True))
            trend, hi, hi_i = 1, h, i
    if trend == 1:
        piv.append((hi_i, hi, 'H', False))
    elif trend == -1:
        piv.append((lo_i, lo, 'L', False))
    return piv


# ------------------------------------------------------------- detect -----
def _all_contractions(piv: list, vol: np.ndarray) -> list:
    """(pivot index of the high, Contraction) for every swing high -> next swing
    low pair. Average volume via cumulative sums (NaN-aware), computed once."""
    v = np.where(np.isnan(vol), 0.0, vol)
    n = (~np.isnan(vol)).astype(float)
    cv, cn = np.concatenate([[0.0], np.cumsum(v)]), np.concatenate([[0.0], np.cumsum(n)])
    out = []
    for k in range(len(piv) - 1):
        h, l = piv[k], piv[k + 1]
        if h.kind == 'H' and l.kind == 'L':
            cnt = cn[l.i + 1] - cn[h.i]
            avg = (cv[l.i + 1] - cv[h.i]) / cnt if cnt else np.nan
            out.append((k, Contraction(h, l, (h.price - l.price) / h.price * 100, float(avg))))
    return out


def detect(df: pd.DataFrame, date=None, preset: str = config.VCP_DEFAULT_PRESET) -> VCPResult:
    """Run the detector on one ticker's daily OHLCV up to `date`."""
    p = config.VCP_PRESETS[preset]
    d = df.loc[:pd.Timestamp(date)] if date is not None else df
    max_bars = int(p['max_weeks'] * 5)
    pre = int(p.get('thrust_bars', 0)) + 60            # bars before the window (thrust check)
    d = d.iloc[-(max_bars + pre):].dropna(subset=['High', 'Low', 'Close'])
    full = d
    d = d.iloc[-max_bars:]
    res = VCPResult(found=False, preset=preset)
    if len(d) < p['min_weeks'] * 5:
        res.checks.append(('enough history', False, f'{len(d)} bars'))
        return res
    hi, lo = d['High'].to_numpy(float), d['Low'].to_numpy(float)
    vol, idx = d['Volume'].to_numpy(float), d.index
    res.close = float(d['Close'].iloc[-1])
    res.pivots = [Pivot(i, idx[i], pr, k, c) for i, pr, k, c in zigzag(hi, lo, p['zz_pct'])]
    piv = res.pivots

    # base start candidates: swing highs no later bar exceeds (by more than ceiling_tol %)
    later_max = np.maximum.accumulate(hi[::-1])[::-1]          # max high from bar i to the end
    tol = 1 + p.get('ceiling_tol', 0.0) / 100.0
    cands = [k for k, pv in enumerate(piv) if pv.kind == 'H' and pv.confirmed
             and pv.price * tol >= later_max[pv.i]]
    if not cands:
        res.checks.append(('base found', False, 'price is at its high — no base'))
        return res
    # every candidate is one reading of the chart; keep the best fit:
    # all checks pass -> the longest base; else the most checks passed (then the longest)
    allc = _all_contractions(piv, vol)
    best = None
    for k in cands:
        r = _evaluate(piv, k, d, [c for j, c in allc if j >= k], p, preset, full)
        score = (r.found, sum(ok for _n, ok, _d in r.checks), r.weeks or 0)
        if best is None or score > best[0]:
            best = (score, r)
    best[1].pivots = res.pivots
    return best[1]


def _thrust(full: pd.DataFrame, start: pd.Timestamp, p: dict) -> tuple[bool, str]:
    """Strong move into the base: volume on the base-start bar vs its 50-day
    average, or the gain over the `thrust_bars` before it."""
    pos = full.index.get_loc(start)
    v50 = full['Volume'].iloc[max(0, pos - 50):pos].mean()
    vx = full['Volume'].iloc[pos] / v50 if v50 else np.nan
    lo = full['Low'].iloc[max(0, pos - p['thrust_bars']):pos + 1].min()
    gain = (full['High'].iloc[pos] / lo - 1) * 100 if lo else np.nan
    ok = (vx >= p['thrust_vol']) or (gain >= p['thrust_gain'])
    return bool(ok), f'start-bar volume {vx:.1f}× · {gain:.0f}% in {p["thrust_bars"]} bars'


def _evaluate(piv: list, k: int, d: pd.DataFrame, contr: list, p: dict, preset: str,
              full: pd.DataFrame) -> VCPResult:
    """The checks for a base that starts at swing high piv[k] (`contr` = its
    contractions)."""
    res = VCPResult(found=False, preset=preset)
    res.close = float(d['Close'].iloc[-1])
    if not contr:
        res.checks.append(('base found', False, 'no pullback after the high yet'))
        return res
    res.base_start = piv[k]
    res.contractions = contr
    if p.get('pivot_rule', 'last_contraction') == 'base_high':
        res.pivot = float(d['High'].iloc[piv[k].i:].max())       # top of the flag
    else:
        res.pivot = contr[-1].high.price                          # high of the last contraction
    res.weeks = (len(d) - 1 - res.base_start.i) / 5.0
    depths = [c.depth for c in contr]
    n = len(depths)
    first_v, last_v = contr[0].avg_volume, contr[-1].avg_volume
    res.vol_ratio = last_v / first_v if first_v and not np.isnan(first_v) else None
    tighten = all(depths[j] <= depths[j - 1] * p['ratio'] for j in range(1, n))
    last_low = contr[-1].low.price
    below = (1 - res.close / res.pivot) * 100

    c = res.checks
    c.append(('base found', True, f'starts {res.base_start.date:%Y-%m-%d} at {res.base_start.price:.2f}'))
    c.append((f'no contraction deeper than {p["max_depth"]:g}%', max(depths) <= p['max_depth'],
              f'deepest {max(depths):.1f}%'))
    c.append((f'{p["min_t"]}–{p["max_t"]} contractions', p['min_t'] <= n <= p['max_t'], f'{n}T'))
    c.append((f'first contraction ≥ {p["min_first_depth"]:g}%', depths[0] >= p['min_first_depth'],
              f'{depths[0]:.1f}%'))
    c.append((f'each ≤ {p["ratio"]:g}× the previous', tighten,
              ' → '.join(f'{x:.1f}' for x in depths) + ' %'))
    c.append((f'last contraction ≤ {p["max_last_depth"]:g}%', depths[-1] <= p['max_last_depth'],
              f'{depths[-1]:.1f}%'))
    c.append((f'base {p["min_weeks"]}–{p["max_weeks"]} weeks',
              p['min_weeks'] <= res.weeks <= p['max_weeks'], f'{res.weeks:.1f} weeks'))
    vol_ok = res.vol_ratio is not None and res.vol_ratio <= p['max_vol_ratio']
    c.append((f'volume dries up (last ≤ {p["max_vol_ratio"]:g}× first)',
              vol_ok or p['max_vol_ratio'] >= 99,
              f'{res.vol_ratio:.2f}×' if res.vol_ratio is not None else 'n/a'))
    if 'thrust_vol' in p:
        ok, txt = _thrust(full, res.base_start.date, p)
        c.append((f'strong move in (≥ {p["thrust_vol"]:g}× volume or ≥ {p["thrust_gain"]:g}%)', ok, txt))
    c.append(('close above the last low', res.close > last_low, f'{res.close:.2f} vs {last_low:.2f}'))
    c.append((f'close ≤ {p["max_below_pivot"]:g}% below the pivot', below <= p['max_below_pivot'],
              f'{-below:+.1f}% vs pivot {res.pivot:.2f}'))
    res.found = all(ok for _name, ok, _d in c)
    return res


def contractions_frame(res: VCPResult) -> pd.DataFrame:
    return pd.DataFrame([{
        '#': k + 1, 'high date': c.high.date.strftime('%Y-%m-%d'), 'high': c.high.price,
        'low date': c.low.date.strftime('%Y-%m-%d') + ('' if c.low.confirmed else ' (running)'),
        'low': c.low.price, 'depth %': c.depth, 'avg volume': c.avg_volume,
    } for k, c in enumerate(res.contractions)])
