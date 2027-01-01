"""숫자와 조사를 화면에 맞게 바꾸는 도구"""
_BATCHIM_LETTERS = set("LMNRlmnr")
_BATCHIM_DIGITS = set("013678")


def has_batchim(word):
    for ch in reversed(word.strip()):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28 != 0
        if ch.isalpha():
            return ch in _BATCHIM_LETTERS
        if ch.isdigit():
            return ch in _BATCHIM_DIGITS
    return False


def josa(word, pair):
    """josa('삼성전자', '은는') -> '삼성전자는'"""
    return word + (pair[0] if has_batchim(word) else pair[1])


def pct(x, d=1):
    v = round(x * 100, d)
    return f"{v + 0.0:.{d}f}%"


def pct_short(x):
    """입력값처럼 딱 떨어지는 비율: 10%, 3.7%"""
    return f"{round(x * 100, 2):g}%"


def pp(x, d=1):
    return f"{abs(x) * 100:.{d}f}%p"


def signed_pp(x, d=2):
    return f"{x * 100:+.{d}f}%p"


def won(x):
    """만 원 단위의 금액: 349만 원, 1억 2,000만 원"""
    v = int(round(x))
    sign, v = ("-" if v < 0 else ""), abs(v)
    eok, man = divmod(v, 10000)
    if eok and man:
        return f"{sign}{eok:,}억 {man:,}만 원"
    if eok:
        return f"{sign}{eok:,}억 원"
    return f"{sign}{man:,}만 원"


def period(days_or_years):
    """1.17 -> '1년 2개월'"""
    months = round(days_or_years * 12)
    y, m = divmod(months, 12)
    return " ".join(p for p in (f"{y}년" if y else "", f"{m}개월" if m else "") if p) or "1개월 미만"
