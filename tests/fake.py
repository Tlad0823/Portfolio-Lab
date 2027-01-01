"""화면 검사용: 인터넷 대신 가상 자료를 쓰게 한다"""
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sample
from lab import data, saved

KOSPI, PRICES = sample.load()
RATES = pd.DataFrame({1: 4.0, 2: 3.8}, index=KOSPI.index).join(sample.rates() * 100)
RATES.loc[RATES.index[-1], 1] = 3.7
data.kospi = lambda force=False: KOSPI
data.prices = lambda code, force=False: PRICES[code]
data.listing = lambda: (dict(sample.NAMES), None)
ETFS_REAL = data.etfs
data.etfs = lambda: ({c: data.classify(*x) for c, x in sample.ETFS.items()}, None)
data.REFERENCE_BOND = "T10"
data.administrative = lambda: (set(sample.ADMIN), None)
data.last_day = lambda now=None: KOSPI.index[-1]
data.rates = lambda: (RATES, None)
saved.FILE = Path(tempfile.mkdtemp()) / "저장" / "저장한 구성.json"        # 실제로 저장한 구성은 건드리지 않는다
