# minervini_lab — TODO plan

Goal: go from screener results to **seeing and understanding** them, following
Minervini's process step by step. Independent of dashboard-screener (own code,
reads the same `downloadData_v1` data); whether/how to merge back is decided at
the end. Decisions agreed 2026-11-28:

- Lab has its own qualifier (Trend Template) — small, so duplication is cheap.
- Only link to dashboard-screener: a read-only comparison script.
- Default profile = `minimum` (identical to dashboard); `book` = stricter option.
- Heavy computation in a batch script → CSV; Streamlit app only reads results.
- Charts in Plotly (interactive); logic in plain functions, app is a thin view.

## Phase 1 — Qualifier (Trend Template)

- [x] **1.0 Spec** — `notes/trend_template.md` (rules, formulas, margins, profiles, edge cases)
- [x] **1.1 Skeleton** — `config.py` (data paths relative, parameters per profile), `sepa/` package
- [x] **1.2 Data** — `sepa/data.py`: universe + daily bars → wide Date×ticker matrices; ragged-end report (stale tickers)
- [x] **1.3 Indicators** — `sepa/indicators.py`: SMA, rolling hi/lo, slope, IBD RS percentile
  - verified 2026-11-28 vs dashboard loader/indicators on the full universe:
    Close, SMA200, 52w high, slope identical where both had data; RS differed
    only because the live download added 60 tickers' 11-27 bar between runs.
- [x] **1.4 Engine** — `sepa/qualifier.py`: `prepare` (indicators, all dates) → `history` (criteria bitmask per date×ticker), `detail` (one date: value / margin / pass per criterion, status), `streaks`, `funnel`
- [x] **1.5 Batch** — `run_qualifier.py [--as-of DATE] [--profile minimum|book] [--limit N]` →
  - `results/<date>/qualifier_<profile>.csv` (detail + streaks + sector/industry, one row per ticker)
  - `results/<date>/funnel_<profile>.csv`
  - `results/history/mask_<profile>.parquet` (bit k-1 = criterion k, 255 = qualified, <NA> = no bar)
  - verified 2026-11-28: `--as-of 2026-11-23` → 411 qualified, **identical** ticker list to dashboard (0 disagreements; RS within 0.08)
- [ ] **1.6 Compare** — `compare_with_dashboard.py --date D`: lab vs `dashboard-screener/results/<D>/screener_results.csv`, list disagreements per criterion
  - ⚠ dashboard result folders are named by **run date** (runs in the European morning) and hold the **previous session's** bar: `results/2026-11-24/` = bar 2026-11-23. Match on the `close` column, not the folder name.
- [ ] **1.7 Tests** — small pytest set on synthetic series (each criterion pass/fail, short history, stale ticker)

## Phase 2 — Qualifier analysis app (Streamlit)

Views, in build order:

- [x] **2.1 Table with margins** — every qualifier, each criterion's value + distance to threshold; sort/filter (RS, sector, margin)
- [x] **2.2 Near misses** — 7/8 tickers, which rule fails and by how much
- [x] **2.3 New / dropped** — entered or left the list today (and last N days); streak length ("fresh" vs "long in Stage 2")
- [x] **2.4 Funnel** — universe → after each criterion → qualified; plus qualified-count over time (market-health gauge)
- [x] **2.5 Sectors / industries** — qualifier counts and share per group
- [x] **2.6 Ticker timeline** — one ticker: price + SMAs + volume chart, and a strip of which criteria passed on which day
- [ ] **2.7 Profile switch** — minimum ↔ book, show what changes
  - sidebar profile picker exists (lists profiles that have a run); missing: a diff view (who qualifies under one profile but not the other)

- [x] **2.8 Screener filter panel** — dashboard-screener's Screener grid ported 1:1 (Market Cap, Sector, Industry, Price, vs 10/21 EMA & 50/200 SMA, within 52w high, 5d/1m/3m/6m gain, ADR, avg volume, ADV, RSI) + simple extras (ATR %, VROC, MFI, ADX, RS, Exchange, Index); replaces the sidebar filters; applies to Qualified / Near misses / New-dropped. Columns from `sepa/context.py`, matched vs dashboard 2026-11-23 (2-decimal rounding; only SPRC differs, volume revised). Not ported: Advanced filters, Combine screens, presets, My Screener / My Lists.
- [x] **2.9 TradingView export + How-it-works** — every ticker list (Qualified, Near misses, Entered / Exited, sector list) has ⭳ TradingView .txt (flat, by industry, by sector) + CSV, format ported from dashboard-screener (`sepa/tradingview.py`); every view has an “ℹ️ How … is built” box

App: `streamlit run app.py` (`sepa/explore.py` = data + figures, `app.py` = page);
`python3 test_app.py` = AppTest smoke + data checks (25 checks, 2026-11-28 all pass).

### Phase 2 — ideas noted while building (not planned yet)
- [ ] Save notes / tags per ticker (watch, reject, why)
- [ ] Export filtered list to TradingView watchlist

## Phase 3 — Beyond the qualifier (later, per ticker)

- [ ] **3.1 Base / VCP** — find current base, contractions (depth sequence), volume dry-up, base length; reference images in `notes/vcp_patterns_docus/`
- [ ] **3.2 Pivot & entry** — pivot price, distance from it
- [ ] **3.3 Stop & risk** — stop below last contraction low, risk %, position size for a given account risk
- [ ] **3.4 Fundamentals** — EPS / sales growth + acceleration (downloadData_v1 `fin_data`)

## Phase 4 — Decide

- [ ] Keep independent, or merge into dashboard-screener (as a tab / module)?

## Notes for testing

- **2026-11-28 (Sat)**: downloadData_v1 is re-downloading history. Some
  tickers end on **Fri 2026-11-27** (half-day session after Thanksgiving),
  others still on **Wed 2026-11-25**; Thu 2026-11-26 was a market holiday.
  Until the download finishes, test with `--as-of 2026-11-25` or expect a
  stale-ticker report — never forward-fill the gap.
