# Trend Template — rule specification

Mark Minervini's entry gate ("Trade Like a Stock Market Wizard", ch. 5;
same rules in "Think & Trade Like a Champion"). He only looks further at a
stock — base, VCP, pivot — once it passes **all 8** criteria.

This file is the single source of truth for what `sepa/qualifier.py` computes.
**Default profile = `minimum`**, identical to dashboard-screener's
`src/leaders/minervini.py` so the two can be compared row by row. The `book`
profile tightens the rules toward Minervini's stated preferences.

## Inputs

| Item | Definition |
|---|---|
| Bars | Daily OHLCV from `downloadData_v1` (`data/market_data/daily/archive` + `current`) |
| Universe | `downloadData_v1/user_input/tradingview_universe.csv` (~4,000 tickers) |
| SMAn | Simple moving average of **Close**, n bars, requires n full bars |
| 52w high / low | Rolling max / min of **Close** over 252 bars (not intraday High/Low) |
| RS | IBD-style blend: 0.4·ROC(63) + 0.2·ROC(126) + 0.2·ROC(189) + 0.2·ROC(252), then percentile rank 0–100 across all tickers loaded that day |

## The 8 criteria

For each criterion the engine stores **value**, **margin** (distance to the
threshold, in %; positive = passes with room) and **pass**.

| # | Book wording (paraphrased) | Formula (`minimum`) | Margin | `book` variant |
|---|---|---|---|---|
| 1 | Price above the 150- and 200-day MA | `C > SMA150` and `C > SMA200` | `min(C/SMA150, C/SMA200) − 1` | same |
| 2 | 150-day MA above the 200-day MA | `SMA150 > SMA200` | `SMA150/SMA200 − 1` | same |
| 3 | 200-day MA trending up at least 1 month, preferably 4–5 months | `SMA200 / SMA200[20 bars ago] − 1 > 0` | the slope % itself | rising over **105 bars** (~5 months) *and* each 21-bar segment of it > 0 |
| 4 | 50-day MA above both the 150- and 200-day MA | `SMA50 > SMA150` and `SMA50 > SMA200` | `min(SMA50/SMA150, SMA50/SMA200) − 1` | same |
| 5 | Price above the 50-day MA | `C > SMA50` | `C/SMA50 − 1` | same |
| 6 | Price at least 30% above the 52-week low ("many of the best are 100%+") | `C ≥ 1.30 × low52` | `C/(1.30·low52) − 1` | same threshold; show `C/low52 − 1` so 100%+ stands out |
| 7 | Price within 25% of the 52-week high ("the closer the better") | `C ≥ 0.75 × high52` | `C/(0.75·high52) − 1` | within **15%** (`0.85 × high52`) |
| 8 | RS rank no less than 70, preferably 80s–90s | `RS ≥ 70` | `RS − 70` (points, not %) | `RS ≥ 80` |

**Qualified** = all 8 pass (`MIN_PASS = 8`). `count` = number passing (0–8).

## Parameters

| Name | `minimum` | `book` |
|---|---|---|
| `SMA_SHORT / MED / LONG` | 50 / 150 / 200 | same |
| `SLOPE_WINDOW` (crit. 3) | 20 | 105, segmented 5 × 21 |
| `ABOVE_52W_LOW` | 1.30 | 1.30 |
| `FROM_52W_HIGH` | 0.75 | 0.85 |
| `MIN_RS` | 70 | 80 |
| `BARS_52W` | 252 | 252 |
| `MIN_PASS` | 8 | 8 |

## Known decisions & edge cases

- **Short history**: a ticker with < 252 bars has no 52w high/low and no full
  RS → criteria 6/7/8 are NaN → not qualified. Report these as
  `insufficient_history`, not as failures.
- **Criterion 3 in `minimum`** is a net 20-bar change, not "rising every day".
  A 200 MA that dipped and recovered still passes. The `book` profile's
  segmented check is the stricter reading.
- **RS universe matters**: the percentile depends on which tickers are loaded.
  Lab and dashboard must load the same universe or RS (and crit. 8) will differ.
- **Ragged last date**: tickers whose file ends before the evaluation date
  must not be forward-filled into a fake bar. Evaluate *as of* a chosen
  date; tickers without a bar on it are reported as `stale`. They are NaN on
  that date, so they are excluded from qualification **and from the RS
  percentile rank** (pandas `rank` skips NaN) — checked 2026-11-28, this is
  exactly the dashboard's behaviour.
- **Bad prices**: VATE, CBIO, DEC have Close <= 0 in early history
  (2020–2023, likely split back-adjustment). `slope_pct` flips sign when the
  old value is negative; `rising_segments` compares levels and is unaffected.
  Lab keeps the dashboard behaviour for now (no masking) so the compare step
  matches; revisit when building the history view.
- **Splits/adjustments**: we trust the downloaded prices as adjusted.

## Open questions

- [x] Ragged date handling for RS universe — stale tickers drop out of the rank, same as dashboard.
- [ ] Mask Close <= 0 as NaN in the loader? (3 tickers, historic dates only.)
- [ ] Should `book` crit. 6 require 100%+? (Book says "many of the best", not a rule → keep as display only.)
- [ ] Liquidity/price floor before the template (e.g. close ≥ $10, avg $-volume)? Minervini doesn't list one in the template; dashboard doesn't either.
