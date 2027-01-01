"""ETF 선별과 국고채 산식 검사. 실행: python tests/test_bonds.py"""
from math import sqrt

import fake
import numpy as np
import pandas as pd
import sample
from lab import backtest, calc, cleaning, data, saved
from lab.calc import HARD, Bond, Criteria
from lab.judge import judge
from test_app import fresh, metric, ok, pick, put, start, texts

KOSPI, PRICES = sample.load()
Y = sample.rates()
P = cleaning.prepare(KOSPI, {c: PRICES[c] for c in ("A", "B", "C", "D", "K2", "T10", "T30")}, 3)
G = calc.rate_factor(Y, P.market, P.start)
YIELDS = {"T10": .04, "T30": .042}


def risk(cash=0, g=G, **amounts):
    return calc.risk(P.returns, P.market, amounts, cash, g, {c: y for c, y in YIELDS.items() if c in amounts})


def near(got, want, tol=1e-6, what=""):
    assert abs(got - want) <= tol, f"{what}: 계산 {got}, 정답 {want}"


def test_classify():
    good = {("KODEX 200", "시장"): None, ("TIGER 200TR", "시장"): None, ("KODEX 코스피", "시장"): None, ("TIGER 코스피고배당", "업종"): None,
            ("TIGER 200 IT", "업종"): None, ("KIWOOM 국고채10년", "채권"): 10, ("TIGER 국채3년", "채권"): 3,
            ("KODEX 국고채30년액티브", "채권"): 30, ("TIGER 국고채30년스트립액티브", "채권"): 30}
    for (name, group), years in good.items():
        e = data.classify(name, group)
        assert e.kind == (data.BOND_ETF if years else data.STOCK_ETF) and e.years == years, (name, e)
    bad = {("KODEX 레버리지", "기타"): "레버리지", ("KODEX 200선물인버스2X", "기타"): "레버리지", ("KIWOOM 국고채10년레버리지", "채권"): "레버리지",
           ("RISE KIS국고채30년Enhanced", "채권"): "레버리지", ("KODEX 200타겟위클리커버드콜", "업종"): "옵션", ("TIGER 미국S&P500", "기타"): "해외",
           ("ACE 미국30년국채액티브(H)", "채권"): "해외", ("KODEX 코스닥150", "시장"): "코스닥", ("RISE KQ고배당", "업종"): "코스닥", ("KODEX 반도체", "업종"): "KOSPI 종목만", ("TIGER 중국소비테마", "업종"): "KOSPI 종목만",
           ("KODEX 200액티브", "시장"): "액티브", ("TIGER 코스닥2000", "기타"): "코스닥", ("KODEX 국채선물10년", "채권"): "선물",
           ("TIGER 25-12 국고채액티브", "채권"): "만기매칭형", ("HANARO KAP초장기국고채", "채권"): "만기를", ("KODEX 종합채권(AA-이상)액티브", "채권"): "국고채만",
           ("KODEX 200미국채혼합", "기타"): "해외", ("SOL 삼성전자채권혼합", "기타"): "섞은", ("KODEX KRX300", "시장"): "KOSPI 종목만",
           ("KODEX 골드", "기타"): "국내 주식", ("TIGER 리츠부동산인프라", "업종"): "리츠"}
    for (name, group), why in bad.items():
        e = data.classify(name, group)
        assert e.kind is None and why in e.why, (name, e)
    t = pd.DataFrame({"Symbol": ["069500", "091160", "148070"], "Category": ["7", "8", "9"]})     # 분류 번호가 바뀌어도 찾는다
    assert data.etf_groups(t) == {"7": "시장", "8": "업종", "9": "채권"}


def test_total():
    for name, want in {"KODEX 200TR": True, "KODEX 200IT TR": True, "KODEX 코스피TR": True, "KODEX 200": False, "TIGER 200 IT": False}.items():
        assert data.classify(name, "시장").total == want, name


def test_gap():
    """괴리율을 구하고, KOSPI 200 ETF들의 중간값이 어긋나면 표시하지 않는다"""
    def table(shift, bond=101.3):
        rows = [(f"{i:06d}", f"회사{i} 200", "1", str(100 * (1 + shift)), "100") for i in range(4)]
        rows += [("069500", "KODEX 200TR", "1", str(100 * (1 + shift)), "100"), ("091160", "KODEX 반도체", "2", "100", "None"),
                 (data_bond, "KIWOOM 국고채10년", "6", str(bond), "100")]
        return pd.DataFrame(rows, columns=["Symbol", "Name", "Category", "Price", "NAV"])
    data_bond, real, keep = "148070", fake.ETFS_REAL, data._table
    try:
        gap, middle = data.disparity(table(.002))
        near(middle, .002), near(gap[data_bond], .013)
        assert "091160" not in gap
        for shift, note, want in ((.002, None, .013), (.006, None, None), (-.006, None, None), (.002, "예전 자료", None)):
            data._table = lambda name, fetch: (table(shift), note)
            got = real()[0][data_bond].gap
            assert (got is None) == (want is None) and (want is None or abs(got - want) < 1e-9)
        no = table(0)
        no["NAV"] = "None"
        data._table = lambda name, fetch: (no, None)            # 순자산가치가 없어도 목록은 쓴다
        assert real()[0][data_bond].kind == data.BOND_ETF and real()[0][data_bond].gap is None
    finally:
        data._table = keep


def test_split():
    """금리 민감도는 정답과 같고, 위험은 나누기만 하며 전체는 그대로다"""
    rk = risk(K2=600, T10=400)
    near(rk.assets[1].gamma, -7)
    near(np.abs(calc.rate_gamma(P.returns["T10"], G) - [0, -7, 0]).max(), 0)
    near(np.abs(calc.rate_gamma(P.returns["T30"], G) - [0, 0, -16]).max(), 0)
    t = risk(T10=300, T30=700)                      # 만기가 다른 국고채를 섞어도 직접 계산한 값과 같다
    move = (.3 * -7 * G[10] + .7 * -16 * G[30]).std() * sqrt(calc.DAYS)
    near(t.rate, move), near(t.gamma, .3 * -7 + .7 * -16), near(sum(x.share_rate for x in t.assets), 1)
    assert t.rate < sum(x.w * x.rate for x in t.assets)                 # 3년·10년·30년 금리가 똑같이 움직이지는 않는다
    near(rk.assets[1].sd, sqrt(.056 ** 2 + .01 ** 2))
    near(rk.mkt, .6 * .18)
    near(rk.rate, .4 * .056)
    near(rk.unsys, sqrt((.6 * .01) ** 2 + (.4 * .01) ** 2))
    near(rk.mkt ** 2 + rk.rate ** 2 + rk.unsys ** 2, rk.sd ** 2)
    for amounts in (dict(K2=600, T10=400), dict(A=300, C=200, T30=500), dict(A=1000)):
        a, b = risk(**amounts), risk(g=None, **amounts)
        near(a.sd, b.sd), near(a.beta, b.beta)
        near(sum(x.share for x in a.assets), 1), near(sum(x.share_mkt for x in a.assets), 1)
    near(b.sys, a.mkt)
    assert not b.split and a.split and calc.rate_factor(None, P.market, P.start) is None
    for m in calc.CURVE:                                                                     # 하나라도 없으면 구분하지 않는다
        assert calc.rate_factor(Y.drop(columns=m), P.market, P.start) is None
        assert calc.rate_factor(Y.assign(**{str(m): 0}).rename(columns={m: -m, str(m): m}), P.market, P.start) is None
    assert calc.rate_factor(Y[Y.index > P.start], P.market, P.start) is None                 # 기간을 덮지 못하면 구분하지 않는다
    near((calc.rate_factor(Y[:-1], P.market, P.start)[:-1].std() - G[:-1].std()).abs().max(), 0, 1e-5)         # 마지막 날 금리가 아직 없어도 계산한다


def test_expected():
    c = Criteria(.10, .20, 1, .037)
    rk = risk(cash=100, K2=500, T10=400)
    beta = rk.assets[0].beta
    near(rk.expected(c, .06), .5 * (.037 + beta * .06) + .4 * .04 + .1 * .037)
    near(calc.outlook(rk, c, .06).expected, rk.expected(c, .06))
    near(calc.future_years(rk, c, P.end)[0].ret, rk.expected(c, .06))
    only = risk(A=1000)
    near(only.expected(c, .06), .037 + only.beta * .06)


def test_mixed():
    """직접 하나씩 넣어 찾은 값과 같다"""
    c = Criteria(.085, .10, 1, .037)
    for y in (.035, .037, .04, .047):
        for rho in (-.2, 0, .2):
            b = np.linspace(0, (.08 - .048) / (.08 - (y - .037)), 20001)
            s = (.048 - b * (y - .037)) / .08
            best = np.sqrt((s * .18) ** 2 + (b * .06) ** 2 + 2 * s * b * rho * .18 * .06).min()
            got = calc.mixed_min_vol(c, .18, .08, Bond(y, .06, rho))
            if .108 - best < .001:
                assert got is None
            else:
                near(got, best, 1e-7)
    near(calc.mixed_min_vol(c, .18, .08, Bond(.047, .06, 0)), .1015, 5e-5)
    near(calc.mixed_min_vol(c, .18, .08, Bond(.047, .06, -.2)), .0961, 5e-5)
    assert calc.mixed_min_vol(Criteria(.12, .1, 1, .037), .18, .08, Bond(.047, .06, -.2)) is None      # Rf + MRP보다 높은 목표 수익률
    assert calc.mixed_min_vol(Criteria(.03, .1, 1, .037), .18, .08, Bond(.047, .06, -.2)) is None


def test_hard():
    names, bond = {c: c for c in P.returns}, Bond(.047, .06, -.2)
    c = Criteria(.085, .10, 1, .037)
    assert calc.feasibility(c, .18) == HARD
    v = judge(risk(A=500, cash=500), c, names, bond)
    assert v.number == "①" and "약 9.6%까지 낮출 수 있습니다. 이 경우" in v.body
    assert "그래도" in judge(risk(A=500, cash=500), Criteria(.085, .09, 1, .037), names, bond).body
    assert "국고채" not in judge(risk(A=500, cash=500), c, names).body
    # 국고채를 섞어 두 기준을 실제로 만족하면 원래대로 판정한다
    YIELDS["T10"] = .06
    try:
        rk = risk(K2=480, T10=520)
        assert rk.sd <= c.limit and rk.expected(c, .08) >= c.target
        assert judge(rk, c, names, bond).title == "조건부로 맞음"
    finally:
        YIELDS["T10"] = .04
    # 주식과 현금만으로는 이 조건을 만족할 수 없다
    rng = np.random.default_rng(1)
    for _ in range(300):
        c = Criteria(rng.uniform(.04, .2), rng.uniform(.03, .3), 1, .037)
        if calc.feasibility(c, .18) == HARD:
            w = dict(zip("ABCD", rng.uniform(0, 100, 4)))
            assert judge(risk(cash=rng.uniform(0, 200), **w), c, names, bond).number == "①"


def test_cause():
    names = {c: c for c in P.returns}
    c = Criteria(.05, .10, 1, .037)
    v = judge(risk(K2=700, T30=300), c, names)
    assert v.source == "주식시장 위험" and v.number == "⑥-나" and v.flags["K2"].endswith("주식시장 위험의 주된 원인")
    v = judge(risk(K2=200, T30=800), c, names)
    assert v.source == "금리 위험" and "만기가 더 짧은" in v.body and v.flags["T30"].endswith("금리 위험의 주된 원인")
    v = judge(risk(T30=1000), Criteria(.07, .10, 1, .037), names)      # 위험도 크고 목표 수익률에도 못 미침
    assert v.number == "⑦" and v.source == "금리 위험" and "T30을 줄이고" in v.body, (v.number, v.body)
    v = judge(risk(T10=900, cash=100), Criteria(.08, .20, 1, .037), names)
    assert v.number == "④" and "주식이나 주식 ETF를 더하는" in v.body
    v = judge(risk(K2=500, T10=500), Criteria(.10, .20, 1, .037), names)
    assert "국고채 ETF를 줄이고 주식의 비중을 높이는" in v.body
    near(v.beta_need, (.10 - .037 - .5 * .003) / .08)
    v = judge(risk(g=None, K2=200, T30=800), c, names)                # 금리 자료가 없으면 구분하지 않는다
    assert v.source is None and v.cause == "비체계적 위험"


def test_payout():
    r = P.returns["T10"].copy()
    assert calc.payout_days(r, P.market, G, .04) == []
    small = r.copy()
    small.iloc[300] -= .007                                         # 지표물이 바뀌어 생기는 정도의 차이는 알리지 않는다
    assert calc.payout_days(small, P.market, G, .04) == []
    assert calc.payout_days(r, P.market, None, .04) == [] == calc.payout_days(r, P.market, G, None)
    days = r.index[[200, 445, 690]]
    r[days] -= .035
    found = calc.payout_days(r, P.market, G, .04)
    assert [d for d, _ in found] == list(days) and all(-.04 < v < -.03 for _, v in found)


def test_backtest():
    a = {"K2": 500, "T10": 500}
    p = {c: PRICES[c] for c in a}
    t = backtest.run(KOSPI, p, a, 100, .06, pd.Series(.037, index=KOSPI.index), yields={"T10": Y[10]})
    assert t.daily["포트폴리오"].result == "전망과 맞음" and t.yearly["포트폴리오"].vol.mid > .9
    r = backtest.run(KOSPI, {"K2": PRICES["K2"]}, {"K2": 500}, 100, .06, rf=.037)
    s = backtest.run(KOSPI, {"K2": PRICES["K2"]}, {"K2": 500}, 100, .06, rf=.037, yields={})
    assert r.daily == s.daily


def test_screen():
    at = start(K2=600, T10=400)
    near(float(metric(at, "변동성(표준편차)")[:-1]), risk(K2=600, T10=400).sd * 100, .051)
    t = texts(at)
    assert "주식시장 95%, 금리 4%" in t and "10년 4.00%" in t and "분배금" in t
    assert metric(at, "기대수익률 (연)") == "7.4% ~ 8.6%"
    put(at, "exp_amt_T10", 100)
    assert any("그중 금리 위험" in d.value.index for d in at.dataframe)
    ok(at.multiselect(key="watch_bond").set_value(["T30"]).run())
    assert any("금리 위험" in d.value.columns for d in at.dataframe)
    ok(next(b for b in at.button if b.label == "검증하기").click().run())
    assert "벗어난 날" in texts(at)
    pick(at, ["K2", "T10", "X2"])
    assert "레버리지·인버스 ETF라서 다루지 않습니다" in texts(at)
    pick(at, ["K2", "T10", "S2"])
    assert "이름으로 알 수 없는 ETF라서 다루지 않습니다" in texts(at) and "순자산가치보다" not in texts(at)
    at = start(A=300, K2=300, T30=400)
    assert "따로 고른 종목이 또" in texts(at)


def test_screen_notes():
    """TR ETF와 괴리율 안내. 판정과 숫자는 바꾸지 않는다"""
    at = start(K2=600, T10=400)
    old = {m.label: m.value for m in at.metric}
    assert "TR ETF라서" in texts(at)
    good = data.etfs
    try:
        gaps = {"K2": .0131, "T10": -.02, "T30": .009}
        data.etfs = lambda: ({c: data.replace(e, gap=gaps.get(c)) for c, e in good()[0].items()}, None)
        at = start(K2=600, T10=400)
        t = texts(at)
        assert "순자산가치보다 1.3% 비싸게" in t and "순자산가치보다 2.0% 싸게" in t and {m.label: m.value for m in at.metric} == old
        at = start(T10=400)
        assert "비싸게" not in texts(at) and "TR ETF라서" not in texts(at)
        pick(at, ["K2", "T30"], ("watch_pick", "watch_etf", "watch_bond"))          # 후보로 살펴볼 때도 알린다
        assert texts(at).count("비싸게") == 1
        ok(at.button(key="add_K2").click().run())
        put(at, "exp_amt_T10", 200)
        put(at, "exp_amt_K2", 200)
        assert "TR ETF라서" in texts(at)
    finally:
        data.etfs = good


def test_screen_hard():
    at = fresh()
    ok(at.sidebar.number_input(key="limit").set_value(10.0).run())
    e = " ".join(x.value for x in at.error)
    assert "주식과 현금만으로는 어려움" in e and "국고채 10년 ETF를 섞으면" not in e      # 가상 자료에서는 거의 낮아지지 않는다
    ok(at.sidebar.number_input(key="target").set_value(8.5).run())
    pick(at, ["K2"])
    put(at, "amt_K2", 500)
    assert "주식과 현금만으로는 달성하기 어려움" in texts(at)


def test_no_table():
    """금리를 받지 못하면 국고채 금리를 직접 묻고, 금리 위험은 구분하지 못했다고 알린다. 입력한 금리는 함께 저장한다"""
    good = data.rates

    def fail():
        raise data.DataError("받지 못했습니다.")
    try:
        data.rates = fail
        saved.FILE.unlink(missing_ok=True)
        at = fresh()
        ok(at.sidebar.number_input(key="rf").set_value(3.7).run())
        pick(at, ["K2", "T10"])
        for c in ("K2", "T10"):
            put(at, f"amt_{c}", 500)
        assert "국고채 10년 금리" in texts(at) and not at.metric
        ok(at.sidebar.number_input(key="bond_10").set_value(4.0).run())
        assert at.metric and "금리 위험을 구분하지 못했습니다" in texts(at)
        ok(next(b for b in at.button if b.label == "검증하기").click().run())
        ok(at.text_input(key="save_name").set_value("국고채").run())
        ok(at.button(key="save").click().run())
        assert saved.read()["국고채"]["bond_yields"] == {"10": 4.0}
        at = fresh()
        ok(at.sidebar.number_input(key="rf").set_value(3.0).run())
        ok(at.button(key="load_saved").click().run())
        assert at.metric and at.sidebar.number_input(key="bond_10").value == 4.0 and "바꾼 내용" not in texts(at)
    finally:
        data.rates = good
        saved.FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
