"""금액을 넣으면 바로 움직이는 그래프

일별 수익률을 해마다의 평균과 공분산으로 줄여 브라우저에 넘긴다. 그러면 금액이 바뀔 때마다 브라우저가 혼자 계산할 수 있다.
화면과 그리기는 live_page/index.html에 있으며, 여기서 만든 값으로 calc.py와 같은 결과를 낸다.
"""
from pathlib import Path

import streamlit.components.v1 as components

from .calc import DAYS, HARD, feasibility, year_parts, future_spans
from .judge import EDGE, HARD_TITLE, SAFE, TITLES, Verdict

_graph = components.declare_component("live_graph", path=str(Path(__file__).with_name("live_page")))


def model(p, codes, c, rf_past, yields, names):
    """p: 정리한 자료, codes: 금액을 넣을 종목, c: 기준, yields: 국고채 ETF의 코드 -> 현재 금리"""
    r, mk = p.returns[codes], p.market
    beta = {x: float(r[x].cov(mk) / mk.var()) for x in codes}
    expected = lambda x, mrp: c.rf + beta[x] * mrp if yields.get(x) is None else yields[x]
    sm = float(mk.std() * DAYS ** .5)
    span = lambda a, b: f"{a:%Y-%m-%d} ~ {b:%Y-%m-%d}"
    past = [dict(label=label, span=span(part[0], part[-1]), mean=(r.loc[part].mean() * DAYS).tolist(), cov=(r.loc[part].cov() * DAYS).values.tolist())
            for label, part in year_parts(r.index, p.start)]
    return dict(
        assets=[dict(code=x, name=names.get(x, x)) for x in codes], past=past,
        future=[dict(label=label, span=span(a, b)) for label, a, b in future_spans(c, p.end)],
        cov=(r.cov() * DAYS).values.tolist(), low=[expected(x, c.mrp_low) for x in codes], high=[expected(x, c.mrp) for x in codes],
        rf=c.rf, cash_past=rf_past or 0.0, target=c.target, limit=c.limit, safe=SAFE, edge=EDGE, hard=feasibility(c, sm) == HARD,
        hard_title=[HARD_TITLE, Verdict("①", HARD_TITLE, "", "").tone],
        titles={"|".join(k): [title, Verdict(number, title, *k).tone] for k, (number, title) in TITLES.items()})


def graph(m, key, on_change):
    return _graph(model=m, key=key, on_change=on_change, default=None)
