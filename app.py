"""포트폴리오 실험실 1단계 화면. 실행: streamlit run app.py"""
import time
import inspect
from html import escape

import pandas as pd
import streamlit as st

from lab import backtest, calc, charts, cleaning, data, live, saved
from lab.calc import HARD, Criteria
from lab.judge import judge, mixed_text
from lab.words import josa, pct, pct_short, period, signed_pp, won

st.set_page_config(page_title="포트폴리오 실험실", page_icon="🧪", layout="wide")
ss = st.session_state
MONEY_MAX = saved.MONEY_MAX
PICKS, WATCH = ("pick", "pick_etf", "pick_bond"), ("watch_pick", "watch_etf", "watch_bond")      # 주식, 주식 ETF, 국고채 ETF를 고르는 칸

COMMON = ("이 결과는 과거 변동성과 시장위험프리미엄 {low}~{high} 가정에 따른 계산이며, 수익을 보장하거나 매매를 권하지 않습니다. "
          "실제 손실은 표시된 금액보다 클 수 있습니다.")
TERMS = {
    "변동성": "수익률이 평균에서 얼마나 크게 흔들리는지를 나타내는 연 단위 표준편차입니다.",
    "베타": "KOSPI가 1% 움직일 때 평균적으로 몇 % 움직이는지를 나타냅니다.",
    "체계적": "시장 전체나 금리가 움직여서 생기는 위험입니다. 종목을 나누어도 없어지지 않습니다.",
    "비체계적": "그 종목에만 있는 이유로 생기는 위험입니다. 서로 다르게 움직이는 종목으로 나누면 줄어듭니다.",
    "기여율": "포트폴리오 전체 위험 중 이 종목이 차지하는 몫입니다. 모두 더하면 100%입니다.",
    "목표": "투자자가 1년에 얻고 싶다고 입력한 수익률입니다.",
    "알파": "진 위험(베타)에 맞는 수익률보다 얼마나 더 벌었는지를 나타냅니다. 지난 성과이며 미래 전망에는 쓰지 않습니다.",
}
st.markdown("""<style>
.block-container{padding-top:2.2rem;max-width:1320px}
.verdict{border-left:6px solid var(--c);background:var(--b);padding:1rem 1.2rem;border-radius:6px;margin:.2rem 0 .8rem;line-height:1.65}
.verdict .t{font-size:1.25rem;font-weight:700;color:var(--c)}
.verdict .p{margin-top:.45rem}.verdict ul{margin:.2rem 0 0;padding-left:1.3rem}
.verdict .g{margin-top:.5rem;font-weight:600}
.good{--c:#1c6b45;--b:#eaf5ee}.warn{--c:#8a5a00;--b:#fdf5e2}.bad{--c:#a23325;--b:#fcedea}
.bar{display:flex;height:30px;border-radius:5px;overflow:hidden;font-size:.85rem;font-weight:600;color:#fff;margin-bottom:.5rem}
.bar div{display:flex;align-items:center;justify-content:center;white-space:nowrap;overflow:hidden}
.head b{font-size:1.75rem;margin-right:.9rem}.head span{color:#5b6765}
.st-key-live_base{position:sticky;top:3.6rem}
.foot{color:#5b6765;font-size:.86rem;border-top:1px solid #dde4e2;margin-top:2rem;padding-top:.8rem}
</style>""", unsafe_allow_html=True)


# ================================================================ 자료
def load_kospi():
    return data.kospi()


def load_prices(codes):
    out, bar = {}, None
    for i, c in enumerate(codes):
        if len(codes) > 1:
            bar = bar or st.progress(0.0)
            bar.progress(i / len(codes), f"주가를 확인하는 중: {name(c)}")
        out[c] = data.prices(c)
    if bar:
        bar.empty()
    return out


def refetcher():
    """프로그램을 켠 동안 종목마다 한 번만 다시 받는다"""
    def fetch(code):
        done = ss.setdefault("refetched", set())
        if code in done:
            return None
        done.add(code)
        try:
            return data.prices(code, force=True)
        except data.DataError:
            return None
    return fetch


def load_names():
    names, note = data.listing()
    admin, _ = data.administrative()
    etfs, etf_note = data.etfs()
    return {**names, **{c: e.name for c, e in etfs.items()}}, admin, etfs, " ".join(x for x in (note, etf_note) if x)


def is_bond(code):
    return code in ETFS and ETFS[code].kind == data.BOND_ETF


def name(code):
    return NAMES.get(code, code)


def why_not(code):
    """다루지 않는 종목이나 ETF이면 그 이유"""
    return (ETFS[code].why or None) if code in ETFS else data.special_kind(code, name(code))


def by_kind(codes):
    """종목을 고르는 칸에 맞게 나눈다: 주식, 주식 ETF, 국고채 ETF. 다루지 않는 ETF는 이유를 알릴 수 있도록 맨 아래에 둔다"""
    stock, etf, bond = [], [], []
    for c in codes:
        (stock if c not in ETFS else bond if is_bond(c) or ETFS[c].kind is None and "채" in name(c) else etf).append(c)
    return stock, sorted(etf, key=lambda c: ETFS[c].kind is None), sorted(bond, key=lambda c: (ETFS[c].kind is None, ETFS[c].years or 0))


# ================================================================ 1~3번 기준 입력
AUTO, MANUAL = "한국은행 ECOS에서 자동으로", "직접 입력"


def rate_table(s):
    """만기별 국고채 금리: (표, 안내, 오류). 금리 위험을 계산하는 데도 쓰므로, 금리를 직접 입력할 때도 받아 본다"""
    try:
        failed = ss.get("rate_fail")        # 실패하면 5분 동안은 다시 요청하지 않는다
        if failed and time.time() - failed[0] < 300:
            raise data.DataError(failed[1])
        with s, st.spinner("국고채 금리를 확인하는 중입니다."):
            table, note = data.rates()
    except data.DataError as e:
        if not failed or time.time() - failed[0] >= 300:
            ss.rate_fail = (time.time(), str(e))
        return None, None, str(e)
    return table, note, None


def auto_rates(s):
    """운용 기간과 분석 기간에 맞는 금리를 받아 표시한다. 받지 못하면 직접 입력으로 넘어간다"""
    table, note, error = rate_table(s)
    ss.table, ss.rates = table, None
    if ss.rate_mode != AUTO:
        return None
    if error:
        s.warning(f"{error} 아래에 직접 입력해 주세요.")
        return None
    ss.rates = table
    now, what, day = data.current_rate(table, ss.horizon)
    end = data.last_day()
    avg = data.average_rate(table, end - pd.DateOffset(years=ss.years), end)
    s.markdown(f"미래 전망용 **{now:.2f}%**")
    s.caption(f"{what}, {day:%Y-%m-%d} 기준" + (". 1년보다 짧은 국고채 금리가 없어 1년 금리를 씁니다." if ss.horizon < 1 else ""))
    s.markdown("과거 평가용 " + (f"**{avg:.2f}%**" if avg is not None else "자료 부족"))
    s.caption(f"최근 {ss.years}년의 국고채 1년 금리 평균")
    if note:
        s.caption("받지 못해 예전 자료를 씁니다: " + note)
    ss.auto_note = f"{what} {now:.2f}%, {day:%Y-%m-%d} 기준, 한국은행 ECOS"
    return now


def criteria():
    s = st.sidebar
    s.header("기준 입력")
    for k, v in dict(horizon=1.0, years=3, mrp=8.0, mrp_low=6.0).items():
        ss.setdefault(k, v)
    # 투자자가 직접 정하는 값이므로 처음에는 비워 둔다
    s.number_input("목표 수익률 (연 %)", 0.0, 100.0, value=None, step=0.5, format="%.1f", key="target", placeholder="예: 8", help=TERMS["목표"])
    s.number_input("허용 변동성 (연 표준편차 %)", 1.0, 100.0, value=None, step=1.0, format="%.1f", key="limit", placeholder="예: 25",
                   help="이 정도까지 흔들리는 것은 감당하겠다고 정한 값입니다. 아래에 손실 금액으로 바꾼 예시가 나옵니다.")
    loss_box = s.empty()
    s.number_input("운용 기간 (년)", 0.5, 3.0, step=0.5, format="%.1f", key="horizon", help="앞으로 투자할 기간입니다. 최대 3년입니다.")
    s.selectbox("분석 기간", cleaning.YEARS, key="years", format_func=lambda y: f"최근 {y}년",
                help="위험을 계산할 때 쓰는 과거 주가의 기간입니다.")
    s.subheader("국고채 금리")
    ss.setdefault("rate_mode", AUTO)
    s.radio("금리를 넣는 방법", [AUTO, MANUAL], key="rate_mode", label_visibility="collapsed")
    rf = auto_rates(s)
    if rf is None:
        s.number_input("미래 전망용 (%)", 0.0, 30.0, value=None, step=0.1, format="%.2f", key="rf", placeholder="예: 3.7",
                       help="운용 기간과 만기가 같은 국고채의 현재 금리입니다. 꼭 입력해야 합니다.")
        s.number_input("과거 평가용 (%)", 0.0, 30.0, value=None, step=0.1, format="%.2f", key="rf_past", placeholder="비워 두어도 됩니다",
                       help="분석 기간 동안의 국고채 1년 금리 평균입니다. 비워 두면 무위험 대비 초과수익률과 알파는 계산하지 않습니다.")
        s.text_input("금리의 기준일과 출처", key="rf_note", placeholder="예: 2026-12-30, 한국은행 ECOS")
        rf = ss.rf
    global BOND_BOX
    BOND_BOX = s.container()
    with s.expander("시장위험프리미엄 가정"):
        st.number_input("기본 (%)", 4.0, 12.0, step=0.5, format="%.2f", key="mrp")
        st.number_input("보수적 (%)", 4.0, 12.0, step=0.5, format="%.2f", key="mrp_low")
        st.caption("기본 8%의 근거는 한국공인회계사회의 2026년 전문가 설문(864명, 8.167%)입니다. "
                   "측정 방법에 따라 3.84~12.74%까지 달라집니다.")
    if ss.mrp_low > ss.mrp:
        s.error("보수적 가정은 기본 가정보다 높을 수 없습니다.")
        return None, loss_box
    if rf is None or ss.target is None or ss.limit is None:
        return None, loss_box
    return Criteria(ss.target / 100, ss.limit / 100, ss.horizon, rf / 100, ss.mrp / 100, ss.mrp_low / 100), loss_box


def rate_moves(p):
    """금리 위험을 계산할 국고채 3년·10년·30년 금리의 하루 변화 (25번). 받지 못했으면 None"""
    return calc.rate_factor(None if ss.table is None else ss.table / 100, p.market, p.start)


def bond_yields(codes):
    """국고채 ETF의 코드 -> 만기가 비슷한 국고채의 현재 금리(소수). 직접 입력해야 하는데 비어 있으면 None"""
    out, empty = {}, []
    for years in sorted({ETFS[c].years for c in codes if is_bond(c)}):
        y = None if ss.table is None else data.bond_yield(ss.table, years)
        if y is None:
            if years not in ASKED:
                ASKED[years] = BOND_BOX.number_input(f"국고채 {years}년 금리 (%)", 0.0, 30.0, value=None, step=0.1, format="%.2f", key=f"bond_{years}",
                                                     placeholder="예: 4.0", help="국고채 ETF의 기대수익률로 씁니다. 가장 최근의 금리를 넣어 주세요.")
            y = ASKED[years]
        if y is None:
            empty.append(f"{years}년")
        out |= {c: None if y is None else y / 100 for c in codes if is_bond(c) and ETFS[c].years == years}
    if empty:
        st.warning(f"왼쪽에서 **국고채 {', '.join(empty)} 금리**를 입력하면 계산할 수 있습니다.")
        return None
    return out


def reference_bond():
    """국고채를 섞은 최소 변동성에 쓰는 국고채 10년 ETF (2번). 자료가 없으면 None"""
    y = None if ss.table is None else data.bond_yield(ss.table, 10)
    if y is None:
        return None
    key = (ss.years, str(k_end.date()), y)
    if ss.get("reference", (None,))[0] != key:
        bond = None
        try:
            code = data.REFERENCE_BOND
            p = cleaning.prepare(k, {code: data.prices(code)}, ss.years, {code})
            if p.status == "ok":
                x = p.returns[code]
                bond = calc.Bond(y / 100, float(x.std() * calc.DAYS ** .5), float(x.corr(p.market)))
        except data.DataError:
            pass
        ss.reference = (key, bond)
    return ss.reference[1]


def show_feasibility(c, sm):
    st.caption("**실현 가능성**은 종목을 고르기 전에, 왼쪽에 입력한 목표 수익률과 허용 변동성이 **서로 맞는 조합인지** 미리 확인하는 것입니다.")
    low, high = calc.min_vol(c, sm, c.mrp_low), calc.min_vol(c, sm, c.mrp)
    result = calc.feasibility(c, sm)
    need = pct(low) if low == high else f"{pct(high)}~{pct(low)}"
    text = f"목표 수익률 {pct_short(c.target)}에 필요한 최소 변동성은 **{need}**, 허용 변동성은 {pct_short(c.limit)}입니다."
    if result == "가능":
        st.success(f"**실현 가능성: 가능.** {text}")
    elif result == "가정에 따라 다름":
        st.warning(f"**실현 가능성: 가정에 따라 다름.** {text} 보수적으로 보면 허용 변동성을 넘어야 합니다.")
    else:
        st.error(f"**실현 가능성: 주식과 현금만으로는 어려움.** 주식과 현금만으로 구성하면, {text} {mixed_text(c, sm, BOND)}처음에 입력한 목표 수익률을 더 낮게 다시 정하거나, "
                 "허용 변동성을 더 높게 다시 정하는 방법이 있습니다.")
    if c.target <= c.rf:
        st.info(f"이 목표 수익률({pct_short(c.target)})은 국고채 수익률({pct_short(c.rf)})보다 높지 않아, "
                "주식 없이도 기대할 수 있는 수준입니다. 포트폴리오 분석은 계속할 수 있습니다.")


# ================================================================ 7번 자료 정리
def explain_feasibility(c, sm):
    with st.expander("실현 가능성은 어떻게 판단하나요?"):
        st.markdown(f"""
수익률을 더 바라면 위험도 더 져야 합니다. 그래서 **"목표 수익률을 기대하려면 적어도 얼마나 흔들리는 것을 받아들여야 하는가"** 를 먼저 계산하고,
그 값(필요한 최소 변동성)을 투자자가 정한 허용 변동성과 비교합니다.

- **필요한 최소 변동성** = (목표 수익률 {pct_short(c.target)} − 국고채 금리 {pct_short(c.rf)}) ÷ 시장위험프리미엄 × KOSPI 변동성 {pct(sm)}
- 시장위험프리미엄은 확실하지 않으므로 보수적 {pct_short(c.mrp_low)}와 기본 {pct_short(c.mrp)}로 두 번 계산합니다.

| 결과 | 뜻 |
| --- | --- |
| **가능** | 보수적으로 보아도 허용 변동성 안에서 목표 수익률을 기대할 수 있음 |
| **가정에 따라 다름** | 기본 가정에서만 가능하고, 보수적으로 보면 허용 변동성을 넘어야 함 |
| **주식과 현금만으로는 어려움** | 기본 가정에서도 허용 변동성을 넘어야 함. 목표 수익률이나 허용 변동성을 다시 정하거나 국고채를 섞는 방법이 있음 |

위의 값은 **주식과 현금만으로** 구성할 때를 계산한 것입니다. 이것만으로 어려우면 국고채 10년 ETF를 섞어 필요한 변동성을 얼마나 낮출 수 있는지도 계산합니다.
목표 수익률을 맞추는 조합 가운데 변동성이 가장 낮은 경우이며, 0.1%p 이상 낮아질 때만 알립니다.

**'가능'이 지금 고른 종목이 좋다는 뜻은 아닙니다.** 비체계적 위험이 전혀 없는 가장 유리한 경우를 가정한 값이라, 실제 종목은 이보다 더 많이 흔들립니다.
고른 종목이 기준에 맞는지는 종목과 금액을 넣은 뒤 나오는 '적합 여부 판정'에서 확인합니다.
""")


def drop_codes(codes, why):
    ss.drop.update({c: why for c in codes})


def set_years(y):
    ss.years = y


def cancel(where):
    """종목을 다시 고르게 한다"""
    if where == "base":
        for key in PICKS:
            ss[key] = []
    else:
        new_exp()


def resolve(codes, amounts, where):
    """자료를 정리하고, 투자자가 정해야 할 일이 있으면 묻는다. 계산할 수 있으면 결과를 돌려준다"""
    use = [c for c in codes if c not in ss.drop]
    if not use:
        st.warning("계산할 종목이 없습니다. 종목을 다시 골라 주세요.")
        return None
    p = cleaning.prepare(load_kospi(), load_prices(use), ss.years, ss.accept, refetcher())
    for x in p.excluded:
        st.warning(f"**{escape(name(x.code))}** 종목은 분석에서 뺐습니다. 이유: {x.reason}. {x.guide}")
        ask_held(x.code, amounts, where)
    for code, why in ss.drop.items():
        if code in codes:
            st.info(f"**{escape(name(code))}** 종목은 직접 뺐습니다. 이유: {why}")
            ask_held(code, amounts, where)
    if p.status == "empty":
        st.error("남은 종목이 없어 계산하지 않았습니다. 종목을 다시 골라 주세요.")
    elif p.status == "kospi":
        st.error(f"KOSPI 자료가 한도({p.limit_days}일)보다 많이 빠져 있어 종목을 빼도 해결되지 않습니다. "
                 "분석 기간을 바꾸거나 나중에 다시 시도해 주세요.")
    elif p.status == "limit":
        st.error(f"자료가 없어 제외한 날이 {len(p.excluded_days)}일로, 한도 {p.limit_days}일을 넘었습니다. 아래 종목을 빼면 계산할 수 있습니다.")
        rows = [("현재", "–", "–", f"{len(p.excluded_days)}일 (한도 {p.limit_days}일)")]
        rows += [(str(i), name(c), f"{n}일", f"{left}일, " + ("계산 가능" if left <= p.limit_days else "아직 초과"))
                 for i, (c, n, left) in enumerate(p.plan, 1)]
        st.table(pd.DataFrame(rows, columns=["순서", "종목", "빠진 날", "빼고 나면 남는 제외일"]).set_index("순서"))
        a, b, d = st.columns(3)
        a.button("표시된 종목을 모두 빼고 계속", key=f"{where}_dropall", on_click=drop_codes,
                 args=([c for c, _, _ in p.plan], "자료가 없는 날이 많음"), type="primary")
        with b.popover("분석 기간 바꾸기"):
            for y in cleaning.YEARS:
                if y != ss.years:
                    st.button(f"최근 {y}년", key=f"{where}_y{y}", on_click=set_years, args=(y,))
        d.button("취소하고 종목 다시 고르기", key=f"{where}_cancel", on_click=cancel, args=(where,))
    elif p.status == "outlier":
        st.error("하루 가격제한폭(±30%)으로 설명되지 않는 수익률이 있습니다. 자료 오류인지 실제 움직임인지 확인해 주세요.")
        st.table(pd.DataFrame([(name(o.code), f"{o.date:%Y-%m-%d}", f"{o.value:+.1%}", f"{o.span}거래일") for o in p.outliers],
                              columns=["종목", "날짜", "수익률", "며칠 치인지"]).set_index("종목"))
        for code in dict.fromkeys(o.code for o in p.outliers):
            a, b = st.columns(2)
            a.button(f"{name(code)}: 실제 움직임이므로 그대로 계산", key=f"{where}_ok_{code}", on_click=ss.accept.add, args=(code,))
            b.button(f"{name(code)}: 오류로 보여 종목을 빼기", key=f"{where}_no_{code}", on_click=drop_codes,
                     args=([code], "확인되지 않는 수익률이 있음"))
    return p if p.status == "ok" else None


def ask_held(code, amounts, where):
    if amounts.get(code, 0) > 0:
        ss.held[code] = st.checkbox(f"{name(code)}: 이미 보유하고 있는 종목입니다", value=ss.held.get(code, False),
                                    key=f"{where}_held_{code}")
        if not ss.held[code]:
            st.caption(f"이 종목에 넣으려던 {won(amounts[code])}은 결과에 포함하지 않았습니다. 다른 종목이나 현금에 다시 배분해 주세요.")


def show_unanalyzed(p, amounts, cash):
    gone = {c: a for c, a in amounts.items() if a > 0 and c not in p.codes and ss.held.get(c)}
    if gone:
        rest = sum(amounts[c] for c in p.codes if c in amounts) + cash
        who = ", ".join(name(c) for c in gone)
        st.warning(f"보유 금액 {won(rest + sum(gone.values()))} 중 {won(sum(gone.values()))}({who})은 분석하지 못했습니다. "
                   f"아래 결과는 나머지 {won(rest)}만의 위험이며, 전체 위험은 이보다 클 수 있습니다.")


def show_admin(codes):
    if ADMIN is None:
        st.caption("관리종목 여부를 확인하지 못했습니다. 한국거래소 KIND에서 직접 확인해 주세요.")
        return
    bad = [name(c) for c in codes if c in ADMIN]
    if bad:
        st.warning(f"**관리종목이 포함되어 있습니다: {', '.join(bad)}** 상장폐지나 거래정지 가능성이 있는 종목입니다. "
                   "이런 위험은 과거 주가로 계산한 변동성에 충분히 반영되지 않아, 실제 손실이 표시된 금액보다 훨씬 클 수 있습니다.")


def show_record(p):
    text = f"실제 분석 기간: {p.start:%Y-%m-%d} ~ {p.end:%Y-%m-%d} (수익률 {len(p.returns)}개)"
    if p.shortened_by:
        who = ", ".join(name(c) for c in p.shortened_by)
        st.info(f"{josa(who, '이가')} 상장한 기간에 맞춰 분석 기간이 {ss.years}년에서 {period(p.years)}로 줄었습니다.")
    if p.accepted:
        st.warning("확인이 필요한 수익률이 포함됨: " +
                   ", ".join(f"{name(o.code)} {o.date:%Y-%m-%d} {o.value:+.1%}" for o in p.accepted))
    with st.expander(f"자료 처리 기록 · {text} · 제외한 날 {len(p.excluded_days)}일"):
        if not p.excluded_days:
            st.write("제외한 날이 없습니다.")
        else:
            rows = [(f"{d:%Y-%m-%d}", ", ".join(w if isinstance(w, str) else f"{name(w[0])}: {w[1]}" for w in why))
                    for d, why in p.excluded_days.items()]
            st.table(pd.DataFrame(rows, columns=["날짜", "이유"]).set_index("날짜"))
        st.caption(f"제외할 수 있는 한도는 {p.limit_days}일입니다. 주가는 액면분할과 증자를 반영하고 배당은 뺀 값입니다.")
    if ss.years == 1 or p.years < 1.5:
        st.caption("분석 기간이 1년 정도이면 변동성의 추정 오차가 약 4.5%라서, 경계에 가까운 판정은 달라질 수 있습니다.")


def past_rate(p, where):
    """실제 분석 기간의 국고채 1년 금리 평균. 자동이 아니고 기간이 줄었다면 다시 입력받는다"""
    if ss.rates is not None:
        v = data.average_rate(ss.rates, p.start, p.end)
        if v is not None:
            st.caption(f"과거 평가용 금리: {p.start:%Y-%m-%d}부터 {p.end:%Y-%m-%d}까지의 국고채 1년 금리 평균 {v:.2f}% (한국은행 ECOS)")
            return v / 100
    if not p.shortened_by:
        return None if ss.rf_past is None else ss.rf_past / 100
    key = f"{p.start:%Y%m%d}"
    saved = ss.rf_periods.get(key)
    v = st.number_input(f"줄어든 분석 기간({p.start:%Y-%m-%d} ~ {p.end:%Y-%m-%d})의 국고채 1년 금리 평균 (%)", 0.0, 30.0,
                        value=saved, step=0.1, key=f"{where}_rfp_{key}", placeholder="입력하면 무위험 대비 초과수익률과 알파를 계산합니다")
    ss.rf_periods[key] = v
    return None if v is None else v / 100


# ================================================================ 결과 화면
class Result:
    def __init__(self, p, amounts, cash, c, rf_past, yields):
        self.p, self.c = p, c
        self.amounts = {k: v for k, v in amounts.items() if v > 0 and k in p.codes}
        self.risk = calc.risk(p.returns, p.market, self.amounts, cash, rate_moves(p), yields)
        self.past = calc.past(p.returns, p.market, self.risk, rf_past)
        self.low = calc.outlook(self.risk, c, c.mrp_low)
        self.high = calc.outlook(self.risk, c, c.mrp)
        self.points = (calc.past_years(p.returns, self.risk, rf_past, p.start), calc.future_years(self.risk, c, p.end))
        self.verdict = judge(self.risk, c, NAMES, BOND)
        self.verdict.body = self.verdict.body.replace("{p_target}", about(self.low.p_target))


def about(x):
    return f"약 {x * 100:.0f}%"


# ---------------------------------------------------------------- 금액 입력과 움직이는 그래프
def from_graph(key, prefix, cash_key):
    """그래프 옆의 칸에 넣은 금액을 받는다"""
    x = ss.get(key)
    if not x:
        return
    ss[f"seen_{key}"] = x["id"]
    for code, a in x["amounts"].items():
        ss[f"{prefix}{code}"] = min(MONEY_MAX, max(0, int(a)))
    if cash_key:
        ss[cash_key] = min(MONEY_MAX, max(0, int(x["cash"])))


def show_graph(key, p, amounts, cash, c, rf_past, yields, prefix, cash_key, before=None, total=None, reserved=0):
    """before: 바꾸기 전의 (금액, 현금), total: 그대로 두어야 하는 총 금액, reserved: 분석하지 못해 입력 칸에 없는 금액"""
    codes = [x for x in p.codes if x in amounts or before and x in before[0]]
    m = live.model(p, codes, c, rf_past, yields, NAMES)
    m |= dict(amounts=[amounts.get(x, 0) for x in codes], cash=cash, seen=ss.get(f"seen_{key}", 0), fixed=total is not None, total=total, reserved=reserved,
              before=before and dict(amounts=[before[0].get(x, 0) for x in codes], cash=before[1]))
    live.graph(m, key, lambda: from_graph(key, prefix, cash_key))


def chart_notes(series, c):
    table = charts.table({who: r.points for who, r in series.items()})
    now = next(iter(series.values())).points[0][-1]
    st.caption("실선은 이 비중으로 들고 있었다고 볼 때의 실제 결과이고, 점선은 가정에 따른 값이며 예측이 아닙니다. "
               "빨간 실선은 입력한 목표 수익률과 허용 변동성입니다. 과거 수익률은 판정에 쓰지 않습니다.")
    st.caption(f"연도는 기준일부터 1년씩 나눈 기간이 주로 속한 해입니다. '{now.label}'의 기간은 {now.start:%Y-%m-%d}부터 {now.end:%Y-%m-%d}까지입니다. "
               f"수익률의 점선은 보수적 {pct_short(c.mrp_low)} 가정"
               + (f"이고, 점 위의 세로선은 기본 {pct_short(c.mrp)} 가정까지의 범위입니다. " if len(series) == 1 else "입니다. ")
               + "앞으로의 값은 해마다 같은 가정을 쓰므로 평평하고, 과거와 앞으로를 잇는 부분은 그 사이의 변화를 뜻하지 않습니다.")
    with st.expander("그래프의 숫자 보기"):
        st.dataframe(pd.DataFrame({"구성": table["구성"], "때": table["때"], "구간": table["구간"], "기간": table["기간"],
                                   "수익률": [pct(a) if pd.isna(b) else f"{pct(a)} ~ {pct(b)}" for a, b in zip(table["수익률"], table["수익률 (기본 가정)"])],
                                   "변동성": [pct(v) for v in table["변동성"]]}), hide_index=True, width="stretch", height="content")


def show_verdict(v, label=""):
    st.markdown(f'<div class="verdict {v.tone}"><div class="t">{label}{escape(v.title)}</div>'
                f'<b>{escape(v.headline)}</b> {escape(v.body)}<div class="g">{escape(v.gap)}</div></div>', unsafe_allow_html=True)


def summary_lines(r, before=None):
    """세 줄 요약 (16번). 누르면 뜻이 나온다"""
    def line(f):
        now = f"**{f(r)}**"
        return f"{f(before)} → {now}" if before else now
    t = pct_short(r.c.target)
    span = period(r.c.horizon)
    with st.expander(f"목표 수익률({t})을 달성할 확률: {line(lambda x: about(x.low.p_target))}"):
        st.write(f"{span} 뒤의 수익률이 연 {t} 이상일 확률입니다. 기대수익률이 목표 수익률과 비슷하면 절반 정도가 됩니다.")
    with st.expander(f"국고채에 넣는 것(국고채 수익률)보다 나을 확률: {line(lambda x: about(x.low.p_rf))}"):
        st.write("위험을 진 보람이 있을 확률입니다. 현금을 섞어도 값이 변하지 않아, 위험을 얼마나 효율적으로 썼는지 비교할 수 있습니다.")
    with st.expander(f"하위 5%의 평균 손실: {line(lambda x: '약 ' + won(x.low.es))}"):
        st.write(f"결과가 가장 나쁜 5%에 속한다면, 평균 약 {won(r.low.es)}을 잃습니다.")


def outlook_table(r):
    a, b = r.low, r.high
    rows = [("하위 5% 금액", won(a.low), won(b.low)), ("중간값", won(a.mid), won(b.mid)), ("상위 5% 금액", won(a.high), won(b.high)),
            ("하위 5%의 평균 손실", won(a.es), won(b.es)), ("국고채보다 나을 확률", pct(a.p_rf), pct(b.p_rf)),
            ("목표 수익률 이상일 확률", pct(a.p_target), pct(b.p_target)), ("원금 손실 확률", pct(a.p_loss), pct(b.p_loss)),
            ("변동성 2배: 하위 5% 금액", won(a.stress_low), won(b.stress_low)),
            ("변동성 2배: 원금 손실 확률", pct(a.stress_loss), pct(b.stress_loss))]
    return pd.DataFrame(rows, columns=["표시할 값", f"보수적 {pct_short(r.c.mrp_low)} 가정", f"기본 {pct_short(r.c.mrp)} 가정"]).set_index("표시할 값")


def span_text(r):
    return f"{pct(r.low.expected)} ~ {pct(r.high.expected)}"


def noise_text(ps):
    if ps.alpha is None:
        return "과거 평가용 국고채 금리 필요"
    return f"{signed_pp(ps.alpha)} (추정 오차 약 ±{ps.alpha_se * 100:.1f}%p)"


def show_total(*results):
    """배당을 다시 투자하는 TR ETF는 과거 수익률의 기준이 다르다고 알린다 (24번)"""
    codes = dict.fromkeys(a.code for r in results for a in r.risk.assets if a.code in ETFS and ETFS[a.code].total)
    if codes:
        st.info(f"**{escape(', '.join(name(c) for c in codes))}**: 배당을 다시 투자하는 TR ETF라서 과거 수익률에 배당이 들어 있습니다. "
                "배당을 뺀 KOSPI나 다른 종목과 비교하면 과거 수익률과 알파가 높게 나올 수 있습니다.")


def show_past(r):
    ps = r.past
    st.subheader("1. 과거 평가 (참고용)")
    st.caption("이 비중으로 들고 있었다면 어땠을까? 과거의 결과이며 판정에는 쓰지 않습니다.")
    a, b, c, d = st.columns(4)
    a.metric("포트폴리오 연 수익률", pct(ps.rp), help="하루 수익률의 평균에 245를 곱한 값입니다. 비중이 기간 내내 일정했다고 가정합니다.")
    b.metric("시장 대비", signed_pp(ps.vs_market), help=f"같은 기간 KOSPI 수익률은 {pct(ps.rm)}입니다.")
    c.metric("무위험 대비", "–" if ps.vs_rf is None else signed_pp(ps.vs_rf), help="국고채보다 얼마나 더 벌었는지입니다.")
    d.metric("알파", "–" if ps.alpha is None else signed_pp(ps.alpha), help=TERMS["알파"])
    if ps.alpha is None:
        st.caption("과거 평가용 국고채 금리가 있으면 무위험 대비 초과수익률과 알파를 계산합니다."
                   + (" 지금은 현금의 이자를 0으로 보았습니다." if r.risk.cash_w > 0 else ""))
    else:
        st.caption(f"알파 {noise_text(ps)}. " + ("알파가 추정 오차의 2배보다 작아 우연과 구분하기 어렵습니다. " if ps.alpha_is_noise else "")
                   + f"참고: 연복리수익률 {pct(ps.cagr)}")
    show_total(r)
    if any(a.code in ETFS for a in r.risk.assets):
        st.caption("ETF가 나누어 준 분배금은 과거 수익률에 들어 있지 않을 수 있습니다." + (
            " 국고채 ETF는 수익의 많은 부분이 이자라서 실제보다 낮게 나올 수 있고, 알파에는 금리가 변한 효과도 섞여 있습니다." if r.risk.bond_w else ""))


def asset_table(r):
    v, shown = r.verdict, r.risk.bond_w > 0 and r.risk.split
    return pd.DataFrame([{"종목": name(a.code), "비중": a.w * 100, "베타": a.beta, "위험 기여율": a.share * 100,
                          "표시": v.flags.get(a.code, "–")} | ({"금리가 1%p 오르면": a.gamma} if shown else {}) for a in r.risk.assets]
                        + ([{"종목": "현금", "비중": r.risk.cash_w * 100, "베타": 0.0, "위험 기여율": 0.0, "표시": "–"} | ({"금리가 1%p 오르면": 0.0} if shown else {})]
                           if r.risk.cash_w > 0 else []))[["종목", "비중", "베타", *(["금리가 1%p 오르면"] if shown else []), "위험 기여율", "표시"]]


TABLE = {"표시": st.column_config.TextColumn(width="large"),
         "금리가 1%p 오르면": st.column_config.NumberColumn(format="%+.1f%%", help="3년·10년·30년 국고채 금리가 모두 1%p 오를 때 가격이 평균적으로 몇 % 움직이는지입니다. KOSPI와 함께 움직인 부분은 뺐습니다. 개별 종목에서는 몇 % 정도의 값이 우연히 나올 수도 있습니다."),
         "비중": st.column_config.NumberColumn(format="%.1f%%"),
         "베타": st.column_config.NumberColumn(format="%.2f", help=TERMS["베타"]),
         "위험 기여율": st.column_config.NumberColumn(format="%.1f%%", help=TERMS["기여율"])}


def risk_bar(rk):
    parts = [("체계적", rk.mkt, "#1f5f5b")] if not rk.split else [("주식시장", rk.mkt, "#1f5f5b"), ("금리", rk.rate, "#3f78b3")]
    parts.append(("비체계적", rk.unsys, "#b5651d"))
    var = sum(x ** 2 for _, x, _ in parts) or 1.0
    parts = [(who, x ** 2 / var * 100, color) for who, x, color in parts]
    st.markdown('<div class="bar">' + "".join(f'<div style="width:{v:.1f}%;background:{color}">{f"{who} {v:.0f}%" if v > 16 else ""}</div>'
                                              for who, v, color in parts) + "</div>", unsafe_allow_html=True)
    if not rk.split:
        st.caption(f"전체 위험을 나눈 비중(분산 기준): 체계적 위험 {parts[0][1]:.0f}%, 비체계적 위험 {parts[1][1]:.0f}%. 두 위험은 제곱해서 더해야 전체 위험이 됩니다."
                   + (" **금리 자료가 없어 금리 위험을 구분하지 못했습니다.** 국고채 ETF의 금리 위험이 비체계적 위험에 들어 있습니다." if rk.bond_w else ""))
    else:
        st.caption(f"전체 위험을 나눈 비중(분산 기준): 체계적 위험 {parts[0][1] + parts[1][1]:.0f}%(주식시장 {parts[0][1]:.0f}%, 금리 {parts[1][1]:.0f}%), "
                   f"비체계적 위험 {parts[2][1]:.0f}%. 위험은 제곱해서 더해야 전체 위험이 됩니다.")


def show_risk(r):
    rk = r.risk
    st.subheader("2. 위험 분석")
    st.caption("위험이 얼마나 크고, 어디서 오는가? 과거 주가로 계산한 값이며, 앞으로도 비슷하다고 가정합니다.")
    a, b, c, d = st.columns(4)
    a.metric("변동성(표준편차)", pct(rk.sd), help=TERMS["변동성"])
    b.metric("베타", f"{rk.beta:.2f}", help=TERMS["베타"])
    c.metric("체계적 위험", pct(rk.sys), help=TERMS["체계적"] + ("" if not rk.split else f" 주식시장 위험 {pct(rk.mkt)}와 금리 위험 {pct(rk.rate)}를 제곱해서 더한 값입니다."))
    d.metric("비체계적 위험", pct(rk.unsys), help=TERMS["비체계적"])
    risk_bar(rk)
    st.dataframe(asset_table(r), hide_index=True, width="stretch", column_config=TABLE)
    if rk.assets:
        top = max(rk.assets, key=lambda x: x.share)
        st.write(f"{josa(name(top.code), '은는')} 투자금의 {top.w * 100:.0f}%지만 전체 위험의 {top.share * 100:.0f}%를 차지합니다."
                 if top.share > top.w + 0.005 else
                 f"위험을 가장 많이 차지하는 종목은 {name(top.code)}입니다. 투자금의 {top.w * 100:.0f}%, 전체 위험의 {top.share * 100:.0f}%입니다.")
    with st.expander("자세히 보기: 위험별 기여율과 종목을 혼자 가졌을 때의 위험"):
        if not rk.split:
            columns = {"체계적 위험 기여율": "share_sys", "비체계적 위험 기여율": "share_unsys", "표준편차": "sd", "체계적 위험": "sys", "비체계적 위험": "unsys"}
        else:
            columns = {"주식시장 위험 기여율": "share_mkt", "금리 위험 기여율": "share_rate", "비체계적 위험 기여율": "share_unsys",
                       "표준편차": "sd", "체계적 위험": "sys", "그중 금리 위험": "rate", "비체계적 위험": "unsys"}
        st.dataframe(pd.DataFrame([{"종목": name(x.code)} | {k: getattr(x, v) * 100 for k, v in columns.items()} for x in rk.assets]),
                     hide_index=True, width="stretch", column_config={k: st.column_config.NumberColumn(format="%.1f%%") for k in columns})
        if any(x.share_mkt < -5e-4 or x.share_rate < -5e-4 for x in rk.assets):
            st.caption("기여율이 음수이면 다른 종목과 반대로 움직여 그 위험을 줄여 준다는 뜻입니다.")
        for x in rk.assets:
            st.caption(f"{name(x.code)}: 시장이 1% 움직일 때 평균적으로 {x.beta:.1f}% 움직임")


def show_outlook(r):
    st.subheader("3. 앞으로의 전망")
    st.caption(f"앞으로 목표 수익률을 기대할 수 있는가? {period(r.c.horizon)} 뒤를 가정에 따라 계산한 값이며 예측이 아닙니다.")
    summary_lines(r)
    st.markdown("#### 가정에 따른 전망")
    a, b = st.columns(2)
    a.metric("기대수익률 (연)", span_text(r), help="주식과 주식 ETF는 국고채 금리에 베타 × 시장위험프리미엄을 더하고, 국고채 ETF는 만기가 비슷한 국고채의 현재 금리를 씁니다. 보수적 가정과 기본 가정으로 두 번 계산합니다.")
    b.metric("변동성(표준편차)", pct(r.risk.sd), help=TERMS["변동성"])
    table = outlook_table(r)
    st.dataframe(table.iloc[:, [0]], width="stretch", height="content")
    st.caption("하위 5% 금액은 이보다 더 줄어들 가능성이 약 5%라는 뜻이며, 손실의 한계가 아닙니다.")
    with st.expander("자세히 보기: 기본 가정으로 계산한 결과"):
        st.dataframe(table, width="stretch", height="content")
    st.markdown("#### 적합 여부 판정")
    v = r.verdict
    show_verdict(v)
    if v.number == "①":
        return
    st.caption(f"위험: {v.risk} · 수익률: {v.ret} · 목표 수익률에 도달할 확률 {about(r.low.p_target)}")
    if v.path in ("가", "나", "다"):
        with st.expander("진단에 쓴 값"):
            rows = [("위험 기준 (허용 변동성의 95%)", pct(r.c.limit * .95, 2)), ("현재 변동성", pct(r.risk.sd, 2)),
                    ("현재 베타", f"{r.risk.beta:.2f}")]
            if r.risk.split:
                rows += [("현재 주식시장 위험", pct(r.risk.mkt, 2)), ("현재 금리 위험", pct(r.risk.rate, 2))]
            if v.beta_need is not None:
                rows.append(("주식에 필요한 베타 (전체 투자 금액 기준)" if r.risk.bond_w else "목표 수익률에 필요한 베타", f"{v.beta_need:.2f} 이상"))
            if v.source == "주식시장 위험" and v.beta_max is not None:
                rows.append(("위험 기준에 맞는 베타", f"{v.beta_max:.2f} 이하"))
            if v.unsys_max is not None:
                rows += [("현재 비체계적 위험", pct(r.risk.unsys, 2)), ("허용되는 비체계적 위험", pct(v.unsys_max, 2) + " 이하")]
            st.table(pd.DataFrame(rows, columns=["항목", "값"]).set_index("항목"))


def show_limits():
    with st.expander("가정과 한계"):
        st.markdown("""
- **과거 변동성:** 앞으로의 변동성, 베타, 상관계수가 분석 기간과 비슷하다고 가정합니다. 급락장에서는 종목들이 함께 떨어져 실제 위험이 더 클 수 있습니다.
- **CAPM과 알파 0:** 기대수익률은 베타로만 정해집니다. 현실에서 베타가 높은 종목이 반드시 더 높은 수익을 주는 것은 아닙니다.
- **국고채 ETF의 기대수익률:** 만기가 비슷한 국고채의 현재 금리가 그대로 유지된다고 가정합니다. 금리가 오르면 손실이 나고, 내리면 더 벌 수 있습니다.
- **금리 위험:** 국고채 3년·10년·30년 금리로 계산합니다. 이 세 금리로 설명되지 않는 부분은 비체계적 위험에 남습니다.
- **ETF:** 상품 이름과 분류로 고르며, 담긴 종목을 하나씩 확인하지는 않습니다. 분배금이 가격에서 빠지면 과거 수익률이 낮게 나옵니다.
- **배당 차이:** 과거 수익률은 배당을 뺀 값이고 시장위험프리미엄은 배당을 포함한 개념입니다. 둘을 직접 비교하지 않습니다.
- **만기 차이:** 시장위험프리미엄은 보통 국고채 10년 금리를 기준으로 논의되지만, 여기서는 운용 기간과 같은 만기의 금리에 더합니다.
- **처음 정한 기준:** ±5% 경계, 1.2배 표시, 제외일 1%, 거래정지 5거래일은 이론값이 아니라 처음 정한 기준입니다. 변동성 2배는 과거 검증에서 실제 변동성이 전망의 1.95배까지 커진 결과를 보고 정했습니다.
- **정규분포:** 확률과 금액은 정규분포를 가정하고 복리 효과를 뺀 근사값입니다. 기간이 길수록 오차가 커집니다.
""")


# ================================================================ 전후 비교 (20번)
def compare(title, note, rows):
    st.subheader(title)
    st.caption(note)
    st.dataframe(pd.DataFrame(rows, columns=["항목", "바꾸기 전", "바꾼 뒤", "변화"]).set_index("항목"), width="stretch")


def show_compare(a, b):
    """a: 바꾸기 전, b: 바꾼 뒤"""
    def rate(label, f, d=2):
        return label, pct(f(a), d), pct(f(b), d), signed_pp(f(b) - f(a), d)

    def money(label, f):
        x = round(f(b)) - round(f(a))
        return label, won(f(a)), won(f(b)), ("+" if x > 0 else "") + won(x)

    rows = [rate("포트폴리오 연 수익률", lambda r: r.past.rp), ("시장 대비", signed_pp(a.past.vs_market), signed_pp(b.past.vs_market),
                                                signed_pp(b.past.vs_market - a.past.vs_market))]
    if a.past.alpha is not None:
        rows += [("무위험 대비", signed_pp(a.past.vs_rf), signed_pp(b.past.vs_rf), signed_pp(b.past.vs_rf - a.past.vs_rf)),
                 ("알파", noise_text(a.past), noise_text(b.past), signed_pp(b.past.alpha - a.past.alpha))]
    compare("1. 과거 평가 (참고용)", "과거의 결과이며 판정에는 쓰지 않습니다.", rows)
    show_total(a, b)

    rows = [rate("변동성(표준편차)", lambda r: r.risk.sd),
            ("베타", f"{a.risk.beta:.2f}", f"{b.risk.beta:.2f}", f"{b.risk.beta - a.risk.beta:+.2f}"),
            rate("체계적 위험", lambda r: r.risk.sys), rate("비체계적 위험", lambda r: r.risk.unsys)]
    if a.risk.split and (a.risk.bond_w or b.risk.bond_w):
        rows[3:3] = [rate("그중 주식시장 위험", lambda r: r.risk.mkt), rate("그중 금리 위험", lambda r: r.risk.rate)]
    compare("2. 위험 분석", "과거 주가로 계산한 값이며, 앞으로도 비슷하다고 가정합니다.", rows)
    old, new = ({x.code: x for x in r.risk.assets} for r in (a, b))
    table = [{"종목": name(k), "비중 (전)": old[k].w * 100 if k in old else 0.0, "비중 (후)": new[k].w * 100 if k in new else 0.0,
              "위험 기여율 (전)": old[k].share * 100 if k in old else 0.0, "위험 기여율 (후)": new[k].share * 100 if k in new else 0.0,
              "표시 (후)": b.verdict.flags.get(k, "–")} for k in dict.fromkeys([*old, *new])]
    if a.risk.cash_w or b.risk.cash_w:
        table.append({"종목": "현금", "비중 (전)": a.risk.cash_w * 100, "비중 (후)": b.risk.cash_w * 100,
                      "위험 기여율 (전)": 0.0, "위험 기여율 (후)": 0.0, "표시 (후)": "–"})
    st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch",
                 column_config={k: st.column_config.NumberColumn(format="%.1f%%") for k in table[0] if "(" in k and "표시" not in k})

    st.subheader("3. 앞으로의 전망")
    st.caption(f"{period(b.c.horizon)} 뒤를 가정에 따라 계산한 값이며 예측이 아닙니다.")
    summary_lines(b, a)
    rows = [("기대수익률 (연)", span_text(a), span_text(b), signed_pp(b.low.expected - a.low.expected, 1) + " (보수적)"),
            ("총 투자 금액", won(a.risk.w0), won(b.risk.w0), won(b.risk.w0 - a.risk.w0)),
            money("하위 5% 금액", lambda r: r.low.low), money("중간값", lambda r: r.low.mid), money("상위 5% 금액", lambda r: r.low.high),
            money("하위 5%의 평균 손실", lambda r: r.low.es), rate("원금 손실 확률", lambda r: r.low.p_loss, 1),
            money("변동성 2배: 하위 5% 금액", lambda r: r.low.stress_low),
            rate("변동성 2배: 원금 손실 확률", lambda r: r.low.stress_loss, 1)]
    st.dataframe(pd.DataFrame(rows, columns=["항목", "바꾸기 전", "바꾼 뒤", "변화"]).set_index("항목"), width="stretch")
    if round(a.risk.w0) != round(b.risk.w0):
        st.caption("총 투자 금액이 달라졌으므로 금액의 변화에는 새로 넣거나 뺀 돈의 효과도 들어 있습니다. 위험의 변화는 비율로 비교해 주세요.")
    st.markdown("#### 적합 여부 판정")
    show_verdict(a.verdict, "바꾸기 전: ")
    show_verdict(b.verdict, "바꾼 뒤: ")
    if b.verdict.number != "①":
        st.caption(f"위험: {a.verdict.risk} → {b.verdict.risk} · 수익률: {a.verdict.ret} → {b.verdict.ret} · "
                   f"목표 수익률에 도달할 확률 {about(a.low.p_target)} → {about(b.low.p_target)}")


# ================================================================ 과거 검증 (22번)
def times(x):
    return f"{x:.2f}배"


def ym(d):
    return f"{d.year}년 {d.month}월"


def show_backtest(t):
    d, y = t.daily["포트폴리오"], t.yearly["포트폴리오"]
    kd, ky = t.daily["KOSPI"], t.yearly["KOSPI"]
    if t.late:
        who = ", ".join(name(c) for c in t.late)
        st.info(f"{who}의 상장일이나 긴 거래정지 때문에, 검증을 {ym(t.start)}부터 시작했습니다.")
    if t.outliers:
        st.warning("확인이 필요한 수익률이 포함되어 있습니다. 자료 오류라면 검증 결과도 달라집니다: "
                   + ", ".join(f"{name(o.code)} {o.date:%Y-%m-%d} {o.value:+.1%}" for o in t.outliers[:5]) + (" 등" if len(t.outliers) > 5 else ""))

    # 결론: 횟수와 손실의 크기가 모두 맞을 때만 초록색을 쓴다
    tone, title = backtest.headline(d)
    lines = [f"전망이 맞다면 하위 5% 경계를 벗어난 날은 {d.low}~{d.high}일이어야 합니다. 실제로는 {d.n:,}일 중 <b>{d.hits}일({pct(d.hits / d.n)})</b>이었습니다."]
    if d.hits:
        lines.append(f"벗어난 날의 평균 손실은 {pct(d.loss, 2)}로, 전망치 {pct(d.expected, 2)}의 <b>{times(d.loss_ratio)}</b>입니다.")
    rough = [e for e in t.events if e.n and e.hits / e.n >= 0.1]
    if rough:       # 전체로는 맞아도 폭락 때의 한계를 결론에 함께 적는다
        lines.append(("다만 " if tone != "bad" else "") + "특별한 사건이 있을 때는 훨씬 자주 벗어났습니다.<ul>"
                     + "".join(f"<li>{escape(e.name)}: {e.n}일 중 {e.hits}일 ({pct(e.hits / e.n, 0)})</li>" for e in rough) + "</ul>")
    a, b = y.vol.worst
    gap = f"1년 뒤의 실제 변동성은 전망의 {y.vol.low:.2f}~{times(y.vol.high)}였고, 가장 크게 빗나간 때는 {ym(a)}부터 1년입니다."
    st.markdown(f'<div class="verdict {tone}"><div class="t">{escape(title)}</div>' + "".join(f'<div class="p">{x}</div>' for x in lines)
                + f'<div class="g">{escape(gap)}</div></div>', unsafe_allow_html=True)
    st.caption(f"검증한 시기: {t.start:%Y-%m-%d} ~ {t.end:%Y-%m-%d}. 각 시점의 전망에는 그날까지의 앞선 3년 자료만 썼습니다.")

    st.subheader("1. 하루 전망")
    st.caption("매일 다음 날의 하위 5% 경계를 계산하고, 실제 수익률이 그보다 낮았던 날을 셉니다. 전망이 맞다면 약 5%여야 합니다.")
    st.dataframe(pd.DataFrame([(who, f"{x.n:,}일", f"{x.hits}일 ({pct(x.hits / x.n)})", f"{x.low}~{x.high}일", x.result, pct(x.loss, 2), pct(x.expected, 2), times(x.loss_ratio))
                               for who, x in (("포트폴리오", d), ("KOSPI", kd))],
                              columns=["대상", "검증한 날", "벗어난 날", "정상 범위", "횟수의 결과", "벗어난 날의 평균 손실", "전망한 평균 손실", "실제 ÷ 전망"]).set_index("대상"), width="stretch")
    st.markdown("**해마다 벗어난 날의 비율** (포트폴리오)")
    st.altair_chart(charts.hit_rates(t.by_year), width="stretch", key="hit_rates")
    st.caption("빨간 선은 5%입니다. 한 해에 몰려 있다면, 전체로는 맞더라도 위험이 갑자기 커지는 시기에는 전망이 늦게 따라간다는 뜻입니다.")

    st.subheader("2. 1년 전망")
    st.caption("매달 말, 앞선 3년의 변동성이 다음 1년에도 이어졌는지 확인합니다. 이 프로그램의 판정과 확률은 모두 이 가정 위에 있습니다.")
    rows = [("포트폴리오 변동성", y.vol), ("KOSPI 변동성", ky.vol), ("상대적인 변동성 (포트폴리오 ÷ KOSPI)", y.rel)]
    st.markdown("아래 숫자는 모두 **실제 ÷ 전망**이며, 1에 가까울수록 정확합니다.")
    st.dataframe(pd.DataFrame([(k, times(x.low), times(x.mid), times(x.high), f"{x.n}번 중 {x.near}번") for k, x in rows],
                              columns=["실제 ÷ 전망", "가장 작은 값", "중간값", "가장 큰 값", "0.8~1.2배에 든 횟수"]).set_index("실제 ÷ 전망"), width="stretch")
    ahead, real = y.relative_values
    st.markdown(f"상대적인 변동성의 중간값: 전망 **{times(ahead)}**, 실제 **{times(real)}**")
    st.markdown("**전망한 변동성과 1년 뒤의 실제 변동성** (포트폴리오)")
    st.altair_chart(charts.vol_history(y.table), width="stretch", key="vol_history")
    st.caption("가로축은 전망한 시점이고, 실제 변동성은 그때부터 1년 동안의 값입니다.")
    st.markdown(f"- **변동성의 크기:** 1보다 크면 실제로는 전망보다 더 흔들렸다는 뜻입니다.\n"
                f"- **상대적인 변동성:** 포트폴리오의 변동성을 KOSPI의 변동성으로 나눈 값입니다. 시장보다 얼마나 더 흔들리는지를 뜻합니다. 변동성의 크기가 빗나가도 이 값을 맞혔다면, 구성끼리 비교한 결과는 비교적 믿을 만합니다.\n"
                f"- **손실:** 1년 뒤의 결과가 하위 5% 금액보다 나빴던 때는 {y.n}번 중 **{y.worse}번**입니다.")
    st.caption(f"{y.n}번을 비교했지만 기간이 대부분 겹쳐, 서로 독립적인 기간은 {y.periods}개 정도입니다. 그래서 1년 전망은 맞았는지 판정하지 않고 범위만 보여 줍니다. "
               "기대수익률도 같은 이유로 검증하지 않습니다.")

    st.subheader("3. 특별한 사건")
    st.caption("KOSPI가 최근 1년 최고점보다 20% 이상 떨어진 시기를 자동으로 찾았습니다.")
    if t.events:
        st.dataframe(pd.DataFrame([(e.name, f"{e.peak:%Y-%m-%d} ~ {e.trough:%Y-%m-%d}", pct(e.kospi), pct(e.actual), pct(e.forecast),
                                    "넘음" if e.actual < e.forecast else "넘지 않음", f"{e.n}일 중 {e.hits}일 ({pct(e.hits / e.n)})") for e in t.events],
                                  columns=["사건", "최고점 ~ 최저점", "KOSPI", "포트폴리오", "직전에 전망한 하위 5%", "전망한 손실을", "벗어난 날"]).set_index("사건"),
                     width="stretch")
        st.caption("'직전에 전망한 하위 5%'는 최고점에서 계산한 1년 뒤의 수익률입니다. 최고점부터 최저점까지의 기간은 1년과 다르므로 참고로만 비교합니다.")
    else:
        st.write("검증한 시기 안에는 해당하는 하락이 없었습니다.")
    if t.skipped_events:
        st.caption(f"첫 전망 시점({t.start:%Y-%m-%d})보다 먼저 시작된 하락 {t.skipped_events}건은 뺐습니다.")

    with st.expander("과거 검증의 한계"):
        st.markdown("""
- **살아남은 종목:** 지금 보유한 종목으로 과거를 검증하므로, 그사이 상장폐지된 종목은 빠져 있습니다. 실제보다 결과가 좋게 나올 수 있습니다.
- **적은 자료:** 약 11년의 자료에는 큰 사건이 몇 번뿐입니다. 다음 사건이 이만큼에서 그친다는 뜻이 아닙니다.
- **비중 고정:** 지금의 비중을 과거 내내 유지했다고 가정합니다.
- **배당:** 실제 수익률에는 배당이 들어 있지 않습니다.
- **처음 정한 기준:** 20% 하락, 10% 안쪽 회복, 0.8~1.2배는 이론값이 아니라 처음 정한 기준입니다.
""")


# ================================================================ 23번 구성 저장
CRITERIA = ("target", "limit", "horizon", "years", "mrp", "mrp_low")


def snapshot():
    """지금 화면에 입력된 구성과 기준"""
    stocks = [{"code": c, "name": name(c), "amount": int(ss.get(f"amt_{c}") or 0)} for key in PICKS for c in ss.get(key, [])]
    x = {"date": f"{pd.Timestamp.now():%Y-%m-%d}", "stocks": [s for s in stocks if s["amount"] > 0], "cash": int(ss.get("cash") or 0),
         "criteria": {k: ss[k] for k in CRITERIA}, "rate_mode": saved.AUTO if ss.rate_mode == AUTO else saved.MANUAL}
    if ss.rates is None:        # 직접 입력한 금리가 있어야 불러와서 바로 계산할 수 있다
        x |= {"rf": ss.get("rf"), "rf_past": ss.get("rf_past"), "rf_note": ss.get("rf_note") or ""}
        bonds = {str(m): ss[f"bond_{m}"] for m in data.MATURITIES if ss.get(f"bond_{m}") is not None}
        if bonds:
            x["bond_yields"] = bonds
    return x


def same(a, b):
    """저장한 뒤 바꾼 내용이 없는지 비교한다"""
    keys = ["cash", "criteria", "rate_mode"] + (["rf", "rf_past", "rf_note", "bond_yields"] if a["rate_mode"] == saved.MANUAL else [])
    money = lambda x: {s["code"]: s["amount"] for s in x["stocks"]}
    return money(a) == money(b) and all(a.get(k) == b.get(k) for k in keys)


def save_now(over=None):
    """저장하기 단추. over: 덮어쓰기로 한 이름"""
    ss.ask_save = None
    title, x = over or (ss.get("save_name") or "").strip(), snapshot()
    if not title:
        ss.save_msg = ("warning", "구성의 이름을 입력해 주세요.")
    elif not x["stocks"]:
        ss.save_msg = ("warning", "종목과 금액을 넣은 뒤에 저장할 수 있습니다.")
    else:
        try:
            if not over and title in saved.read():
                ss.ask_save = title
                return
            saved.put(title, x)
            ss.current, ss.saved_pick = (title, x), title
            ss.save_msg = ("success", f"'{title}' 구성을 저장했습니다.")
        except saved.SaveError as e:
            ss.save_msg = ("error", str(e))


def cannot_load(stocks):
    """저장한 종목 중 지금은 불러올 수 없는 것: 코드 -> 이유"""
    why = {s["code"]: why_not(s["code"]) if s["code"] in NAMES else "지금의 종목 목록에 없음" for s in stocks}
    return {c: x for c, x in why.items() if x}


def load_saved(title, x, gone):
    """저장한 구성을 화면에 넣는다. gone: 불러올 수 없는 종목의 코드 -> 이유"""
    left = [s for s in x["stocks"] if s["code"] not in gone]
    for s in left:
        ss[f"amt_{s['code']}"] = s["amount"]
    for key, codes in zip(PICKS, by_kind(s["code"] for s in left)):
        ss[key] = codes
    for key in WATCH:
        ss[key] = []
    ss.cash = x["cash"]
    for k in CRITERIA:
        ss[k] = x["criteria"][k]
    ss.rate_mode = AUTO if x["rate_mode"] == saved.AUTO else MANUAL
    if x.get("rf") is not None:
        ss.rf, ss.rf_past, ss.rf_note = x["rf"], x.get("rf_past"), x["rf_note"]
    for m, v in x.get("bond_yields", {}).items():
        ss[f"bond_{m}"] = v
    # 앞의 구성에서 내린 결정과 실험은 이어받지 않는다
    ss.drop, ss.accept, ss.held = {}, set(), {}
    for k in [k for k in ss if k in ("base", "exp") or str(k).startswith("base_held_")]:
        del ss[k]
    ss.current, ss.save_name, ss.ask_save, ss.ask_delete = (title, {**x, "stocks": left}), title, None, None
    if gone:
        lost = [s for s in x["stocks"] if s["code"] in gone]
        ss.save_msg = ("warning", "불러오지 못한 종목이 있습니다: " + ", ".join(f"{s['name']} {won(s['amount'])}({gone[s['code']]})" for s in lost)
                       + (f". 모두 {won(sum(s['amount'] for s in lost))}이 빠졌으며," if len(lost) > 1 else ".") + " 나머지만 불러왔습니다. 저장한 구성은 그대로 남아 있습니다.")


def delete_saved(title):
    ss.ask_delete = None
    try:
        saved.remove(title)
        ss.pop("saved_pick", None)
        if (ss.get("current") or [None])[0] == title:
            ss.current = None
        ss.save_msg = ("success", f"'{title}' 구성을 지웠습니다.")
    except saved.SaveError as e:
        ss.save_msg = ("error", str(e))


def ask(key, value):
    ss[key] = value


def show_message():
    if msg := ss.pop("save_msg", None):
        getattr(st, msg[0])(escape(msg[1], quote=False))


def show_saved():
    """저장한 구성을 골라 불러오거나 지운다"""
    try:
        items = saved.read()
    except saved.SaveError as e:
        st.error(str(e))
        return
    if not items:
        return
    if ss.get("saved_pick") not in items:
        ss.pop("saved_pick", None)
    title = st.selectbox("저장한 구성", list(items), key="saved_pick", format_func=lambda n: f"{n} ({items[n]['date']} 저장)" if n in items else n)
    x = items[title]
    a, b = st.columns(2)
    a.button("불러오기", key="load_saved", on_click=load_saved, args=(title, x, cannot_load(x["stocks"])),
             width="stretch")
    b.button("지우기", key="delete_saved", on_click=ask, args=("ask_delete", title), width="stretch")
    if ss.get("ask_delete") == title:
        st.warning(f"'{escape(title)}' 구성을 지울까요? 지우면 되돌릴 수 없습니다.")
        a, b = st.columns(2)
        a.button("지웁니다", key="delete_yes", on_click=delete_saved, args=(title,), width="stretch")
        b.button("취소", key="delete_no", on_click=ask, args=("ask_delete", None), width="stretch")


def show_save():
    """지금의 구성에 이름을 붙여 저장한다"""
    st.text_input("이 구성의 이름", key="save_name", max_chars=saved.NAME_MAX, placeholder="예: 반도체 중심")
    st.button("저장하기", key="save", on_click=save_now, width="stretch",
              help=f"종목과 금액, 현금, 왼쪽의 기준을 이 컴퓨터에만 저장합니다. 저장하는 곳: {saved.FILE.parent}")
    title = (ss.save_name or "").strip()
    if ss.get("ask_save") and ss.ask_save == title:
        st.warning(f"'{escape(title)}' 구성이 이미 있습니다. 지금의 구성으로 덮어쓸까요?")
        a, b = st.columns(2)
        a.button("덮어쓰기", key="save_yes", on_click=save_now, args=(title,), width="stretch")
        b.button("취소", key="save_no", on_click=ask, args=("ask_save", None), width="stretch")
    show_message()
    if ss.get("current"):
        title, x = ss.current
        if not same(x, snapshot()):
            st.caption(f"'{escape(title)}'에서 바꾼 내용이 있습니다. 남기려면 다시 저장해 주세요.")
        else:
            st.caption(f"지금 화면은 {x['date']}에 저장한 '{escape(title)}' 구성입니다. " +
                       ("지금의 주가와 금리로 계산하므로" if x["rate_mode"] == saved.AUTO else
                        "금리는 저장할 때 직접 입력한 값이고 주가는 지금의 자료이므로") + " 저장한 날과 결과가 다를 수 있습니다.")


# ================================================================ 화면 순서
st.markdown('<div class="head"><b>포트폴리오 실험실</b><span>내가 고른 이 조합으로, 목표 수익률을 감당할 수 있는 위험 안에서 기대할 수 있는지 실험합니다.</span></div>',
            unsafe_allow_html=True)
ASKED, BOND_BOX = {}, None      # 이번 화면에서 직접 입력받은 국고채 만기별 금리
crit, loss_box = criteria()
try:
    with st.spinner("KOSPI 자료와 종목 목록을 확인하는 중입니다."):
        NAMES, ADMIN, ETFS, list_note = load_names()
        k = load_kospi()
except data.DataError as e:
    st.error(str(e))
    st.caption("인터넷 연결을 확인하고 화면을 새로고침해 주세요. 계속 안 되면 '자료시험.bat'으로 어떤 자료가 문제인지 확인할 수 있습니다.")
    st.stop()
if crit is None:
    for key in (*PICKS, *WATCH, "exp_how", "save_name"):       # 기준을 지우고 다시 넣는 동안 고른 종목이 사라지지 않게 한다
        if key in ss:
            ss[key] = ss[key]
    if ss.target is None or ss.limit is None:
        st.info("왼쪽에 **목표 수익률**과 **허용 변동성**을 입력하면 시작합니다. 1년에 얼마를 얻고 싶은지, 얼마나 흔들리는 것까지 감당할 수 있는지를 직접 정해 주세요.")
        box = st.columns([1, 2])[0]
        with box:
            show_saved()
            show_message()
        st.stop()
    st.warning("왼쪽에서 **미래 전망용 국고채 금리**를 입력하면 시작할 수 있습니다. 한국은행 경제통계시스템(ECOS)에서 "
               "운용 기간과 만기가 같은 국고채 금리를 확인해 주세요." if ss.rates is None and ss.rf is None else "왼쪽의 가정을 확인해 주세요.")
    st.stop()
if list_note:
    st.caption("종목 목록: " + list_note)
for key, v in dict(drop={}, accept=set(), held={}, rf_periods={}, watch=[]).items():
    ss.setdefault(key, v)
k_end = k.index[-1]
kr = k[k.index >= cleaning._base_day(k, k_end - pd.DateOffset(years=ss.years))].pct_change().dropna()
sm = calc.market_sd(kr)
BOND = reference_bond() if calc.feasibility(crit, sm) == HARD else None

tab_main, tab_lab, tab_test = st.tabs(["① 종목 입력과 결과", "② 후보 살펴보기와 비중 바꿔 보기", "③ 과거 검증"])


def label(c):
    return f"{name(c)} ({c})" + (" · 다루지 않음" if c in ETFS and ETFS[c].kind is None else "")


# 새 버전의 Streamlit에는 모두 고르기 단추가 생기는데, 잘못 누르면 수백 종목을 받게 되므로 끈다
ONE_BY_ONE = {"select_all": False} if "select_all" in inspect.signature(st.multiselect).parameters else {}


def choose(keys, codes, where=None):
    """주식, 주식 ETF, 국고채 ETF를 따로 고르게 한다"""
    picked = []
    for key, kind, hint, group, box in zip(keys, ("주식", "주식 ETF", "국고채 ETF"), ("KOSPI 종목의 이름을 입력하세요", "예: KODEX 200", "예: 국고채10년"),
                                           by_kind(codes), where or [st] * 3):
        usable = sum(ETFS[c].kind is not None for c in group if c in ETFS)
        picked += box.multiselect(kind + (f" ({usable}개)" if usable else ""), group, key=key, format_func=label, placeholder=hint, **ONE_BY_ONE)
    return blocked(picked)


def blocked(codes):
    """다루지 않는 종목과 ETF를 걸러 낸다"""
    ok = []
    for c in codes:
        kind = why_not(c)
        if kind:
            st.warning(f"**{escape(name(c))}**: {josa(kind, ('이라서', '라서'))} 다루지 않습니다.")
        else:
            ok.append(c)
    return ok


def show_gaps(codes):
    """순자산가치와 1% 넘게 차이 나는 가격을 알린다 (24번)"""
    for c in codes:
        gap = ETFS[c].gap if c in ETFS else None
        if gap is not None and abs(gap) > data.GAP_SHOW:
            st.warning(f"**{escape(name(c))}**: 이 ETF는 순자산가치보다 {pct(abs(gap))} " + (
                "비싸게 거래되고 있습니다. 차이가 줄어들면 그만큼 손실이 생길 수 있습니다." if gap > 0 else
                "싸게 거래되고 있습니다. 차이가 줄어들기 전에 팔면 가치보다 덜 받게 됩니다.") + " (오늘 처음 받은 가격 기준)")


def show_etf_notes(p):
    """괴리율, 국고채 ETF에 쓴 금리, 이자를 나누어 준 날로 보이는 급락을 알린다"""
    show_gaps(p.codes)
    bonds = [c for c in p.codes if is_bond(c)]
    if bonds and ss.table is not None:
        used = {ETFS[c].years: data.bond_yield(ss.table, ETFS[c].years) for c in bonds}
        text = ", ".join(f"{m}년 {y:.2f}%" for m, y in sorted(used.items()) if y is not None)
        if text:
            st.caption(f"국고채 ETF의 기대수익률에 쓴 현재 금리: {text} (한국은행 ECOS)")
    g = rate_moves(p) if bonds else None
    for c in bonds:
        y = None if ss.table is None else data.bond_yield(ss.table, ETFS[c].years)
        days = calc.payout_days(p.returns[c], p.market, g, None if y is None else y / 100)
        if days:
            st.info(f"**{name(c)}**: 금리와 관계없이 크게 떨어진 날이 {len(days)}일 있습니다 ("
                    + ", ".join(f"{d:%Y-%m-%d} {v:+.1%}" for d, v in days[:4]) + (" 등" if len(days) > 4 else "")
                    + "). 이자를 한꺼번에 나누어 준 날로 보이며, 이 때문에 변동성이 실제보다 크게 나올 수 있습니다.")
    if any(c in ETFS and not is_bond(c) for c in p.codes) and any(c not in ETFS for c in p.codes):
        st.caption("주식 ETF 안에 따로 고른 종목이 또 들어 있을 수 있습니다. 함께 움직이는 정도는 위험 계산에 이미 반영되어 있습니다.")


def new_exp(added=()):
    """현재 구성을 실험의 출발점으로 복사한다. added: 이미 담아 둔 후보 종목"""
    ss.exp = {"amounts": dict(ss.base["amounts"]), "cash": ss.base["cash"]}
    for code in added:
        ss.exp["amounts"].setdefault(code, 0)
    for key in [x for x in ss if str(x).startswith("exp_") and x != "exp_how"]:
        del ss[key]


def add_to_exp(code):
    ss.exp["amounts"].setdefault(code, 0)


def drop_from_exp(code):
    """담아 둔 후보를 실험에서 뺀다"""
    ss.exp["amounts"].pop(code, None)
    ss.pop(f"exp_amt_{code}", None)


base_p = base_r = None
with tab_main:
    show_feasibility(crit, sm)
    explain_feasibility(crit, sm)
    left, right = st.columns([1, 2], gap="large")
    with left:
        show_saved()
        picked = choose(PICKS, NAMES)
        for key in [x for x in ss if str(x).startswith("amt_") and x[4:] not in picked]:
            del ss[key]
        # 금액은 그래프 옆의 칸에서 받는다
        amounts, cash = {c: ss.setdefault(f"amt_{c}", 0) for c in picked}, ss.setdefault("cash", 0)
        total = sum(amounts.values()) + cash
        if picked:
            show_admin(picked)
        st.caption(f"기준일 {k_end:%Y-%m-%d} · 최근 {ss.years}년 KOSPI 변동성 {pct(sm)}"
                   + (f" · 국고채 금리: {note}" if (note := ss.auto_note if ss.rates is not None else ss.get("rf_note")) else ""))
        show_save()
    now = {"amounts": {c: a for c, a in amounts.items() if a > 0}, "cash": cash}
    # 고르지 않은 종목에 대한 결정은 지우고, 다시 고르면 새로 판단한다
    using = set(picked) | set(ss.get("exp", {}).get("amounts", {}))
    ss.drop = {c: w for c, w in ss.drop.items() if c in using}
    ss.accept &= using
    if ss.get("base") != now:       # 금액이 바뀌면 실험도 새 구성에서 다시 시작한다
        added = [c for c in ss.get("exp", {}).get("amounts", {}) if c not in ss.get("base", {}).get("amounts", {})]
        ss.base = now
        new_exp(added)
    with right, st.container(key="live_base"):
        if not picked:
            st.info("왼쪽에서 종목을 고르면 여기에 금액을 넣는 칸과 그래프가 나옵니다. 금액을 넣으면 수익률과 변동성이 바로 움직입니다.")
        else:
            try:
                base_p = resolve(picked, amounts, "base")
            except data.DataError as e:
                st.error(str(e))
            if base_p:
                spot = st.container()
    if base_p:
        show_unanalyzed(base_p, now["amounts"], cash)
        show_record(base_p)
        show_etf_notes(base_p)
        base_y = bond_yields(base_p.codes)
        if base_y is None:
            base_p = None
    if base_p:
        base_rf = past_rate(base_p, "base")
        with spot:
            show_graph("graph_base", base_p, amounts, cash, crit, base_rf, base_y, "amt_", "cash")
    if base_p and any(now["amounts"].get(c) for c in base_p.codes):
        base_r = Result(base_p, now["amounts"], cash, crit, base_rf, base_y)
        chart_notes({"현재 구성": base_r}, crit)
        show_past(base_r)
        show_risk(base_r)
        show_outlook(base_r)
        show_limits()
loss_total = total or 1000
loss_box.caption(f"손실 예시: {won(loss_total)}을 {period(crit.horizon)} 투자하면, 결과가 나쁜 5%의 경우 약 "
                 f"{won(calc.loss_example(loss_total, crit, sm))} 넘게 잃을 수 있습니다.")

with tab_lab:
    if not base_r:
        st.info("먼저 '① 종목 입력과 결과'에서 종목과 금액을 넣어 주세요.")
    else:
        st.subheader("후보 살펴보기")
        st.markdown("궁금한 종목을 직접 넣어 **현재 포트폴리오에 더하면 어떨지** 살펴봅니다. 순서는 추가한 순서이며 추천이 아닙니다.")
        ss.watch = choose(WATCH, [c for c in NAMES if c not in base_r.amounts], st.columns(3))
        if ss.watch:
            show_admin(ss.watch)
        box, rows, notes = st.empty(), [], []
        for code in ss.watch:
            try:
                p = cleaning.prepare(load_kospi(), load_prices([*base_r.amounts, code]), ss.years, set(ss.accept) | {code}, refetcher())
            except data.DataError as e:
                notes.append(str(e))
                continue
            why = next((x for x in p.excluded if x.code == code), None)
            if why:
                notes.append(f"**{name(code)}**: {why.reason}. {why.guide}")
                continue
            if p.status != "ok":
                notes.append(f"**{name(code)}**: 자료가 없는 날이 한도보다 많아 비교하지 못했습니다.")
                continue
            w0 = base_r.risk.w0
            port = sum(p.returns[c] * (a / w0) for c, a in base_r.amounts.items())
            g = rate_moves(p)
            x = calc.candidate(p.returns[code], port, p.market, g)
            rows.append({"종목": name(code), "베타": round(x.beta, 2)} | ({} if g is None else {"금리 위험": x.rate * 100})
                        | {"비체계적 위험": x.unsys * 100, "상관계수": round(x.corr, 2),
                         "조금 추가하면 위험이": "줄어듦" if x.lowers_risk else "줄지 않음",
                         "분석 기간": period(p.years) + (" (짧음)" if p.shortened_by else "")})
            if any(o.code == code for o in p.accepted):
                notes.append(f"**{name(code)}**: 확인이 필요한 수익률이 포함되어 있습니다. 담으면 확인을 요청합니다.")
            if p.shortened_by and p.years < base_p.years - 0.02:
                notes.append(f"**{name(code)}** 종목을 담으면 분석 기간이 {period(base_p.years)}에서 {period(p.years)}로 줄어듭니다.")
            box.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
                "비체계적 위험": st.column_config.NumberColumn(format="%.1f%%", help=TERMS["비체계적"]),
                "금리 위험": st.column_config.NumberColumn(format="%.1f%%", help="금리가 움직여서 생기는 체계적 위험입니다. 국고채 ETF에서 크게 나타납니다."),
                "베타": st.column_config.NumberColumn(format="%.2f", help=TERMS["베타"]),
                "상관계수": st.column_config.NumberColumn(format="%.2f", help="현재 포트폴리오와 얼마나 같은 방향으로 움직이는지입니다. 1에 가까울수록 함께 움직입니다.")})
        for n in notes:
            st.warning(n)
        show_gaps(ss.watch)
        if rows:
            st.caption("'조금 추가하면'은 적은 금액을 더할 때만 맞습니다. 실제 비중의 결과는 담은 뒤 아래의 '비중 바꿔 보기'에서 확인하세요.")
            spots = st.columns(3)
            for i, code in enumerate(c for c in ss.watch if name(c) in {r["종목"] for r in rows}):
                inside = code in ss.exp["amounts"]
                spots[i % 3].button(f"{name(code)}: " + ("실험에 담았습니다" if inside else "실험에 담기"), key=f"add_{code}",
                          on_click=add_to_exp, args=(code,), disabled=inside)

        st.divider()
        st.subheader("비중 바꿔 보기")
        st.markdown("금액을 넣으면 **그래프와 판정이 바로 움직이고**, 입력을 마치면 아래의 자세한 비교도 새 금액으로 바뀝니다. 새 종목은 위의 '후보 살펴보기'에서 담을 수 있습니다.")
        base_known = {c: a for c, a in ss.base["amounts"].items() if c in base_p.codes}
        base_total = sum(base_known.values()) + ss.base["cash"]
        added = [c for c in ss.exp["amounts"] if c not in ss.base["amounts"]]
        how = st.radio("바꾸는 방법", ["보유 종목이나 현금을 줄여서 산다", "새 돈을 더 넣는다"], key="exp_how", horizontal=True,
                       help="첫 번째는 총 투자 금액이 그대로이고, 종목 금액을 바꾸면 현금이 저절로 맞춰집니다.")
        fixed = how.startswith("보유")
        spot = st.container()
        exp = {c: ss.setdefault(f"exp_amt_{c}", int(ss.exp["amounts"][c])) for c in [*base_known, *added]}
        spent = sum(exp.values())
        exp_cash = base_total - spent if fixed else ss.setdefault("exp_cash", int(ss.exp["cash"]))
        if not fixed:
            diff = spent + exp_cash - base_total
            st.write(f"새로 넣는 돈 **{won(diff)}**" if diff >= 0 else f"포트폴리오에서 빼는 돈 **{won(-diff)}**")
        buttons = st.columns(4)
        buttons[0].button("현재 구성으로 되돌리기", on_click=new_exp, args=(added,))
        for i, code in enumerate(added, 1):
            buttons[i % 4].button(f"{name(code)} 빼기", key=f"drop_{code}", on_click=drop_from_exp, args=(code,))

        # 담아 둔 종목은 금액이 0이어도 함께 계산해, 금액을 넣는 즉시 그래프가 움직이게 한다
        p, exp_y = None, None
        try:
            new = [c for c in added if c not in base_p.codes]
            p = resolve([*base_p.codes, *new], {**ss.base["amounts"], **exp}, "exp") if new else base_p
        except data.DataError as e:
            st.error(str(e))
        if p and not any(c in p.codes for c in base_known):
            st.warning("비교할 수 있는 종목이 남지 않았습니다.")
            p = None
        if p:
            if p is not base_p:
                show_admin([c for c in exp if c in p.codes])
                show_record(p)
                show_etf_notes(p)
            exp_y = bond_yields(p.codes)
        if p and exp_y is not None:
            if p.start != base_p.start:
                st.info("전과 후를 같은 기간으로 비교하기 위해, 바꾸기 전의 포트폴리오도 줄어든 기간으로 다시 계산했습니다.")
            lost = sum(a for c, a in exp.items() if c not in p.codes)
            if lost:
                st.caption("분석하지 못한 종목은 바꾼 뒤의 금액에서 뺐습니다.")
            rf_p = past_rate(p, "exp") if p is not base_p else base_rf
            with spot:
                show_graph("graph_exp", p, exp, exp_cash, crit, rf_p, exp_y, "exp_amt_", None if fixed else "exp_cash",
                           before=(base_known, ss.base["cash"]), total=base_total if fixed else None, reserved=lost)
            changed = {c: a for c, a in exp.items() if a > 0}
            if exp_cash < 0:
                st.warning("금액을 총 투자 금액에 맞추면 자세한 비교가 나옵니다.")
            elif changed == base_known and exp_cash == ss.base["cash"]:
                st.info("아직 바꾼 것이 없습니다. 위의 금액을 바꿔 보세요.")
            elif not any(c in p.codes for c in changed):
                st.warning("주식이 하나도 없어 자세히 비교할 수 없습니다.")
            else:
                before, after = Result(p, base_known, ss.base["cash"], crit, rf_p, exp_y), Result(p, changed, exp_cash, crit, rf_p, exp_y)
                chart_notes({"바꾸기 전": before, "바꾼 뒤": after}, crit)
                show_compare(before, after)
                show_limits()

with tab_test:
    if not base_r:
        st.info("먼저 '① 종목 입력과 결과'에서 종목과 금액을 넣어 주세요.")
    else:
        st.subheader("과거에 이 프로그램을 썼다면 전망이 맞았을까?")
        st.markdown("과거의 여러 시점으로 돌아가 **그때까지의 자료만으로** 전망을 계산하고, 그 뒤의 실제 결과와 비교합니다. "
                    "①에 입력한 현재 구성을 검증하며, 분석 기간의 설정과 관계없이 앞선 3년으로 전망합니다.")
        setup = (tuple(sorted(base_r.amounts.items())), ss.base["cash"], crit.mrp_low, ss.rates is None and crit.rf, str(k_end.date()),
                 ss.table is None and tuple(base_y.items()))
        if st.button("검증하기", type="primary"):
            with st.spinner("과거의 전망을 계산하는 중입니다."):
                try:
                    one = None if ss.rates is None else ss.rates[1] / 100
                    ss.backtest = (setup, backtest.run(k, load_prices(list(base_r.amounts)), base_r.amounts, ss.base["cash"], crit.mrp_low, one, crit.rf,
                                                             {c: ss.table[ETFS[c].years] / 100 if ss.table is not None and ETFS[c].years in ss.table else y
                                                              for c, y in base_y.items()}))
                except (backtest.CannotTest, data.DataError) as e:
                    ss.backtest = (setup, str(e))
        done = ss.get("backtest")
        if done and done[0] != setup:
            st.info("구성이나 가정이 바뀌었습니다. '검증하기'를 다시 눌러 주세요.")
        elif done and isinstance(done[1], str):
            st.warning(done[1])
        elif done:
            show_backtest(done[1])

st.markdown(f'<div class="foot">{COMMON.format(low=pct_short(crit.mrp_low), high=pct_short(crit.mrp))}</div>', unsafe_allow_html=True)
