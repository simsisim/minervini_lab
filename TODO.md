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
- [x] **2.10 RS line + benchmark panel** — Ticker view: benchmark candles + 50/200-day SMAs on top; close ÷ S&P 500 (^GSPC) or Nasdaq 100 (^NDX), its 50-day SMA, 52-week-high dots (big = RS line high while price is not: "RS leads"), summary (high today, last high, distance, 1m/3m trend). `sepa/rsline.py`. 2026-11-25: 80 of 449 qualifiers at an RS-line 52w high, 43 of them ahead of price
  - [x] RS-line operands in recipes (RS line, RS line High(n), RS line SMA(n), Highest Close(n); benchmark per recipe) + built-ins **RS line leads price** (43 on 2026-11-25), **RS line uptrend** (420)
- [x] **2.11 Pick recipes → Combine in the Qualified view** — after the Filters: category chips, Include / Exclude (NOT), All (AND) / Any (OR), counts per recipe, ✓ column per included recipe; recipes run only on the filtered tickers (dashboard-screener "Combine screens" style, one level)
- [x] **2.12 Recipe history + daily routine** — `daily.py` = run_qualifier → recipe history (every saved recipe on each missing bar, on that bar's qualified list; rebuilt when a recipe is edited; default backfill 126 bars) → `results/<date>/recipes_<profile>.csv`. RS percentile history saved by run_qualifier (`results/history/rs.parquet`). App: “Flagged within the last N bars” in Qualified (k/N + last flagged columns), Recipe history strip in the Ticker view. 2026-11-25: history == live for all 4 built-ins; RS line leads price 43 today, 234 within 5 bars

App: `streamlit run app.py` (`sepa/explore.py` = data + figures, `app.py` = page);
`python3 test_app.py` = AppTest smoke + data checks (77 checks, 2026-11-28 all pass).

### Phase 2 — ideas noted while building (not planned yet)
- [ ] Save notes / tags per ticker (watch, reject, why)
- [ ] Export filtered list to TradingView watchlist

## Phase 3 — VCP (step 2) — spec: `notes/vcp.md`

Recipes are awareness tools for a human check, not "the" VCP (Minervini judges by eye).

- [x] **3.0 Spec** — `notes/vcp.md`: A Minervini's terms (footprint `13W 25/3 4T`), B rule recipes, C structure detector, D comparison + review
- [x] **3.B Rule recipes** — TrendSpider-style condition builder
  - engine `sepa/recipes.py` (blocks all/any/on-off; Close/Open/High/Low/Volume, SMA, EMA, Range High/Low, Volume SMA, RS, market cap; D/W; N ago; > ≥ < ≤ within ±%)
  - built-ins `recipes/`: VCP Pre-Breakout (TrendSpider) = text file; (TrendSpider, video) = SMA50 / ±1%
  - user copies `my_recipes/` (Save as); `run_recipe.py` CLI
  - app view **VCP recipes** (editor, block counts, results, fails-one-block, export) + Ticker view recipe check
  - 2026-11-25, qualified input: TrendSpider 54 pass, video variant 9; BOX values checked by hand
- [ ] **3.C Contraction detector** — `sepa/vcp.py`, presets `config.VCP_PRESETS`
  - [x] stage 1: percentage zig-zag swings, best-fit base start (ceiling_tol), contractions + depths + volume, pivot, footprint `nW deep/last kT`, 9 checks; Ticker view: preset switch, checks, contractions table, chart overlay (swings, shaded base, T1 −25% …, pivot)
  - [x] `tight_flag` preset (1.5–6 weeks, first pullback ≥ 6%, deepest ≤ 12%, level or shrinking pullbacks, strong move in: ≥ 1.5× volume or ≥ 20% before; pivot = top of the flag). ~30 qualifiers/day (11-23: 30 of 411, 11-25: 33 of 449)
  - [x] calibration: `notes/calibration.csv` (known trades) + `calibrate.py` + one test per case. TGTX 2026-11-24 (Minervini on X, reported by the user): only tight_flag finds it on 11-23, pivot 68.03 = buy point
  - [ ] more calibration cases (user collects Minervini's posted buys)
  - [ ] calibrate by eye on 10–20 qualifiers (loose list 2026-11-25: VRNS, AVPT, FA, HGTY, MSGS, QNST, ROP, LLY, PAG, DXCM, JLL, WAB, ZYME …; default: EXPD)
  - [x] stage 2: detector presets as recipes, category **"VCP structure"** (`recipes/vcp_detector_*.json`, type `detector`) — Pick recipes (footprint + to-pivot columns), VCP recipes view (no editor; settings in config), Ticker recipe check, history in daily.py (one-time backfill ~9 min for 4 presets × 126 bars; daily a few seconds; a preset change in config rebuilds that preset's history). Detector ~2 ms per ticker-day after a speed-up
  - [ ] editable detector settings in the app (sliders + Save as), once calibration shows which matter
- [ ] **3.D Compare + review** — one table with a column per recipe, sorted by how many flag a ticker; review marks ✅ / ❌ / 🤔 in `reviews/reviews.csv`
- [ ] **3.2 Pivot & entry** — from 3.C
- [ ] **3.3 Stop & risk** — stop below the last contraction low, risk %, position size
- [ ] **3.4 Fundamentals** — EPS / sales growth + acceleration (downloadData_v1 `fin_data`)

## Next up (agreed 2026-11-28)

- [ ] **Run `python3 daily.py`** once downloadData_v1 has finished (last bar 2026-11-27) — adds 11-27 to the qualifier and every recipe history
- [ ] **3.2 Near pivot / broke out today** — two daily lists as "VCP structure" recipes: base detected, close within ~3% below the pivot; and close above the previous bar's pivot on ≥ 1.4× 50-day volume. Acceptance test: TGTX near pivot 11-20 / 11-23, broke out 11-24
- [ ] **More calibration cases** — user collects Minervini's posted buys (ticker, date, buy point) → `notes/calibration.csv`, check with `calibrate.py`
- [ ] **Review the tight_flag list by eye** (2026-11-25: IBEX, CAH, R, ROP, USFD, SKY, V, MA, …) — which are real flags?
  - [ ] if large caps like V / MA / LLY / ABBV / PRU look wrong: tighten "strong move in" (require the ≥ 20% gain, or ≥ 2× volume)
- [ ] Then: 3.3 stop & risk, 3.D review marks, editable detector settings

## Phase 4 — Decide

- [ ] Keep independent, or merge into dashboard-screener (as a tab / module)?

## Notes for testing

- **2026-11-28 (Sat)**: downloadData_v1 is re-downloading history. Some
  tickers end on **Fri 2026-11-27** (half-day session after Thanksgiving),
  others still on **Wed 2026-11-25**; Thu 2026-11-26 was a market holiday.
  Until the download finishes, test with `--as-of 2026-11-25` or expect a
  stale-ticker report — never forward-fill the gap.
