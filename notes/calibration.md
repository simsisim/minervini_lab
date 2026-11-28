# Calibration — known trades

Minervini judges VCPs and flags by eye and publishes no algorithm. His
**actual trades** (as he posts them publicly, e.g. on X) are the only ground
truth for tuning the detector presets.

Cases live in [`calibration.csv`](calibration.csv), one row per trade:

| column | meaning |
|---|---|
| ticker, buy_date | the trade |
| buy_point | the price level he bought above (pivot), if known |
| setup | his / our name for it (VCP, tight flag, …) |
| source | where it comes from — "reported by the user" = not verified here |
| note | what happened |

`python3 calibrate.py` checks every case:

- **before the buy** (last bar before `buy_date`): which presets detect a base,
  its footprint and pivot — and how close that pivot is to `buy_point`
- **on the buy date**: close vs that pivot, volume vs the 50-day average
  (= what a "broke out today" rule would see)
- how many qualifiers each preset flags on that day (so a looser preset that
  catches a case is not judged on that case alone)

`test_app.py` turns every case into a test: some preset must find the base on
the bar before the buy with its pivot within 2% of `buy_point`.

Add a line whenever a new trade is known. Avoid tuning to one case.
