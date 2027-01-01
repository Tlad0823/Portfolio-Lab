"""브라우저에서 계산하는 그래프의 값이 calc.py, judge.py와 같은지 비교한다. node가 있어야 한다. 실행: python tests/test_live.py"""
import json
import shutil
import subprocess

import fake
import numpy as np
import sample
from lab import calc, cleaning, live
from lab.calc import Criteria
from lab.judge import judge
from pathlib import Path

KOSPI, PRICES = sample.load()
CODES = ["A", "B", "C", "D", "K2", "T10", "T30"]
YIELDS = {"T10": .04, "T30": .042}
SOURCE = (Path(live.__file__).with_name("live_page") / "index.html").read_text(encoding="utf-8")
CALC = SOURCE.split("/*CALC*/")[1].split("/*END*/")[0]


def test_same():
    """금액과 기준을 무작위로 바꾼 1,000가지 구성의 수익률, 변동성, 전망, 판정이 모두 같다"""
    if not shutil.which("node"):
        print("node가 없어 비교하지 않았습니다.")
        return
    rng, cases, want = np.random.default_rng(3), [], []
    for years in (1, 3, 10):
        p = cleaning.prepare(KOSPI, {c: PRICES[c] for c in CODES}, years)
        for i in range(334):
            c = Criteria(rng.uniform(.03, .18), rng.uniform(.05, .35), float(rng.choice([.5, 1, 2.5, 3])), .037)
            amounts = {k: int(a) for k, a in zip(CODES, rng.integers(0, 900, 7) * (rng.random(7) > .5))}
            if not any(amounts.values()):
                amounts["A"] = 10
            cash, rf_past = int(rng.integers(0, 500) * (rng.random() > .5)), [None, .03][i % 2]
            m = live.model(p, CODES, c, rf_past, YIELDS, {})
            rk = calc.risk(p.returns, p.market, amounts, cash, None, YIELDS)
            v = judge(rk, c, {k: k for k in CODES})
            points = [*calc.past_years(p.returns, rk, rf_past, p.start), *calc.future_years(rk, c, p.end)]
            assert [y["label"] for y in (*m["past"], *m["future"])] == [q.label for q in points]
            assert m["past"][0]["span"].startswith(f"{points[0].start:%Y-%m-%d}")
            cases.append([m, [amounts[k] for k in CODES], cash])
            want.append(([[q.ret, q.sd] for q in points], points[-1].ret_high, rk.sd, [v.title, v.tone]))
    code = CALC + """
let s=''; process.stdin.on('data',d=>s+=d).on('end',()=>console.log(JSON.stringify(JSON.parse(s).map(([m,a,c])=>{
  const r=solve(m,a,c); return [r.points.map(p=>[p.ret,p.sd]), r.high, r.sd, r.verdict]; }))));"""
    out = json.loads(subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True, check=True).stdout)
    seen = set()
    for got, (points, high, sd, verdict) in zip(out, want):
        assert np.allclose(got[0], points, atol=1e-9) and abs(got[1] - high) < 1e-9 and abs(got[2] - sd) < 1e-9
        assert got[3] == verdict, (got[3], verdict)
        seen.add(verdict[0])
    assert len(seen) == 7, seen        # 일곱 가지 판정이 모두 나왔는지


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
