"""적합 여부 판정, 원인 진단, 설명 문구 (설계서 17~19번)"""
from dataclasses import dataclass, field
from math import sqrt

from .calc import HARD, Criteria, Risk, feasibility, min_vol, mixed_min_vol
from .words import josa, pct, pct_short, pp

EPS = 1e-9
SAFE, EDGE = 0.95, 1.05     # 위험 판정의 경계
HARD_TITLE = "주식과 현금만으로는 달성하기 어려움"
RATIO_FLAG = 1.2            # '비중보다 위험이 큼' 기준


@dataclass
class Verdict:
    number: str                 # 설명 문구 번호 (①~⑦)
    title: str                  # 종합 판정
    risk: str                   # 충족 / 경계 / 초과
    ret: str                    # 충족 / 가정에 따라 다름 / 미달
    headline: str = ""          # 굵은 첫 문장
    body: str = ""              # 이유와 방향, 대가
    gap: str = ""               # 기준까지 남은 차이
    path: str = "생략"           # 생략 / 가 / 나 / 다 / 없음
    cause: str | None = None    # 체계적 위험 / 비체계적 위험
    source: str | None = None   # 체계적 위험 중 더 큰 쪽: 주식시장 위험 / 금리 위험
    conflict: bool = False      # 필요한 베타가 위험 한도를 넘는 경우
    beta_need: float | None = None      # 필요한 베타
    beta_max: float | None = None       # 한도에 맞는 최대 베타
    unsys_max: float | None = None      # 허용되는 비체계적 위험
    flags: dict = field(default_factory=dict)   # 종목 코드 -> 표시 문구

    @property
    def tone(self):
        return {"②": "good", "③": "warn", "④": "warn", "⑤": "warn"}.get(self.number, "bad")


def risk_level(sd, limit):
    x = sd / limit
    return "충족" if x <= SAFE + EPS else "경계" if x <= EDGE + EPS else "초과"


def return_level(rk: Risk, c: Criteria):
    if rk.expected(c, c.mrp_low) >= c.target - EPS:
        return "충족"
    if rk.expected(c, c.mrp) >= c.target - EPS:
        return "가정에 따라 다름"
    return "미달"


TITLES = {
    ("충족", "충족"): ("②", "기준에 맞음"),
    ("충족", "가정에 따라 다름"): ("③", "조건부로 맞음"),
    ("충족", "미달"): ("④", "위험은 적절, 목표 수익률에 미달"),
    ("경계", "충족"): ("⑤", "주의 필요"),
    ("경계", "가정에 따라 다름"): ("⑤", "주의 필요"),
    ("경계", "미달"): ("⑥-다", "조정 필요"),
    ("초과", "충족"): ("⑥", "조정 필요"),
    ("초과", "가정에 따라 다름"): ("⑥", "조정 필요"),
    ("초과", "미달"): ("⑦", "다시 구성 필요"),
}


def _reset_text(c, both=True):
    text = f"처음에 입력한 목표 수익률({pct_short(c.target)})을 더 낮게 다시 정하"
    if both:
        return text + f"거나, 허용 변동성({pct_short(c.limit)})을 더 높게 다시 정하는 방법이 있습니다."
    return text + "는 방법도 있습니다."


def mixed_text(c: Criteria, sm, bond):
    """국고채 10년 ETF를 섞으면 필요한 변동성이 얼마나 낮아지는지 알린다 (2번). 알릴 것이 없으면 빈 문장"""
    v = mixed_min_vol(c, sm, c.mrp, bond) if bond else None
    if v is None:
        return ""
    return (f"국고채 10년 ETF를 섞으면 필요한 변동성을 약 {pct(v)}까지 낮출 수 있습니다. "
            + ("이 경우 기본 가정에서는 허용 변동성 안에서도 목표 수익률을 기대할 수 있습니다. " if v <= c.limit + EPS
               else "그래도 허용 변동성보다 높습니다. "))


def judge(rk: Risk, c: Criteria, names: dict, bond=None) -> Verdict:
    """names: 종목 코드 -> 종목 이름, bond: 기준으로 쓰는 국고채 10년 ETF (2번)"""
    sm, d = rk.sm, c.limit * SAFE
    level, ret = risk_level(rk.sd, c.limit), return_level(rk, c)
    low, high = rk.expected(c, c.mrp_low), rk.expected(c, c.mrp)
    over = rk.sd - d
    vol_gap = f"변동성 {pp(over)} 초과" if over > EPS else f"변동성 여유 {pp(over)}"

    # ① 주식과 현금만으로 어려운 기준이면 진단하지 않는다.
    # 다만 국고채를 섞어 실제로 기준을 만족하면 원래대로 판정한다. 주식과 현금만으로는 이 조건을 만족할 수 없다
    meets = rk.sd <= c.limit + EPS and high >= c.target - EPS
    if feasibility(c, sm) == HARD and not meets:
        need = min_vol(c, sm, c.mrp)
        return Verdict(
            "①", HARD_TITLE, level, ret,
            "현재 가정에서는 주식과 현금만으로 이 목표 수익률을 달성하기 어렵습니다.",
            f"주식과 현금만으로 연 {pct_short(c.target)}를 기대하려면 변동성(표준편차)을 최소 {pct(need)}까지 받아들여야 하지만, "
            f"허용 변동성은 {pct_short(c.limit)}입니다. {mixed_text(c, sm, bond)}{_reset_text(c)} "
            "허용 변동성을 높이면 더 큰 손실도 감수해야 합니다.",
            f"기준까지: 필요한 변동성이 {pp(need - c.limit)} 더 큼", path="없음")

    number, title = TITLES[level, ret]
    v = Verdict(number, title, level, ret)
    cash, bonds = rk.cash_w > EPS, rk.bond_w > EPS
    stock_w = 1 - rk.cash_w - rk.bond_w
    stocks = stock_w > EPS
    split = rk.split                                        # 금리 위험을 구분했는지
    best = max((a.expected(c, c.mrp) for a in rk.assets), default=0.0)     # 한 종목으로 기대할 수 있는 가장 높은 수익률
    if d > rk.rate:
        v.beta_max = sqrt(d ** 2 - rk.rate ** 2) / sm

    # ------------------------------------------------ 진단 (18번)
    if ret == "미달":
        v.path = "나" if level == "충족" else "다"
        v.beta_need = (c.target - c.rf - rk.bond_extra(c.rf)) / c.mrp      # 주식과 주식 ETF에 필요한 베타
        # 국고채까지 바꿀 수 있다고 보아도, 목표 수익률을 맞추면 위험 기준을 넘는지
        lowest = mixed_min_vol(c, sm, c.mrp, bond) if bond else None
        v.conflict = (min_vol(c, sm, c.mrp) if lowest is None else lowest) > d + EPS
        if v.path == "다" and not v.conflict:
            need = ((v.beta_need + rk.beta - rk.beta_stock) * sm) ** 2 + rk.rate ** 2
            if bonds and need >= d ** 2:                    # 지금의 국고채를 그대로 두고는 맞출 수 없다
                v.cause, v.source = "체계적 위험", "금리 위험"
            else:
                v.cause = "비체계적 위험"
                v.unsys_max = sqrt(max(0.0, d ** 2 - need))
    elif level != "충족":
        v.path = "가"
        if rk.sys > d + EPS:
            v.cause = "체계적 위험"
            v.source = "금리 위험" if rk.rate > rk.mkt else "주식시장 위험"
        else:
            v.cause = "비체계적 위험"
            v.unsys_max = sqrt(max(0.0, d ** 2 - rk.sys ** 2))

    top = None
    if v.cause and rk.assets:
        key = {"금리 위험": "share_rate", "주식시장 위험": "share_mkt"}.get(v.source, "share_unsys")
        blame = v.source if v.source and split else v.cause
        top = max(rk.assets, key=lambda a: getattr(a, key))
        top_share = getattr(top, key)
    if v.path in ("가", "다"):
        for a in rk.assets:
            marks = []
            if a.ratio >= RATIO_FLAG - EPS:
                marks.append("비중보다 위험이 큼")
            if a is top:
                marks.append(f"{blame}의 주된 원인")
            if marks:
                v.flags[a.code] = " · ".join(marks)
    top_name = names.get(top.code, top.code) if top else ""

    # ------------------------------------------------ 문구 (19번)
    span = f"{pct(low).rstrip('%')}~{pct(high)}"
    conflict_text = (
        "목표 수익률에 필요한 베타를 맞추면 체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘습니다. "
        f"종목을 바꾸기보다 {_reset_text(c)} 허용 변동성을 높이면 더 큰 손실도 감수해야 합니다.")
    systematic_text = (
        "현금이나 국고채 ETF를 늘리거나, 베타가 낮은 종목의 비중을 높이는 방향을 실험해 보세요. 대신 기대수익률이 낮아집니다.")
    rate_text = (
        "만기가 더 짧은 국고채 ETF나 현금의 비중을 높이는 방향을 실험해 보세요. "
        "만기가 짧은 쪽의 금리가 더 낮다면 기대수익률도 낮아집니다.")
    safe = "현금과 국고채 ETF" if cash and bonds else "국고채 ETF" if bonds else "현금"      # 줄이면 주식의 비중이 늘어나는 것

    if number == "②":
        v.headline = "입력한 기준에 맞습니다."
        v.body = (f"변동성(표준편차)은 허용 변동성 이내이고, 기대수익률은 {span}로 보수적으로 보아도 "
                  "목표 수익률 이상입니다. 다만 평균을 기준으로 한 판정이므로, 실제로 목표 수익률에 도달할 확률은 "
                  "{p_target}입니다.")
        v.gap = f"여유: 변동성 {pp(over)}"

    elif number == "③":
        if not stocks:
            way = "주식이나 주식 ETF를 더하는 방향"
        elif cash or bonds:
            way = "주식의 비중을 높이는 방향"
        elif len(rk.assets) > 1:
            way = "베타가 높은 종목의 비중을 높이는 방향"
        else:
            way = "베타가 더 높은 종목을 더하는 방향"
        v.headline = "가정에 따라 결과가 달라집니다."
        v.body = (f"변동성(표준편차)은 허용 변동성 이내지만, 기대수익률이 {span}라서 보수적으로 보면 목표 수익률에 "
                  f"못 미칩니다. {way}을 실험해 보세요. 대신 변동성도 커집니다. {_reset_text(c, False)}")
        v.gap = f"기준까지: 보수적 가정에서 기대수익률 {pp(c.target - low)} 부족 / {vol_gap}"

    elif number == "④":
        v.headline = "위험은 허용 범위 안이지만 목표 수익률에는 미치지 못합니다."
        if v.conflict:
            v.body = conflict_text
        else:
            all_stock = c.rf + rk.beta_stock / stock_w * c.mrp if stocks else 0.0       # 지금의 주식만으로 채웠을 때의 기대수익률
            if not stocks:
                way = "주식이나 주식 ETF를 더하는 방향"
            elif (cash or bonds) and all_stock >= c.target - EPS:
                way = f"{josa(safe, '을를')} 줄이고 주식의 비중을 높이는 방향"
            elif best >= c.target - EPS:
                way = (f"{josa(safe, '을를')} 줄이고, " if cash or bonds else "") + "베타가 높은 종목의 비중을 높이는 방향"
            else:
                way = "베타가 더 높은 종목을 더하는 방향"
            v.body = (f"{way}을 실험해 보세요. 대신 변동성도 커집니다. "
                      f"위험을 늘리고 싶지 않다면, {_reset_text(c, False)}")
        v.gap = f"기준까지: 기대수익률 {pp(c.target - high)} 부족 / {vol_gap}"

    elif number == "⑤":
        v.headline = "위험이 허용 범위의 경계에 있습니다."
        v.body = "추정 오차를 감안하면 허용 변동성을 넘을 수도 있습니다. "
        if v.source == "금리 위험":
            v.body += "체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘으며, 그중 금리 위험이 더 큽니다. " + rate_text
        elif v.cause == "체계적 위험":
            v.body += ("시장보다 크게 움직이는 구성이라 체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘습니다. "
                       if rk.beta > 1 else "체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘습니다. ") + systematic_text
        else:
            v.body += (f"비체계적 위험의 대부분이 {top_name}에서 나오므로, " if top_share > 0.5
                       else f"비체계적 위험이 가장 많이 나오는 종목은 {top_name}입니다. ")
            v.body += f"{top_name}의 비중을 낮추는 방향을 실험해 보세요. 기대수익률도 낮아질 수 있습니다."
        v.gap = f"기준까지: {vol_gap}"

    elif number == "⑥":
        v.number = "⑥-나" if v.cause == "체계적 위험" else "⑥-가"
        v.headline = "조정이 필요합니다."
        if v.source == "금리 위험":
            v.body = ("체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘으며, 그중 금리 위험이 더 큽니다. "
                      "만기가 비슷한 국고채를 더 담아도 줄지 않으므로, " + rate_text)
        elif v.cause == "체계적 위험":
            v.body = (("시장보다 크게 움직이는 구성이라 " if rk.beta > 1 else "")
                      + "체계적 위험만으로도 위험 기준(허용 변동성의 95%)을 넘습니다. "
                      "비슷한 종목을 더 담아도 줄지 않으므로, " + systematic_text)
        else:
            v.body = (f"변동성(표준편차)이 {pct(rk.sd)}로 허용 변동성을 넘으며, "
                      f"{top_name}의 비체계적 위험이 주된 원인입니다. {top_name}의 비중을 낮추고 다르게 움직이는 "
                      "종목이나 현금의 비중을 높이는 방향을 실험해 보세요. 위험은 줄지만 기대수익률도 낮아질 수 있습니다.")
        v.gap = f"기준까지: {vol_gap}"

    else:   # ⑥-다, ⑦
        reachable = best >= c.target - EPS
        if number == "⑦":
            v.headline = "위험은 크지만 목표 수익률에는 미치지 못합니다."
            lead = "" if reachable or v.conflict else "현재 종목은 비중을 바꿔도 목표 수익률에 도달할 수 없습니다. "
        else:
            v.headline = "조정이 필요합니다."
            lead = "위험은 경계에 있는데 기대수익률도 목표 수익률보다 낮습니다. "
        if v.conflict:
            v.body = lead + conflict_text
        elif v.source == "금리 위험":
            v.body = lead + ("국고채 ETF의 금리 위험이 커서, 지금의 국고채를 그대로 두고는 두 기준을 함께 맞출 수 없습니다. "
                             f"{josa(top_name, '을를')} 줄이고, 주식이나 만기가 더 짧은 국고채 ETF의 비중을 높이는 방향을 실험해 보세요. "
                             "주식의 비중이 높아지면 주식시장 위험은 커집니다.")
        else:
            if number == "⑥-다" and cash:
                lead += "현금을 늘리면 기대수익률이 더 낮아지므로, "
            v.body = lead + "비체계적 위험이 큰 종목을 줄이고, " + (
                "주식이나 주식 ETF를 더하는 방향" if not stocks
                else "보유 종목 중 베타가 높은 종목의 비중을 높이는 방향" if reachable
                else "베타가 더 높은 종목을 더하는 방향") + "을 실험해 보세요. 베타가 높아지면 체계적 위험은 커집니다."
        v.gap = f"기준까지: 기대수익률 {pp(c.target - high)} 부족 / {vol_gap}"
    return v
