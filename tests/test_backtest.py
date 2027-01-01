"""과거 검증(22번) 검사. 실행: python tests/test_backtest.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sample
from lab import backtest, calc

K, P = sample.load()
AB = {"A": 600, "B": 400}


def near(a, b, tol):
    assert abs(a - b) <= tol, (a, b)


def rebuild(change):
    """마지막 부분의 일별 수익률을 바꾼 자료"""
    out = {}
    for c in "AB":
        d = P[c].copy()
        d["Close"] = d["Close"].iloc[0] * (1 + change(d["Close"].pct_change().fillna(0))).cumprod()
        out[c] = d
    k = K.iloc[0] * (1 + change(K.pct_change().fillna(0))).cumprod()
    return k, out


def test_forecast_matches_main():
    """과거 시점의 전망이 본 프로그램의 산식과 같은 값을 낸다"""
    r = pd.DataFrame({c: P[c]["Close"].pct_change() for c in "AB"}).dropna()
    m = K.pct_change().dropna()
    mix = r["A"] * .6 + r["B"] * .4
    f = backtest.forecasts(mix, m, pd.Series(.037, index=m.index), .06)
    rk = calc.risk(r.iloc[-735:], m.iloc[-735:], AB, 0)
    near(f["sd"].iloc[-1], rk.sd, 1e-10)
    near(f["e"].iloc[-1], .037 + rk.beta * .06, 1e-10)
    near(f["sd"].iloc[-1], .2178, 5e-5)                 # 정답지 21번


def test_calm():
    """정규분포 자료에서는 약 5%가 벗어나고 변동성 비율이 1에 가깝다"""
    x = backtest.run(K, P, AB, 0, .06, rf=.037)
    d = x.daily["포트폴리오"]
    assert d.result == "전망과 맞음" and 1800 < d.n < 2000 and d.low < d.n * .05 < d.high
    near(d.loss / d.expected, 1, .15)
    y = x.yearly["포트폴리오"]
    assert 80 < y.n < 90 and y.periods in (7, 8) and .8 < y.vol.low < y.vol.high < 1.2 and y.vol.near == y.n


def test_relative():
    """상대적인 변동성은 포트폴리오 변동성 / KOSPI 변동성이고, 표의 값은 그 실제 / 전망이다"""
    y = backtest.run(K, P, AB, 0, .06, rf=.037).yearly["포트폴리오"]
    t = y.table
    ahead, real = t["전망"] / t["KOSPI 전망"], t["실제"] / t["KOSPI 실제"]
    near(y.relative_values[0], ahead.median(), 1e-12)
    near(y.rel.mid, (real / ahead).median(), 1e-12)
    near(ahead.iloc[-1], 1.21, .1)                      # 21.78% / 18%


def test_range_example():
    n = 1900
    band = 1.96 * (n * .0475) ** .5
    assert (backtest.ceil(n * .05 - band), backtest.floor(n * .05 + band)) == (77, 113)


def test_headline():
    def h(hits, ratio):
        return backtest.headline(backtest.Daily(1954, hits, 79, 116, .02 * ratio, .02))
    assert h(102, 1.21) == ("warn", "벗어난 횟수는 전망과 맞지만, 나쁜 날의 손실은 전망보다 큼")
    assert h(102, 1.05)[0] == "good" and h(145, 1.35)[0] == "bad" and h(60, 1.0)[0] == "warn"


def test_axis():
    from lab import charts
    for top, want in ((.107, [.01, .03, .05, .07, .09, .11]), (.30, [.05, .15, .25, .35])):
        t = pd.DataFrame({"포트폴리오": [.025, top], "날 수": [240, 240]}, index=[2025, 2026])
        got = [x["encoding"]["y"]["axis"]["values"] for x in charts.hit_rates(t).to_dict()["layer"] if "axis" in x["encoding"]["y"]]
        assert got and got[0] == want, got


def test_shock():
    """마지막 해에 시장 전체가 3배로 흔들리면 크기는 빗나가지만 상대적인 변동성은 맞는다"""
    def change(r):
        r = r.copy()
        r.iloc[-245:] *= 3
        return r
    k, p = rebuild(change)
    x = backtest.run(k, p, AB, 0, .06, rf=.037)
    y = x.yearly["포트폴리오"]
    assert y.vol.high > 2.5 and .85 < y.rel.low and y.rel.high < 1.15
    assert x.daily["포트폴리오"].result == "위험을 낮게 봄"
    assert y.vol.worst[1] >= k.index[-60]


def test_no_future():
    """나중 자료를 바꿔도 그 전의 전망은 바뀌지 않는다"""
    def change(r):
        r = r.copy()
        r.iloc[-100:] *= 5
        return r
    k, p = rebuild(change)
    a = backtest.run(K, P, AB, 0, .06, rf=.037).yearly["포트폴리오"].table
    b = backtest.run(k, p, AB, 0, .06, rf=.037).yearly["포트폴리오"].table
    old = a.index[a.index < K.index[-101]]
    assert np.allclose(a.loc[old, ["전망", "하위 5%"]], b.loc[old, ["전망", "하위 5%"]])


def test_events():
    d = pd.bdate_range("2019-01-01", periods=900)
    v = np.concatenate([np.linspace(100, 120, 300), np.linspace(120, 80, 30), np.linspace(80, 125, 170),       # -33% 뒤 회복
                        np.linspace(125, 104, 200), np.linspace(104, 130, 200)])                                 # -17%는 사건이 아니다
    k = pd.Series(v, index=d)
    e = backtest.find_events(k)
    assert e == [(d[299], d[329])], e
    assert backtest.find_events(pd.Series(np.linspace(100, 70, 200), index=d[:200])) == [(d[0], d[199])]         # 아직 끝나지 않은 하락


def test_short_and_halt():
    try:
        backtest.run(K, P, {"E": 100}, 0, .06)
        raise AssertionError
    except backtest.CannotTest as e:
        assert "4년" in str(e)
    a = P["A"].copy()
    a.iloc[300:330, 1] = 0          # 오래전 30일 정지: 그 뒤부터 검증한다
    x = backtest.run(K, {"A": a, "B": P["B"]}, AB, 0, .06, rf=.037)
    assert x.late == ["A"] and x.start > backtest.run(K, P, AB, 0, .06).start


def test_cash():
    """현금을 절반 섞으면 전망한 변동성도 절반이다"""
    a = backtest.run(K, P, AB, 0, .06, rf=.037).yearly["포트폴리오"].table
    b = backtest.run(K, P, AB, 1000, .06, rf=.037).yearly["포트폴리오"].table
    assert np.allclose(a["전망"] / 2, b["전망"])


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
