# minervini_lab

Sandbox for expanding the Minervini process (SEPA) beyond the existing
Trend Template screener — VCP detection, pivots, stops/risk, position sizing,
and a detailed per-step "workflow" view.

## How it relates to dashboard-screener

- **Detector logic lives in the repo**, at
  `dashboard-screener/src/patterns/vcp.py`
  (to be created), same model as Cup & Handle / GLB. The screener and the
  charts here therefore always use the same rules.
- **This folder holds only exploration**: drawer / inspection scripts, charts,
  notes. Scripts add the repo to `sys.path` via a path relative to the script
  (dashboard-screener is a sibling of `sandBox/`):

  ```python
  DASH = Path(__file__).resolve().parents[2] / 'dashboard-screener'   # minervini_lab/x.py
  sys.path.insert(0, str(DASH))
  ```

- Reuses from the repo: price history (`data_history/`), RS percentiles,
  `src/leaders/minervini.py` (Trend Template), `src/workflow.py` (funnels).

## Layout

```
minervini_lab/
  README.md
  charts/      PNG output of drawer scripts
  notes/       book notes, rule definitions
    vcp_patterns_docus/   VCP example screenshots + screen text (local only, not in git)
```

## Run

Every day, after downloadData_v1 has updated:

```bash
python3 daily.py                               # qualifier + recipe history + today's recipes (~2–3 min)
python3 daily.py --as-of 2026-11-25            # a past bar (e.g. while the download is still running)
```

Single steps:

```bash
python3 run_qualifier.py                       # Trend Template, latest bar, whole universe (~75 s)
python3 run_qualifier.py --as-of 2026-11-25    # a past date (use when the download is mid-way)
python3 run_qualifier.py --profile book        # stricter book reading
python3 run_qualifier.py --limit 150           # quick smoke test (RS ranks only those tickers)
```
Output in `results/` (not in git).

```bash
streamlit run app.py      # explorer: Qualified · Near misses · New/dropped · Funnel · Sectors · Ticker
python3 test_app.py       # app smoke + data checks
python3 calibrate.py                                           # detector vs known trades (notes/calibration.csv)
python3 run_recipe.py --list                                   # VCP rule recipes
python3 run_recipe.py "VCP Pre-Breakout (TrendSpider)" --date 2026-11-25
```

## Plan

See [TODO.md](TODO.md). Rule spec for step 1: [notes/trend_template.md](notes/trend_template.md).

## Sibling sandbox

`../cup_handle_ideas/cupAndHandle/` — draw_cup_handle.py, draw_glb.py.
