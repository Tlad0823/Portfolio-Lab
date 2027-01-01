"""주가 받기와 저장 (설계서 4번)

FinanceDataReader로 받는다. 종목 주가는 네이버 증권의 수정주가(배당 제외), KOSPI와 종목 목록은 한국거래소,
관리종목은 KIND 자료다. 한 번 받은 자료는 그날 안에 다시 받지 않는다.
"""
import re
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import pandas as pd

CACHE = Path(__file__).resolve().parents[1] / "받은자료"
KST = timezone(timedelta(hours=9))
REFERENCE_BOND = "148070"       # 2번에서 기준으로 쓰는 국고채 10년 ETF (KIWOOM 국고채10년, 2011년 10월 상장)
CLOSE_TIME = time(18, 0)        # 이 시각이 지나야 그날의 종가를 쓴다
HISTORY = 11                    # 받아 둘 기간(년)
# 이름만으로 알 수 없는 KOSPI 상장 펀드
FUNDS = {"088980", "415640", "094800", "152550", "168490"}


class DataError(Exception):
    """화면에 그대로 보여 줄 수 있는 자료 오류"""


def last_day(now=None):
    """장이 끝난 가장 최근 날짜(휴장일은 받은 자료에서 저절로 걸러진다)"""
    now = now or datetime.now(KST)
    day = now.date() if now.time() >= CLOSE_TIME else now.date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return pd.Timestamp(day)


def special_kind(code, name):
    """1단계에서 다루지 않는 상품이면 그 종류를 돌려준다"""
    if "스팩" in name or "기업인수목적" in name:
        return "스팩"
    if "리츠" in name.replace("메리츠", ""):    # 메리츠금융지주 등은 리츠가 아니다
        return "리츠"
    if code in FUNDS:
        return "펀드"
    if re.search(r"\bETF\b|\bETN\b", name):
        return "ETF"
    return None


def _fdr():
    try:
        import FinanceDataReader as fdr
    except ImportError as e:
        raise DataError("주가를 받는 도구가 설치되지 않았습니다. '실행.bat'으로 다시 시작해 주세요.") from e
    return fdr


def _save(df, name, day):
    CACHE.mkdir(exist_ok=True)
    for old in CACHE.glob(f"{name}_*.csv"):
        old.unlink(missing_ok=True)
    df.to_csv(CACHE / f"{name}_{day:%Y%m%d}.csv", encoding="utf-8-sig")


def _saved(name, day):
    f = CACHE / f"{name}_{day:%Y%m%d}.csv"
    return f if f.exists() else None


def _read_prices(f):
    return pd.read_csv(f, index_col=0, parse_dates=True)


def _clean(df, day, columns):
    if df is None or df.empty:
        return pd.DataFrame(columns=columns)
    df = df[columns].apply(pd.to_numeric, errors="coerce")
    df.index = pd.to_datetime(df.index).normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[df.index <= day]
    return df[df["Close"] > 0]


def prices(code, force=False):
    """종목의 수정주가와 거래량"""
    day = last_day()
    if not force and (f := _saved(code, day)):
        return _read_prices(f)
    try:
        raw = _fdr().DataReader(f"NAVER:{code}", (day - pd.DateOffset(years=HISTORY)).strftime("%Y-%m-%d"),
                                day.strftime("%Y-%m-%d"))
    except DataError:
        raise
    except Exception as e:
        raise DataError(f"{code} 주가를 받지 못했습니다. 인터넷 연결을 확인하고 잠시 뒤 다시 시도해 주세요. ({type(e).__name__})") from e
    df = _clean(raw, day, ["Close", "Volume"])
    if not df.empty:
        _save(df, code, day)
    return df


def kospi(force=False):
    """KOSPI 지수의 종가. 한국거래소에서 받지 못하면 네이버 증권에서 받는다"""
    day = last_day()
    if not force and (f := _saved("KOSPI", day)):
        return _read_prices(f)["Close"]
    start, end = (day - pd.DateOffset(years=HISTORY)).strftime("%Y-%m-%d"), day.strftime("%Y-%m-%d")
    errors = []
    for source in ("KRX:KOSPI", "NAVER:KOSPI"):
        try:
            df = _clean(_fdr().DataReader(source, start, end), day, ["Close"])
            if len(df) > 200:
                _save(df, "KOSPI", day)
                return df["Close"]
            errors.append("자료 부족")
        except DataError:
            raise
        except Exception as e:
            errors.append(type(e).__name__)
    raise DataError(f"KOSPI 지수를 받지 못했습니다. 인터넷 연결을 확인하고 잠시 뒤 다시 시도해 주세요. ({', '.join(errors)})")


def _table(name, fetch):
    """(표, 안내). 받지 못하면 예전에 저장한 표를 쓴다"""
    day = pd.Timestamp(datetime.now(KST).date())
    f = _saved(name, day)
    note = None
    if not f:
        try:
            _save(fetch(), name, day)
            f = _saved(name, day)
        except DataError:
            raise
        except Exception as e:
            old = sorted(CACHE.glob(f"{name}_*.csv"))
            if not old:
                raise DataError(type(e).__name__) from e
            f = old[-1]
            note = f"{f.stem[-8:-4]}년 {f.stem[-4:-2]}월 {f.stem[-2:]}일에 받은 자료를 씁니다."
    return pd.read_csv(f, index_col=0, dtype=str), note


def listing():
    """KOSPI 종목 목록: 코드 -> 이름"""
    def fetch():
        df = _fdr().StockListing("KOSPI")
        if df is None or len(df) < 100:
            raise ValueError("empty")
        return pd.DataFrame(df)[["Code", "Name"]].astype(str)
    try:
        df, note = _table("종목목록", fetch)
    except DataError as e:
        raise DataError(f"KOSPI 종목 목록을 받지 못했습니다. 잠시 뒤 다시 시도해 주세요. ({e})") from e
    return dict(zip(df["Code"].str.zfill(6), df["Name"])), note


# ---------------------------------------------------------------- ETF 선별 (24번)
# 분류 번호는 종류가 분명한 상품이 속한 번호로 찾는다. 상품이 목록에 없을 때만 오른쪽 번호를 쓴다
ANCHORS = {"시장": ("069500", "1"), "업종": ("091160", "2"), "채권": (REFERENCE_BOND, "6")}
STOCK_ETF, BOND_ETF = "주식 ETF", "국고채 ETF"
_NOT_ETF = (                    # 이름에 들어 있으면 다루지 않는 말과 이유. 앞에 있는 것부터 확인한다
    (r"레버리지|인버스|2X|곱버스|ENHANCED", "레버리지·인버스 ETF"),
    (r"커버드콜|프리미엄|버퍼|타겟위클리|타겟데일리", "옵션을 함께 쓰는 ETF"),
    (r"미국|일본|중국(?!소비)|차이나|인도|유로|글로벌|선진국|신흥국|베트남|대만|나스닥|S&P|달러|엔화|\(H\)|\(UH\)", "해외 자산이나 환율과 관련된 ETF"),
    (r"혼합|TRF|TDF|TIF|자산배분|멀티에셋", "주식과 채권을 섞은 ETF"),
    (r"리츠|부동산", "리츠·부동산 ETF"),
    (r"코스닥|KOSDAQ|KQ", "코스닥 ETF"),
    (r"선물", "선물을 담은 ETF"),
)
MATURITIES = (1, 2, 3, 5, 10, 20, 30)


@dataclass(frozen=True)
class Etf:
    name: str
    kind: str | None            # 주식 ETF / 국고채 ETF / None(다루지 않음)
    years: int | None = None    # 국고채의 만기
    why: str = ""               # 다루지 않는 이유
    gap: float | None = None    # 괴리율. 시점이 맞는지 확인하지 못했으면 None

    @property
    def total(self):
        """배당을 다시 투자하는 TR 상품인지"""
        return self.kind == STOCK_ETF and bool(re.search(r"TR(?![A-Z])", self.name.upper()))


def classify(name, group):
    """ETF의 이름과 분류(시장 / 업종 / 채권 / 기타)로 다룰 수 있는지 정한다"""
    text = name.upper()
    for pattern, why in _NOT_ETF:
        if re.search(pattern, text):
            return Etf(name, None, why=why)
    if group in ("시장", "업종"):       # 시장포트폴리오가 KOSPI이므로 KOSPI 종목만 담은 상품으로 한정한다 (24번)
        if not re.search(r"코스피|KOSPI|(?<![0-9])200(?![0-9])", text):
            return Etf(name, None, why="KOSPI 종목만 담았는지 이름으로 알 수 없는 ETF")
        if "액티브" in text:
            return Etf(name, None, why="운용사가 다른 종목도 담을 수 있는 액티브 ETF")
        return Etf(name, STOCK_ETF)
    if group == "채권":
        if not re.search(r"국고채|국채", text):
            return Etf(name, None, why="국고채만 담은 것이 아닌 채권 ETF")
        if re.search(r"\d{2}-\d{2}|만기", text):
            return Etf(name, None, why="만기매칭형 ETF")
        found = re.findall(r"(\d+)\s*년", text)
        if len(found) != 1 or re.search(r"\d\s*[~-]\s*\d+\s*년", text) or int(found[0]) not in MATURITIES:
            return Etf(name, None, why="만기를 이름으로 확인할 수 없는 국고채 ETF")
        return Etf(name, BOND_ETF, int(found[0]))
    return Etf(name, None, why="국내 주식이나 국고채가 아닌 ETF")


def etf_groups(table):
    """분류 번호 -> 시장 / 업종 / 채권"""
    where = dict(zip(table["Symbol"], table["Category"]))
    return {where.get(code, usual): group for group, (code, usual) in ANCHORS.items()}


GAP_SHOW = 0.01         # 괴리율이 이보다 크면 알린다
GAP_CLOCK = 0.005       # KOSPI 200 ETF들의 괴리율 중간값이 이보다 크면 가격과 순자산가치의 시점이 다른 것으로 본다


def etf_table():
    """지금의 ETF 목록과 가격, 순자산가치"""
    df = pd.DataFrame(_fdr().StockListing("ETF/KR"))
    if len(df) < 100:
        raise ValueError("empty")
    for col in ("Price", "NAV"):        # 가격이 빠져도 목록은 쓸 수 있다
        if col not in df:
            df[col] = None
    return df[["Symbol", "Name", "Category", "Price", "NAV"]].astype(str)


def disparity(df):
    """(코드별 괴리율, KOSPI 200 ETF들의 중간값). 중간값을 구할 수 없으면 None"""
    price, nav = (pd.to_numeric(df[c], errors="coerce") for c in ("Price", "NAV"))
    ok = (price > 0) & (nav > 0)
    gap = pd.Series((price[ok] / nav[ok] - 1).values, index=df["Symbol"][ok].str.zfill(6))
    base = gap[df["Name"][ok].str.fullmatch(r"\S+ 200(TR)?").fillna(False).values]
    return gap, float(base.median()) if len(base) >= 3 else None


def etfs():
    """(코드 -> Etf, 안내). 받지 못하면 빈 목록"""
    try:
        df, note = _table("ETF시세", etf_table)      # 가격과 순자산가치가 없던 예전 표와 섞이지 않게 이름을 바꿨다
    except DataError as e:
        return {}, f"ETF 목록을 받지 못해 지금은 ETF를 고를 수 없습니다. ({e})"
    df["Symbol"] = df["Symbol"].str.zfill(6)
    groups = etf_groups(df)
    gap, middle = disparity(df)
    if note or middle is None or abs(middle) > GAP_CLOCK:       # 예전 자료이거나 시점이 다르면 표시하지 않는다
        gap = {}
    gap = dict(gap)
    return {code: replace(classify(name, groups.get(kind, "기타")), gap=gap.get(code))
            for code, name, kind in zip(df["Symbol"], df["Name"], df["Category"])}, note


def administrative():
    """관리종목 코드 묶음. 확인하지 못하면 None"""
    def fetch():
        df = _fdr().StockListing("KRX-ADMINISTRATIVE")
        return pd.DataFrame(df)[["Symbol", "Name"]].astype(str)
    try:
        df, note = _table("관리종목", fetch)
    except DataError:
        return None, None
    return set(df["Symbol"].str.zfill(6)), note


# ---------------------------------------------------------------- 국고채 금리 (한국은행 ECOS)
# 통계표 817Y002(시장금리, 일별)의 항목 번호. 받은 항목의 이름이 맞는지 다시 확인하고 쓴다
RATE_ITEMS = {1: "010190000", 2: "010195000", 3: "010200000", 5: "010200001", 10: "010210000", 20: "010220000", 30: "010230000"}


def rates():
    """(국고채 만기별 일별 금리 %, 안내)"""
    def fetch():
        day = pd.Timestamp(datetime.now(KST).date())
        start, out = (day - pd.DateOffset(years=HISTORY)).strftime("%Y-%m-%d"), {}
        for years, item in RATE_ITEMS.items():
            try:
                df = _fdr().DataReader(f"ECOS:817Y002/{item}", start, day.strftime("%Y-%m-%d"))
                col = next(c for c in df.columns if re.fullmatch(rf"국고채.*\({years}년\)", str(c).replace(" ", "")))
            except DataError:
                raise
            except Exception:
                if years == 1:      # 1년 금리는 과거 평가에도 쓰므로 꼭 있어야 한다
                    raise
                continue
            out[str(years)] = pd.to_numeric(df[col], errors="coerce")
        table = pd.DataFrame(out)
        if table["1"].notna().sum() < 200:
            raise ValueError("empty")
        return table.dropna(how="all").sort_index()
    try:
        df, note = _table("금리표", fetch)       # 만기를 늘리기 전에 저장한 표와 섞이지 않게 이름을 바꿨다
    except DataError as e:
        raise DataError(f"한국은행 ECOS에서 국고채 금리를 받지 못했습니다. ({e})") from e
    df = df.apply(pd.to_numeric, errors="coerce")
    df.index, df.columns = pd.to_datetime(df.index), [int(c) for c in df.columns]
    return df, note


def current_rate(df, horizon):
    """운용 기간에 맞는 현재 금리: (금리 %, 만기 설명, 기준일)

    같은 만기가 없으면 앞뒤 만기의 금리를 기간에 비례해 섞고, 1년보다 짧으면 가장 짧은 1년을 쓴다
    """
    have = [m for m in sorted(df.columns) if df[m].notna().any()]
    low = max([m for m in have if m <= horizon], default=have[0])
    high = min([m for m in have if m >= horizon], default=have[-1])
    both = df[[low, high]] if low != high else df[[low]]
    row = both.dropna().iloc[-1]
    if low == high:
        return float(row[low]), f"국고채 {low}년", row.name
    part = (horizon - low) / (high - low)
    return float(row[low] * (1 - part) + row[high] * part), f"국고채 {low}년과 {high}년의 중간", row.name


def bond_yield(df, years):
    """만기가 비슷한 국고채의 현재 금리 % (14번). 그 만기의 금리를 받지 못했으면 앞뒤 만기로 구하고, 그것도 없으면 None"""
    have = [m for m in df.columns if df[m].notna().any()]
    if not have or not min(have) <= years <= max(have):
        return None
    return current_rate(df, years)[0]


def average_rate(df, start, end):
    """분석 기간의 국고채 1년 금리 평균 %. 자료가 기간을 덮지 못하면 None"""
    one = df[1].dropna()
    part = one[start:end]
    if part.empty or one.index[0] > start + pd.Timedelta(days=10) or part.index[-1] < end - pd.Timedelta(days=14):
        return None
    return float(part.mean())
