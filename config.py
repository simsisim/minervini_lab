"""
minervini_lab configuration — data paths and Trend Template parameters.

Paths are relative to this file: the lab expects `downloadData_v1` (and, for
the compare step only, `dashboard-screener`) as siblings of `sandBox/`:

    _invest2024/python/
        downloadData_v1/
        dashboard-screener/
        sandBox/minervini_lab/   <- this file
"""
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent
PYTHON_ROOT = LAB_ROOT.parents[1]                      # _invest2024/python

# ---------------------------------------------------------------- data ----
DOWNLOAD_ROOT = PYTHON_ROOT / 'downloadData_v1'
UNIVERSE_CSV = DOWNLOAD_ROOT / 'user_input' / 'tradingview_universe.csv'
DAILY_ARCHIVE = DOWNLOAD_ROOT / 'data' / 'market_data' / 'daily' / 'archive'   # 2020 -> 2025
DAILY_CURRENT = DOWNLOAD_ROOT / 'data' / 'market_data' / 'daily' / 'current'   # 2026 -> today
DAILY_BATCH = DOWNLOAD_ROOT / 'data' / 'market_data_batch' / 'daily'           # prices_1d_*.csv
FIN_DATA_DIR = DOWNLOAD_ROOT / 'data' / 'fin_data'

# compare step only (read-only)
DASHBOARD_ROOT = PYTHON_ROOT / 'dashboard-screener'
DASHBOARD_RESULTS = DASHBOARD_ROOT / 'results'

# ------------------------------------------------------------- outputs ----
RESULTS_DIR = LAB_ROOT / 'results'
CHARTS_DIR = LAB_ROOT / 'charts'

# ------------------------------------------------------ general bars -----
BARS_52W = 252
MIN_BARS = 210            # fewer bars -> reported as short history

# IBD-style RS blend: weighted 3/6/9/12-month ROC, latest quarter doubled
IBD_RS_LOOKBACKS = (63, 126, 189, 252)
IBD_RS_WEIGHTS = (0.4, 0.2, 0.2, 0.2)

# RS line (stock close / benchmark close) — Ticker view
RS_BENCHMARKS = {'S&P 500': '^GSPC', 'Nasdaq 100': '^NDX'}
RS_BENCHMARK = '^GSPC'

# ------------------------------------------- Trend Template profiles -----
# Spec: notes/trend_template.md. `minimum` == dashboard-screener's
# src/leaders/minervini.py (so the compare step lines up row by row).
PROFILES = {
    'minimum': {
        'sma_short': 50,
        'sma_med': 150,
        'sma_long': 200,
        'slope_window': 20,        # crit. 3: SMA200 net change over N bars > 0
        'slope_segments': 1,       # 1 = single net-change check
        'above_52w_low': 1.30,     # crit. 6: C >= 1.30 x 52w low
        'from_52w_high': 0.75,     # crit. 7: C >= 0.75 x 52w high
        'min_rs': 70,              # crit. 8
        'min_pass': 8,
    },
    'book': {
        'sma_short': 50,
        'sma_med': 150,
        'sma_long': 200,
        'slope_window': 105,       # ~5 months ...
        'slope_segments': 5,       # ... and each 21-bar segment rising
        'above_52w_low': 1.30,
        'from_52w_high': 0.85,     # within 15% of the high
        'min_rs': 80,
        'min_pass': 8,
    },
}
DEFAULT_PROFILE = 'minimum'


# ------------------------------------------- VCP contraction detector -----
# Spec: notes/vcp.md §C. Percentage zig-zag on daily highs / lows; a
# contraction = swing high -> following swing low, depth in %.
VCP_PRESETS = {
    'strict': {
        'ceiling_tol': 1.0,     # later highs may exceed the base start by this % (right side)
        'zz_pct': 5.0,            # swing reversal threshold, % (smaller moves are ignored)
        'min_t': 3, 'max_t': 6,   # number of contractions
        'min_first_depth': 12.0,  # first (deepest) contraction at least, %
        'max_depth': 30.0,        # no contraction deeper than, %
        'ratio': 0.75,            # each depth <= ratio x the previous one
        'max_last_depth': 8.0,    # last contraction at most, %
        'min_weeks': 4, 'max_weeks': 52,
        'max_vol_ratio': 0.8,     # avg volume last contraction / first contraction
        'max_below_pivot': 10.0,  # close at most this % below the pivot
    },
    'default': {
        'ceiling_tol': 2.0,     # later highs may exceed the base start by this % (right side)
        'zz_pct': 4.0,
        'min_t': 2, 'max_t': 6,
        'min_first_depth': 10.0,
        'max_depth': 35.0,
        'ratio': 0.9,
        'max_last_depth': 10.0,
        'min_weeks': 3, 'max_weeks': 65,
        'max_vol_ratio': 1.0,
        'max_below_pivot': 15.0,
    },
    'loose': {
        'ceiling_tol': 3.0,     # later highs may exceed the base start by this % (right side)
        'zz_pct': 3.0,
        'min_t': 2, 'max_t': 8,
        'min_first_depth': 8.0,
        'max_depth': 50.0,
        'ratio': 1.1,
        'max_last_depth': 15.0,
        'min_weeks': 2, 'max_weeks': 65,
        'max_vol_ratio': 99.0,    # no volume test
        'max_below_pivot': 20.0,
    },
    # short, shallow pause right after a strong move to a new high (TGTX 2026-11);
    # not O'Neil's "high tight flag" (that needs ~100% in < 8 weeks first)
    'tight_flag': {
        'ceiling_tol': 2.0,
        'zz_pct': 3.0,
        'min_t': 2, 'max_t': 6,
        'min_first_depth': 6.0,
        'max_depth': 12.0,
        'ratio': 1.15,            # pullbacks level or shrinking
        'max_last_depth': 8.0,
        'min_weeks': 1.5, 'max_weeks': 6,
        'max_vol_ratio': 1.0,
        'max_below_pivot': 8.0,
        'pivot_rule': 'base_high',   # buy point = top of the flag (highest high since the start)
        'thrust_vol': 1.5,        # strong move in: base-start bar volume >= 1.5x its 50-day avg ...
        'thrust_gain': 20.0,      # ... or price up >= 20% ...
        'thrust_bars': 40,        # ... in the 40 bars before the base start
    },
}
VCP_DEFAULT_PRESET = 'default'
# pivot_rule (all presets): 'last_contraction' (default) = high of the last
# contraction (Minervini's VCP pivot); 'base_high' = highest high since the base start
