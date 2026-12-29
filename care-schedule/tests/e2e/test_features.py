"""기능별 브라우저 테스트. 표시가 없으면 오늘은 2027-01-15(금)."""

import re
import time as time_module
from datetime import date, time

import pytest
from playwright.sync_api import expect
from sqlalchemy import text

from core.db import WRITE_LOCK_KEY
from tests.conftest import PIN
from tests.e2e.test_layout import SEED
from tests.e2e.test_smoke import SHOTS, button, cell, pick, shot, tap_logo


def open_app(page, server):
    page.goto(server.url)
    expect(card(page, "next")).to_be_visible()


def idle(page):
    expect(page.locator("[data-testid=stApp][data-test-script-state=notRunning]")).to_be_visible()


def calendar(page):
    page.get_by_role("tab", name="달력").tap()
    expect(page.locator("#title")).to_be_visible()
    idle(page)


def enter_admin(page):
    tap_logo(page)
    page.get_by_label("PIN 6자리").fill(PIN)
    button(page, "확인").tap()
    expect(button(page, "종료")).to_be_visible()
    idle(page)


def seed(db):
    with db.begin() as conn:
        conn.exec_driver_sql(SEED)


def rows(db, sql):
    with db.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql))]


def set_time(page, label, value, root=None):
    idle(page)  # 저장 직후 입력창이 새로 그려지면 열어 둔 목록이 닫힌다.
    (root or page).get_by_role("combobox", name=label).tap()
    page.get_by_role("option", name=value, exact=True).tap()


def has_state(page, day, state):
    expect(cell(page, day)).to_have_class(re.compile(rf"\b{state}\b"))


def card(page, name):
    return page.locator(f".st-key-card_{name}")


def test_E1_E2_홈(page, server, db):
    seed(db)
    open_app(page, server)
    expect(page).to_have_url(server.url + "/")  # 비밀번호 없이 바로 열린다.
    expect(page.get_by_role("tab", name="홈")).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tab")).to_have_count(2)
    for value in ("1월 15일 (금)", "6시간 30분", "06:30~09:30", "15:30~19:00"):
        expect(card(page, "today")).to_contain_text(value)
    expect(card(page, "next")).to_contain_text("1월 18일 (월)")
    expect(card(page, "today").locator(".note")).to_contain_text("병원 예약이 있어서")  # 오늘 메모만 보인다.
    expect(page.get_by_text("간식 챙겨 주세요")).to_have_count(0)
    with db.begin() as conn:
        conn.execute(text("DELETE FROM day_memos WHERE work_date = '2027-01-15'"))
    page.reload()
    expect(card(page, "next")).to_be_visible()
    expect(page.locator(".note")).to_have_count(0)
    for name in ("week", "last_week", "memo"):
        expect(card(page, name)).to_have_count(0)


@pytest.mark.parametrize("expected", [
    pytest.param(["쉬는 날", "휴무"], marks=pytest.mark.now("2027-01-16T10:00:00"), id="주말"),
    pytest.param(["쉬는 날", "신정"], marks=pytest.mark.now("2027-01-01T00:00:00"), id="공휴일"),
    pytest.param(["등록된 일정이 없어요"], marks=pytest.mark.now("2027-01-15T23:59:59"), id="일정없음"),
])
def test_E3_근무가_없는_오늘(page, server, expected):
    open_app(page, server)
    for value in expected:
        expect(card(page, "today")).to_contain_text(value)


def test_E4_E5_E6_달력_표시(page, server, db):
    seed(db)
    open_app(page, server)
    calendar(page)
    colors = {"2027-01-14": (227, 238, 255), "2027-01-11": (221, 245, 230), "2027-01-04": (127, 207, 152),
              "2027-01-20": (241, 243, 245), "2027-01-02": (241, 243, 245)}
    for day, rgb in colors.items():
        assert cell(page, day).evaluate("e => getComputedStyle(e).backgroundColor") == "rgb({}, {}, {})".format(*rgb)
    number = "e => getComputedStyle(e.querySelector('.num')).color"
    assert cell(page, "2027-01-01").evaluate(number) == "rgb(200, 30, 30)"
    assert cell(page, "2027-01-03").evaluate(number) != "rgb(200, 30, 30)"
    expect(page.locator("#grid .today")).to_have_attribute("data-date", "2027-01-15")

    assert page.locator(".legend span").all_inner_texts() == ["근무 예정", "근무 완료", "급여 지급 완료"]
    blue, green = "rgb(29, 78, 216)", "rgb(15, 74, 38)"
    for day, value, color in (("2027-01-04", "6", green), ("2027-01-05", "6.5", green), ("2027-01-11", "6", green),
                              ("2027-01-14", "6", blue)):
        expect(cell(page, day).locator(".hours")).to_have_text(value)
        assert cell(page, day).locator(".hours").evaluate(
            "e => [getComputedStyle(e).backgroundColor, getComputedStyle(e).color]") == [color, "rgb(255, 255, 255)"]
    expect(cell(page, "2027-01-20").locator(".hours")).to_have_count(0)
    expect(cell(page, "2027-01-20")).to_contain_text("휴무")

    pick(page, "2027-01-05", "1월 5일 (화)")
    for value in ("06:30~09:30", "15:30~19:00", "6시간 30분", "연장 30분", "84,500원", "급여 지급 완료"):
        expect(card(page, "day")).to_contain_text(value)
    names = card(page, "month").locator(".facts span")
    expect(names).to_have_text(["예상 근무", "확정 근무", "지급 예정 급여 (1/15 금)", "지급된 급여"])
    expect(card(page, "month")).to_contain_text("396,500원")  # 지급까지 끝난 주만
    pay = rows(db, "SELECT status, (extract(epoch FROM (am_end-am_start)+(pm_end-pm_start))/60)::int, hourly_wage"
                   " FROM work_days WHERE status <> 'off'")
    expected = sum((m * w + 30) // 60 for _, m, w in pay)
    confirmed = sum((m * w + 30) // 60 for s, m, w in pay if s == "completed")
    for value in (expected, confirmed):
        expect(card(page, "month")).not_to_contain_text(f"{value:,}원")
    shot(page, "month_guest")
    enter_admin(page)
    expect(names).to_have_text(["예상 근무", "예상 급여", "확정 근무", "확정 급여"])
    for value in (expected, confirmed):
        expect(card(page, "month")).to_contain_text(f"{value:,}원")
    button(page, "종료").tap()
    expect(names).to_have_count(4)

    page.get_by_label("다음 달").tap()
    expect(page.locator("#title")).to_have_text("2027년 2월")
    expect(cell(page, "2027-02-09")).to_have_attribute("aria-label", re.compile("설날 대체"))
    expect(card(page, "day")).to_have_count(0)  # 고른 날짜가 없으면 상자도 없다.

    # 다른 달을 보다가도 달력 탭을 다시 열면 이번 달과 오늘로 돌아온다.
    page.get_by_role("tab", name="홈").tap()
    expect(card(page, "today")).to_be_visible()
    calendar(page)
    expect(page.locator("#title")).to_have_text("2027년 1월")
    expect(card(page, "day")).to_contain_text("1월 15일 (금)")


def test_E7_E8_E9_관리자_진입(page, server, db):
    open_app(page, server)
    calendar(page)
    names = ("일정 추가", "근무 완료", "휴무로 설정", "메모 쓰기", "메모 고치기", "정산하기", "기본 설정", "종료")
    for name in names:
        expect(button(page, name)).to_have_count(0)
    for _ in range(5):  # 3초를 넘겨 5번
        tap_logo(page, 1)
        page.wait_for_timeout(850)
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.wait_for_timeout(3000)

    tap_logo(page)
    for wrong, message in (("12", "숫자 6자리"), ("000000", "4번 더 틀리면")):
        page.get_by_label("PIN 6자리").fill(wrong)
        button(page, "확인").tap()
        expect(page.get_by_role("dialog")).to_contain_text(message)
    for _ in range(4):
        page.get_by_label("PIN 6자리").fill("000000")
        button(page, "확인").tap()
        idle(page)
        page.wait_for_timeout(400)
    expect(page.get_by_role("dialog")).to_contain_text("잠겼어요")
    page.get_by_label("PIN 6자리").fill(PIN)
    button(page, "확인").tap()
    expect(page.get_by_role("dialog")).to_contain_text("여러 번 틀려서")
    with db.begin() as conn:
        conn.execute(text("UPDATE auth_attempts SET locked_until = NULL"))
    page.get_by_label("PIN 6자리").fill(PIN)
    button(page, "확인").tap()
    expect(button(page, "종료")).to_be_visible()

    button(page, "종료").tap()
    expect(button(page, "종료")).to_have_count(0)


def test_E10_E11_일정_관리(page, server, db):
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    button(page, "1월 일정 20일 만들기").tap()
    has_state(page, "2027-01-29", "scheduled")
    assert rows(db, "SELECT count(*) FROM work_days") == [(20,)]

    pick(page, "2027-01-16", "1월 16일 (토)")  # 휴일에 오전만 추가
    page.get_by_text("오후 근무", exact=True).tap()
    button(page, "일정 추가").tap()
    has_state(page, "2027-01-16", "scheduled")
    expect(card(page, "day")).to_contain_text("39,000원")

    pick(page, "2027-01-12", "1월 12일 (화)")  # 30분 단축해서 완료
    set_time(page, "오후 시작", "16:00")
    button(page, "근무 완료").tap()
    has_state(page, "2027-01-12", "completed")
    expect(card(page, "day")).to_contain_text("단축 30분")
    expect(card(page, "month")).to_contain_text("71,500원")
    assert rows(db, "SELECT pm_start, status FROM work_days WHERE work_date='2027-01-12'") == [(time(16, 0), "completed")]

    button(page, "예정으로 되돌리기").tap()
    has_state(page, "2027-01-12", "scheduled")

    set_time(page, "오전 시작", "11:00")  # 잘못된 시간
    button(page, "수정 저장").tap()
    expect(page.get_by_text("종료 시간은 시작 시간보다 늦어야")).to_be_visible()
    assert rows(db, "SELECT am_end FROM work_days WHERE work_date='2027-01-12'") == [(time(9, 30),)]

    pick(page, "2027-01-18", "1월 18일 (월)")  # 미래: 완료 버튼 없음
    expect(button(page, "근무 완료")).to_have_count(0)
    button(page, "휴무로 설정").tap()
    has_state(page, "2027-01-18", "off")
    button(page, "휴무 해제").tap()
    page.get_by_role("dialog").get_by_role("button", name="휴무 해제").tap()
    has_state(page, "2027-01-18", "none")
    assert rows(db, "SELECT count(*) FROM work_days WHERE work_date='2027-01-18'") == [(0,)]


def test_E12_E19_정산과_지급_취소(page, server, db):
    open_app(page, server)
    seed(db)
    with db.begin() as conn:  # 지난주를 미지급으로 되돌린 상태에서 시작
        conn.execute(text("UPDATE work_days SET payment_id = NULL"))
        conn.execute(text("DELETE FROM weekly_payments"))
    page.reload()
    expect(card(page, "next")).to_be_visible()
    enter_admin(page)
    calendar(page)
    dialog, week = page.get_by_role("dialog"), page.locator(".st-key-week_2027-01-04")
    week.get_by_role("button", name="정산하기").tap()
    confirm = dialog.get_by_role("button", name="지급 완료 처리")
    expect(confirm).to_be_visible()
    confirm.evaluate("e => { e.click(); e.click(); }")  # 빠르게 두 번
    has_state(page, "2027-01-04", "paid")
    assert rows(db, "SELECT week_start, amount, paid_on FROM weekly_payments") == [
        (date(2027, 1, 4), 396500, date(2027, 1, 15))]
    expect(page.locator(".st-key-week_2027-01-18").get_by_role("button", name="정산하기")).to_be_disabled()
    pick(page, "2027-01-04", "1월 4일 (월)")
    expect(button(page, "수정 저장")).to_have_count(0)
    expect(card(page, "day")).to_contain_text("급여 지급 완료")
    expect(week).to_have_count(0)
    for value in ("1월 4일 ~ 1월 10일", "30.5시간", "1월 15일 (금)", "396,500원"):
        expect(card(page, "day")).to_contain_text(value)

    card(page, "day").get_by_role("button", name="지급 취소").tap()
    dialog.get_by_role("button", name="지급 취소").tap()
    has_state(page, "2027-01-04", "completed")
    assert rows(db, "SELECT count(*) FROM weekly_payments") == [(0,)]
    expect(week.get_by_role("button", name="정산하기")).to_be_enabled()  # 정산 상자가 다시 나온다.


def test_E13_기본_설정(page, server, db):
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    button(page, "기본 설정").tap()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("시급 (원)").fill("14000")
    set_time(page, "오후 종료", "19:00", dialog)
    dialog.get_by_role("button", name="토", exact=True).tap()
    dialog.get_by_text("공휴일은 기본 휴무").tap()
    dialog.get_by_role("button", name="저장", exact=True).tap()
    expect(dialog).to_have_count(0)
    assert rows(db, "SELECT hourly_wage, pm_end, work_weekdays, holidays_off FROM settings ORDER BY effective_from DESC"
                    " LIMIT 1") == [(14000, time(19, 0), [1, 2, 3, 4, 5, 6], False)]
    page.get_by_label("다음 달").tap()
    # 2027년 2월: 월~토 24일, 공휴일도 근무
    button(page, "2월 일정 24일 만들기").tap()
    has_state(page, "2027-02-09", "scheduled")
    pick(page, "2027-02-06", "2월 6일 (토)")
    expect(card(page, "day")).to_contain_text("91,000원")


def test_E14_E16_메모와_공유(page, server, db):
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    memo = "<img src=x onerror=alert(1)> **별표** 30분 늦음"
    dialog = page.get_by_role("dialog")
    for name, value in (("메모 쓰기", "처음 메모"), ("메모 고치기", memo)):
        page.get_by_role("button", name=name).tap()
        dialog.get_by_role("textbox").fill(value)
        button(page, "메모 저장").tap()
        expect(dialog).to_have_count(0)
        expect(card(page, "day").get_by_test_id("stText")).to_have_text(value)
        idle(page)

    other = page.context.browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    guest = other.new_page()
    open_app(guest, server)
    expect(card(guest, "today").locator(".note p")).to_have_text(memo)  # 입력한 글자 그대로
    calendar(guest)
    expect(card(guest, "day").get_by_test_id("stText")).to_have_text(memo)
    expect(button(guest, "종료")).to_have_count(0)  # 관리자모드는 공유되지 않는다.
    button(page, "1월 일정 20일 만들기").tap()
    has_state(page, "2027-01-15", "scheduled")
    guest.reload()
    expect(card(guest, "today")).to_contain_text("근무 예정")
    other.close()
    assert page.browser_errors == []


def test_E21_날짜_선택_달력(page, server, db):
    """오늘이 선택되어 있고 공휴일이 빨간색이며, 고른 날짜로 저장된다."""
    seed(db)
    with db.begin() as conn:
        conn.execute(text("UPDATE work_days SET payment_id = NULL"))
        conn.execute(text("DELETE FROM weekly_payments"))
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    dialog = page.get_by_role("dialog")
    opener = dialog.locator("#open")

    def picker(day):
        return dialog.locator(f"button[data-pick='{day}']")

    page.locator(".st-key-week_2027-01-04").get_by_role("button", name="정산하기").tap()
    expect(opener).to_have_text("2027년 1월 15일 (금)")
    opener.tap()
    expect(picker("2027-01-15")).to_have_attribute("aria-pressed", "true")
    expect(picker("2027-01-16")).to_be_disabled()  # 지급일은 오늘까지만
    expect(picker("2027-01-01")).to_have_attribute("aria-label", re.compile("신정"))
    assert picker("2027-01-01").evaluate("e => getComputedStyle(e).color") == "rgb(200, 30, 30)"
    shot(page, "date_pick")
    picker("2027-01-11").tap()
    expect(opener).to_have_text("2027년 1월 11일 (월)")
    idle(page)
    dialog.get_by_role("button", name="지급 완료 처리").tap()
    has_state(page, "2027-01-04", "paid")
    assert rows(db, "SELECT paid_on FROM weekly_payments") == [(date(2027, 1, 11),)]

    button(page, "기본 설정").tap()
    dialog.get_by_label("시급 (원)").fill("15000")
    opener.tap()
    expect(picker("2027-01-15")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_label("다음 달").tap()
    expect(picker("2027-02-09")).to_have_attribute("aria-label", re.compile("설날 대체"))
    picker("2027-02-01").tap()
    idle(page)
    expect(dialog.get_by_label("시급 (원)")).to_have_value("15000")  # 먼저 적은 값이 남아 있다.
    dialog.get_by_role("button", name="저장", exact=True).tap()
    expect(dialog).to_have_count(0)
    assert rows(db, "SELECT effective_from, hourly_wage FROM settings ORDER BY 1 DESC LIMIT 1") == [
        (date(2027, 2, 1), 15000)]
    assert page.browser_errors == []


def test_E22_두_번_눌러_휴무(page, server, db):
    seed(db)
    open_app(page, server)
    calendar(page)

    def double(day):
        idle(page)
        page.wait_for_timeout(500)
        cell(page, day).tap()
        cell(page, day).tap()

    double("2027-01-21")  # 일반모드에서는 아무 일도 없다.
    expect(card(page, "day")).to_contain_text("1월 21일 (목)")
    idle(page)
    has_state(page, "2027-01-21", "scheduled")

    enter_admin(page)
    double("2027-01-21")
    has_state(page, "2027-01-21", "off")
    assert rows(db, "SELECT status FROM work_days WHERE work_date = '2027-01-21'") == [("off",)]
    double("2027-01-21")  # 다시 두 번 누르면 기본 시간으로 돌아온다.
    has_state(page, "2027-01-21", "scheduled")
    expect(cell(page, "2027-01-21")).to_contain_text("6")
    assert rows(db, "SELECT am_start, am_end, pm_start, pm_end FROM work_days WHERE work_date = '2027-01-21'") == [
        (time(6, 30), time(9, 30), time(15, 30), time(18, 30))]
    dialog = page.get_by_role("dialog")
    look = """e => [e, e.querySelector('.num'), e.querySelector('.hours')].map(
        x => x && [getComputedStyle(x).color, getComputedStyle(x).backgroundColor])"""
    usual = cell(page, "2027-01-22").evaluate(look)
    for day in ("2027-01-23", "2027-01-24"):  # 토요일, 일요일
        double(day)
        has_state(page, day, "scheduled")
        idle(page)
        page.wait_for_timeout(300)
        assert cell(page, day).evaluate(look) == usual
        assert rows(db, f"SELECT am_start, pm_end, hourly_wage FROM work_days WHERE work_date = '{day}'") == [
            (time(6, 30), time(18, 30), 13000)]
        double(day)  # 다시 두 번 누르면 "휴무" 글자 없이 원래 쉬는 날로 돌아간다.
        has_state(page, day, "off")
        expect(cell(page, day)).not_to_contain_text("휴무")
        assert rows(db, f"SELECT count(*) FROM work_days WHERE work_date = '{day}'") == [(0,)]
    double("2027-01-09")  # 정산된 주의 토요일
    expect(dialog).to_contain_text("이미 정산된 주")
    shot(page, "cannot_change_week")
    dialog.get_by_role("button", name="확인").tap()
    expect(dialog).to_have_count(0)

    idle(page)
    page.get_by_label("다음 달").tap()
    expect(page.locator("#title")).to_have_text("2027년 2월")
    double("2027-02-09")  # 평일 공휴일(대체공휴일)
    has_state(page, "2027-02-09", "scheduled")
    idle(page)
    page.wait_for_timeout(300)
    assert cell(page, "2027-02-09").evaluate(look) == usual
    shot(page, "holiday_work")
    double("2027-02-09")
    has_state(page, "2027-02-09", "off")
    assert cell(page, "2027-02-09").evaluate("e => getComputedStyle(e.querySelector('.num')).color") == "rgb(200, 30, 30)"
    page.get_by_label("이전 달").tap()
    expect(page.locator("#title")).to_have_text("2027년 1월")

    dialog = page.get_by_role("dialog")
    for day, state, message in (("2027-01-12", "completed", "근무 완료된 날"), ("2027-01-05", "paid", "급여 지급까지 끝난 날")):
        double(day)
        expect(dialog).to_contain_text(message)
        dialog.get_by_role("button", name="확인").tap()
        expect(dialog).to_have_count(0)
        has_state(page, day, state)
    assert rows(db, "SELECT count(*) FROM work_days WHERE status = 'completed'") == [(8,)]

    # 천천히 두 번 누르면 날짜만 선택된다.
    for _ in range(2):
        cell(page, "2027-01-22").tap()
        page.wait_for_timeout(700)
    idle(page)
    has_state(page, "2027-01-22", "scheduled")
    assert page.browser_errors == []


def test_E23_합계는_시간으로(page, server, db):
    open_app(page, server)
    expect(page.locator("#logo")).to_have_text("선우네 돌봄 스케쥴")
    expect(page).to_have_title("선우네 돌봄 스케쥴")
    calendar(page)
    expect(card(page, "month")).to_contain_text("0일 · 0시간")
    seed(db)
    page.reload()
    calendar(page)
    expect(card(page, "month")).to_contain_text("8일 · 48.5시간")  # 완료 8일, 하루는 6.5시간
    expect(card(page, "month")).not_to_contain_text("분")


def test_E24_홈에서_메모_쓰고_지우기(page, server, db):
    open_app(page, server)
    expect(page.locator(".st-key-memo_open")).to_have_count(0)
    enter_admin(page)
    dialog = page.get_by_role("dialog")
    page.get_by_role("button", name="메모 쓰기").tap()
    expect(dialog).to_contain_text("1월 15일 (금)")
    dialog.get_by_role("textbox").fill("간식은 냉장고에 있어요")
    expect(dialog.get_by_text("Press")).to_be_hidden()  # Streamlit의 영어 안내문
    shot(page, "memo_dialog")
    button(page, "메모 저장").tap()
    expect(card(page, "today").locator(".note p")).to_have_text("간식은 냉장고에 있어요")
    assert rows(db, "SELECT work_date, memo FROM day_memos") == [(date(2027, 1, 15), "간식은 냉장고에 있어요")]
    idle(page)
    page.wait_for_timeout(300)
    shot(page, "home_admin")

    calendar(page)  # 달력의 날짜 카드: 시급 줄은 없고, 메모 버튼이 일정 편집보다 위에 있다.
    expect(card(page, "day")).not_to_contain_text("시급")
    memo_y = page.locator(".st-key-memo_open").bounding_box()["y"]
    assert memo_y < button(page, "일정 추가").bounding_box()["y"] - 200
    page.get_by_role("button", name="메모 고치기").tap()
    expect(dialog.get_by_role("textbox")).to_have_value("간식은 냉장고에 있어요")
    button(page, "메모 지우기").tap()
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("button", name="메모 쓰기")).to_be_visible()
    assert rows(db, "SELECT count(*) FROM day_memos") == [(0,)]
    assert page.browser_errors == []


def test_E25_시간_선택_범위(page, server, db):
    seed(db)
    with db.begin() as conn:  # 범위를 좁히기 전에 저장한 시간은 목록에 남아 값이 바뀌지 않는다.
        conn.execute(text("UPDATE work_days SET pm_end = '21:30' WHERE work_date = '2027-01-22'"))
    open_app(page, server)
    calendar(page)
    enter_admin(page)

    def choices(label, root=page):
        idle(page)
        box = root.get_by_role("combobox", name=label)
        box.tap()
        options = page.get_by_role("option")
        expect(options.first).to_be_visible()
        seen, last = [], None
        while last != seen[-1:]:  # 긴 목록은 보이는 만큼만 그려지므로 끝까지 내려가며 모은다.
            last = seen[-1:]
            seen += [t for t in options.all_inner_texts() if t not in seen]
            options.last.scroll_into_view_if_needed()
            page.wait_for_timeout(150)
        page.get_by_role("option", selected=True).tap()
        return seen[0], seen[-1], len(seen)

    expected = {"오전 시작": ("06:30", "11:30", 11), "오전 종료": ("07:00", "12:00", 11),
                "오후 시작": ("12:00", "20:30", 18), "오후 종료": ("12:30", "21:00", 18)}
    pick(page, "2027-01-21", "1월 21일 (목)")
    for label, result in expected.items():
        assert choices(label) == result, label
    pick(page, "2027-01-22", "1월 22일 (금)")
    assert choices("오후 종료") == ("12:30", "21:30", 19)

    button(page, "기본 설정").tap()
    dialog = page.get_by_role("dialog")
    for label, result in expected.items():
        assert choices(label, dialog) == result, label


def test_E26_PIN_확인하는_중_표시(page, server, db):
    open_app(page, server)
    tap_logo(page)
    dialog = page.get_by_role("dialog")
    waiting = dialog.get_by_role("button", name="확인하는 중…")

    def submit_slowly(pin, name=None):
        with db.begin() as conn:  # 이 행을 잡고 있는 동안 서버의 PIN 확인이 끝나지 않는다.
            conn.execute(text("SELECT * FROM auth_attempts FOR UPDATE"))
            page.get_by_label("PIN 6자리").fill(pin)
            button(page, "확인").tap()
            expect(waiting).to_be_visible(timeout=500)
            expect(waiting).to_be_disabled()
            page.wait_for_timeout(1500)
            expect(waiting).to_be_visible()
            if name:
                shot(page, name)

    submit_slowly("000000")
    expect(dialog).to_contain_text("4번 더 틀리면")
    expect(button(page, "확인")).to_be_enabled()
    expect(waiting).to_have_count(0)
    submit_slowly(PIN, "pin_wait")
    expect(button(page, "종료")).to_be_visible()
    expect(dialog).to_have_count(0)
    assert rows(db, "SELECT fail_count FROM auth_attempts WHERE scope = 'admin'") == [(0,)]
    assert page.browser_errors == []


def test_E27_모든_버튼의_대기_표시(page, server, db):
    open_app(page, server)
    enter_admin(page)
    busy = page.locator("button[aria-busy=true]")

    def press_slowly(target, name=None):
        with db.begin() as conn:  # 저장 잠금을 잡고 있는 동안 서버의 저장이 끝나지 않는다.
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": WRITE_LOCK_KEY})
            target.tap()
            expect(busy).to_have_count(1, timeout=500)
            page.wait_for_timeout(1500)
            expect(busy).to_have_count(1)
            if name:
                shot(page, name)
            target.dispatch_event("click")  # 다시 눌러도 한 번만 처리된다.
        expect(busy).to_have_count(0)

    page.get_by_role("button", name="메모 쓰기").tap()
    page.get_by_role("dialog").get_by_role("textbox").fill("간식 챙겨 주세요")
    press_slowly(page.get_by_role("dialog").locator("[data-testid=stFormSubmitButton] button"), "busy_memo")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert rows(db, "SELECT memo FROM day_memos") == [("간식 챙겨 주세요",)]

    calendar(page)
    press_slowly(page.locator("[class*=st-key-edit_][class*=_complete] button"), "busy_complete")
    has_state(page, "2027-01-15", "completed")
    expect(button(page, "예정으로 되돌리기")).to_be_visible()  # 글자가 원래대로 보인다.

    # 저장하지 못해도 표시가 남지 않는다.
    idle(page)
    set_time(page, "오전 시작", "11:00")
    button(page, "수정 저장").tap()
    expect(page.get_by_text("종료 시간은 시작 시간보다 늦어야")).to_be_visible()
    expect(busy).to_have_count(0)
    expect(button(page, "수정 저장")).to_be_visible()
    button(page, "종료").tap()
    expect(page.locator(".st-key-admin_bar")).to_have_count(0)
    assert page.browser_errors == []


def test_E28_정산할_때_남은_근무_완료_처리(page, server, db):
    seed(db)
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    dialog, week = page.get_by_role("dialog"), page.locator(".st-key-week_2027-01-11")
    later = page.locator(".st-key-week_2027-01-18")
    expect(later).to_contain_text("아직 지나지 않은 근무가 4일 있어요.")
    expect(later.get_by_role("button", name="정산하기")).to_be_disabled()

    week.get_by_role("button", name="정산하기").tap()
    for value in ("2일 있어요", "1월 14일 (목)", "6시간 · 78,000원", "1월 15일 (금)", "6.5시간 · 84,500원"):
        expect(dialog).to_contain_text(value)
    shot(page, "complete_week")
    button(page, "아니요").tap()
    expect(dialog).to_have_count(0)
    has_state(page, "2027-01-14", "scheduled")

    idle(page)
    week.get_by_role("button", name="정산하기").tap()
    green = "rgb(15, 74, 38)"
    expect(button(page, "네, 완료 처리할게요")).to_have_css("background-color", green)
    button(page, "네, 완료 처리할게요").tap()
    confirm = dialog.get_by_role("button", name="지급 완료 처리")  # 이어서 정산 창이 열린다.
    expect(confirm).to_be_visible()
    expect(confirm).to_have_css("background-color", green)
    shot(page, "settle_dialog")
    expect(dialog).to_contain_text("5일 · 30.5시간")
    expect(dialog).to_contain_text("396,500원")
    has_state(page, "2027-01-15", "completed")
    assert rows(db, "SELECT count(*) FROM weekly_payments") == [(1,)]  # 아직 지급 완료는 아니다.
    confirm.tap()
    has_state(page, "2027-01-15", "paid")
    expect(dialog).to_have_count(0)
    assert rows(db, "SELECT total_minutes, amount FROM weekly_payments WHERE week_start = '2027-01-11'") == [(1830, 396500)]
    assert page.browser_errors == []


def test_E29_메모가_있는_날짜_표시(page, server, db):
    seed(db)
    with db.begin() as conn:  # 급여 지급 완료일과 쉬는 날에도 보인다.
        conn.execute(text("INSERT INTO day_memos (work_date, memo) VALUES ('2027-01-05', '가'), ('2027-01-16', '나')"))
    open_app(page, server)  # 일반모드
    calendar(page)
    dot = "e => getComputedStyle(e, '::after').content !== 'none'"
    marked = page.locator("button[data-date]").evaluate_all(f"list => list.filter({dot}).map(e => e.dataset.date)")
    assert marked == ["2027-01-05", "2027-01-13", "2027-01-15", "2027-01-16"]
    expect(cell(page, "2027-01-13")).to_have_attribute("aria-label", re.compile("메모 있음"))
    expect(cell(page, "2027-01-14")).not_to_have_attribute("aria-label", re.compile("메모"))
    shot(page, "memo_dots")

    enter_admin(page)
    pick(page, "2027-01-13", "1월 13일 (수)")
    page.get_by_role("button", name="메모 고치기").tap()
    button(page, "메모 지우기").tap()
    expect(cell(page, "2027-01-13")).not_to_have_attribute("aria-label", re.compile("메모"))
    assert not cell(page, "2027-01-13").evaluate(dot)
    assert page.browser_errors == []


def test_E30_누른_날짜에_커서가_남음(page, server, db):
    seed(db)
    open_app(page, server)
    calendar(page)
    for day, label in (("2027-01-21", "1월 21일 (목)"), ("2027-01-12", "1월 12일 (화)")):
        cell(page, day).click()  # PC 마우스
        expect(card(page, "day")).to_contain_text(label)
        idle(page)
        page.wait_for_timeout(200)
        # 달력이 갱신돼도 누른 칸이 그대로 있어야 커서가 첫 칸으로 옮겨 가지 않는다.
        assert cell(page, day).evaluate("e => e.getRootNode().activeElement === e")
        assert cell(page, day).evaluate("e => getComputedStyle(e).userSelect") == "none"


def test_E31_세_번_눌러_완료_되돌리기(page, server, db):
    seed(db)
    with db.begin() as conn:  # 고친 시간이 그대로 남는지 본다.
        conn.execute(text("UPDATE work_days SET pm_end = '19:00' WHERE work_date = '2027-01-12'"))
    open_app(page, server)
    calendar(page)
    dialog = page.get_by_role("dialog")

    def tap(day, times, gap=0):
        idle(page)
        page.wait_for_timeout(500)
        for _ in range(times):
            cell(page, day).tap()
            page.wait_for_timeout(gap)

    tap("2027-01-12", 3)  # 일반모드에서는 아무 일도 없다.
    idle(page)
    has_state(page, "2027-01-12", "completed")

    enter_admin(page)
    query = "SELECT status, am_start, pm_end, hourly_wage FROM work_days WHERE work_date = '2027-01-12'"
    before = rows(db, query)[0]
    tap("2027-01-12", 3, gap=250)  # 사람이 누르는 빠르기
    has_state(page, "2027-01-12", "scheduled")
    assert rows(db, query) == [("scheduled", *before[1:])]
    expect(dialog).to_have_count(0)

    tap("2027-01-11", 6)  # 더 많이 눌러도 휴무까지 가지 않는다.
    has_state(page, "2027-01-11", "scheduled")
    page.wait_for_timeout(700)
    idle(page)
    has_state(page, "2027-01-11", "scheduled")
    expect(dialog).to_have_count(0)

    tap("2027-01-13", 2)  # 두 번이면 방법을 알려준다.
    expect(dialog.get_by_test_id("stMarkdownContainer").locator("p").filter(has_text="요.")).to_have_text(
        ["1월 13일 (수)은 근무 완료된 날이에요.", "빠르게 세 번 누르면 예정으로 돌아가요."])  # 문장마다 한 줄
    shot(page, "cannot_change")
    dialog.get_by_role("button", name="확인").tap()
    expect(dialog).to_have_count(0)
    has_state(page, "2027-01-13", "completed")

    tap("2027-01-05", 3)  # 급여 지급 완료일은 안내만 하고 그대로다.
    expect(dialog).to_contain_text("지급 취소")
    shot(page, "cannot_change_paid")
    has_state(page, "2027-01-05", "paid")
    assert page.browser_errors == []


@pytest.mark.parametrize("last", [
    pytest.param("2027년 2월", marks=pytest.mark.now("2027-01-27T10:00:00"), id="평소"),
    pytest.param("2027년 3월", marks=pytest.mark.now("2027-01-28T00:00:00"), id="끝에서_두번째_근무일"),
    pytest.param("2027년 3월", marks=pytest.mark.now("2027-01-31T10:00:00"), id="마지막_근무일_뒤_주말"),
])
def test_E32_일반모드에서_볼_수_있는_달(page, server, db, last):
    seed(db)
    open_app(page, server)
    calendar(page)
    title, before, after = page.locator("#title"), page.get_by_label("이전 달"), page.get_by_label("다음 달")
    expect(title).to_have_text("2027년 1월")
    before.tap()
    expect(title).to_have_text("2026년 12월")  # 달력의 첫 달
    expect(before).to_be_disabled()
    after.tap()
    expect(title).to_have_text("2027년 1월")
    for month in ("2027년 2월", "2027년 3월"):
        after.tap()
        expect(title).to_have_text(month)
        expect(before).to_be_enabled()
        if month == last:
            break
        expect(after).to_be_enabled()
    expect(after).to_be_disabled()
    shot(page, "last_month")

    enter_admin(page)  # 관리자모드는 제한이 없다.
    page.get_by_role("tab", name="홈").tap()
    calendar(page)
    for month in ("2027년 2월", "2027년 3월", "2027년 4월"):
        after.tap()
        expect(title).to_have_text(month)
    button(page, "종료").tap()
    expect(title).to_have_text("2027년 1월")  # 볼 수 없는 달에서 종료하면 이번 달로 온다.
    expect(before).to_be_enabled()
    assert page.browser_errors == []


def test_E33_지급_예정_급여가_쌓임(page, server, db):
    seed(db)
    open_app(page, server)
    calendar(page)
    values, names = (card(page, "month").locator(f".facts {tag}") for tag in ("b", "span"))
    expect(values.nth(2)).to_have_text("234,000원")  # 월·화·수 완료
    expect(values.nth(3)).to_have_text("396,500원")
    row, value = names.nth(2).bounding_box(), values.nth(2).bounding_box()
    assert row["height"] < 30 and row["x"] + row["width"] <= value["x"]  # 한 줄에 들어간다.
    card(page, "month").scroll_into_view_if_needed()
    shot(page, "month_box")

    enter_admin(page)
    pick(page, "2027-01-14", "1월 14일 (목)")
    button(page, "근무 완료").tap()
    has_state(page, "2027-01-14", "completed")
    button(page, "종료").tap()
    expect(values.nth(2)).to_have_text("312,000원")  # 하루치가 더해진다.

    # 지급 완료 처리를 하면 다음 지급일로 넘어간다. 1/18 주는 근무가 없어서 건너뛴다.
    with db.begin() as conn:
        conn.execute(text("UPDATE work_days SET status = 'off', am_start = NULL, am_end = NULL, pm_start = NULL,"
                          " pm_end = NULL WHERE work_date BETWEEN '2027-01-18' AND '2027-01-24'"))
    page.reload()
    calendar(page)
    enter_admin(page)
    page.locator(".st-key-week_2027-01-11").get_by_role("button", name="정산하기").tap()
    button(page, "네, 완료 처리할게요").tap()
    page.get_by_role("dialog").get_by_role("button", name="지급 완료 처리").tap()
    has_state(page, "2027-01-15", "paid")
    button(page, "종료").tap()
    expect(names.nth(2)).to_have_text("지급 예정 급여 (1/29 금)")
    expect(values.nth(2)).to_have_text("0원")
    expect(values.nth(3)).to_have_text("793,000원")
    enter_admin(page)
    page.wait_for_timeout(500)
    cell(page, "2027-01-29").tap()  # 금요일이 휴무가 되면 목요일이 지급일이다.
    cell(page, "2027-01-29").tap()
    has_state(page, "2027-01-29", "off")
    button(page, "종료").tap()
    expect(names.nth(2)).to_have_text("지급 예정 급여 (1/28 목)")

    page.get_by_label("다음 달").tap()  # 다른 달에는 나오지 않는다.
    expect(names).to_have_text(["예상 근무", "확정 근무", "지급된 급여"])
    assert page.browser_errors == []


def test_E34_기기에서_관리자모드_유지(page, server, db):
    seed(db)
    open_app(page, server)
    cookies = lambda: {c["name"]: c for c in page.context.cookies()}
    assert "care_admin" not in cookies()
    with page.expect_response("**/session/remember") as answer:
        enter_admin(page)
    assert answer.value.status == 204
    cookie = cookies()["care_admin"]
    assert cookie["httpOnly"] and cookie["sameSite"] == "Lax" and cookie["expires"] > time_module.time() + 399 * 86400
    assert PIN not in cookie["value"] and "care_admin" not in page.evaluate("document.cookie")

    page.reload()  # 새로고침
    expect(button(page, "종료")).to_be_visible()
    server.stop()
    server.start()  # 서버가 잠들었다 깨거나 새로 배포된 뒤
    page.goto(server.url)
    expect(button(page, "종료")).to_be_visible()
    calendar(page)
    pick(page, "2027-01-14", "1월 14일 (목)")
    button(page, "근무 완료").tap()  # 저장도 된다.
    has_state(page, "2027-01-14", "completed")

    other = page.context.browser.new_context()  # 다른 기기는 그대로 일반모드다.
    guest = other.new_page()
    guest.goto(server.url)
    expect(card(guest, "next")).to_be_visible()
    expect(button(guest, "종료")).to_have_count(0)
    body, _, signature = cookie["value"].rpartition(".")
    for fake in ("1", "9999999999.a.b", f"9{body}.{signature}", f"{body}.{'0' * 64}", "가"):  # 고친 표식은 통하지 않는다.
        assert other.request.post(f"{server.url}/session/remember", data=fake).status == 403
        if fake.isascii():
            other.add_cookies([{"name": "care_admin", "value": fake, "url": server.url}])
            guest.reload()
            expect(card(guest, "next")).to_be_visible()
            expect(button(guest, "종료")).to_have_count(0)
    assert other.request.post(f"{server.url}/session/remember", data=cookie["value"]).status == 403
    other.close()

    with page.expect_response("**/session/forget"):
        button(page, "종료").tap()
    expect(button(page, "종료")).to_have_count(0)
    assert "care_admin" not in cookies()
    page.reload()
    expect(card(page, "next")).to_be_visible()
    expect(button(page, "종료")).to_have_count(0)
    enter_admin(page)  # 다시 켜면 다시 기억한다.
    page.wait_for_timeout(500)
    page.reload()
    expect(button(page, "종료")).to_be_visible()
    assert page.browser_errors == []


def test_E35_세_번_눌러_완료_처리(page, server, db):
    seed(db)
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    dialog = page.get_by_role("dialog")

    def tap(day, times, gap=0):
        idle(page)
        page.wait_for_timeout(500)
        for _ in range(times):
            cell(page, day).tap()
            page.wait_for_timeout(gap)

    query = "SELECT status, am_start, am_end, pm_start, pm_end, hourly_wage FROM work_days WHERE work_date = '2027-01-15'"
    before = rows(db, query)[0]  # 오늘, 6.5시간
    tap("2027-01-15", 3, gap=250)
    has_state(page, "2027-01-15", "completed")
    assert rows(db, query) == [("completed", *before[1:])]
    tap("2027-01-15", 3)  # 다시 세 번이면 예정으로 돌아온다.
    has_state(page, "2027-01-15", "scheduled")
    assert rows(db, query) == [before]

    tap("2027-01-14", 6)  # 더 많이 눌러도 한 번만 바뀐다.
    has_state(page, "2027-01-14", "completed")
    page.wait_for_timeout(700)
    idle(page)
    has_state(page, "2027-01-14", "completed")
    expect(dialog).to_have_count(0)

    tap("2027-01-15", 2, gap=250)  # 두 번은 그대로 휴무다.
    has_state(page, "2027-01-15", "off")

    tap("2027-01-18", 3)  # 아직 오지 않은 날
    expect(dialog).to_contain_text("아직 오지 않은 날이에요.")
    dialog.get_by_role("button", name="확인").tap()
    expect(dialog).to_have_count(0)
    has_state(page, "2027-01-18", "scheduled")
    assert page.browser_errors == []


def test_E36_두_달에_걸친_주는_지급일이_있는_달에만(page, server, db):
    seed(db)
    open_app(page, server)
    enter_admin(page)
    calendar(page)
    weeks = page.locator("[class*=st-key-week_]")

    def shown():
        return weeks.evaluate_all("list => list.map(e => [...e.classList].find(c => c.startsWith('st-key-week_')).slice(12))")

    def go(month):
        page.get_by_label("다음 달").tap()
        expect(page.locator("#title")).to_have_text(month)
        idle(page)

    assert shown() == ["2026-12-28", "2027-01-11", "2027-01-18", "2027-01-25"]  # 1/4 주는 정산 완료
    color = "e => getComputedStyle(e).backgroundColor"
    settle = weeks.nth(1).get_by_role("button", name="정산하기")
    assert card(page, "settle").evaluate(color) == cell(page, "2027-01-11").evaluate(color)
    assert weeks.nth(1).evaluate(color) == "rgb(255, 255, 255)"
    assert settle.evaluate(color) == cell(page, "2027-01-11").locator(".hours").evaluate(color)
    card(page, "settle").screenshot(path=SHOTS / "settle_box.png")
    go("2027년 2월")
    assert shown() == ["2027-02-01", "2027-02-08", "2027-02-15", "2027-02-22"]
    go("2027년 3월")
    assert shown() == ["2027-03-01", "2027-03-08", "2027-03-15", "2027-03-22"]
    button(page, re.compile("3월 일정 .*만들기")).tap()
    has_state(page, "2027-03-31", "scheduled")
    go("2027년 4월")
    button(page, re.compile("4월 일정 .*만들기")).tap()
    has_state(page, "2027-04-02", "scheduled")
    expect(weeks).to_have_count(5)
    assert shown() == ["2027-03-29", "2027-04-05", "2027-04-12", "2027-04-19", "2027-04-26"]  # 4/2 금 ~ 4/30 금

    for day in ("2027-04-02", "2027-04-01"):  # 목·금을 쉬면 지급일이 3/31이라 3월로 옮겨 간다.
        idle(page)
        page.wait_for_timeout(500)
        cell(page, day).tap()
        cell(page, day).tap()
        has_state(page, day, "off")
    expect(page.locator(".st-key-week_2027-03-29")).to_have_count(0)
    page.get_by_label("이전 달").tap()
    expect(page.locator(".st-key-week_2027-03-29")).to_be_visible()
    assert page.browser_errors == []
