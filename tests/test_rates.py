"""국고채 금리를 기간에 맞추는 규칙 검사. 실행: python tests/test_rates.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab.data import average_rate, current_rate

D = pd.bdate_range("2023-01-02", "2026-12-30")
T = pd.DataFrame({1: 3.0, 2: 3.4, 3: 3.6}, index=D)
T.loc[D[-1], 1] = float("nan")          # 마지막 날 1년 금리가 아직 없는 경우
T.loc["2026-01-01":, 1] += 0.5


def near(a, b):
    assert abs(a - b) < 1e-9, (a, b)


def test_current():
    for t, want, what in ((.5, 3.5, "국고채 1년"), (1, 3.5, "국고채 1년"), (1.5, 3.45, "국고채 1년과 2년의 중간"),
                          (2, 3.4, "국고채 2년"), (2.5, 3.5, "국고채 2년과 3년의 중간"), (3, 3.6, "국고채 3년")):
        v, name, _ = current_rate(T, t)
        near(v, want)
        assert name == what
    assert current_rate(T, 1)[2] == D[-2] and current_rate(T, 2)[2] == D[-1]
    near(current_rate(T[[1, 3]], 2)[0], 3.55)       # 2년 금리를 받지 못하면 1년과 3년으로 구한다


def test_average():
    near(average_rate(T, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31")), 3.0)
    near(average_rate(T, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-12-30")), 3.5)
    assert average_rate(T, pd.Timestamp("2020-01-01"), pd.Timestamp("2026-12-30")) is None


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
