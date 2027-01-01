"""화면을 자동으로 눌러 보는 검사. 실행: python tests/test_app.py"""
from pathlib import Path

import fake
from lab import data
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
ETFS = fake.sample.ETFS
P, ORIGINAL = fake.PRICES, dict(fake.PRICES)
D = fake.KOSPI.index


def ok(at):
    assert not at.exception, [e.message for e in at.exception]
    return at


def fresh(target=10.0, limit=20.0):
    """프로그램을 새로 켜고 기준을 입력한다. None이면 비워 둔다"""
    at = ok(AppTest.from_file(APP, default_timeout=60).run())
    for key, v in (("target", target), ("limit", limit)):
        if v is not None:
            at.sidebar.number_input(key=key).set_value(v)
    return ok(at.run())


def put(at, key, v):
    """그래프 옆의 칸에 금액을 넣은 것과 같게 한다"""
    at.session_state[key] = v
    return ok(at.run())


def pick(at, codes, keys=("pick", "pick_etf", "pick_bond")):
    """종목마다 알맞은 칸에서 고른다"""
    groups = ([c for c in codes if c not in ETFS], [c for c in codes if c in ("K2", "X2", "S2")], [c for c in codes if c in ("T10", "T30")])
    for key, want in zip(keys, groups):
        if at.multiselect(key=key).value != want:
            ok(at.multiselect(key=key).set_value(want).run())
    return at


def start(**amounts):
    at = pick(fresh(), list(amounts))
    for c, a in amounts.items():
        put(at, f"amt_{c}", a)
    return at


def metric(at, label):
    return next(m.value for m in at.metric if m.label == label)


def texts(at):
    return " ".join(x.value for kind in (at.markdown, at.warning, at.error, at.info, at.caption) for x in kind)


def test_blank():
    """처음에는 목표 수익률과 허용 변동성이 비어 있고, 넣기 전에는 실현 가능성을 말하지 않는다"""
    at = fresh(None, None)
    assert at.sidebar.number_input(key="target").value is None and at.sidebar.number_input(key="limit").value is None
    assert "실현 가능성" not in texts(at) and not at.error and not at.warning and "입력하면 시작합니다" in texts(at)
    at = fresh(10.0, None)
    assert "실현 가능성" not in texts(at) and "입력하면 시작합니다" in texts(at)
    ok(at.sidebar.number_input(key="limit").set_value(20.0).run())
    assert "실현 가능성" in texts(at)
    at = start(A=600, B=400)
    old = {m.label: m.value for m in at.metric}
    ok(at.sidebar.number_input(key="target").set_value(None).run())      # 지우고 다시 넣어도 고른 종목과 금액이 남는다
    assert not at.metric
    ok(at.sidebar.number_input(key="target").set_value(10.0).run())
    assert {m.label: m.value for m in at.metric} == old


def test_live():
    at = fresh()
    assert "실현 가능성: 가능" in " ".join(x.value for x in at.success) and not at.metric
    assert not [b for b in at.button if "분석" in b.label] and "연습용" not in texts(at)
    at = start(A=600, B=400)
    assert metric(at, "변동성(표준편차)") == "21.8%" and metric(at, "포트폴리오 연 수익률") == "12.0%"
    put(at, "cash", 1000)           # 금액만 바꿔도 바로 다시 계산한다
    assert metric(at, "변동성(표준편차)") == "10.9%" and "위험은 적절" in texts(at)
    put(at, "amt_A", 0)
    put(at, "amt_B", 0)
    assert not at.metric


def test_experiment():
    at = start(A=600, B=400)
    put(at, "exp_amt_A", 300)
    put(at, "exp_amt_B", 200)
    lines = [e.label for e in at.expander if "→" in e.label]
    assert "약 50% → **약 39%**" in lines[0] and "349만 원 → **약 156만 원**" in lines[2]
    put(at, "exp_amt_A", 1300)
    assert "총 투자 금액에 맞추면" in texts(at) and model(at, "graph_exp")["cash"] == -500      # 넘친 만큼 그래프 옆에서 알린다
    ok(at.radio(key="exp_how").set_value("새 돈을 더 넣는다").run())
    assert "새로 넣는 돈 **500만 원**" in texts(at)
    put(at, "exp_cash", 100)
    put(at, "amt_A", 700)            # 처음 구성을 바꾸면 실험도 새로 시작한다
    assert at.session_state["exp_amt_A"] == 700
    for key, v in (("target", 15.0), ("target", 3.0), ("horizon", 2.5)):
        ok(at.sidebar.number_input(key=key).set_value(v).run())
    for y in (1, 5, 10):
        ok(at.sidebar.selectbox(key="years").set_value(y).run())


def model(at, key):
    """그래프에 넘긴 값"""
    import json
    found = [json.loads(c.proto.json_args)["model"] for c in at.get("component_instance") if c.proto.id.endswith(key) or key in c.proto.id]
    return found[0] if found else None


def test_graph():
    """고르기만 해도 그래프 자리가 나오고, 담은 후보는 금액이 0이어도 막대에 들어간다"""
    at = fresh()
    assert model(at, "graph_base") is None
    pick(at, ["A", "B"])
    m = model(at, "graph_base")
    assert m["amounts"] == [0, 0] and not m["fixed"] and m["before"] is None and not at.metric
    put(at, "amt_A", 600)
    put(at, "cash", 400)
    assert model(at, "graph_base")["amounts"] == [600, 0]
    m = model(at, "graph_exp")
    assert m["fixed"] and m["total"] == 1000 and m["before"] == {"amounts": [600], "cash": 400}
    ok(at.multiselect(key="watch_pick").set_value(["C"]).run())
    ok(at.button(key="add_C").click().run())
    m = model(at, "graph_exp")
    assert [a["code"] for a in m["assets"]] == ["A", "C"] and m["amounts"] == [600, 0] and "아직 바꾼 것이 없습니다" in texts(at)
    put(at, "exp_amt_C", 100)
    assert model(at, "graph_exp")["cash"] == 300
    ok(at.button(key="drop_C").click().run())
    assert [a["code"] for a in model(at, "graph_exp")["assets"]] == ["A"]


def test_choosers():
    """주식, 주식 ETF, 국고채 ETF를 따로 고르고, 다루지 않는 ETF는 맨 아래에 둔다"""
    at = fresh()
    options = lambda key: at.multiselect(key=key).options
    assert all("ETF" not in x and "가상 2" not in x for x in options("pick")) and len(options("pick")) == 7
    assert options("pick_etf")[0].startswith("가상 200TR") and all("다루지 않음" in x for x in options("pick_etf")[1:])
    assert [x.split(" (")[0] for x in options("pick_bond")] == ["가상 국고채10년", "가상 국고채30년액티브"]
    assert "주식 ETF (1개)" in [x.label for x in at.multiselect]


def test_candidates():
    at = start(A=600, B=400)
    ok(at.multiselect(key="watch_pick").set_value(["C", "E", "F", "G"]).run())
    t = texts(at)
    assert "거래가 재개된 뒤" in t and "상장한 지 1년 미만" in t and "3년에서 1년 2개월로 줄어듭니다" in t
    ok(at.button(key="add_C").click().run())
    ok(at.button(key="add_E").click().run())
    put(at, "exp_amt_A", 300)
    put(at, "exp_amt_E", 100)
    assert "줄어든 기간으로 다시 계산" in texts(at) and "관리종목이 포함" in texts(at)
    put(at, "amt_B", 300)            # 담아 둔 후보는 남는다
    assert at.session_state["exp_amt_C"] == 0
    ok([b for b in at.button if "되돌리기" in b.label][0].click().run())


def test_cleaning_choices():
    try:
        P["A"] = ORIGINAL["A"].drop(D[[-20 * i for i in range(1, 10)]])
        at = start(A=400, B=400)
        assert at.table[0].value.iloc[1, 0] == "가상 A"
        ok(at.button(key="base_dropall").click().run())
        ok(at.checkbox[0].check().run())
        assert "보유 금액 800만 원 중 400만 원(가상 A)" in texts(at)
        at = start(A=400, B=400)
        ok(at.button(key="base_y5").click().run())
        assert at.metric
        at = start(A=400, B=400)
        ok(at.button(key="base_cancel").click().run())
        assert not at.metric and not at.multiselect(key="pick").value
        P["A"] = ORIGINAL["A"].copy()
        P["A"].iloc[-100:, 0] *= 2
        at = start(A=400, B=400)
        ok(at.button(key="base_ok_A").click().run())
        assert "확인이 필요한 수익률이 포함됨" in texts(at)
        at = start(A=400, B=400)
        ok(at.button(key="base_no_A").click().run())
        assert at.metric
    finally:
        P["A"] = ORIGINAL["A"]
    at = start(F=100)
    assert any("남은 종목이 없어" in e.value for e in at.error)


def test_backtest():
    at = start(A=600, B=400)
    button = lambda: next(b for b in at.button if b.label == "검증하기")
    ok(button().click().run())
    assert "벗어난 횟수와 손실의 크기가 모두 전망과 맞음" in texts(at) and "이어야 합니다. 실제로는" in texts(at)
    put(at, "cash", 500)
    assert "다시 눌러 주세요" in texts(at)
    ok(button().click().run())
    assert "다시 눌러 주세요" not in texts(at)
    at = start(E=100)
    ok(button().click().run())
    assert "4년 넘게" in texts(at)


def test_no_rates():
    good = data.rates

    def fail():
        raise data.DataError("받지 못했습니다.")
    try:
        data.rates = fail
        at = fresh()
        assert "직접 입력해 주세요" in texts(at)
        ok(at.sidebar.number_input(key="rf").set_value(3.7).run())
        ok(at.multiselect(key="pick").set_value(["E"]).run())
        put(at, "amt_E", 100)
        assert [n for n in at.number_input if "줄어든" in n.label] and metric(at, "알파") == "–"
    finally:
        data.rates = good


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
