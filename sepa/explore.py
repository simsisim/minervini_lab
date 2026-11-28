"""
Read-side helpers for the app: load batch results, derive the analysis
tables, build Plotly figures. No Streamlit import (testable on its own).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from sepa import data, indicators as ind, qualifier as q  # noqa: E402

GREEN, RED, GREY, BLUE = '#2e9e5b', '#d0453d', '#bdbdbd', '#1565c0'


# ---------------------------------------------------------------- runs ----
def available_runs(results_dir: Path = config.RESULTS_DIR) -> pd.DataFrame:
    """(date, profile, path) for every results/<date>/qualifier_<profile>.csv."""
    rows = []
    if results_dir.exists():
        for d in results_dir.iterdir():
            if not (d.is_dir() and re.fullmatch(r'\d{4}-\d{2}-\d{2}', d.name)):
                continue
            for f in d.glob('qualifier_*.csv'):
                rows.append({'date': d.name, 'profile': f.stem.removeprefix('qualifier_'), 'path': f})
    return pd.DataFrame(rows, columns=['date', 'profile', 'path']).sort_values(
        'date', ascending=False, ignore_index=True)


def load_run(date: str, profile: str, results_dir: Path = config.RESULTS_DIR) -> pd.DataFrame:
    df = pd.read_csv(results_dir / date / f'qualifier_{profile}.csv', index_col='ticker',
                     parse_dates=['qualified_since', 'last_bar'])
    for c in ('new', 'dropped'):
        df[c] = df[c].fillna(False).astype(bool)
    return df


def load_funnel(date: str, profile: str, results_dir: Path = config.RESULTS_DIR) -> pd.DataFrame:
    return pd.read_csv(results_dir / date / f'funnel_{profile}.csv')


def load_mask(profile: str, results_dir: Path = config.RESULTS_DIR) -> pd.DataFrame | None:
    f = results_dir / 'history' / f'mask_{profile}.parquet'
    return pd.read_parquet(f) if f.exists() else None


# -------------------------------------------------------------- labels ----
def criterion_labels(profile: str) -> dict:
    """Human labels per criterion with the profile's thresholds filled in."""
    p = config.PROFILES[profile]
    seg = (f'{p["slope_window"]} bars' if p['slope_segments'] == 1 else
           f'{p["slope_window"]} bars, each {p["slope_window"] // p["slope_segments"]}-bar part')
    return {
        1: 'Close > MA150 & MA200',
        2: 'MA150 > MA200',
        3: f'MA200 rising ({seg})',
        4: 'MA50 > MA150 & MA200',
        5: 'Close > MA50',
        6: f'Close ≥ {p["above_52w_low"]:.2f}× 52w low',
        7: f'Within {round((1 - p["from_52w_high"]) * 100)}% of 52w high',
        8: f'RS ≥ {p["min_rs"]}',
    }


def margin_labels(profile: str) -> dict:
    p = config.PROFILES[profile]
    return {
        'm1': 'C vs MA150/200 %', 'm2': 'MA150 vs MA200 %', 'm3': 'MA200 slope %',
        'm4': 'MA50 vs MA150/200 %', 'm5': 'C vs MA50 %',
        'm6': f'vs {p["above_52w_low"]:.2f}×low %', 'm7': f'vs {p["from_52w_high"]:.2f}×high %',
        'm8': f'RS − {p["min_rs"]}',
    }


# ------------------------------------------------------------ analysis ----
def near_misses(run: pd.DataFrame, profile: str) -> pd.DataFrame:
    """Tickers at 7/8 with the failing criterion and how far it is from passing."""
    labels = criterion_labels(profile)
    nm = run[(run['count'] == len(q.CRITERIA) - 1) & (run['status'] == 'ok')].copy()
    k = nm['failing'].astype(str).str.split(',').str[0].astype(int)
    nm['fails'] = k.map(labels)
    nm['fail_margin'] = [nm.at[t, f'm{i}'] for t, i in zip(nm.index, k)]
    return nm.sort_values('fail_margin', ascending=False)


def events(mask: pd.DataFrame, date, days: int) -> pd.DataFrame:
    """Entered / exited the qualified list on each of the last `days` bars up
    to `date`. Each ticker is compared with its own previous bar (a ticker
    with no bar that day produces no event)."""
    m = mask.loc[:pd.Timestamp(date)]
    qual = (m == q.ALL_PASS).astype('float').where(m.notna())
    prev = qual.ffill().shift(1)
    window = qual.index[-days:]
    cur, prv = qual.loc[window], prev.loc[window]
    rows = []
    for kind, cond in (('entered', (cur == 1) & (prv == 0)), ('exited', (cur == 0) & (prv == 1))):
        s = cond.stack()
        for (d, t) in s[s].index:
            rows.append({'date': d, 'ticker': t, 'event': kind})
    return pd.DataFrame(rows, columns=['date', 'ticker', 'event']).sort_values(
        ['date', 'event', 'ticker'], ascending=[False, True, True], ignore_index=True)


def qualified_over_time(mask: pd.DataFrame) -> pd.DataFrame:
    live = mask.notna().sum(axis=1)
    n = (mask == q.ALL_PASS).sum(axis=1)
    out = pd.DataFrame({'qualified': n, 'with_bar': live})
    out['share_%'] = out['qualified'] / out['with_bar'] * 100
    return out[out['with_bar'] > 0]


def criterion_pass_over_time(mask: pd.DataFrame, profile: str) -> pd.DataFrame:
    """% of tickers (with a bar) passing each criterion, per date."""
    labels = criterion_labels(profile)
    live = mask.notna().sum(axis=1)
    m = mask.astype('float')
    cols = {}
    for k, name in labels.items():
        bit = ((m // (1 << (k - 1))) % 2)
        cols[f'{k}. {name}'] = bit.sum(axis=1) / live * 100
    return pd.DataFrame(cols)[live > 0]


def by_group(run: pd.DataFrame, col: str) -> pd.DataFrame:
    """Qualified count and share per sector/industry (tickers with a bar only)."""
    live = run[run['status'] != 'stale']
    g = live.groupby(live[col].fillna('—'))
    out = pd.DataFrame({'tickers': g.size(), 'qualified': g['qualified'].sum(),
                        'near_miss_7of8': g['count'].apply(lambda s: int((s == 7).sum())),
                        'median_rs_qualified': g.apply(
                            lambda d: d.loc[d['qualified'], 'rs'].median(), include_groups=False)})
    out['share_%'] = out['qualified'] / out['tickers'] * 100
    return out.sort_values(['qualified', 'share_%'], ascending=False)


# ------------------------------------------------------------- ticker -----
def ticker_frame(ticker: str, profile: str, date=None) -> pd.DataFrame | None:
    """One ticker's OHLCV + the template's lines, up to `date`."""
    df = data.load_daily(ticker)
    if df is None or df.empty:
        return None
    if date is not None:
        df = df.loc[:pd.Timestamp(date)]
    p = config.PROFILES[profile]
    c = df[['Close']]
    df['sma50'] = ind.sma(c, p['sma_short'])['Close']
    df['sma150'] = ind.sma(c, p['sma_med'])['Close']
    df['sma200'] = ind.sma(c, p['sma_long'])['Close']
    df['low52'] = ind.rolling_low(c)['Close']
    df['high52'] = ind.rolling_high(c)['Close']
    return df


def checklist(row: pd.Series, profile: str) -> pd.DataFrame:
    """The 8 criteria for one ticker: label, value, margin, pass."""
    labels = criterion_labels(profile)
    vcols = {1: 'v1_close_vs_ma150_200', 2: 'v2_ma150_vs_ma200', 3: 'v3_ma200_slope',
             4: 'v4_ma50_vs_ma150_200', 5: 'v5_close_vs_ma50', 6: 'v6_above_52w_low',
             7: 'v7_from_52w_high', 8: 'v8_rs'}
    units = {8: 'pts'}
    return pd.DataFrame([{
        '#': k, 'criterion': labels[k],
        'value': row.get(vcols[k]), 'unit': units.get(k, '%'),
        'margin': row.get(f'm{k}'), 'pass': bool(row.get(f'c{k}')),
    } for k in labels])


def ticker_figure(df: pd.DataFrame, ticker: str, profile: str, mask_col: pd.Series | None,
                  bars: int = 252, rsf: pd.DataFrame | None = None,
                  bench_name: str = 'S&P 500', bench: pd.DataFrame | None = None,
                  vcp_res=None) -> go.Figure:
    """Benchmark panel (if `bench`), candles + MA50/150/200 + threshold lines,
    RS line (if `rsf`), volume, and a strip showing which criteria passed on
    which day."""
    p = config.PROFILES[profile]
    d = df.iloc[-bars:]
    has_strip = mask_col is not None and mask_col.notna().any()
    has_rs = rsf is not None and rsf['rs'].reindex(d.index).notna().any()
    has_bench = bench is not None and bench['Close'].reindex(d.index).notna().any()
    panels = ((['bench'] if has_bench else []) + ['price'] + (['rs'] if has_rs else [])
              + ['vol'] + (['strip'] if has_strip else []))
    px_h = {'bench': 200, 'price': 400, 'rs': 160, 'vol': 100, 'strip': 150}   # pixels per panel
    heights = [px_h[x] for x in panels]
    row = {name: i + 1 for i, name in enumerate(panels)}
    fig = make_subplots(rows=len(panels), cols=1, shared_xaxes=True, vertical_spacing=0.025,
                        row_heights=[h / sum(heights) for h in heights])
    if has_bench:
        bd = bench.reindex(d.index)
        fig.add_trace(go.Candlestick(x=d.index, open=bd['Open'], high=bd['High'], low=bd['Low'],
                                     close=bd['Close'], name=bench_name, showlegend=False,
                                     increasing_line_color='#7a8b99',
                                     decreasing_line_color='#c9a0a0'), row['bench'], 1)
        for col, color, name in (('sma50', '#1f77b4', f'{bench_name} MA50'),
                                 ('sma200', '#7f3fbf', f'{bench_name} MA200')):
            fig.add_trace(go.Scatter(x=d.index, y=bd[col], name=name, showlegend=False,
                                     line=dict(color=color, width=1, dash='dot')), row['bench'], 1)
        fig.update_yaxes(title_text=bench_name, row=row['bench'], col=1, tickfont_size=9)
    pr = row['price']
    fig.add_trace(go.Candlestick(x=d.index, open=d['Open'], high=d['High'], low=d['Low'],
                                 close=d['Close'], name=ticker, showlegend=False), pr, 1)
    for col, color, name in (('sma50', '#1f77b4', 'MA50'), ('sma150', '#ff7f0e', 'MA150'),
                             ('sma200', '#7f3fbf', 'MA200')):
        fig.add_trace(go.Scatter(x=d.index, y=d[col], name=name, line=dict(color=color, width=1.4)), pr, 1)
    last = d.iloc[-1]
    for y, name in ((last['high52'] * p['from_52w_high'], f'{p["from_52w_high"]:.2f}× 52w high (crit. 7)'),
                    (last['low52'] * p['above_52w_low'], f'{p["above_52w_low"]:.2f}× 52w low (crit. 6)')):
        if pd.notna(y):
            fig.add_hline(y=y, line=dict(dash='dot', width=1, color=GREY), row=pr, col=1,
                          annotation_text=name, annotation_position='top left',
                          annotation_font_size=10)
    if has_rs:
        r = rsf.reindex(d.index)
        base = r['rs'].dropna().iloc[0]
        scale = lambda s: s / base * 100                                   # noqa: E731
        fig.add_trace(go.Scatter(x=d.index, y=scale(r['rs']), name=f'RS line vs {bench_name}',
                                 line=dict(color=BLUE, width=1.5)), row['rs'], 1)
        fig.add_trace(go.Scatter(x=d.index, y=scale(r['rs_sma50']), name='RS line SMA50',
                                 line=dict(color=BLUE, width=1, dash='dot'), opacity=0.6),
                      row['rs'], 1)
        nh = r[r['rs_new_high'] & ~r['rs_lead']]
        ld = r[r['rs_lead']]
        fig.add_trace(go.Scatter(x=nh.index, y=scale(nh['rs']), mode='markers',
                                 name='RS line 52w high (price too)',
                                 marker=dict(color=BLUE, size=5, opacity=0.5)), row['rs'], 1)
        fig.add_trace(go.Scatter(x=ld.index, y=scale(ld['rs']), mode='markers',
                                 name='RS line 52w high, price not (RS leads)',
                                 marker=dict(color=BLUE, size=9, line=dict(color='white', width=1))),
                      row['rs'], 1)
        fig.update_yaxes(title_text='RS line', row=row['rs'], col=1, tickfont_size=9)
    if vcp_res is not None and vcp_res.pivots:
        _vcp_overlay(fig, vcp_res, d.index[0], pr)
    vol_color = np.where(d['Close'] >= d['Open'], GREEN, RED)
    fig.add_trace(go.Bar(x=d.index, y=d['Volume'], marker_color=vol_color, name='Volume',
                         showlegend=False), row['vol'], 1)
    if has_strip:
        m = mask_col.reindex(d.index).astype('float')
        labels = criterion_labels(profile)
        z, text = [], []
        for k in sorted(labels, reverse=True):
            bit = ((m // (1 << (k - 1))) % 2)
            z.append(bit.to_numpy())
            text.append([labels[k]] * len(m))
        fig.add_trace(go.Heatmap(
            x=d.index, y=[str(k) for k in sorted(labels, reverse=True)], z=z,
            customdata=np.array(text), zmin=0, zmax=1,
            colorscale=[[0, RED], [1, GREEN]], showscale=False, xgap=0, ygap=1,
            hovertemplate='%{x|%Y-%m-%d}<br>%{customdata}: %{z}<extra></extra>'), row['strip'], 1)
        fig.update_yaxes(title_text='criteria', row=row['strip'], col=1, tickfont_size=9)
    fig.update_yaxes(title_text=ticker, row=pr, col=1, tickfont_size=9)
    fig.update_xaxes(rangebreaks=[dict(bounds=['sat', 'mon'])], rangeslider_visible=False)
    fig.update_layout(height=sum(heights) + 60, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation='h', y=1.02, x=0), hovermode='x unified')
    return fig


def qualified_figure(qot: pd.DataFrame) -> go.Figure:
    fig = make_subplots(specs=[[{'secondary_y': True}]])
    fig.add_trace(go.Scatter(x=qot.index, y=qot['qualified'], name='qualified (count)',
                             line=dict(color=GREEN)), secondary_y=False)
    fig.add_trace(go.Scatter(x=qot.index, y=qot['share_%'], name='% of universe',
                             line=dict(color=GREY, width=1)), secondary_y=True)
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation='h', y=1.08, x=0), hovermode='x unified')
    fig.update_yaxes(title_text='count', secondary_y=False)
    fig.update_yaxes(title_text='%', secondary_y=True)
    return fig


def recipe_history_figure(h: pd.DataFrame, bars: int = 126) -> go.Figure:
    """Strip: one row per recipe, one column per bar; 1 flagged, 0 qualified
    but not flagged, blank = not qualified that day."""
    h = h.iloc[-bars:]
    z = h.astype('float').T
    fig = go.Figure(go.Heatmap(
        x=h.index, y=list(z.index), z=z.to_numpy(), zmin=0, zmax=1, xgap=1, ygap=2,
        colorscale=[[0, '#e8ecef'], [1, GREEN]], showscale=False,
        hovertemplate='%{x|%Y-%m-%d}<br>%{y}: %{z}<extra></extra>'))
    fig.update_xaxes(rangebreaks=[dict(bounds=['sat', 'mon'])])
    fig.update_layout(height=60 + 34 * len(z), margin=dict(l=10, r=10, t=10, b=10),
                      yaxis=dict(autorange='reversed', tickfont_size=10))
    return fig


ORANGE = '#ef6c00'


def _vcp_overlay(fig: go.Figure, r, x0, row: int):
    """Zig-zag swings, the base, each contraction with its depth, the pivot."""
    pv = [p for p in r.pivots if p.date >= x0]
    if pv:
        fig.add_trace(go.Scatter(x=[p.date for p in pv], y=[p.price for p in pv], mode='lines',
                                 name='zig-zag swings', line=dict(color='#9e9e9e', width=1)), row, 1)
    if r.base_start is None:
        return
    end = r.pivots[-1].date if r.pivots else None
    fig.add_vrect(x0=r.base_start.date, x1=end, fillcolor=ORANGE, opacity=0.06, line_width=0,
                  row=row, col=1)
    for k, c in enumerate(r.contractions, 1):
        fig.add_trace(go.Scatter(
            x=[c.high.date, c.low.date], y=[c.high.price, c.low.price], mode='lines+markers',
            line=dict(color=ORANGE, width=2), marker=dict(size=5), showlegend=(k == 1),
            name='contractions', hovertemplate=f'T{k}: -{c.depth:.1f}%<extra></extra>'), row, 1)
        fig.add_annotation(x=c.low.date, y=c.low.price, text=f'T{k} −{c.depth:.0f}%',
                           showarrow=False, yshift=-12, font=dict(size=10, color=ORANGE),
                           row=row, col=1)
    if r.pivot:
        fig.add_hline(y=r.pivot, line=dict(color=ORANGE, width=1.2, dash='dash'), row=row, col=1,
                      annotation_text=f'pivot {r.pivot:.2f}', annotation_position='top right',
                      annotation_font=dict(size=10, color=ORANGE))
