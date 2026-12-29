"""여러 화면 폭에서 가로 스크롤, 글자 잘림, 터치 크기, 글꼴을 확인하고 캡처를 남긴다."""

import json
import urllib.request

import pytest
from playwright.sync_api import expect
from sqlalchemy import text

from tests.conftest import PIN
from tests.e2e.test_smoke import SHOTS, button, cell, pick, shot, tap_logo

LONG_MEMO = "병원 예약이 있어서 오후에는 30분 일찍 와 주세요. " * 5 + "https://example.com/" + "a" * 80

SEED = f"""
INSERT INTO weekly_payments (week_start, total_minutes, amount, paid_on) VALUES ('2027-01-04', 1830, 396500, '2027-01-09');
INSERT INTO work_days (work_date, status, am_start, am_end, pm_start, pm_end, base_minutes, hourly_wage, payment_id)
SELECT d, CASE WHEN d < '2027-01-14' THEN 'completed' ELSE 'scheduled' END, '06:30', '09:30', '15:30',
       CASE WHEN d IN ('2027-01-05', '2027-01-15') THEN time '19:00' ELSE '18:30' END, 360, 13000,
       CASE WHEN d < '2027-01-10' THEN (SELECT id FROM weekly_payments) END
FROM (SELECT g::date AS d FROM generate_series(date '2027-01-04', '2027-01-29', '1 day') g) x
WHERE extract(isodow FROM d) < 6 AND d <> '2027-01-20';
INSERT INTO work_days (work_date, status, base_minutes, hourly_wage) VALUES ('2027-01-20', 'off', 0, 13000);
INSERT INTO day_memos (work_date, memo) VALUES ('2027-01-15', '{LONG_MEMO}'), ('2027-01-13', '간식 챙겨 주세요');
"""

# 화면 밖으로 나가거나 상자 안에서 잘린 요소를 찾는다(컴포넌트 내부 포함).
PROBLEMS = """() => {
  const found = [], walk = (root) => root.querySelectorAll("*").forEach((e) => {
    if (e.shadowRoot) walk(e.shadowRoot);
    const box = e.getBoundingClientRect(), style = getComputedStyle(e);
    if (!box.width || !box.height || style.visibility === "hidden" || style.position === "absolute") return;
    const name = e.tagName + "." + e.className + ": " + (e.textContent || "").slice(0, 30);
    if (box.right > innerWidth + 1 || box.left < -1) found.push("화면 밖 " + name);
    if (e.matches("button, b, dd, dt, h3, p, .badge") && e.scrollWidth > e.clientWidth + 1 && e.clientWidth)
      found.push("잘림 " + name);
    if (e.matches("[data-testid=stHorizontalBlock]") && e.scrollWidth > e.clientWidth + 1) found.push("안쪽 가로 스크롤 " + name);
    if (e.matches("[data-testid=stSelectbox]") && box.height < 70) found.push("낮은 입력칸 " + box.height);
    if (e.matches("button:not([tabindex='-1'])") && !e.closest("[data-testid=stToast], [data-testid=stNumberInputContainer]")
        && box.height < 44 && e.getAttribute("aria-label") !== "Close") found.push("작은 버튼 " + box.height + " " + name);
  });
  walk(document.querySelector("[data-testid=stApp]") || document.body);
  document.querySelectorAll("[role=dialog]").forEach(walk);
  if (document.documentElement.scrollWidth > innerWidth) found.push("가로 스크롤");
  return found;
}"""


def idle(page):
    expect(page.locator("[data-testid=stApp][data-test-script-state=notRunning]")).to_be_visible()


def check(page, name):
    expect(page.locator("[data-testid=stApp][data-test-script-state=notRunning]")).to_be_visible()
    page.wait_for_timeout(250)
    problems = page.evaluate(PROBLEMS)
    size = page.viewport_size
    page.set_viewport_size({"width": size["width"], "height": 2700 if "dialog" not in name else 900})
    page.wait_for_timeout(200)
    shot(page, f"{size['width']}_{name}")
    page.set_viewport_size(size)
    assert problems == [], f"{size['width']}px {name}"


@pytest.mark.parametrize("width", [320, 360, 390, 412, 768])
def test_E17_화면_폭(page, server, db, width):
    page.set_viewport_size({"width": width, "height": 800})
    with db.begin() as conn:
        conn.exec_driver_sql(SEED)
    page.goto(server.url)
    expect(page.locator(".st-key-card_next")).to_contain_text("1월 18일")
    assert page.evaluate("document.fonts.check('16px Pretendard')")
    check(page, "home")

    page.get_by_role("tab", name="달력").tap()
    expect(cell(page, "2027-01-15")).to_be_visible()
    check(page, "calendar")
    page.locator(".st-key-card_month").scroll_into_view_if_needed()
    assert page.get_by_role("tablist").bounding_box()["y"] >= -1  # 탭이 위에 고정된다.

    tap_logo(page)
    pin = page.get_by_label("PIN 6자리")
    expect(pin).to_be_visible()
    assert pin.get_attribute("inputmode") == "numeric"
    check(page, "pin_dialog")
    pin.fill(PIN)
    button(page, "확인").tap()
    expect(button(page, "종료")).to_be_visible()
    pick(page, "2027-01-14", "1월 14일 (목)")
    check(page, "admin")
    button(page, "기본 설정").tap()
    expect(page.get_by_role("dialog").get_by_label("시급 (원)")).to_be_visible()
    check(page, "settings_dialog")
    sizes = page.evaluate("[...document.querySelectorAll('input, textarea, [role=spinbutton]')]"
                          ".map(e => parseFloat(getComputedStyle(e).fontSize))")
    assert min(sizes) >= 16  # 더 작으면 iPhone이 입력할 때 화면을 확대한다.
    page.get_by_role("dialog").locator("#open").tap()
    expect(page.get_by_role("dialog").locator("button[data-pick='2027-01-15']")).to_be_visible()
    check(page, "date_dialog")
    idle(page)
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)  # 날짜 고르기에도 #title이 있다.

    for _ in range(4):  # 6주에 걸치고 일정이 없는 2027년 5월
        before = page.locator("#title").inner_text()
        page.get_by_label("다음 달").tap()
        expect(page.locator("#title")).not_to_have_text(before)
    expect(page.locator("#title")).to_have_text("2027년 5월")
    check(page, "empty_month")
    assert page.browser_errors == []


def test_E18_홈_화면_추가(page, server):
    def get(path):
        with urllib.request.urlopen(server.url + path) as response:
            return response.headers.get_content_type(), response.read()

    kind, body = get("/manifest.webmanifest")
    manifest = json.loads(body)
    assert kind == "application/manifest+json" and manifest["display"] == "standalone"
    for path in [icon["src"] for icon in manifest["icons"]] + ["/app/static/apple-touch-icon.png"]:
        assert get(path)[0] == "image/png"

    page.goto(server.url)
    expect(page.locator(".st-key-card_today")).to_be_visible()
    assert page.locator("head link[rel=manifest]").count() == 1
    assert page.locator("head link[rel=apple-touch-icon]").count() == 1
    assert page.locator("head meta[name=viewport]").count() == 1
    assert page.locator("head meta[name=robots]").get_attribute("content") == "noindex, nofollow"

    page.goto(server.url + "/session/login")  # 예전에 저장한 로그인 주소
    expect(page).to_have_url(server.url + "/")


@pytest.mark.parametrize("now", [
    pytest.param("메모", id="메모"),
    pytest.param("근무", id="근무"),
    pytest.param("공휴일", marks=pytest.mark.now("2027-02-09T10:00:00"), id="공휴일"),
])
def test_E20_홈은_스크롤_없이_한_화면(page, server, db, now):
    with db.begin() as conn:
        conn.exec_driver_sql(SEED)
        if now != "메모":
            conn.execute(text("DELETE FROM day_memos"))
    page.goto(server.url)
    # 주소창을 뺀 실제 화면 크기: iPhone SE, 작은 Android, iPhone, 큰 Android, 홈 화면에서 연 iPhone
    for width, height in ((375, 553), (360, 560), (360, 640), (390, 664), (412, 780), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(200)
        expect(page.locator(".st-key-card_next")).to_contain_text("다음 근무")
        main = page.locator("[data-testid=stMain]")
        assert main.evaluate("e => e.scrollHeight - e.clientHeight") <= 0, f"{width}x{height}"
        page.screenshot(path=SHOTS / f"home_{now}_{width}x{height}.png")
    assert page.evaluate(PROBLEMS) == []
