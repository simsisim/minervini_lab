"""
Screener filter panel — ported 1:1 from dashboard-screener's
dashboard_filters.py (threshold families, 'Custom…' ranges, build_mask), for
the filters the lab can compute itself (sepa/context.py). The dashboard's
'Advanced filters' (stage, RTI, Stockbee, timing signals, …) and 'Combine
screens' are intentionally left out.

A selection value is a label from the family's option list ('All', '> 5%',
…) or ('custom', lo, hi) from the revealed slider.
"""
from __future__ import annotations

import pandas as pd

THRESHOLD_FAMILIES = {
    'vs_ma': [('All', None), ('> 0%', (0, None)), ('> 2%', (2, None)),
              ('> 5%', (5, None)), ('> 10%', (10, None)),
              ('< 0%', (None, 0)), ('< -2%', (None, -2)), ('< -5%', (None, -5))],
    'gain': [('All', None), ('> 0%', (0, None)), ('> 5%', (5, None)),
             ('> 10%', (10, None)), ('> 25%', (25, None)), ('< 0%', (None, 0)),
             ('< -5%', (None, -5)), ('< -10%', (None, -10))],
    'within_high': [('All', None), ('within 5%', (-5, 0)), ('within 10%', (-10, 0)),
                    ('within 15%', (-15, 0)), ('within 25%', (-25, 0)),
                    ('within 50%', (-50, 0))],
    'adr': [('All', None), ('> 3%', (3, None)), ('> 5%', (5, None)),
            ('> 7%', (7, None)), ('> 10%', (10, None)), ('> 20%', (20, None)),
            ('< 2%', (None, 2))],
    'volume': [('All', None), ('> 100K', (100e3, None)), ('> 500K', (500e3, None)),
               ('> 1M', (1e6, None)), ('> 5M', (5e6, None)), ('> 20M', (20e6, None))],
    'adv_dollar': [('All', None), ('> $1M', (1e6, None)), ('> $5M', (5e6, None)),
                   ('> $20M', (20e6, None)), ('> $100M', (100e6, None))],
    'price': [('All', None), ('> $5', (5, None)), ('> $10', (10, None)),
              ('> $20', (20, None)), ('> $50', (50, None)), ('> $100', (100, None))],
    'mktcap': [('All', None), ('> $50M (micro+)', (50e6, None)),
               ('> $300M (small+)', (300e6, None)), ('> $2B (mid+)', (2e9, None)),
               ('> $10B (large)', (10e9, None)), ('> $100B', (100e9, None))],
    'rsi': [('All', None), ('< 30 (oversold)', (None, 30)), ('30 - 40', (30, 40)),
            ('40 - 50', (40, 50)), ('50 - 60', (50, 60)), ('> 70', (70, None))],
    'vroc': [('All', None), ('> 0%', (0, None)), ('> 50%', (50, None)),
             ('> 100%', (100, None)), ('< 0%', (None, 0)), ('< -50%', (None, -50))],
    'mfi': [('All', None), ('> 80 (overbought)', (80, None)), ('60 - 80', (60, 80)),
            ('40 - 60', (40, 60)), ('20 - 40', (20, 40)), ('< 20 (oversold)', (None, 20))],
    'adx': [('All', None), ('> 20 (trending)', (20, None)), ('> 25', (25, None)),
            ('> 30 (strong)', (30, None)), ('< 20 (range)', (None, 20))],
    # lab addition (same shape as ADR)
    'atr': [('All', None), ('> 2%', (2, None)), ('> 3%', (3, None)),
            ('> 5%', (5, None)), ('> 8%', (8, None)), ('< 2%', (None, 2)),
            ('< 3%', (None, 3))],
    'rs': [('All', None), ('≥ 70', (70, None)), ('≥ 80', (80, None)),
           ('≥ 90', (90, None)), ('≥ 95', (95, None))],
}

# slider bounds per family for 'Custom…' (lo, hi, step)
CUSTOM_RANGE = {
    'vs_ma': (-50.0, 50.0, 0.5), 'gain': (-100.0, 300.0, 1.0),
    'within_high': (-100.0, 0.0, 0.5), 'adr': (0.0, 60.0, 0.5),
    'volume': (0.0, 50e6, 100e3), 'adv_dollar': (0.0, 500e6, 1e6),
    'price': (0.0, 1000.0, 1.0), 'mktcap': (0.0, 200e9, 0.5e9),
    'rsi': (0.0, 100.0, 1.0), 'vroc': (-200.0, 500.0, 5.0),
    'mfi': (0.0, 100.0, 1.0), 'adx': (0.0, 60.0, 1.0),
    'atr': (0.0, 30.0, 0.25), 'rs': (0.0, 100.0, 1.0),
}

# (key, label, column, family)
FILTER_SPECS = [
    ('mktcap', 'Market Cap', 'market_cap', 'mktcap'),
    ('price', 'Last Closing Price', 'close', 'price'),
    ('vs10', 'Price vs 10ema', 'pct_vs_10ema', 'vs_ma'),
    ('vs21', 'Price vs 21ema', 'pct_vs_21ema', 'vs_ma'),
    ('vs50', 'Price vs 50sma', 'pct_vs_50sma', 'vs_ma'),
    ('vs200', 'Price vs 200sma', 'pct_vs_200sma', 'vs_ma'),
    ('within_high', 'Price within %52w High', 'pct_from_52w_high', 'within_high'),
    ('gain5', 'Price 5d %Gain', 'gain_5d', 'gain'),
    ('gain1m', 'Price 1m %Gain', 'gain_1m', 'gain'),
    ('gain3m', 'Price 3m %Gain', 'gain_3m', 'gain'),
    ('gain6m', 'Price 6m %Gain', 'gain_6m', 'gain'),
    ('adr', '20d ADR %', 'adr20_pct', 'adr'),
    ('avgvol', '50d Av. Volume', 'avg_volume50', 'volume'),
    ('adv', '50d Av. Dollar Volume (ADV)', 'adv50_dollar', 'adv_dollar'),
    ('rsi14', 'RSI 14', 'rsi14', 'rsi'),
    # simple extras (dashboard's 'Volume & trend' block + lab ATR / RS)
    ('atr', 'ATR 14 %', 'atr14_pct', 'atr'),
    ('vroc', 'VROC 25d %', 'vroc25', 'vroc'),
    ('mfi', 'MFI 14', 'mfi14', 'mfi'),
    ('adx', 'ADX 13 (trend strength)', 'adx13', 'adx'),
    ('rs', 'RS percentile', 'rs', 'rs'),
]
SPEC_BY_KEY = {k: (label, col, fam) for k, label, col, fam in FILTER_SPECS}

# grid layout, as in the dashboard (row 1 also holds Sector / Industry)
ROW1 = ['mktcap', 'price', 'vs10']
ROW2 = ['vs21', 'vs50', 'vs200', 'within_high', 'gain5']
ROW3 = ['gain1m', 'gain3m', 'gain6m', 'adr', 'avgvol']
ROW4 = ['adv', 'rsi14']
ROW5 = ['atr', 'vroc', 'mfi', 'adx', 'rs']

MULTI = {'sector': 'sector', 'industry': 'industry', 'exchange': 'exchange'}


def selection_to_range(value, family):
    if value is None or value == 'All':
        return None
    if isinstance(value, (tuple, list)) and value and value[0] == 'custom':
        return (float(value[1]), float(value[2]))
    return dict(THRESHOLD_FAMILIES[family]).get(value)


def build_mask(df: pd.DataFrame, selections: dict, multi: dict | None = None,
               indexes: list | None = None) -> pd.Series:
    """AND of every active threshold + multiselects. NaN never passes a
    threshold. A column missing from `df` (older run) makes its active filter
    match nothing, as in the dashboard."""
    mask = pd.Series(True, index=df.index)
    for key, value in selections.items():
        _label, col, fam = SPEC_BY_KEY[key]
        rng = selection_to_range(value, fam)
        if rng is None:
            continue
        if col not in df.columns:
            return pd.Series(False, index=df.index)
        s, (lo, hi) = df[col], rng
        if lo is not None:
            mask &= s.notna() & (s >= lo)
        if hi is not None:
            mask &= s.notna() & (s <= hi)
    for key, values in (multi or {}).items():
        if values:
            mask &= df[MULTI[key]].isin(values).fillna(False)
    if indexes:
        sel = set(indexes)
        members = df.get('index_membership', pd.Series('', index=df.index)).fillna('')
        mask &= members.map(lambda s: bool(sel & {x.strip() for x in s.split(',')}))
    return mask


def active_count(selections: dict, multi: dict, indexes: list) -> int:
    return (sum(1 for v in selections.values() if v != 'All')
            + sum(1 for v in multi.values() if v) + (1 if indexes else 0))


def index_choices(df: pd.DataFrame) -> list:
    """Index names from the universe 'Index' column, most members first."""
    counts = {}
    for s in df.get('index_membership', pd.Series(dtype=str)).dropna():
        for x in s.split(','):
            x = x.strip()
            if x:
                counts[x] = counts.get(x, 0) + 1
    return sorted(counts, key=counts.get, reverse=True)
