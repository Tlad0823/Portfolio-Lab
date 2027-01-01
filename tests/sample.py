"""검사용 가상 자료

가상 종목 A~D는 설계서 21번 정답지의 베타·표준편차·상관계수와 정확히 같아지도록 만들었다.
실제 종목이 아니며, 계산을 검사하는 데만 쓴다. 화면에는 나오지 않는다.
"""
from functools import lru_cache
from math import sqrt

import numpy as np
import pandas as pd

DAYS, SM, N = 245, 0.18, 735
END = pd.Timestamp("2026-12-30")
NAMES = {"A": "가상 A", "B": "가상 B", "C": "가상 C", "D": "가상 D",
         "E": "가상 E", "F": "가상 F", "G": "가상 G"}
# 가상 ETF. T10과 T30은 국고채 10년과 30년, K2는 KOSPI 200
ETFS = {"T10": ("가상 국고채10년", "채권"), "T30": ("가상 국고채30년액티브", "채권"), "K2": ("가상 200TR", "시장"), "X2": ("가상 레버리지", "시장"), "S2": ("가상 반도체", "업종")}
SG, GAMMA, REST = 0.008, {"T10": -7.0, "T30": -16.0}, {"T10": 0.01, "T30": 0.03}     # 금리 변화의 변동성, 금리 민감도, 나머지 변동성
SHORT, LONG = 0.003, 0.004      # 3년과 30년 금리만 따로 움직이는 변동성
LAST = {3: 0.037, 10: 0.04, 30: 0.042}      # 마지막 날의 금리
ADMIN = {"E"}
_BETA = {"A": 1.3, "B": 0.7, "C": 0.5, "D": 0.6}
_SD = {"A": 0.30, "B": 0.20, "C": 0.35, "D": 0.30}
_RHO = {("A", "B"): 0.3, ("C", "D"): 0.2}
_MEAN = {"M": 0.10, "A": 0.14, "B": 0.09, "C": 0.06, "D": 0.08}


def _block(rng, n):
    """평균 0, 분산 1, 서로 상관 없는 난수로 시장과 A~D의 일별 수익률을 만든다"""
    x = rng.standard_normal((n, 5))
    x -= x.mean(axis=0)
    q, _ = np.linalg.qr(x)
    q *= sqrt(n - 1)
    codes = list(_BETA)
    cov = np.zeros((4, 4))
    for i, a in enumerate(codes):
        cov[i, i] = _SD[a] ** 2 - (_BETA[a] * SM) ** 2
        for j, b in enumerate(codes):
            if (a, b) in _RHO:
                cov[i, j] = cov[j, i] = _RHO[a, b] * _SD[a] * _SD[b] - _BETA[a] * _BETA[b] * SM ** 2
    e = q[:, 1:] @ np.linalg.cholesky(cov).T
    out = {"M": q[:, 0] * SM / sqrt(DAYS) + _MEAN["M"] / DAYS}
    for i, a in enumerate(codes):
        out[a] = (_BETA[a] * SM * q[:, 0] + e[:, i]) / sqrt(DAYS) + _MEAN[a] / DAYS
    return pd.DataFrame(out)


def _calendar():
    """해마다 245거래일이 되도록 평일에서 휴장일을 뺀 달력"""
    days = []
    for y in range(11, 0, -1):
        span = pd.bdate_range(END - pd.DateOffset(years=y) + pd.Timedelta(days=1), END - pd.DateOffset(years=y - 1))
        drop = np.linspace(3, len(span) - 4, len(span) - DAYS).round().astype(int)
        days += list(span.delete(drop))
    return pd.DatetimeIndex(days)


def _etfs(r, first, vol):
    """국고채 3년·10년·30년 금리와 ETF. 마지막 3년에는 금리 변화가 KOSPI, A~D와 정확히 무관하다"""
    rng, more, parts = np.random.default_rng(20270101), np.random.default_rng(7), []
    for block in (r.iloc[:-N], r.iloc[-N:]):
        x = np.column_stack([np.ones(len(block)), block.values, rng.standard_normal((len(block), 4)), more.standard_normal((len(block), 2))])
        parts.append(np.linalg.qr(x)[0][:, -6:] * sqrt(len(block) - 1))
    z = pd.DataFrame(np.vstack(parts) / sqrt(DAYS), index=r.index)
    change = pd.DataFrame({3: .9 * z[0] * SG + z[4] * SHORT, 10: z[0] * SG, 30: .9 * z[0] * SG + z[5] * LONG})
    y = pd.concat([pd.DataFrame(0.0, index=first.index, columns=change.columns), change]).cumsum()
    y += pd.Series(LAST) - y.iloc[-1]
    out = {c: LAST[m] / DAYS + GAMMA[c] * change[m] + z[i] * REST[c] for i, c, m in ((1, "T10", 10), (2, "T30", 30))}
    out["K2"] = r["M"] + z[3] * 0.01
    price = lambda x: pd.concat([pd.Series(10000.0, index=first.index), (1 + x).cumprod() * 10000])
    etf = {c: pd.DataFrame({"Close": price(x), "Volume": vol}) for c, x in out.items()}
    return etf, y


@lru_cache(maxsize=1)
def rates():
    """국고채 3년·10년·30년의 일별 금리(소수)"""
    kospi, prices = load()
    r = pd.DataFrame({"M": kospi, **{c: prices[c]["Close"] for c in _BETA}}).pct_change().iloc[1:]
    first = pd.DataFrame(0.0, index=kospi.index[:1], columns=r.columns)
    return _etfs(r, first, pd.Series(100000.0, index=kospi.index))[1]


@lru_cache(maxsize=1)
def load():
    rng = np.random.default_rng(20261231)
    dates = _calendar()
    r = pd.concat([_block(rng, len(dates) - N), _block(rng, N)], ignore_index=True)
    r.index = dates
    first = pd.DataFrame(0.0, index=[dates[0] - pd.Timedelta(days=1)], columns=r.columns)
    p = (1 + pd.concat([first, r])).cumprod() * 10000
    kospi = p["M"] / 4
    vol = pd.Series(100000.0, index=p.index)
    prices = {c: pd.DataFrame({"Close": p[c], "Volume": vol}) for c in _BETA}
    noise = pd.Series(rng.standard_normal(len(p)) * 0.02, index=p.index)
    e = (1 + 1.6 * p["M"].pct_change().fillna(0) + noise).cumprod() * 5000
    prices["E"] = pd.DataFrame({"Close": e, "Volume": vol})[p.index > END - pd.DateOffset(months=14)]
    f = prices["B"].copy()
    f.iloc[-12:, 1] = 0.0
    f.iloc[-12:, 0] = f.iloc[-13, 0]
    prices["F"] = f
    prices |= _etfs(r, first, vol)[0]
    prices["G"] = prices["D"][p.index > END - pd.DateOffset(months=8)]
    return kospi, prices
