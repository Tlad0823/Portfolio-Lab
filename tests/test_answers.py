"""설계서 21번 정답지 검사. 실행: python tests/test_answers.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sample
from lab import calc, cleaning
from lab.calc import Criteria
from lab.judge import judge

KOSPI, PRICES = sample.load()
P = cleaning.prepare(KOSPI, {c: PRICES[c] for c in "ABCD"}, 3)
C = Criteria(0.10, 0.20, 1, 0.037)
MIX = {"AB": {"A": .6, "B": .4}, "CD": {"C": .5, "D": .5}, "A": {"A": 1.0}}


def make(mix, w, target=0.10, t=1):
    c = Criteria(target, 0.20, t, 0.037)
    rk = calc.risk(P.returns, P.market, {k: 1000 * w * v for k, v in MIX[mix].items()}, 1000 * (1 - w))
    return rk, c, judge(rk, c, {k: k for k in "ABCD"})


def near(got, want, tol, what=""):
    assert abs(got - want) <= tol, f"{what}: 계산 {got}, 정답 {want}"


def test_sample():
    assert P.status == "ok" and len(P.returns) == 735 and not P.excluded_days
    near(calc.market_sd(P.market), 0.18, 1e-9)


def test_portfolios():
    rows = [
        ("AB", 1, .10, 1.06, 21.78, 19.08, 10.50, 10.06, 12.18, 742, "조정 필요", "체계적 위험"),
        ("A", .75, .10, .98, 22.50, 17.55, 14.08, 9.55, 11.50, 725, "조정 필요", "비체계적 위험"),
        ("AB", .92, .10, .98, 20.04, 17.55, 9.66, 9.55, 11.50, 766, "주의 필요", "비체계적 위험"),
        ("AB", .75, .10, .80, 16.34, 14.31, 7.88, 8.47, 10.06, 816, "조건부로 맞음", None),
        ("AB", .70, .08, .74, 15.25, 13.36, 7.35, 8.15, 9.64, 831, "기준에 맞음", None),
        ("AB", .50, .10, .53, 10.89, 9.54, 5.25, 6.88, 7.94, 890, "위험은 적절, 목표 수익률에 미달", None),
        ("CD", 1, .10, .55, 25.22, 9.90, 23.20, 7.00, 8.10, 655, "다시 구성 필요", "비체계적 위험"),
        ("CD", .79, .10, .43, 19.93, 7.82, 18.33, 6.31, 7.18, 735, "조정 필요", "비체계적 위험"),
    ]
    for mix, w, target, b, sd, s, u, e6, e8, v5, title, cause in rows:
        rk, c, v = make(mix, w, target)
        k = f"{mix} {w:.0%}"
        near(rk.beta, b, .0051, k + " 베타")
        for got, want, n in ((rk.sd, sd, "변동성"), (rk.sys, s, "체계적"), (rk.unsys, u, "비체계적"),
                             (c.rf + rk.beta * .06, e6, "기대 6%"), (c.rf + rk.beta * .08, e8, "기대 8%")):
            near(got * 100, want, .0051, k + " " + n)
        near(calc.outlook(rk, c, .06).low, v5, .51, k + " 하위 5%")
        assert v.title == title and v.cause == cause, (k, v.title, v.cause)


def test_diagnosis():
    near(calc.min_vol(C, .18, .06) * 100, 18.90, .006)
    near(calc.min_vol(C, .18, .08) * 100, 14.17, .006)
    c15 = Criteria(.15, .20, 1, .037)
    near(calc.min_vol(c15, .18, .06) * 100, 33.90, .006)
    near(calc.min_vol(c15, .18, .08) * 100, 25.43, .006)
    assert calc.feasibility(c15, .18) == calc.HARD and calc.feasibility(C, .18) == "가능"
    assert calc.min_vol(Criteria(.03, .2, 1, .037), .18, .06) == 0
    assert calc.feasibility(Criteria(.03, .2, 1, .037), .18) == "가능"
    near(calc.loss_example(1000, C, .18), 225, .6)
    near(make("AB", 1)[2].beta_max, 1.0556, .0001)
    near(make("A", .75)[2].unsys_max * 100, 7.28, .006)
    v = make("CD", 1)[2]
    near(v.beta_need, .7875, 1e-6)
    near(v.unsys_max * 100, 12.65, .006)
    a, b = make("AB", 1)[0].assets
    for got, want in ((a.share, 77.4), (b.share, 22.6), (a.share_unsys, 90.0), (b.share_unsys, 10.0),
                      (a.share_sys, 73.6), (b.share_sys, 26.4), (a.sys, 23.4), (b.sys, 12.6), (a.unsys, 18.8), (b.unsys, 15.5)):
        near(got * 100, want, .051)
    near(a.ratio, 1.29, .0051)
    near(b.ratio, .56, .0051)


def test_outlook():
    for w, t, low, mid, high, pt, pl, sl, sp, rf, es in (
            (1, 1, 742, 1101, 1459, 50.1, 32.2, 384, 40.9, 61.5, 349),
            (.75, 1, 816, 1085, 1353, 46.3, 30.2, 547, 39.8, 61.5, 252),
            (1, 3, 681, 1302, 1922, 50.2, 21.2, 61, 34.5, 69.3, 476)):
        rk, c, _ = make("AB", w, t=t)
        o = calc.outlook(rk, c, .06)
        for got, want in ((o.low, low), (o.mid, mid), (o.high, high), (o.stress_low, sl), (o.es, es)):
            near(got, want, .51)
        for got, want in ((o.p_target, pt), (o.p_loss, pl), (o.stress_loss, sp), (o.p_rf, rf)):
            near(got * 100, want, .051)
    near(calc.outlook(*make("A", .75)[:2], .06).es, 369, .51)
    near(calc.outlook(*make("A", .75)[:2], .06).p_rf * 100, 60.3, .051)
    near(calc.outlook(*make("AB", .5)[:2], .06).es, 156, .51)


def test_floor():
    """변동성이 크고 기간이 길어도 금액은 0 아래로, 손실은 투자 금액 위로 가지 않는다"""
    rk, c, _ = make("CD", 1, t=3)
    rk.sd = 0.6
    o = calc.outlook(rk, c, .06)
    assert o.low == 0 and o.stress_low == 0 and o.es == 1000


def test_past():
    p = calc.past(P.returns, P.market, make("AB", 1)[0], .04)     # Rm 10%, Rp 12%
    for got, want in ((p.rm, 10), (p.rp, 12), (p.vs_rf, 8), (p.vs_market, 2), (p.alpha, 1.64), (p.alpha_se, 6.06)):
        near(got * 100, want, .0051)
    assert p.alpha_is_noise
    assert calc.past(P.returns, P.market, make("AB", 1)[0], None).alpha is None


def test_points():
    rk, c, _ = make("AB", 1, t=2.5)
    bars = calc.past_years(P.returns, rk, None, P.start)
    assert [b.label for b in bars] == ["2024", "2025", "2026"]
    near(sum(b.ret for b in bars) / 3 * 100, 12, .15)        # 3년을 나눈 값의 평균은 3년 전체와 같다
    f = calc.future_years(rk, c, P.end)
    assert [b.label for b in f] == ["2027", "2028", "2029 (6개월)"]
    near(f[0].ret * 100, 10.06, .0051)
    near(f[0].ret_high * 100, 12.18, .0051)
    near(f[0].sd * 100, 21.78, .0051)
    q = cleaning.prepare(KOSPI, {"E": PRICES["E"]}, 3)      # 1년 2개월은 점 하나로 합친다
    assert [b.label for b in calc.past_years(q.returns, calc.risk(q.returns, q.market, {"E": 1}, 0), None, q.start)] == ["2026 (1년 2개월)"]
    day = P.end + calc.pd.DateOffset(days=5)                 # 새해 초에도 연도가 밀리지 않는다
    assert calc._year(day - calc.pd.DateOffset(years=1), day) == "2026"
    assert calc.future_years(rk, c, day)[0].label == "2027"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
