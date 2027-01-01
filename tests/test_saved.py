"""구성 저장(23번) 검사. 실행: python tests/test_saved.py"""
import json

import fake
from lab import cleaning, saved
from test_app import fresh as open_app, metric, ok, put, start, texts

F = saved.FILE


def clean():
    F.unlink(missing_ok=True)


def fresh():
    return open_app(None, None)       # 처음 켠 화면: 기준이 비어 있어도 저장한 구성은 불러올 수 있다


def save(at, title):
    ok(at.text_input(key="save_name").set_value(title).run())
    return ok(at.button(key="save").click().run())


def click(at, key):
    return ok(at.button(key=key).click().run())


def keys(at):
    return {b.key for b in at.button}


def test_round_trip():
    """저장한 뒤 프로그램을 새로 켜고 불러오면 입력과 결과가 모두 같다"""
    clean()
    at = fresh()
    assert "load_saved" not in keys(at)
    at = start(A=600, B=400)
    put(at, "cash", 500)
    for key, v in dict(target=9.0, limit=25.0, horizon=2.0, mrp=7.5, mrp_low=5.5).items():
        ok(at.sidebar.number_input(key=key).set_value(v).run())
    ok(at.sidebar.selectbox(key="years").set_value(5).run())
    save(at, " 첫 구성 ")
    assert any("저장했습니다" in x.value for x in at.success) and "지금 화면은" in texts(at)
    x = json.loads(F.read_text(encoding="utf-8"))["첫 구성"]
    assert set(x) == {"date", "stocks", "cash", "criteria", "rate_mode"}         # 주가, 자동 금리, 결과는 저장하지 않는다
    old = {m.label: m.value for m in at.metric}
    at = click(fresh(), "load_saved")
    assert {m.label: m.value for m in at.metric} == old
    assert at.sidebar.number_input(key="target").value == 9.0 and at.sidebar.selectbox(key="years").value == 5
    assert at.session_state["cash"] == 500 and "저장한 날과 결과가 다를 수 있습니다" in texts(at)
    put(at, "amt_A", 700)
    assert "바꾼 내용이 있습니다" in texts(at)


def test_overwrite_and_delete():
    clean()
    at = save(start(A=600, B=400), "가")
    put(at, "amt_A", 100)
    click(at, "save")
    amount = lambda: saved.read()["가"]["stocks"][0]["amount"]
    assert "덮어쓸까요" in texts(at) and amount() == 600                       # 묻기 전에는 바꾸지 않는다
    click(at, "save_no")
    assert "덮어쓸까요" not in texts(at) and amount() == 600
    click(at, "save")
    click(at, "save_yes")
    assert amount() == 100
    save(at, "나")
    assert list(saved.read()) == ["나", "가"] and at.selectbox(key="saved_pick").value == "나"
    click(at, "delete_saved")
    assert "지울까요" in texts(at) and len(saved.read()) == 2
    click(at, "delete_no")
    click(at, "delete_saved")
    click(at, "delete_yes")
    assert list(saved.read()) == ["가"] and at.selectbox(key="saved_pick").value == "가"
    click(at, "delete_saved")
    click(at, "delete_yes")
    assert saved.read() == {} and "load_saved" not in keys(at)


def test_refuse():
    clean()
    at = start(A=600)
    click(at, "save")
    assert "이름을 입력해" in texts(at)
    save(open_app(), "빈 구성")
    assert not F.exists()


def test_switch():
    """다른 구성을 불러오면 앞 구성의 종목과 실험이 남지 않는다"""
    clean()
    at = save(start(A=600, B=400), "가")
    at = save(start(B=300, C=200), "나")
    ok(at.multiselect(key="watch_pick").set_value(["A"]).run())
    click(at, "add_A")
    put(at, "exp_amt_B", 100)
    ok(at.selectbox(key="saved_pick").set_value("가").run())
    click(at, "load_saved")
    assert at.multiselect(key="pick").value == ["A", "B"] and at.session_state["amt_B"] == 400
    assert at.session_state["exp_amt_B"] == 400 and "exp_amt_C" not in at.session_state
    assert metric(at, "변동성(표준편차)") == "21.8%"


def test_gone():
    """목록에서 빠진 종목은 알리고 나머지만 불러온다"""
    clean()
    save(start(A=600, B=400), "가")
    x = saved.read()["가"]
    x["stocks"] += [{"code": "Z", "name": "없어진 종목", "amount": 300}, {"code": "S2", "name": "가상 반도체", "amount": 200}]
    saved.put("가", x)
    at = click(fresh(), "load_saved")
    t = texts(at)
    assert "없어진 종목 300만 원(지금의 종목 목록에 없음)" in t and "가상 반도체 200만 원(KOSPI 종목만" in t and "모두 500만 원이" in t
    assert len(saved.read()["가"]["stocks"]) == 4 and at.multiselect(key="pick").value == ["A", "B"] and at.metric


def test_manual_rate():
    clean()
    at = start(A=600, B=400)
    ok(at.sidebar.radio(key="rate_mode").set_value("직접 입력").run())
    ok(at.sidebar.number_input(key="rf").set_value(3.1).run())
    ok(at.sidebar.number_input(key="rf_past").set_value(2.9).run())
    ok(at.sidebar.text_input(key="rf_note").set_value("시험용").run())
    save(at, "직접")
    old = {m.label: m.value for m in at.metric}
    at = click(fresh(), "load_saved")
    assert at.sidebar.number_input(key="rf").value == 3.1 and at.sidebar.text_input(key="rf_note").value == "시험용"
    assert {m.label: m.value for m in at.metric} == old and "직접 입력한 값이고" in texts(at)


def test_broken_file():
    """파일이 망가졌으면 알리고, 덮어쓰지 않는다"""
    for bad in ("{망가짐", "[]", '{"가": {}}', '{"가": {"date": "x", "stocks": [], "cash": -5}}'):
        F.parent.mkdir(parents=True, exist_ok=True)
        F.write_text(bad, encoding="utf-8")
        at = start(A=600)
        assert "읽지 못했습니다" in texts(at) and at.metric
        save(at, "새 구성")
        assert F.read_text(encoding="utf-8") == bad
    clean()


def test_same_ranges():
    assert tuple(cleaning.YEARS) == saved.YEARS and not str(saved.FILE).startswith(str(fake.Path.home()))


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("통과:", name)
