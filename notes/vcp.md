# VCP — Volatility Contraction Pattern

Step 2 of the lab pipeline. Input = the Trend Template qualified list (step 1),
optionally narrowed by the filter panel. Output = candidates for a **human**
to look at. No recipe here is "the" VCP: Minervini judges the pattern by eye,
and every scanner is someone's translation of his words into rules. Recipes
are awareness tools; results depend strongly on their parameters (as with
Cup & Handle strict / default / loose).

```
STEP 1  Qualifier (Trend Template)                 notes/trend_template.md
   ↓  qualified list (+ filter panel)
STEP 2  VCP recipes, several, side by side
         • rule recipes     (B)  condition builder, TrendSpider-style
         • structure recipe (C)  contraction detector, strict/default/loose
   ↓  per ticker: which recipes flag it + footprint + annotated chart
STEP 3  Human review  ✅ / ❌ / 🤔  kept over time   (D)
```

---

## A. Minervini's VCP, in his terms

Sources: *Trade Like a Stock Market Wizard* ch. 10, *Think & Trade Like a
Champion*. Paraphrased; numbers are his guidelines, not hard rules.

| Element | What he describes | Measurable? |
|---|---|---|
| Context | Only after a prior uptrend, stock in Stage 2 (Trend Template passed) | yes — step 1 |
| Base length | roughly 3 to 65 weeks | yes |
| Contractions ("T") | 2–6 successive pullbacks, each **smaller** than the one before, often about half (e.g. 25% → 12% → 6% → 3%) | mostly — needs a swing definition |
| Footprint | notation `13W 25/3 4T` = 13 weeks, deepest 25%, shallowest 3%, 4 contractions | yes, once contractions are found |
| Volume | dries up as the contractions tighten, lowest in the last one | yes (several possible measures) |
| Pivot | high of the last, tightest contraction; tight price, very low volume ("the line of least resistance") | yes |
| Entry | breakout through the pivot on expanding volume | yes |
| Shakeouts | undercuts of a prior low inside the base can be constructive | judgement |
| "Character" | tightness of closes, how "orderly" it looks | judgement |

What stays judgement: which swings count as a contraction (minor wiggles vs
real pullbacks), whether the base is "orderly", whether a shakeout is
constructive. That is exactly where recipes disagree.

---

## B. Rule recipes — condition builder (TrendSpider-style)

### B.1 Model

A **recipe** is a list of named **blocks**. Each block is *All of the following*
(AND) or *Any of the following* (OR) over **conditions**, and can be switched
off. Top level: all enabled blocks must pass (AND).

A **condition** = `left  operator  right`

- **operand** = an indicator on a timeframe at "N candles ago", or a constant:

| Indicator | Meaning | Params |
|---|---|---|
| `close` `open` `high` `low` `volume` | bar value | — |
| `sma` / `ema` | moving average of close | n |
| `range_high` / `range_low` | highest high / lowest low of the last n bars (TrendSpider `RANGE(n, 0), High/Low`) | n |
| `vol_sma` | average volume | n |
| `highest_close` | highest close of the last n bars (Range High uses intraday highs) | n |
| `rs_line` | close ÷ benchmark close (recipe setting `benchmark`, default S&P 500 `^GSPC`) | — |
| `rs_line_high` / `rs_line_sma` | highest / average RS line of the last n bars | n |
| `rs` | RS percentile (lab, step 1) | — (daily, latest only) |
| `market_cap` | from the universe file (today's snapshot) | — |

  Timeframe `D` (daily) or `W` (weekly: bars resampled to weeks ending Friday,
  the current week is the partial week up to the evaluation date — like
  TrendSpider's "current candle").
  `ago` = candles ago (0 = the evaluation bar).

- **operators**: `>` `>=` `<` `<=`, and `within` = |left − right| ≤ p% of right.

### B.2 Storage

JSON, one file per recipe:

```json
{
  "name": "VCP Pre-Breakout (TrendSpider)",
  "description": "…",
  "blocks": [
    {"name": "Liquidity", "mode": "all", "enabled": true, "conditions": [
      {"left": {"ind": "market_cap"}, "op": ">", "right": {"const": 2e9}},
      {"left": {"ind": "close", "tf": "D", "ago": 0}, "op": ">",
       "right": {"ind": "sma", "n": 20, "tf": "D", "ago": 0}}
    ]}
  ]
}
```

- built-ins: `recipes/*.json` — read-only in the app, *Save as* makes a copy
- user copies: `my_recipes/*.json`

### B.3 Built-in: VCP Pre-Breakout (TrendSpider)

From `notes/vcp_patterns_docus/Text File.txt` (TrendSpider video
"Building a VCP Scanner"). Mapping to lab data:

| Block | TrendSpider | Lab condition | Note |
|---|---|---|---|
| Liquidity (all) | Market-Cap > 2,000,000,000 | `market_cap > 2e9` | universe snapshot, not historical |
| | D Close > D SMA(20) | `close > sma(20)` | screenshots show SMA(50) → variant |
| | RP(yearly) for SPX500 > 70 | `rs > 70` | **different measure**: TS = 1-year performance vs S&P 500; lab = IBD-style RS percentile vs whole universe. Redundant after step 1 (RS ≥ 70) |
| Uptrend nearing breakout (all) | D Close ≤ D Range(100) High, 1 ago | `close <= range_high(100, ago 1)` | yesterday's ceiling — excludes names that already broke out today |
| | D Close within ±7% of D Range(100) High, 1 ago | `close within 7% of range_high(100, ago 1)` | with the rule above: 0–7% below the 100-day high. Screenshots show ±1% → variant |
| | W Close within ±20% of W Range(100) High | `W close within 20% of W range_high(100)` | within 20% of the ~2-year high |
| Higher lows (all) | D Range(10) Low > D Range(10) Low, 10 ago | `range_low(10) > range_low(10, ago 10)` | low of days 1–10 above low of days 11–20 |
| | same for 20 and 30 | `range_low(20) > range_low(20, ago 20)`, `range_low(30) > range_low(30, ago 30)` | this is the only "contraction" proxy |
| Volume contracting (any) | D Vol SMA(20), 1 ago < same, X ago, X = 30/25/20/15/10/5 | `vol_sma(20, ago 1) < vol_sma(20, ago X)` | **loose**: any one of six passes; "lower than 5 bars ago" alone is close to a coin flip |

Variant built-in: **VCP Pre-Breakout (TrendSpider, video)** — SMA(50) and
±1% as in screenshots ex_3 / ex_4, otherwise the same.

Weak points (why it is a proxy, not a detector): it never measures the
contractions or their depths, has no pivot, the volume block is loose, and
"near the 100-day high" is not the same as "near the pivot of the base".

### B.3b Built-ins: RS line (category "RS line")

Minervini: the RS line should trend up and ideally make a new high as the
stock leaves its base, often **before** the price.

- **RS line leads price** — RS line ≥ RS line High(252); Close < Highest
  Close(252) and within 15% of it; RS line > RS line SMA(50).
  2026-11-25: 43 of 449 qualifiers (identical to the Ticker view's RS-line
  module).
- **RS line uptrend** — RS line > RS line SMA(50) and RS line SMA(50) > its
  value 21 bars ago. 2026-11-25: 420 of 449 — loose on qualifiers, meant as a
  block to combine.

### B.3c Applying recipes in the Qualified view

Like dashboard-screener's "Combine screens", after the Filters panel:
**1 Pick recipes** (category chips; Include or Exclude (NOT)) → **2 Combine**
(All (AND) / Any (OR)), with a count per recipe and a ✓ column per included
recipe. Recipes only run on the tickers left after the Filters. Editing stays
in the VCP recipes view.

### B.4 What the app shows

- per-block counts (how many tickers pass each block, and all) → sensitivity
  of each block is visible
- results table → click opens the Ticker view
- Ticker view: every condition of the current recipe with its left / right
  values and pass ✅ / ❌ — *why* a stock did or did not pass
- TradingView / CSV export as in the other views

---

## C. Structure recipe — contraction detector (stage 1 built: `sepa/vcp.py`)

Stage 1 (2026-11-28): detector + chart overlay + checks in the Ticker view,
presets strict / default / loose in `config.VCP_PRESETS`. Decisions while
building:
- **Base start = best fit.** Every confirmed swing high that later highs do
  not exceed by more than `ceiling_tol` % is one reading of the chart; keep
  the one passing every check (longest base), else the one passing the most
  checks. "Oldest allowed high" pulled the end of the prior advance into the
  base; "most recent" reset the base on every new high.
- A stock at a fresh 52-week high has no base (e.g. TGTX on 11-25: high on
  11-24 → just left its base).
- First run, 449 qualifiers on 2026-11-25: strict 0 · default 1 (EXPD
  `3W 11/5 2T`) · loose 26 — after the mid-November dip most bases are short
  (2–3 weeks) and shallow (first pullback 8–12%). Calibration by eye next.

**Tight flag preset** (added after TGTX, bought by Minervini on 2026-11-24
per the user): short, shallow pause right after a strong move to a new high.
1.5–6 weeks, first pullback ≥ 6%, deepest ≤ 12%, pullbacks level or
shrinking (≤ 1.15×), volume drying up, a strong move in (base-start bar ≥ 1.5×
volume or ≥ 20% in the 40 bars before), and pivot = top of the flag (highest
high since the start), not the last contraction's high. Not O'Neil's "high
tight flag" (that needs ~100% in < 8 weeks first). Known trades:
`notes/calibration.md`.

Stage 2 (built): each preset is a recipe in category **"VCP structure"**
(`recipes/vcp_detector_<preset>.json`, `"type": "detector"`) — usable in
Pick recipes → Combine (with footprint and distance-to-pivot columns), in the
VCP recipes view and in the daily history. Settings stay in
`config.VCP_PRESETS`; editing one rebuilds that preset's history. Stage 3 =
3.2 pivot & entry.

### Original design

Goal: find the actual contractions and compute the footprint.

1. **Base**: starts at the highest high of the lookback (e.g. last 65 weeks)
   that is followed by a pullback ≥ `min_first_depth` (e.g. 10%); ends today.
2. **Swings**: zig-zag on highs/lows with a **percentage reversal** threshold
   (e.g. 3–5%) — alternative: N-bar pivots. This is the main parameter
   choice; it decides what counts as a "real" pullback.
3. **Contractions**: each swing high → following swing low, depth %
   = (high − low) / high. Keep the sequence from the base start.
4. **Tests** (parameters, strict / default / loose):
   - count between `min_t` and `max_t` (2–6)
   - each depth ≤ `ratio` × previous (e.g. ≤ 0.8×; Minervini's "about half" = strict)
   - deepest ≤ `max_depth` (e.g. 35%), last ≤ `max_last_depth` (e.g. 10%)
   - base length within `min_weeks`–`max_weeks`
   - volume: average volume in the last contraction < in the first (or
     < 50-day average by x%)
   - close within `pivot_pct` below the pivot
5. **Output**: footprint `nW deepest/last kT`, contraction list (dates,
   depths, volume), pivot price, distance to pivot; drawn on the chart.

---

## D. Comparison and review (after C)

- **Side by side**: one table, a column per recipe (✓ / blank), sorted by
  how many recipes flag a ticker.
- **Sensitivity**: change one parameter, see the list change (B: edit a
  condition; C: parameter sliders).
- **Review marks**: ✅ looks like a VCP / ❌ no / 🤔 maybe, per ticker and
  date, with the recipes that flagged it. Stored in `reviews/reviews.csv`.
  Over time: which recipe and settings agree with *your* eye.

---

## E. Open questions

- [ ] Weekly bars: week ending Friday, current week partial — confirm with
      TrendSpider behaviour if a result looks off.
- [ ] Should rule recipes be able to use step-1 values (e.g. `count`,
      margins) as operands? (Not now.)
- [ ] C: percentage zig-zag vs N-bar pivots — try both on the example charts.
- [ ] Review marks: per ticker+date, or per ticker+base (one mark until the
      base breaks out or fails)?
