"""자료 정리 규칙 (설계서 7번)

처리 순서: 상장 기간 → 거래정지 → 날짜 맞추기 → 수익률 → 극단값
"""
from dataclasses import dataclass, field

import pandas as pd

HALT_DAYS = 5           # 거래정지를 허용하는 날 수
MISS_RATE = 0.01        # 제외한 날의 한도
YEARS = (1, 3, 5, 10)   # 고를 수 있는 분석 기간


@dataclass
class Excluded:
    code: str
    reason: str
    guide: str


@dataclass
class Outlier:
    code: str
    date: pd.Timestamp
    value: float
    span: int           # 며칠 치 수익률인지


@dataclass
class Prepared:
    status: str = "ok"          # ok / limit / kospi / outlier / empty
    returns: pd.DataFrame | None = None
    market: pd.Series | None = None
    start: pd.Timestamp | None = None       # 실제 분석 기간의 시작
    end: pd.Timestamp | None = None
    shortened_by: list = field(default_factory=list)    # 기간을 줄인 종목
    total_days: int = 0
    limit_days: int = 0
    excluded_days: dict = field(default_factory=dict)   # 날짜 -> 이유 목록
    excluded: list = field(default_factory=list)        # 규칙으로 뺀 종목
    plan: list = field(default_factory=list)            # (종목, 빠진 날, 남는 제외일)
    outliers: list = field(default_factory=list)        # 확인이 필요한 수익률
    accepted: list = field(default_factory=list)        # 투자자가 그대로 계산하기로 한 수익률

    @property
    def codes(self):
        return [] if self.returns is None else list(self.returns.columns)

    @property
    def years(self):
        return (self.end - self.start).days / 365.25


def _base_day(kospi, day):
    """첫 수익률을 계산할 수 있도록, 시작일이나 그 직전 거래일을 찾는다"""
    before = kospi.index[kospi.index <= day]
    return before[-1] if len(before) else kospi.index[0]


def _halted(df):
    return df.index[df["Volume"] == 0]


def _guide_halt(kospi, df, years, end):
    """정지 기간이 포함되지 않도록 바꿀 수 있는 분석 기간"""
    ok = []
    for y in YEARS:
        base = _base_day(kospi, end - pd.DateOffset(years=y))
        if y < years and df.index[0] <= base and (_halted(df) >= base).sum() <= HALT_DAYS:
            ok.append(f"{y}년")
    if ok:
        return f"분석 기간을 {', '.join(ok)}으로 바꾸면 분석할 수 있습니다."
    return "분석 기간을 줄여도 정지 기간이 포함되어, 지금은 분석할 수 없습니다."


def _removal_plan(bad, kospi_bad, limit):
    """한도를 넘을 때 빼야 할 종목을 미리 계산한다"""
    left, plan = dict(bad), []
    while left:
        now = len(set().union(kospi_bad, *left.values()))
        if now <= limit:
            break

        def revived(code):
            others = set().union(kospi_bad, *(b for c, b in left.items() if c != code))
            return len(left[code] - others)

        code = max(left, key=lambda c: (revived(c), len(left[c])))
        count = len(left.pop(code))
        plan.append((code, count, len(set().union(kospi_bad, *left.values()))))
    return plan


def prepare(kospi, prices, years, accept=(), refetch=None) -> Prepared:
    """종목과 KOSPI를 공통 기간으로 맞춘다

    kospi: 날짜별 종가, prices: 코드 -> Close·Volume 표
    accept: 투자자가 극단값을 그대로 계산하기로 한 종목
    refetch: 자료를 한 번 더 받아 오는 함수. 코드를 넣으면 새 표를 돌려준다
    """
    prices, out = dict(prices), Prepared()
    kospi = kospi.dropna().sort_index()
    prices = {c: d.dropna(subset=["Close"]).sort_index() for c, d in prices.items()}
    for c in [c for c, d in prices.items() if d.empty]:
        out.excluded.append(Excluded(c, "주가 자료가 없음", "종목 코드가 맞는지 확인해 주세요."))
        del prices[c]
    if not prices:
        out.status = "empty"
        return out
    end = min(kospi.index[-1], max(d.index[-1] for d in prices.values()))
    kospi = kospi[:end]
    prices = {c: d[:end] for c, d in prices.items()}
    out.end = end
    wanted = _base_day(kospi, end - pd.DateOffset(years=years))
    one_year = _base_day(kospi, end - pd.DateOffset(years=1))

    # 상장한 지 1년 미만
    for c, d in list(prices.items()):
        if d.empty or d.index[0] > one_year:
            when = (d.index[0] if len(d) else end) + pd.DateOffset(years=1)
            out.excluded.append(Excluded(c, "상장한 지 1년 미만",
                                         f"{when:%Y년 %m월 %d일} 무렵부터 분석할 수 있습니다."))
            del prices[c]

    # 거래정지. 종목이 빠지면 공통 기간이 길어질 수 있어 다시 확인한다
    while prices:
        base = max([wanted] + [d.index[0] for d in prices.values()])
        drop = []
        for c, d in prices.items():
            late = (kospi.index > d.index[-1]).sum()
            halts = (_halted(d) >= base).sum()
            if d["Volume"].iloc[-1] == 0 or late > HALT_DAYS:
                drop.append(Excluded(c, "현재 거래정지 중", "거래가 재개된 뒤 다시 시도해 주세요."))
            elif halts > HALT_DAYS:
                drop.append(Excluded(c, f"분석 기간에 거래가 없던 날이 {halts}일 (거래정지 포함)",
                                     _guide_halt(kospi, d, years, end)))
        if not drop:
            break
        out.excluded += drop
        for x in drop:
            del prices[x.code]
    if not prices:
        out.status = "empty"
        return out
    if base > wanted:
        out.shortened_by = [c for c, d in prices.items() if d.index[0] == base]

    # 날짜 맞추기
    def scan():
        days = kospi.index[kospi.index >= base]
        for d in prices.values():
            days = days.union(d.index[d.index >= base])
        bad = {c: set(days.difference(d.index)) | set(_halted(d)[_halted(d) >= base]) for c, d in prices.items()}
        return days, set(days.difference(kospi.index)), bad

    days, kospi_bad, bad = scan()
    if refetch:
        again = [c for c, d in prices.items() if len(days.difference(d.index))]
        for c in again:         # 빠진 주가는 한 번 더 받아 본다
            new = refetch(c)
            if new is not None and not new.empty:
                prices[c] = new.dropna(subset=["Close"]).sort_index()[:end]
        if again:
            days, kospi_bad, bad = scan()
    out.total_days, out.limit_days = len(days), int(len(days) * MISS_RATE)
    for day in sorted(set().union(kospi_bad, *bad.values())):
        why = ["KOSPI 자료 없음"] if day in kospi_bad else []
        for c, b in bad.items():
            if day in b:
                why.append((c, "거래 없음" if day in prices[c].index else "주가 없음"))
        out.excluded_days[day] = why
    if len(kospi_bad) > out.limit_days:
        out.status = "kospi"
        return out
    if len(out.excluded_days) > out.limit_days:
        out.status, out.plan = "limit", _removal_plan(bad, kospi_bad, out.limit_days)
        return out

    # 수익률
    good = days.difference(pd.DatetimeIndex(list(out.excluded_days)))
    where = pd.Series(range(len(days)), index=days)
    span = where[good].diff()

    def outliers(c):
        p = prices[c]["Close"].reindex(good)
        r, found = p.pct_change(), []
        room = 1 / p.shift()                    # 수정주가를 1원 단위로 반올림한 오차
        for day in r.index[(r > 0.3 + room) | (r < -0.3 - room)]:
            n = int(span[day])
            if r[day] > 1.3 ** n - 1 + room[day] or r[day] < 0.7 ** n - 1 - room[day]:
                found.append(Outlier(c, day, float(r[day]), n))
        return found

    for c in prices:
        found = outliers(c)
        if found and refetch and c not in accept:
            new = refetch(c)
            if new is not None and not new.empty:
                new = new.dropna(subset=["Close"]).sort_index()[:end]
                if not len(good.difference(new.index)):
                    prices[c] = new
                    found = outliers(c)
        (out.accepted if c in accept else out.outliers).extend(found)
    frame = pd.DataFrame({c: d["Close"].reindex(good) for c, d in prices.items()})
    out.returns = frame.pct_change().iloc[1:]
    out.market = kospi.reindex(good).pct_change().iloc[1:]
    out.start = good[0]
    if out.outliers:
        out.status = "outlier"
    return out
