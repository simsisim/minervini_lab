"""
Streamlit editor for rule recipes (notes/vcp.md §B) — TrendSpider-style
blocks of conditions.

State: `rcp_struct` holds the recipe's shape (name, description, block and
condition ids); every editable field lives in its own widget key
(`rb_<block id>_*`, `rc_<condition id>_*`), seeded when a recipe is loaded.
`current()` rebuilds the recipe dict from those keys.
"""
from __future__ import annotations

import uuid

import streamlit as st

from sepa import recipes as rc

SS = st.session_state
IND_KEYS = list(rc.INDICATORS)
# condition row: left (ind, n, tf, ago) · gap · op, ±% · right (type, ind|value, n, tf, ago) · ✕
ROW_W = [2.2, 0.8, 0.6, 0.6, 0.3, 0.9, 0.8, 1.0, 1.4, 0.8, 0.6, 0.6, 0.4]
HEAD = ['left', 'n', 'D/W', 'ago', '', 'operator', '±%', 'right', '', 'n', 'D/W', 'ago', '']


def _id() -> str:
    return uuid.uuid4().hex[:8]


# ------------------------------------------------------------ seed state ----
def _seed_operand(cid: str, side: str, o: dict):
    p = f'rc_{cid}_{side}'
    if 'const' in o:
        SS[f'{p}kind'] = 'Value'
        SS[f'{p}const'] = float(o['const'])
        SS[f'{p}ind'], SS[f'{p}n'], SS[f'{p}tf'], SS[f'{p}ago'] = 'close', 20, 'D', 0
    else:
        SS[f'{p}kind'] = 'Indicator'
        SS[f'{p}ind'] = o['ind']
        SS[f'{p}n'] = int(o.get('n', 20))
        SS[f'{p}tf'] = o.get('tf', 'D')
        SS[f'{p}ago'] = int(o.get('ago', 0))
        SS[f'{p}const'] = 0.0


def _seed_condition(c: dict) -> str:
    cid = _id()
    _seed_operand(cid, 'l', c['left'])
    _seed_operand(cid, 'r', c['right'])
    SS[f'rc_{cid}_op'] = c['op']
    SS[f'rc_{cid}_pct'] = float(c.get('pct', 5.0))
    return cid


def _seed_block(b: dict) -> dict:
    bid = _id()
    SS[f'rb_{bid}_name'] = b['name']
    SS[f'rb_{bid}_mode'] = b.get('mode', 'all')
    SS[f'rb_{bid}_on'] = bool(b.get('enabled', True))
    return {'id': bid, 'conds': [_seed_condition(c) for c in b['conditions']]}


def load_into_state(recipe: dict):
    SS['rcp_struct'] = {'name': recipe['name'], 'description': recipe.get('description', ''),
                        'category': recipe.get('category', ''),
                        'extra': {k: recipe[k] for k in ('type', 'preset') if k in recipe},
                        'blocks': [_seed_block(b) for b in recipe['blocks']]}
    SS['rcp_bench'] = recipe.get('benchmark') or rc.config.RS_BENCHMARK


# ---------------------------------------------------------- read state ----
def _operand(cid: str, side: str) -> dict:
    p = f'rc_{cid}_{side}'
    if SS.get(f'{p}kind') == 'Value':
        return {'const': float(SS[f'{p}const'])}
    ind = SS[f'{p}ind']
    _label, takes_n, static = rc.INDICATORS[ind]
    o = {'ind': ind}
    if takes_n:
        o['n'] = int(SS[f'{p}n'])
    if not static:
        o['tf'] = SS[f'{p}tf']
        o['ago'] = int(SS[f'{p}ago'])
    return o


def current() -> dict:
    s = SS['rcp_struct']
    blocks = []
    for b in s['blocks']:
        bid = b['id']
        conds = []
        for cid in b['conds']:
            c = {'left': _operand(cid, 'l'), 'op': SS[f'rc_{cid}_op'], 'right': _operand(cid, 'r')}
            if c['op'] == 'within':
                c['pct'] = float(SS[f'rc_{cid}_pct'])
            conds.append(c)
        blocks.append({'name': SS[f'rb_{bid}_name'], 'mode': SS[f'rb_{bid}_mode'],
                       'enabled': bool(SS[f'rb_{bid}_on']), 'conditions': conds})
    out = {'name': s['name'], 'description': s.get('description', ''),
           'benchmark': SS.get('rcp_bench') or rc.config.RS_BENCHMARK, 'blocks': blocks}
    if s.get('category'):
        out['category'] = s['category']
    out.update(s.get('extra', {}))
    return out


# ------------------------------------------------------------ callbacks ----
def _add_condition(bi: int):
    SS['rcp_struct']['blocks'][bi]['conds'].append(_seed_condition(
        {'left': {'ind': 'close', 'tf': 'D', 'ago': 0}, 'op': '>',
         'right': {'ind': 'sma', 'n': 50, 'tf': 'D', 'ago': 0}}))


def _remove_condition(bi: int, cid: str):
    SS['rcp_struct']['blocks'][bi]['conds'].remove(cid)


def _add_block():
    SS['rcp_struct']['blocks'].append(_seed_block(
        {'name': f'Block {len(SS["rcp_struct"]["blocks"]) + 1}', 'mode': 'all',
         'enabled': True, 'conditions': []}))
    _add_condition(len(SS['rcp_struct']['blocks']) - 1)


def _remove_block(bi: int):
    SS['rcp_struct']['blocks'].pop(bi)


# --------------------------------------------------------------- widgets ----
def _operand_widgets(cid: str, side: str, cols: list, allow_value: bool):
    """cols: [kind/ind, value-or-n, tf, ago] (4 columns)."""
    p = f'rc_{cid}_{side}'
    if allow_value:
        kind = cols[0].selectbox('type', ['Indicator', 'Value'], key=f'{p}kind',
                                 label_visibility='collapsed')
    else:
        kind = 'Indicator'
    if kind == 'Value':
        cols[1].number_input('value', key=f'{p}const', format='%g', label_visibility='collapsed')
        return
    tgt = cols[1] if allow_value else cols[0]
    ind = tgt.selectbox('indicator', IND_KEYS, key=f'{p}ind', label_visibility='collapsed',
                        format_func=lambda k: rc.INDICATORS[k][0])
    _label, takes_n, static = rc.INDICATORS[ind]
    rest = cols[2:] if allow_value else cols[1:]
    if takes_n:
        rest[0].number_input('n', 1, 500, key=f'{p}n', label_visibility='collapsed',
                             help='period (bars)')
    if not static:
        rest[1].selectbox('tf', ['D', 'W'], key=f'{p}tf', label_visibility='collapsed',
                          help='D = daily, W = weekly')
        rest[2].number_input('ago', 0, 500, key=f'{p}ago', label_visibility='collapsed',
                             help='candles ago (0 = the evaluation bar)')


def editor(read_only_note: str = ''):
    """Draw every block and condition of the recipe in state."""
    s = SS['rcp_struct']
    if read_only_note:
        st.caption(read_only_note)
    benches = {v: k for k, v in rc.config.RS_BENCHMARKS.items()}
    st.selectbox('RS line benchmark', list(benches), key='rcp_bench', format_func=benches.get,
                 help='index for the RS line indicators (RS line, RS line High, RS line SMA)')
    for bi, b in enumerate(s['blocks']):
        bid = b['id']
        with st.container(border=True):
            h = st.columns([3, 2, 1, 1])
            h[0].text_input('block name', key=f'rb_{bid}_name', label_visibility='collapsed')
            h[1].selectbox('mode', list(rc.MODES), key=f'rb_{bid}_mode',
                           format_func=rc.MODES.get, label_visibility='collapsed')
            h[2].toggle('on', key=f'rb_{bid}_on', help='switch the block off without deleting it')
            h[3].button('✕ block', key=f'rb_{bid}_del', on_click=_remove_block, args=(bi,),
                        use_container_width=True)
            if b['conds']:
                hd = st.columns(ROW_W)
                for col, txt in zip(hd, HEAD):
                    if txt:
                        col.caption(txt)
            for cid in list(b['conds']):
                c = st.columns(ROW_W)
                _operand_widgets(cid, 'l', [c[0], c[1], c[2], c[3]], allow_value=False)
                op = c[5].selectbox('op', list(rc.OPS), key=f'rc_{cid}_op',
                                    format_func=rc.OPS.get, label_visibility='collapsed')
                if op == 'within':
                    c[6].number_input('±%', 0.0, 100.0, step=0.5, key=f'rc_{cid}_pct',
                                      label_visibility='collapsed', help='± % of the right side')
                _operand_widgets(cid, 'r', [c[7], c[8], c[9], c[10], c[11]][:5], allow_value=True)
                c[12].button('✕', key=f'rc_{cid}_del', on_click=_remove_condition,
                             args=(bi, cid), help='remove condition')
            st.button('＋ condition', key=f'rb_{bid}_add', on_click=_add_condition, args=(bi,))
    st.button('＋ block', key='rcp_add_block', on_click=_add_block)
