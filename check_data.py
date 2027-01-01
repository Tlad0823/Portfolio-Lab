"""주가 자료 시험: 설계서 7번 규칙에 필요한 자료가 모두 나오는지 확인한다. '자료시험.bat'으로 실행한다"""
import sys
from datetime import datetime, time
from pathlib import Path
from time import sleep

import pandas as pd

from lab import calc, cleaning, data

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
lines, bad, detail, excluded = [], 0, [], []


def check(title, f):
    global bad
    try:
        ok, note = f()
    except Exception as e:      # 어떤 오류든 결과로 적는다
        ok, note = False, f"{type(e).__name__}: {e}"
    bad += not ok
    lines.append(f"[{'정상' if ok else '실패'}] {title}: {note}")
    print(lines[-1], flush=True)


keep = {}


def t_kospi():
    k = keep["k"] = data.kospi(force=True)
    year = len(k[k.index > k.index[-1] - pd.DateOffset(years=1)])
    return year > 230 and k.index[-1] >= data.last_day() - pd.Timedelta(days=7), \
        f"{k.index[0]:%Y-%m-%d} ~ {k.index[-1]:%Y-%m-%d}, 최근 1년 {year}거래일"


def t_price():
    d = keep["p"] = data.prices("005930", force=True)
    return len(d) > 2000 and (d["Volume"] > 0).mean() > .9, \
        f"삼성전자 {d.index[0]:%Y-%m-%d} ~ {d.index[-1]:%Y-%m-%d}, {len(d)}일, 마지막 종가 {d['Close'].iloc[-1]:,.0f}원"


def t_adjusted():
    # 삼성전자는 2018년 5월 4일에 50대 1로 액면분할했다. 반영되지 않았다면 하루에 -98%로 나온다
    r = keep["p"]["Close"]["2018-04-01":"2018-06-30"].pct_change().dropna()
    return len(r) > 40 and r.abs().max() < .3, f"2018년 액면분할 전후의 가장 큰 하루 변화 {r.abs().max():.1%}"


def t_halt():
    d = keep["p"]["2018-04-28":"2018-05-04"]
    n = int((d["Volume"] == 0).sum())
    return n > 0, f"2018년 액면분할로 거래가 정지된 날 중 거래량 0으로 표시된 날 {n}일 (자료에 있는 날 {len(d)}일)"


def t_listing():
    names, note = data.listing()
    keep["n"] = names
    return len(names) > 700 and names.get("005930") == "삼성전자" and "005935" in names, \
        f"{len(names)}종목, 우선주 포함 {'예' if '005935' in names else '아니요'}" + (f" ({note})" if note else "")


def t_first():
    d = data.prices("373220", force=True)       # LG에너지솔루션, 2022년 1월 27일 상장
    return str(d.index[0].date()) == "2022-01-27", f"LG에너지솔루션의 첫 주가 {d.index[0]:%Y-%m-%d} (실제 상장일 2022-01-27)"


def t_admin():
    a, note = data.administrative()
    if a is None:
        return False, "관리종목 목록을 받지 못함"
    return len(a) > 0, f"전체 {len(a)}종목, 그중 KOSPI {len(a & set(keep.get('n', {})))}종목" + (f" ({note})" if note else "")


def t_match():
    p = cleaning.prepare(keep["k"], {"005930": keep["p"], "000660": data.prices("000660", force=True)}, 3)
    return p.status == "ok", f"삼성전자·SK하이닉스와 KOSPI의 3년 자료: 수익률 {len(p.returns) if p.returns is not None else 0}개, 제외한 날 {len(p.excluded_days)}일"


def t_rates():
    df, note = data.rates()
    now, what, day = data.current_rate(df, 1)
    end = data.last_day()
    avg = data.average_rate(df, end - pd.DateOffset(years=3), end)
    keep["r"] = df
    ok = {1, 2, 3} <= set(df.columns) and avg is not None and 0 < now < 15 and day >= end - pd.Timedelta(days=14)
    return ok, f"받은 만기 {', '.join(f'{c}년' for c in df.columns)}, 현재 1년 {now:.2f}% ({day:%Y-%m-%d}), 최근 3년 평균 " + (
        "없음" if avg is None else f"{avg:.2f}%") + (f" ({note})" if note else "")


def t_long_rates():
    df = keep["r"]
    have = [m for m in (5, 10, 20, 30) if m in df and df[m].notna().sum() > 2000]
    text = ", ".join(f"{m}년 {df[m].dropna().iloc[-1]:.2f}%" for m in have)
    return 10 in have and 30 in have, f"현재 {text}" if have else "받지 못함"


def t_etfs():
    e, note = data.etfs()
    if not e:
        return False, note
    keep["e"] = e
    kinds = {k: {c: x for c, x in e.items() if x.kind == k} for k in (data.STOCK_ETF, data.BOND_ETF, None)}
    for k, v in kinds.items():
        out = detail if k else excluded
        out.append(f"\n[{k or '제외한 ETF'}] {len(v)}개")
        out.extend(f"{c} {x.name}" + (f" (만기 {x.years}년)" if x.years else f" / {x.why}" if x.why else "") + (" (배당을 다시 투자하는 TR)" if x.total else "")
                   for c, x in v.items())
    want = {"069500": data.STOCK_ETF, "091160": None, data.REFERENCE_BOND: data.BOND_ETF}
    miss = [c for c, k in want.items() if c not in e or e[c].kind != k]
    return not miss, (f"전체 {len(e)}개 중 쓸 수 있는 주식 ETF {len(kinds[data.STOCK_ETF])}개, 국고채 ETF {len(kinds[data.BOND_ETF])}개, 제외한 ETF {len(kinds[None])}개"
                      + (f". 잘못 고른 기준 상품: {', '.join(miss)}" if miss else ""))


def t_gap():
    """괴리율을 구할 수 있는지, 장중이면 가격과 순자산가치가 함께 움직이는지 확인한다"""
    old = data.etf_table()
    gap, middle = data.disparity(old)
    if middle is None:
        return False, "KOSPI 200 ETF의 가격이나 순자산가치가 없어 괴리율을 구하지 못함"
    use = [c for c, x in keep["e"].items() if x.kind and c in gap.index]
    far = [f"{keep['e'][c].name} {gap[c]:+.1%}" for c in use if abs(gap[c]) > data.GAP_SHOW]
    text = (f"KOSPI 200 ETF들의 괴리율 중간값 {middle:+.2%}, " + ("±0.5% 안이라 괴리율을 표시함" if abs(middle) <= data.GAP_CLOCK else "±0.5%를 넘어 오늘은 표시하지 않음")
            + f", ±1%를 넘는 ETF {len(far)}개" + (f"({', '.join(far[:5])})" if far else ""))
    now = datetime.now(data.KST)
    if now.weekday() >= 5 or not time(9, 5) <= now.time() <= time(15, 18):
        return True, text + ". 장이 열려 있지 않아 함께 움직이는지는 확인하지 못함"
    print("가격과 순자산가치가 함께 움직이는지 보려고 2분 동안 기다립니다.", flush=True)
    sleep(120)
    new = data.etf_table()
    base = [c for c, x in keep["e"].items() if x.kind == data.STOCK_ETF and "200" in x.name]
    moved = {col: sum(a[c] != b[c] for c in base if c in a and c in b)
             for col in ("Price", "NAV") for a, b in [(dict(zip(old["Symbol"], old[col])), dict(zip(new["Symbol"], new[col])))]}
    if not moved["Price"]:
        return True, text + ". 2분 동안 가격이 바뀌지 않아(휴장일) 함께 움직이는지는 확인하지 못함"
    return True, text + (f". 2분 동안 가격은 {moved['Price']}개, 순자산가치는 {moved['NAV']}개가 바뀜: "
                         + ("장중에도 같은 시점의 값" if moved["NAV"] else "장중에는 가격과 시점이 다를 수 있음"))


def _pair(code):
    p = cleaning.prepare(keep["k"], {code: data.prices(code, force=True)}, 3, {code})
    if p.status != "ok":
        raise ValueError(f"{code} 자료를 맞추지 못함 ({p.status}, {[x.reason for x in p.excluded]})")
    return p, p.returns[code]


def t_stock_etf():
    p, r = _pair("069500")
    rk = calc.risk(p.returns, p.market, {"069500": 1}, 0)
    return .85 < rk.beta < 1.2 and rk.unsys < .3 * rk.sd, f"KODEX 200의 3년 베타 {rk.beta:.2f}, 변동성 {rk.sd:.1%}, 비체계적 위험 {rk.unsys:.1%}"


def t_bonds():
    """금리 민감도가 만기에 맞게 나오는지, 이자가 가격에 남아 있는지 확인한다"""
    table, ok, out = keep["r"] / 100, True, []
    picks = {10: data.REFERENCE_BOND}
    for years in (3, 30):       # 이름에 액티브나 스트립이 없는 상품을 먼저 쓴다
        found = sorted(((c, x) for c, x in keep["e"].items() if x.years == years), key=lambda v: (("액티브" in v[1].name) + ("스트립" in v[1].name), v[0]))
        if found:
            picks[years] = found[0][0]
    for years, code in sorted(picks.items()):
        try:
            p, r = _pair(code)
        except Exception as e:
            out.append(f"{keep['e'][code].name}: {e}")
            ok = ok and years != 10
            continue
        g = calc.rate_factor(table, p.market, p.start)
        if g is None:
            return False, "국고채 3년·10년·30년 금리의 날짜가 주가와 맞지 않음"
        now = data.bond_yield(keep["r"], years) / 100
        rk = calc.risk(p.returns, p.market, {code: 1}, 0, g, {code: now})
        gamma = calc.rate_gamma(r, g)
        y = table[list(calc.CURVE)].reindex(p.market.index.union(table.index)).ffill()
        effect = y.loc[p.market.index].diff().fillna(0) @ gamma
        b = r.cov(p.market) / p.market.var() - effect.cov(p.market) / p.market.var()
        own = (r - b * p.market - effect).mean() * calc.DAYS        # 금리와 KOSPI의 효과를 뺀 연 수익률
        drops, rest = calc.payout_days(r, p.market, g, now), calc.unexplained(r, p.market, g)
        level = table[years].dropna()[p.start:p.end].mean()
        out.append(f"{keep['e'][code].name}: 금리 1%p에 {rk.gamma:+.1f}%(3년 {gamma[0]:+.1f}, 10년 {gamma[1]:+.1f}, 30년 {gamma[2]:+.1f}), "
                   f"변동성 {rk.sd:.1%} 중 금리 위험 {rk.rate:.1%}, 금리 효과를 뺀 연 수익률 {own:.1%}(평균 금리 {level:.1%}), "
                   f"설명되지 않는 가장 큰 하락 {rest.min():+.2%}({rest.idxmin():%Y-%m-%d}), 분배로 보이는 급락(기준 {-now / 2:.2%}) "
                   + (", ".join(f"{d:%Y-%m-%d} {v:+.1%}" for d, v in drops[:5]) or "없음"))
        if years == 10:
            ok = -11 < rk.gamma < -5
    return ok, " / ".join(out)


print("주가와 금리, ETF 자료를 시험합니다. 1~4분 정도 걸릴 수 있습니다.\n")
for title, f in (("KOSPI 지수", t_kospi), ("종목 주가와 거래량", t_price), ("수정주가", t_adjusted), ("거래정지 표시", t_halt),
                 ("종목 목록", t_listing), ("상장일 확인", t_first), ("관리종목", t_admin), ("날짜 맞추기", t_match), ("국고채 금리", t_rates), ("국고채 5~30년 금리", t_long_rates),
                 ("ETF 목록과 선별", t_etfs), ("주식 ETF", t_stock_etf), ("국고채 ETF의 금리 위험", t_bonds), ("괴리율", t_gap)):
    check(title, f)
end = "모두 정상입니다." if not bad else f"{bad}개 항목이 실패했습니다. 이 화면의 글이나 '자료시험결과.txt'를 Claude에게 보내 주세요."
print("\n" + end)
Path(__file__).with_name("자료시험결과.txt").write_text("\n".join([*lines, "", end, *detail]), encoding="utf-8-sig")
if excluded:
    Path(__file__).with_name("제외한ETF.txt").write_text("\n".join(excluded).strip(), encoding="utf-8-sig")
    print("쓸 수 있는 ETF는 '자료시험결과.txt'에, 제외한 ETF와 이유는 '제외한ETF.txt'에 저장했습니다.")
