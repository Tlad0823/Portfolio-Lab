"""구성 저장 (23번): 이름을 붙인 구성과 기준을 이 컴퓨터의 파일 하나에 저장한다"""
import json
import os
from pathlib import Path

# 새 버전으로 폴더를 바꿔도 지워지지 않도록 프로그램 폴더 밖에 둔다
FILE = Path.home() / "포트폴리오실험실 저장" / "저장한 구성.json"
NAME_MAX = 30
MONEY_MAX = 10_000_000      # 만 원
AUTO, MANUAL = "자동", "직접 입력"
YEARS = (1, 3, 5, 10)
# 화면의 입력 범위와 같다
RANGE = dict(target=(0, 100), limit=(1, 100), horizon=(0.5, 3), mrp=(4, 12), mrp_low=(4, 12))


class SaveError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 저장 오류"""


def _number(v, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise ValueError(v)
    return v


def _check(x):
    """파일의 값이 화면에 그대로 넣을 수 있는 값인지 확인한다"""
    for s in x["stocks"]:
        if not (isinstance(s["code"], str) and isinstance(s["name"], str)):
            raise ValueError(s)
        s["amount"] = int(_number(s["amount"], 1, MONEY_MAX))
    if len({s["code"] for s in x["stocks"]}) != len(x["stocks"]):
        raise ValueError("같은 종목이 두 번 있음")
    x["cash"] = int(_number(x["cash"], 0, MONEY_MAX))
    c = x["criteria"]
    for key, (low, high) in RANGE.items():
        c[key] = float(_number(c[key], low, high))
    if c["years"] not in YEARS or x["rate_mode"] not in (AUTO, MANUAL) or not isinstance(x["date"], str):
        raise ValueError(x)
    for key in ("rf", "rf_past"):
        if x.get(key) is not None:
            x[key] = float(_number(x[key], 0, 30))
    for y in x.get("bond_yields", {}).values():
        _number(y, 0, 30)
    x["rf_note"] = str(x.get("rf_note") or "")
    return x


def read():
    """{이름: 구성}. 최근에 저장한 것이 앞에 온다"""
    if not FILE.exists():
        return {}
    try:
        items = json.loads(FILE.read_text(encoding="utf-8"))
        return {str(name): _check(x) for name, x in items.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SaveError(f"저장한 구성을 읽지 못했습니다. 내용이 지워지지 않도록 저장도 멈췄습니다. 파일을 확인해 주세요: {FILE}") from e


def _write(items):
    """새 파일을 다 쓴 뒤에 바꿔 끼워, 도중에 멈춰도 예전 파일이 남게 한다"""
    new = FILE.with_suffix(".tmp")
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(new, FILE)
    except OSError as e:
        raise SaveError(f"파일에 쓰지 못했습니다. 폴더를 확인해 주세요: {FILE.parent}") from e


def put(name, item):
    items = read()
    items.pop(name, None)
    _write({name: item, **items})


def remove(name):
    items = read()
    if items.pop(name, None) is not None:
        _write(items)
