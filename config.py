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
