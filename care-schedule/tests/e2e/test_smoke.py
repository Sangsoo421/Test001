"""STEP 2 전체 흐름. 오늘은 2027-01-15(금)로 고정되어 있다."""

import re
from pathlib import Path

from playwright.sync_api import expect
from sqlalchemy import text

from tests.conftest import PASSWORD, PIN

SHOTS = Path(__file__).with_name("screenshots")


def shot(page, name):
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=SHOTS / f"{name}.png", full_page=True)


def cell(page, day):
    return page.locator(f"button[data-date='{day}']")


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def tap_logo(page, times=5):
    for _ in range(times):
        page.locator("#logo").tap()


def pick(page, day, title):
    cell(page, day).tap()
    expect(page.locator(".st-key-card_day").get_by_role("heading", name=title)).to_be_visible()
    # 이전 날짜의 입력창이 남아 있지 않게 다 그려질 때까지 기다린다.
    expect(page.locator("[data-testid=stApp][data-test-script-state=notRunning]")).to_be_visible()


def no_side_scroll(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_전체_흐름(page, server, db):
    page.goto(server.url)
    expect(page).to_have_url(re.compile("/session/login$"))
    page.get_by_label("비밀번호").fill("wrong")
    button(page, "들어가기").tap()
    expect(page.get_by_role("alert")).to_contain_text("맞지 않아요")
    page.get_by_label("비밀번호").fill(PASSWORD)
    button(page, "들어가기").tap()
    expect(page.get_by_role("heading", name="오늘 2027년 1월 15일 (금)")).to_be_visible()

    # 4번은 반응 없음, 이어서 1번 더 누르면 PIN 입력
    tap_logo(page, 4)
    page.wait_for_timeout(700)
    expect(page.get_by_label("PIN 6자리")).to_have_count(0)
    tap_logo(page, 1)
    page.get_by_label("PIN 6자리").fill("000000")
    button(page, "확인").tap()
    expect(page.get_by_text("4번 더 틀리면")).to_be_visible()
    page.get_by_label("PIN 6자리").fill(PIN)
    button(page, "확인").tap()
    expect(button(page, "종료")).to_be_visible()

    page.get_by_role("tab", name="달력").tap()
    button(page, "1월 일정 20일 만들기").tap()
    expect(page.locator(".st-key-card_month")).to_contain_text("1,560,000원")
    expect(cell(page, "2027-01-05")).to_have_class(re.compile("scheduled"))
    no_side_scroll(page)

    # 달력은 일요일부터 시작하고, 날짜가 자기 요일 아래에 있다.
    names = page.locator("#names span")
    assert names.all_inner_texts() == list("일월화수목금토")
    for index, day in ((0, "2027-01-03"), (1, "2027-01-04"), (5, "2027-01-01"), (6, "2027-01-02")):
        assert abs(names.nth(index).bounding_box()["x"] - cell(page, day).bounding_box()["x"]) < 1

    # 화요일은 25분 연장해서 완료
    pick(page, "2027-01-05", "1월 5일 (화)")
    end = page.get_by_role("group", name="오후 종료")
    if end.count() == 0:
        shot(page, "time_input")
        end = page.get_by_label("오후 종료")
    segments = end.get_by_role("spinbutton")
    assert segments.count() == 2, end.first.evaluate("e => e.outerHTML")
    segments.nth(0).click()
    page.keyboard.type("1855")
    page.keyboard.press("Tab")
    button(page, "근무 완료").tap()
    expect(cell(page, "2027-01-05")).to_have_class(re.compile("completed"))
    expect(page.locator(".st-key-card_day")).to_contain_text("연장 25분")
    expect(page.locator(".st-key-card_day")).to_contain_text("83,417원")

    for n, name in ((4, "월"), (6, "수"), (7, "목"), (8, "금")):
        pick(page, f"2027-01-0{n}", f"1월 {n}일 ({name})")
        button(page, "근무 완료").tap()
        expect(cell(page, f"2027-01-0{n}")).to_have_class(re.compile("completed"))

    week = page.locator(".st-key-week_2027-01-04")
    week.get_by_role("button", name="정산하기").tap()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("395,417원")
    shot(page, "settle")
    dialog.get_by_role("button", name="지급 완료 처리").tap()
    expect(cell(page, "2027-01-05")).to_have_class(re.compile("paid"))
    assert cell(page, "2027-01-05").evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(237, 228, 255)"
    with db.connect() as conn:
        assert conn.execute(text("SELECT total_minutes, amount FROM weekly_payments")).all() == [(1825, 395417)]
    shot(page, "calendar_admin")

    # 지급 취소 → 초록색, 다시 정산 → 보라색
    week.get_by_role("button", name="지급 취소").tap()
    dialog.get_by_role("button", name="지급 취소").tap()
    expect(cell(page, "2027-01-05")).to_have_class(re.compile("completed"))
    week.get_by_role("button", name="정산하기").tap()
    dialog.get_by_role("button", name="지급 완료 처리").tap()
    expect(cell(page, "2027-01-05")).to_have_class(re.compile("paid"))

    # 메모는 입력한 글자 그대로 보인다.
    pick(page, "2027-01-15", "1월 15일 (금)")
    page.get_by_label("메모").fill("<b>병원</b> 방문")
    button(page, "메모 저장").tap()
    expect(page.locator(".st-key-card_day [data-testid=stText]")).to_have_text("<b>병원</b> 방문")

    # 기본 설정: 오늘부터 시급 14,000원
    button(page, "기본 설정").tap()
    expect(dialog.get_by_label("시급 (원)")).to_have_value("13000")
    shot(page, "settings")
    dialog.get_by_label("시급 (원)").fill("14000")
    dialog.get_by_role("button", name="저장", exact=True).tap()
    expect(page.locator(".st-key-card_day")).to_contain_text("84,000원")

    # 휴무와 일정 취소
    pick(page, "2027-01-18", "1월 18일 (월)")
    button(page, "휴무로 설정").tap()
    expect(cell(page, "2027-01-18")).to_have_class(re.compile("off"))
    pick(page, "2027-01-19", "1월 19일 (화)")
    button(page, "일정 취소").tap()
    dialog.get_by_role("button", name="일정 취소").tap()
    expect(cell(page, "2027-01-19")).to_have_class(re.compile("none"))

    # 달 이동과 공휴일
    page.get_by_label("이전 달").tap()
    expect(page.locator("#title")).to_have_text("2026년 12월")
    assert "holiday" in cell(page, "2026-12-25").get_attribute("class")
    page.get_by_label("다음 달").tap()
    expect(page.locator("#title")).to_have_text("2027년 1월")

    # 관리자모드 종료 → 조회만 가능
    button(page, "종료").tap()
    expect(button(page, "종료")).to_have_count(0)
    pick(page, "2027-01-15", "1월 15일 (금)")
    for name in ("수정 저장", "근무 완료", "메모 저장", "정산하기", "지급 취소", "기본 설정"):
        expect(button(page, name)).to_have_count(0)
    shot(page, "calendar_view")

    # 서버를 다시 시작해도 로그인과 데이터가 유지된다.
    server.stop()
    server.start()
    page.goto(server.url)
    expect(page.locator(".st-key-card_last_week")).to_contain_text("395,417원")
    expect(page.locator(".st-key-card_next")).to_contain_text("1월 20일 (수)")
    expect(page.locator(".st-key-card_memo")).to_contain_text("<b>병원</b> 방문")
    no_side_scroll(page)
    shot(page, "home")
    assert page.browser_errors == []


def test_로그인_없이_다른_주소로_들어와도_데이터가_보이지_않음(page, server):
    """Streamlit은 모르는 주소에도 화면 HTML을 내려주므로 첫 화면의 로그인 확인을 거치지 않는다."""
    page.goto(server.url + "/calendar")
    expect(page.get_by_text("로그인이 필요해요.")).to_be_visible(timeout=20000)
    expect(page.locator(".st-key-card_today")).to_have_count(0)
    expect(page.get_by_role("tab")).to_have_count(0)
