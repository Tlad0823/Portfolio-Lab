"""자료 정리 규칙(7번) 검사. 실행: python tests/test_cleaning.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sample
from lab.cleaning import _removal_plan, prepare
from lab.data import special_kind

K, P = sample.load()
D = K.index


def copy(code):
    return P[code].copy()


def test_short_history():
    p = prepare(K, {"A": P["A"], "E": P["E"]}, 3)
    assert p.status == "ok" and p.shortened_by == ["E"] and 1.1 < p.years < 1.25
    p = prepare(K, {"A": P["A"], "G": P["G"]}, 3)
    assert [x.code for x in p.excluded] == ["G"] and p.codes == ["A"] and len(p.returns) == 735


def test_halt():
    p = prepare(K, {"A": P["A"], "F": P["F"]}, 3)
    assert p.excluded[0].reason == "현재 거래정지 중"
    a = copy("A"); a.iloc[-105:-100, 1] = 0                     # 5일 정지는 그날만 뺀다
    p = prepare(K, {"A": a, "B": P["B"]}, 3)
    assert p.status == "ok" and len(p.excluded_days) == 5 and len(p.returns) == 730
    a.iloc[-400:-394, 1] = 0                                    # 11일이면 종목을 뺀다
    p = prepare(K, {"A": a, "B": P["B"]}, 3)
    assert p.codes == ["B"] and "1년" in p.excluded[0].guide, p.excluded


def test_missing_limit():
    a = P["A"].drop(D[[-50, -90, -130]]); b = P["B"].drop(D[[-50, -200]])
    p = prepare(K, {"A": a, "B": b}, 3)
    assert p.status == "ok" and p.limit_days == 7 and len(p.excluded_days) == 4      # 겹친 날은 한 번
    a = P["A"].drop(D[[-20 * i for i in range(1, 9)]])
    p = prepare(K, {"A": a, "B": P["B"]}, 3)
    assert p.status == "limit" and p.plan == [("A", 8, 0)]
    p = prepare(K, {"A": a, "B": P["B"]}, 3, refetch=lambda c: P[c])                 # 다시 받아 해결
    assert p.status == "ok" and not p.excluded_days
    k = K.drop(D[[-20 * i for i in range(1, 9)]])
    assert prepare(k, {"B": P["B"]}, 3).status == "kospi"


def test_plan_example():
    d = [pd.Timestamp("2026-01-01") + pd.Timedelta(days=i) for i in range(20)]
    bad = {"A": set(d[0:6]), "B": set(d[6:11]), "C": set(d[11:14])}
    assert _removal_plan(bad, set(), 7) == [("A", 6, 8), ("B", 5, 3)]                # 설계서 7번의 예시


def test_outlier():
    a = copy("A"); a.iloc[-100:, 0] *= 2
    p = prepare(K, {"A": a, "B": P["B"]}, 3)
    assert p.status == "outlier" and len(p.outliers) == 1 and p.outliers[0].span == 1
    p = prepare(K, {"A": a, "B": P["B"]}, 3, accept={"A"})
    assert p.status == "ok" and len(p.accepted) == 1
    a = copy("A").drop(D[-100]); a.iloc[-99:, 0] *= 1.5          # 이틀 치 +50%는 상한 +69% 안이다
    assert prepare(K, {"A": a, "B": P["B"]}, 3).status == "ok"
    a.iloc[-99:, 0] *= 1.2
    p = prepare(K, {"A": a, "B": P["B"]}, 3)
    assert p.status == "outlier" and p.outliers[0].span == 2


def test_names():
    assert special_kind("138040", "메리츠금융지주") is None
    assert special_kind("330590", "롯데리츠") == "리츠" and special_kind("088260", "이리츠코크렙") == "리츠"
    assert special_kind("005935", "삼성전자우") is None and special_kind("1", "가나스팩1호") == "스팩"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
