"""과거 검증 (설계서 22번)

과거의 여러 시점으로 돌아가, 그때까지의 자료만으로 전망을 계산하고 그 뒤의 실제 결과와 비교한다.
"""
from dataclasses import dataclass, field
from math import ceil, floor, sqrt

import pandas as pd

from .calc import DAYS, Z_95, Z_ES
from .cleaning import HALT_DAYS, prepare

WINDOW = 3 * DAYS           # 전망에 쓰는 자료: 앞선 3년
LOSS_OVER = 1.1             # 나쁜 날의 손실이 전망보다 크다고 보는 기준 (배)
NEAR = 0.20                 # 변동성이 '비슷했다'고 보는 범위 (±20%)
DROP, BACK = -0.20, -0.10   # 특별한 사건의 시작과 끝: 최근 1년 최고점 대비 하락률
# 잘 알려진 사건의 이름. 최저점이 이 기간 안에 있을 때만 붙인다
EVENTS = (("2020년 코로나 폭락", "2020-02-15", "2020-04-30"), ("2022년 금리 인상기", "2022-01-01", "2023-03-31"))


class CannotTest(Exception):
    """검증할 수 없는 이유. 화면에 그대로 보여 준다"""


@dataclass
class Daily:
    n: int              # 검증한 날
    hits: int           # 하위 5% 경계를 벗어난 날
    low: int            # 정상 범위
    high: int
    loss: float         # 벗어난 날의 실제 평균 손실
    expected: float     # 그날들에 계산해 둔 하위 5%의 평균 손실

    @property
    def result(self):
        return "위험을 낮게 봄" if self.hits > self.high else "위험을 높게 봄" if self.hits < self.low else "전망과 맞음"

    @property
    def loss_ratio(self):
        """벗어난 날의 실제 평균 손실 / 전망한 평균 손실"""
        return self.loss / self.expected if self.expected > 0 else 0.0


def headline(d):
    """결론의 색과 제목. 횟수와 손실의 크기를 함께 본다"""
    deep = d.loss_ratio > LOSS_OVER
    if d.result == "전망과 맞음":
        return ("warn", "벗어난 횟수는 전망과 맞지만, 나쁜 날의 손실은 전망보다 큼") if deep else ("good", "벗어난 횟수와 손실의 크기가 모두 전망과 맞음")
    if d.result == "위험을 낮게 봄":
        return "bad", "위험을 낮게 봄: 전망보다 자주 벗어났" + ("고, 나쁜 날의 손실도 더 큼" if deep else "음")
    return "warn", "위험을 높게 봄: 전망보다 드물게 벗어났" + ("지만, 나쁜 날의 손실은 더 큼" if deep else "음")


@dataclass
class Ratios:
    low: float
    mid: float
    high: float
    near: int           # 0.8~1.2배 안에 든 횟수
    n: int
    worst: tuple        # 가장 크게 빗나간 전망 시점과 1년 뒤


@dataclass
class Yearly:
    n: int              # 비교한 횟수
    periods: int        # 서로 겹치지 않는 기간의 수
    vol: Ratios         # 실제 변동성 / 전망한 변동성
    rel: Ratios | None  # KOSPI와의 상대적인 변동성의 실제 / 전망
    worse: int          # 하위 5% 금액보다 나빴던 횟수
    table: pd.DataFrame = field(repr=False, default=None)

    @property
    def relative_values(self):
        """상대적인 변동성(대상 / KOSPI)의 중간값: (전망, 실제)"""
        t = self.table
        return float((t["전망"] / t["KOSPI 전망"]).median()), float((t["실제"] / t["KOSPI 실제"]).median())


@dataclass
class Event:
    name: str
    peak: pd.Timestamp
    trough: pd.Timestamp
    kospi: float        # KOSPI의 하락률
    actual: float       # 포트폴리오의 실제 수익률
    forecast: float     # 최고점에서 전망한 1년 뒤 하위 5% 수익률
    n: int
    hits: int


@dataclass
class Report:
    start: pd.Timestamp         # 첫 전망 시점
    end: pd.Timestamp
    daily: dict
    yearly: dict
    events: list
    skipped_events: int         # 전망할 수 있는 시기보다 먼저 시작된 하락
    by_year: pd.DataFrame
    late: list                  # 기간을 줄인 종목
    outliers: list


def _usable(df):
    """거래가 없던 날이 허용치를 넘으면, 넘지 않게 되는 날부터만 쓴다"""
    halts = df.index[df["Volume"] == 0]
    return df[df.index > halts[-HALT_DAYS - 1]] if len(halts) > HALT_DAYS else df


def forecasts(r, m, rf, mrp, stock=None, extra=0.0):
    """날마다 그날까지의 3년 자료로 계산한 전망. r, m: 일별 수익률, rf: 그날의 국고채 1년 금리

    stock: 국고채 ETF를 뺀 수익률(베타를 계산한다), extra: 국고채가 무위험수익률보다 더 벌어 주는 몫
    """
    sd = r.rolling(WINDOW).std() * sqrt(DAYS)
    beta = (r if stock is None else stock).rolling(WINDOW).cov(m) / m.rolling(WINDOW).var()
    return pd.DataFrame({"sd": sd, "sm": m.rolling(WINDOW).std() * sqrt(DAYS), "e": rf + beta * mrp + extra}).dropna()


def daily(r, f):
    """다음 날의 하위 5% 경계와 실제를 비교한다"""
    known = f.shift().reindex(r.index).dropna()     # 전날까지 알던 값만 쓴다
    mu, sd, real = known["e"] / DAYS, known["sd"] / sqrt(DAYS), r[known.index]
    hit = real < mu - Z_95 * sd
    n, band = len(known), 1.96 * sqrt(len(known) * 0.05 * 0.95)
    es = Z_ES * sd - mu
    some = bool(hit.any())
    return Daily(n, int(hit.sum()), ceil(n * 0.05 - band), floor(n * 0.05 + band),
                 float(-real[hit].mean()) if some else 0.0, float(es[hit].mean()) if some else 0.0), hit


def _ratios(x, ends):
    far = (x.map(lambda v: max(v, 1 / v))).idxmax()
    return Ratios(float(x.min()), float(x.median()), float(x.max()), int(x.between(1 - NEAR, 1 + NEAR).sum()), len(x), (far, ends[far]))


def yearly(r, m, f, relative):
    """달마다 1년 뒤의 변동성과 손실을 비교한다"""
    last, rows = r.index[-1], []
    for s in f.groupby([f.index.year, f.index.month]).tail(1).index:
        end = s + pd.DateOffset(years=1)
        if end > last or s == last:
            continue
        real, km = r[(r.index > s) & (r.index <= end)], m[(m.index > s) & (m.index <= end)]
        rows.append({"시점": s, "끝": real.index[-1], "전망": f.at[s, "sd"], "실제": real.std() * sqrt(DAYS),
                     "KOSPI 전망": f.at[s, "sm"], "KOSPI 실제": km.std() * sqrt(DAYS),
                     "하위 5%": f.at[s, "e"] - Z_95 * f.at[s, "sd"], "수익률": float((1 + real).prod()) - 1})
    if not rows:
        return None
    t = pd.DataFrame(rows).set_index("시점")
    vol = t["실제"] / t["전망"]
    rel = vol / (t["KOSPI 실제"] / t["KOSPI 전망"])
    years = (t["끝"].iloc[-1] - t.index[0]).days / 365.25
    return Yearly(len(t), max(1, floor(years + 0.02)), _ratios(vol, t["끝"]), _ratios(rel, t["끝"]) if relative else None,
                  int((t["수익률"] < t["하위 5%"]).sum()), t)


def find_events(kospi):
    """KOSPI가 최근 1년 최고점보다 20% 이상 떨어진 시기: (최고점 날짜, 최저점 날짜)

    하락률이 10% 안쪽으로 줄면 그 시기가 끝난 것으로 본다
    """
    top = kospi.rolling(DAYS, min_periods=1).max()
    gap, out, now = kospi / top - 1, [], None
    for i, day in enumerate(kospi.index):
        if now is None and gap.iloc[i] <= DROP:
            recent = kospi.iloc[max(0, i - DAYS + 1):i + 1]
            now = [recent.idxmax(), day]
        elif now and gap.iloc[i] > BACK:
            out.append(tuple(now))
            now = None
        if now and kospi.iloc[i] < kospi[now[1]]:
            now[1] = day
    return out + ([tuple(now)] if now else [])


def run(kospi, prices, amounts, cash, mrp, rates=None, rf=0.0, yields=None) -> Report:
    """현재 포트폴리오와 KOSPI의 전망을 과거 자료로 검증한다

    rates: 날짜별 국고채 1년 금리(소수). 없으면 rf를 모든 날에 쓴다
    yields: 국고채 ETF의 코드 -> 만기가 비슷한 국고채의 날짜별 금리(소수). 숫자 하나면 모든 날에 쓴다
    """
    codes = [c for c in amounts if amounts[c] > 0]
    used = {c: _usable(prices[c]) for c in codes}
    late = {c: d.index[0] for c, d in used.items()}
    span = max(1, ceil((kospi.index[-1] - kospi.index[0]).days / 365.25))
    p = prepare(kospi, used, span, accept=set(codes))
    if p.status != "ok" or set(p.codes) != set(codes):
        raise CannotTest("자료가 없는 날이 많거나 분석할 수 없는 종목이 있어 검증하지 못했습니다.")
    if len(p.returns) < WINDOW + DAYS:
        raise CannotTest("검증하려면 모든 종목의 주가가 4년 넘게 필요합니다. 앞선 3년으로 전망하고 1년 뒤와 비교하기 때문입니다.")
    m = p.market

    def on_days(x):
        if not isinstance(x, pd.Series):
            return pd.Series(float(x), index=m.index)
        x = x.dropna()
        return x.reindex(m.index.union(x.index)).ffill().bfill()[m.index]

    rate = on_days(rf if rates is None else rates)
    w0 = sum(amounts[c] for c in codes) + cash
    r = sum(p.returns[c] * (amounts[c] / w0) for c in codes) + rate * (cash / w0) / DAYS

    bonds = {c: on_days(y) for c, y in (yields or {}).items() if c in codes}
    stock = sum((p.returns[c] * (amounts[c] / w0) for c in codes if c not in bonds), pd.Series(0.0, index=m.index))
    extra = sum((amounts[c] / w0 * (y - rate) for c, y in bonds.items()), pd.Series(0.0, index=m.index))

    out_d, out_y, by_year, fc = {}, {}, {}, {}
    for who, x in (("포트폴리오", r), ("KOSPI", m)):
        f = fc[who] = forecasts(x, m, rate, mrp) if who == "KOSPI" else forecasts(x, m, rate, mrp, stock, extra)
        out_d[who], hit = daily(x, f)
        out_y[who] = yearly(x, m, f, relative=who != "KOSPI")
        g = hit.groupby(hit.index.year)
        by_year[who] = g.mean()
        if who == "포트폴리오":
            hits = hit
            counts = g.size()
    first = fc["포트폴리오"].index[0]
    k = kospi[(kospi.index >= m.index[0] - pd.Timedelta(days=10)) & (kospi.index <= m.index[-1])]
    events, skipped = [], 0
    for peak, trough in find_events(k):
        if peak < first:
            skipped += 1
            continue
        inside = r[(r.index > peak) & (r.index <= trough)]
        f = fc["포트폴리오"][:peak].iloc[-1]
        h = hits[(hits.index > peak) & (hits.index <= trough)]
        title = next((n for n, a, b in EVENTS if pd.Timestamp(a) <= trough <= pd.Timestamp(b)), f"{trough.year}년 하락")
        events.append(Event(title, peak, trough, float(k[trough] / k[peak] - 1),
                            float((1 + inside).prod()) - 1, float(f["e"] - Z_95 * f["sd"]), len(h), int(h.sum())))
    table = pd.DataFrame(by_year)
    table["날 수"] = counts
    latest = max(late.values())
    return Report(first, m.index[-1], out_d, out_y, events, skipped, table,
                  [c for c, d in late.items() if d == latest and d > kospi.index[5]], p.accepted)
