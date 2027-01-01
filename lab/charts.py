"""그래프의 숫자 표와 과거 검증 그래프. 수익률·변동성 그래프는 live.py에 있다"""
import altair as alt
import pandas as pd

from .words import pct

INK, MUTED, GRID, LINE = "#1c2524", "#5b6765", "#e3e9e7", "#a23325"
PAST, FUTURE = "과거 (실제)", "앞으로 (가정)"


def table(series):
    """series: 이름 -> (과거 목록, 앞으로 목록). 그래프에 쓰는 숫자를 표로 만든다"""
    rows = []
    for who, (past, future) in series.items():
        for k, b in enumerate([*past, *future]):
            is_past = k < len(past)
            rows.append({"구성": who, "때": PAST if is_past else FUTURE, "구간": b.label, "x": k,
                         "기간": f"{b.start:%Y-%m-%d} ~ {b.end:%Y-%m-%d}",
                         "수익률": b.ret, "수익률 (기본 가정)": b.ret_high, "변동성": b.sd})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 과거 검증 (22번)
def hit_rates(by_year):
    """해마다 하위 5% 경계를 벗어난 날의 비율"""
    d = pd.DataFrame({"해": [str(y) for y in by_year.index], "비율": by_year["포트폴리오"].to_numpy(), "날": by_year["날 수"].astype(int).to_numpy()})
    d = d[d["날"] >= 20].copy()         # 며칠뿐인 해는 비율이 뜻을 갖지 못해 뺀다
    d["글자"] = [pct(v) for v in d["비율"]]
    d["설명"] = [f"{n}일 중 {round(v * n)}일" for v, n in zip(d["비율"], d["날"])]
    top = max(0.08, d["비율"].max() * 1.2)
    x = alt.X("해:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, ticks=False, domain=False, labelColor=INK, labelFontSize=12))
    # 기준인 5%가 눈금에 나타나도록 홀수로 적는다. 값이 크면 5, 15, 25%로 넓힌다
    ticks = [v / 100 for v in (range(1, 100, 2) if top <= 0.16 else range(5, 100, 10)) if v / 100 <= top]
    base = "abs(datum.value - 0.05) < 0.001"
    y = alt.Y("비율:Q", scale=alt.Scale(domain=[0, top], nice=False),
              axis=alt.Axis(format=".0%", title=None, gridColor=GRID, ticks=False, domain=False, values=ticks, tickCount=len(ticks), labelOverlap=False,
                            labelColor=alt.condition(base, alt.value(LINE), alt.value(MUTED)),
                            labelFontWeight=alt.condition(base, alt.value("bold"), alt.value("normal"))))
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#93a09d", tooltip=None).encode(y="y:Q")
    line = alt.Chart(pd.DataFrame({"y": [0.05]})).mark_rule(color=LINE, strokeWidth=2, tooltip=None).encode(y="y:Q")
    bars = alt.Chart(d).mark_bar(color="#1f7a72", size=34).encode(
        x=x, y=y, tooltip=[alt.Tooltip("해:N"), alt.Tooltip("글자:N", title="벗어난 비율"), alt.Tooltip("설명:N", title="벗어난 날")])
    def text(**kw):
        return alt.Chart(d).mark_text(dy=-8, color=INK, fontSize=12, fontWeight=600, tooltip=None, **kw).encode(x=x, y="비율:Q", text="글자:N")
    return alt.layer(zero, bars, line, text(stroke="white", strokeWidth=4), text()).properties(height=210).configure_view(stroke=None)


def vol_history(table):
    """달마다 전망한 변동성과 1년 뒤의 실제 변동성"""
    d = table.reset_index()[["시점", "끝", "전망", "실제"]].melt(["시점", "끝"], var_name="구분", value_name="변동성")
    d["글자"], d["기간"] = [pct(v) for v in d["변동성"]], [f"{a:%Y-%m-%d} ~ {b:%Y-%m-%d}" for a, b in zip(d["시점"], d["끝"])]
    x = alt.X("시점:T", title=None, axis=alt.Axis(format="%Y", tickCount="year", grid=False, labelColor=INK, labelFontSize=12, domainColor="#93a09d"))
    y = alt.Y("변동성:Q", scale=alt.Scale(domainMin=0),
              axis=alt.Axis(format=".0%", title=None, gridColor=GRID, ticks=False, domain=False, labelColor=MUTED, tickCount=5))
    color = alt.Color("구분:N", scale=alt.Scale(domain=["전망", "실제"], range=["#87938f", "#1f7a72"]),
                      legend=alt.Legend(title=None, orient="top", labelFontSize=12, symbolType="stroke", symbolStrokeWidth=3))
    base = alt.Chart(d)
    return alt.layer(
        base.mark_line(strokeWidth=2.5, tooltip=None).encode(x=x, y=y, color=color),
        base.mark_point(size=60, opacity=0, filled=True).encode(x=x, y=y, tooltip=[
            alt.Tooltip("구분:N"), alt.Tooltip("글자:N", title="변동성 (연)"), alt.Tooltip("기간:N", title="실제와 비교한 1년")]),
    ).properties(height=240).configure_view(stroke=None)
