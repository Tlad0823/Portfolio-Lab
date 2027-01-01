"""위험과 수익률 계산 (설계서 1~3번, 8~16번)

비율은 모두 소수로 다룬다. 10%는 0.10이다.
"""
from dataclasses import dataclass, field
from math import sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd

from .words import period

MIX_SHOW = 0.001    # 국고채를 섞어 이만큼(0.1%p) 이상 낮아질 때만 알린다 (2번)
DAYS = 245          # 1년의 거래일 수 (6번)
Z_95 = 1.645        # 하위 5%의 경계
Z_ES = 2.063        # 하위 5% 안에서 Z의 크기를 평균한 값
CURVE = (3, 10, 30)  # 금리 위험에 쓰는 국고채 만기 (25번)
STRESS = 2.0        # 변동성 확대 배수. 과거 검증(22번)에서 실제 변동성이 전망의 1.95배까지 커져 1.5에서 올렸다
_N = NormalDist()


def _div(a, b):
    return a / b if b > 1e-15 else 0.0


@dataclass
class Criteria:
    """투자자가 입력하는 기준 (1번)"""
    target: float               # 목표 수익률 R*
    limit: float                # 허용 변동성 L
    horizon: float              # 운용 기간 T
    rf: float                   # 미래 전망용 국고채 금리
    mrp: float = 0.08           # 기본 시장위험프리미엄
    mrp_low: float = 0.06       # 보수적 시장위험프리미엄


# ---------------------------------------------------------------- 1~3번
def loss_example(w0, c: Criteria, sm):
    """허용 변동성을 금액으로 바꾼 손실 예시 (1번)"""
    e = c.rf + c.mrp_low * c.limit / sm
    return max(0.0, w0 * (Z_95 * c.limit * sqrt(c.horizon) - e * c.horizon))


def min_vol(c: Criteria, sm, mrp):
    """목표 수익률에 필요한 최소 변동성 (2번). 국고채 금리 이하이면 0"""
    return max(0.0, (c.target - c.rf) / mrp * sm)


@dataclass
class Bond:
    """기준으로 쓰는 국고채 10년 ETF (2번)"""
    y: float            # 국고채 10년의 현재 금리
    sd: float           # ETF의 변동성
    corr: float         # KOSPI와의 상관계수


def mixed_min_vol(c: Criteria, sm, mrp, bond: Bond):
    """국고채 10년 ETF를 섞었을 때 필요한 최소 변동성 (2번). 알릴 만큼 낮아지지 않으면 None

    목표 수익률을 정확히 맞추는 KOSPI·국고채·현금 조합 가운데 변동성이 가장 낮은 것이다. 빌린 돈은 쓰지 않는다
    """
    e, t = c.target - c.rf, bond.y - c.rf
    if e <= 0 or e > mrp or t >= mrp:
        return None
    cov = bond.corr * sm * bond.sd
    below = (t * sm) ** 2 + (mrp * bond.sd) ** 2 - 2 * t * mrp * cov
    b = _div(e * (sm ** 2 * t - mrp * cov), below)
    b = min(max(b, 0.0), (mrp - e) / (mrp - t))         # 국고채 비중. 주식과 합쳐 1을 넘지 않게 한다
    s = (e - b * t) / mrp                               # 주식 비중
    v = sqrt((s * sm) ** 2 + (b * bond.sd) ** 2 + 2 * s * b * cov)
    return v if min_vol(c, sm, mrp) - v >= MIX_SHOW else None


HARD = "주식과 현금만으로는 어려움"


def feasibility(c: Criteria, sm):
    """주식과 현금만으로 구성할 때의 실현 가능성 (3번): 가능 / 가정에 따라 다름 / 주식과 현금만으로는 어려움"""
    if min_vol(c, sm, c.mrp_low) <= c.limit + 1e-12:
        return "가능"
    if min_vol(c, sm, c.mrp) <= c.limit + 1e-12:
        return "가정에 따라 다름"
    return HARD


# ---------------------------------------------------------------- 금리 위험 (25번)
def rate_factor(rates, market: pd.Series, start):
    """국고채 3년·10년·30년 금리의 하루 변화에서 각각 KOSPI와 함께 움직인 부분을 뺀 표. 하나라도 계산할 수 없으면 None

    rates: 날짜별·만기별 국고채 금리(소수), start: 분석 기간의 첫 가격 날짜
    """
    if rates is None or not set(CURVE) <= set(rates.columns):
        return None
    days, out = market.index.insert(0, start), {}
    for m in CURVE:
        y = rates[m].dropna().sort_index()
        if y.empty or y.index[0] > start or len(days.difference(y.index)) > max(5, len(days) * 0.01):
            return None
        change = y.reindex(days.union(y.index)).ffill()[days].diff().iloc[1:]
        g = change - change.cov(market) / market.var() * (market - market.mean())
        if not g.std() > 1e-9:
            return None
        out[m] = g - g.mean()
    return pd.DataFrame(out)


def rate_gamma(r: pd.Series, g: pd.DataFrame):
    """수익률이 세 금리에 각각 얼마나 움직이는지: 회귀분석으로 한꺼번에 구한다"""
    return np.linalg.pinv(g.cov().values) @ np.array([float(r.cov(g[m])) for m in g])


def unexplained(r: pd.Series, market: pd.Series, g: pd.DataFrame):
    """KOSPI와 세 금리로 설명되지 않는 하루 수익률"""
    e = r - r.cov(market) / market.var() * market - g @ rate_gamma(r, g)
    return e - e.median()


def payout_days(r: pd.Series, market: pd.Series, g, y):
    """이자를 한꺼번에 나누어 준 날로 보이는 급락: (날짜, 크기) 목록 (25번)

    설명되지 않는 하락이 하루에 국고채 현재 금리 y의 절반을 넘을 때만 고른다. g: rate_factor의 결과
    """
    if g is None or y is None:
        return []
    e = unexplained(r, market, g)
    return [(d, float(v)) for d, v in e[e < -y / 2].items()]


# ---------------------------------------------------------------- 8~13번
@dataclass
class Asset:
    code: str
    w: float            # 비중
    beta: float
    sd: float           # 표준편차
    ret: float          # 과거 연 수익률
    sys: float = 0.0    # 혼자 가졌을 때의 체계적 위험
    unsys: float = 0.0  # 혼자 가졌을 때의 비체계적 위험
    share: float = 0.0          # 전체 위험 기여율
    share_sys: float = 0.0      # 체계적 위험 기여율
    share_unsys: float = 0.0    # 비체계적 위험 기여율
    ratio: float = 0.0          # 전체 위험 기여율 / 현금을 뺀 비중
    y: float | None = None      # 국고채 ETF이면 만기가 비슷한 국고채의 현재 금리
    gamma: float = 0.0          # 모든 만기의 금리가 함께 오를 때 움직이는 정도 (세 민감도의 합)
    rate: float = 0.0           # 혼자 가졌을 때의 금리 위험
    share_mkt: float = 0.0      # 주식시장 위험 기여율
    share_rate: float = 0.0     # 금리 위험 기여율

    def expected(self, c, mrp):
        """연 기대수익률 (14번)"""
        return c.rf + self.beta * mrp if self.y is None else self.y


@dataclass
class Risk:
    w0: float                   # 총 투자 금액
    cash_w: float               # 현금 비중
    beta: float
    sd: float                   # 변동성
    sys: float                  # 체계적 위험
    unsys: float                # 비체계적 위험
    sm: float                   # KOSPI 표준편차
    n: int                      # 수익률 개수
    assets: list = field(default_factory=list)
    mkt: float = 0.0            # 체계적 위험 중 주식시장 위험
    rate: float = 0.0           # 체계적 위험 중 금리 위험
    gamma: float = 0.0
    split: bool = False         # 금리 위험을 구분했는지

    @property
    def beta_stock(self):
        """국고채를 뺀 주식과 주식 ETF의 베타. 기대수익률에는 이 값을 쓴다"""
        return sum(a.w * a.beta for a in self.assets if a.y is None)

    @property
    def bond_w(self):
        return sum(a.w for a in self.assets if a.y is not None)

    def bond_extra(self, rf):
        """국고채가 무위험수익률보다 더 벌어 주는 몫"""
        return sum(a.w * (a.y - rf) for a in self.assets if a.y is not None)

    def expected(self, c, mrp):
        """연 기대수익률 (14번)"""
        return c.rf + self.beta_stock * mrp + self.bond_extra(c.rf)

    @property
    def years(self):
        return self.n / DAYS


def market_sd(market: pd.Series):
    return float(market.std() * sqrt(DAYS))


def risk(returns: pd.DataFrame, market: pd.Series, amounts: dict, cash: float, g=None, yields=None) -> Risk:
    """비중, 변동성, 베타, 위험 분해와 기여율 (8~10번, 12~13번)

    g: rate_factor의 결과. 없으면 금리 위험을 구분하지 않는다. yields: 국고채 ETF의 코드 -> 현재 금리(소수)
    """
    yields = yields or {}
    codes = [c for c, a in amounts.items() if a > 0]
    w0 = sum(amounts[c] for c in codes) + cash
    if w0 <= 0:
        raise ValueError("투자 금액이 없습니다.")
    w = pd.Series({c: amounts[c] / w0 for c in codes}, dtype=float)
    r = returns[codes]
    rp = (r * w).sum(axis=1)                     # 현금의 분산과 공분산은 0
    vm = float(market.var())
    sm = sqrt(vm * DAYS)
    split = g is not None
    cov_g = g.cov().values * DAYS if split else np.zeros((len(CURVE), len(CURVE)))
    assets, var_p, beta_p, gamma_p = [], 0.0, 0.0, np.zeros(len(CURVE))
    cov_p, gammas = {}, {}
    for c in codes:
        cov_p[c] = float(r[c].cov(rp)) * DAYS
        a = Asset(c, float(w[c]), float(r[c].cov(market)) / vm,
                  float(r[c].std() * sqrt(DAYS)), float(r[c].mean() * DAYS))
        a.y = yields.get(c)
        gammas[c] = rate_gamma(r[c], g) if split else np.zeros(len(CURVE))
        a.gamma = float(gammas[c].sum())
        a.rate = sqrt(max(0.0, float(gammas[c] @ cov_g @ gammas[c])))
        a.sys = sqrt((a.beta * sm) ** 2 + a.rate ** 2)
        a.unsys = sqrt(max(0.0, a.sd ** 2 - a.sys ** 2))
        assets.append(a)
        var_p += a.w * cov_p[c]
        beta_p += a.w * a.beta
        gamma_p += a.w * gammas[c]
    var_mkt, var_rate = (beta_p * sm) ** 2, max(0.0, float(gamma_p @ cov_g @ gamma_p))     # KOSPI와 g는 서로 무관하므로 그대로 더한다
    var_sys = var_mkt + var_rate
    var_uns = max(0.0, var_p - var_sys)
    stock_w = sum(a.w for a in assets)
    for a in assets:
        k = a.w * cov_p[a.code]                  # 전체 위험 기여
        k_mkt, k_rate = a.w * a.beta * beta_p * sm ** 2, a.w * float(gammas[a.code] @ cov_g @ gamma_p)
        k_sys = k_mkt + k_rate                   # 체계적 위험 기여
        a.share_mkt, a.share_rate = _div(k_mkt, var_mkt), _div(k_rate, var_rate)
        a.share = _div(k, var_p)
        a.share_sys = _div(k_sys, var_sys)
        a.share_unsys = _div(k - k_sys, var_uns)
        a.ratio = _div(a.share, a.w / stock_w)
    return Risk(w0, cash / w0, beta_p, sqrt(max(0.0, var_p)), sqrt(var_sys),
                sqrt(var_uns), sm, len(r), assets, sqrt(var_mkt), sqrt(var_rate), float(gamma_p.sum()), split)


# ---------------------------------------------------------------- 8번, 11번
@dataclass
class Past:
    rp: float
    rm: float
    vs_market: float
    cagr: float
    vs_rf: float | None = None
    alpha: float | None = None
    alpha_se: float | None = None

    @property
    def alpha_is_noise(self):
        return self.alpha is not None and abs(self.alpha) < 2 * self.alpha_se


def excess(rp, rm, rf, beta, unsys, years):
    """무위험 대비, 시장 대비, 알파, 알파의 추정 오차 (11번)"""
    return rp - rf, rp - rm, rp - (rf + beta * (rm - rf)), unsys / sqrt(years)


def past(returns, market, rk: Risk, rf_past) -> Past:
    """과거 수익률과 초과수익률. rf_past가 없으면 무위험 대비와 알파는 비운다"""
    cash_r = rf_past or 0.0
    rp = sum(a.w * a.ret for a in rk.assets) + rk.cash_w * cash_r
    rm = float(market.mean() * DAYS)
    daily = sum(returns[a.code] * a.w for a in rk.assets) + rk.cash_w * cash_r / DAYS
    cagr = float((1 + daily).prod()) ** (DAYS / rk.n) - 1
    out = Past(rp, rm, rp - rm, cagr)
    if rf_past is not None:
        rest = sqrt(rk.unsys ** 2 + rk.rate ** 2)       # 알파는 KOSPI만 기준으로 하므로 나머지 위험을 모두 오차로 본다
        out.vs_rf, _, out.alpha, out.alpha_se = excess(rp, rm, rf_past, rk.beta, rest, rk.years)
    return out


# ---------------------------------------------------------------- 14~16번
@dataclass
class Outlook:
    expected: float     # 연 기대수익률
    low: float          # 하위 5% 금액
    mid: float          # 중간값
    high: float         # 상위 5% 금액
    es: float           # 하위 5%의 평균 손실
    p_target: float     # 목표 수익률 이상일 확률
    p_rf: float         # 국고채보다 나을 확률
    p_loss: float       # 원금 손실 확률
    stress_low: float   # 변동성 2배일 때 하위 5% 금액
    stress_loss: float  # 변동성 2배일 때 원금 손실 확률


def _below(x, mu, sd):
    """수익률이 x보다 낮을 확률"""
    if sd <= 1e-12:
        return 1.0 if mu < x - 1e-12 else 0.0
    return _N.cdf((x - mu) / sd)


def outlook(rk: Risk, c: Criteria, mrp) -> Outlook:
    t, w0 = c.horizon, rk.w0
    e = rk.expected(c, mrp)
    mu, sd = e * t, rk.sd * sqrt(t)
    return Outlook(
        expected=e,
        # 빌린 돈이 없으므로 금액은 0보다 작아질 수 없고, 손실은 투자 금액을 넘을 수 없다
        low=max(0.0, w0 * (1 + mu - Z_95 * sd)),
        mid=w0 * (1 + mu),
        high=w0 * (1 + mu + Z_95 * sd),
        es=min(w0, max(0.0, w0 * (Z_ES * sd - mu))),
        p_target=1 - _below(c.target * t, mu, sd),
        p_rf=1 - _below(c.rf * t, mu, sd),
        p_loss=_below(0.0, mu, sd),
        stress_low=max(0.0, w0 * (1 + mu - Z_95 * STRESS * sd)),
        stress_loss=_below(0.0, mu, STRESS * sd),
    )


# ---------------------------------------------------------------- 5번
@dataclass
class Candidate:
    beta: float
    sd: float
    unsys: float
    corr: float
    lowers_risk: bool
    n: int
    rate: float = 0.0       # 금리 위험


def candidate(stock: pd.Series, portfolio: pd.Series, market: pd.Series, g=None) -> Candidate:
    """후보 종목 하나를 현재 포트폴리오와 비교한다"""
    sm = market_sd(market)
    beta = float(stock.cov(market) / market.var())
    sd = float(stock.std() * sqrt(DAYS))
    corr = float(stock.corr(portfolio)) if portfolio.std() > 0 else 0.0
    sp = float(portfolio.std() * sqrt(DAYS))
    rate = float((g @ rate_gamma(stock, g)).std() * sqrt(DAYS)) if g is not None else 0.0
    return Candidate(beta, sd, sqrt(max(0.0, sd ** 2 - (beta * sm) ** 2 - rate ** 2)), corr, corr * sd < sp, len(stock), rate)


# ---------------------------------------------------------------- 그래프
@dataclass
class YearPoint:
    label: str
    start: pd.Timestamp
    end: pd.Timestamp
    ret: float                  # 연 수익률. 미래는 보수적 가정
    ret_high: float | None      # 미래의 기본 가정
    sd: float                   # 연 표준편차


def _year(start, end, months=12):
    """기간이 주로 속한 해(한가운데 날짜의 연도). 1년이 아니면 길이를 함께 적는다"""
    return f"{(start + (end - start) / 2).year}" + ("" if months == 12 else f" ({period(months / 12)})")


def year_parts(days, start) -> list:
    """분석 기간을 최근부터 1년씩 나눈 (이름, 날짜들). 오래된 것부터 돌려준다

    남는 기간이 6개월보다 짧으면 연 단위로 바꾼 값이 크게 흔들리므로 가장 오래된 해와 합친다
    """
    end = days[-1]
    months = round((end - start).days / 365.25 * 12)
    full, rest = divmod(months, 12)
    marks = [12 * k for k in range(full + 1)]
    if rest >= 6 or full == 0:
        marks.append(months)
    else:
        marks[-1] = months
    out = []
    for a, b in zip(marks, marks[1:]):
        lo, hi = start if b == months else end - pd.DateOffset(months=b), end - pd.DateOffset(months=a)
        out.append((_year(lo, hi, b - a), days[(days > lo) & (days <= hi)]))
    return out[::-1]


def past_years(returns, rk: Risk, rf_past, start) -> list:
    """해마다의 수익률과 변동성(연 단위)"""
    daily = sum(returns[a.code] * a.w for a in rk.assets) + rk.cash_w * (rf_past or 0.0) / DAYS
    return [YearPoint(label, part[0], part[-1], float(daily[part].mean() * DAYS), None, float(daily[part].std() * sqrt(DAYS)))
            for label, part in year_parts(daily.index, start)]


def future_spans(c: Criteria, today) -> list:
    """운용 기간을 1년씩 나눈 (이름, 시작, 끝)"""
    out, left, k = [], c.horizon, 0
    while left > 1e-9:
        months = 12 if left >= 1 - 1e-9 else max(1, round(left * 12))
        start = today + pd.DateOffset(years=k)
        end = start + pd.DateOffset(months=months)
        out.append((_year(start, end, months), start, end))
        left, k = left - 1, k + 1
    return out


def future_years(rk: Risk, c: Criteria, today) -> list:
    """앞으로의 기대수익률과 변동성(연 단위). 가정이 같으므로 해마다 값이 같다"""
    return [YearPoint(label, a, b, rk.expected(c, c.mrp_low), rk.expected(c, c.mrp), rk.sd) for label, a, b in future_spans(c, today)]
