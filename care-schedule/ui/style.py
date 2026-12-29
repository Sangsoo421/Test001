"""색과 공통 CSS, 카드 안에 쓰는 작은 HTML 조각. 색은 여기서만 정한다."""

from collections.abc import Iterable
from html import escape

import streamlit as st

from core.payroll import COMPLETED, NONE, OFF, PAID, SCHEDULED, WorkDay
from ui.text import STATE_LABELS, extra_text, minutes_text, range_text

TEXT = "#1F2933"
MUTED = "#5B6470"
LINE = "#E4E9F0"
HOLIDAY = "#C81E1E"
PRIMARY = "#2F62D9"  # .streamlit/config.toml의 primaryColor와 같은 값

# 상태: (글자, 배경). 모두 대비 4.5:1 이상.
STATE_COLORS = {
    SCHEDULED: ("#1D4ED8", "#E3EEFF"),
    COMPLETED: ("#166534", "#DDF5E6"),
    PAID: ("#6D28D9", "#EDE4FF"),
    OFF: (MUTED, "#F1F3F5"),
    NONE: (MUTED, "#FFFFFF"),
}
STATE_CSS = "\n".join(f".{name} {{ color: {fg}; background: {bg}; }}" for name, (fg, bg) in STATE_COLORS.items())

GLOBAL_CSS = f"""<style>
/* Streamlit 기본 요소 숨기기 */
[data-testid="stHeader"], [data-testid="stSidebar"], footer {{ display: none; }}
[data-testid="stHeaderActionElements"] {{ display: none; }}

/* 전체 배치 */
[data-testid="stMainBlockContainer"] {{
  max-width: 480px;
  padding: calc(8px + env(safe-area-inset-top)) 16px calc(32px + env(safe-area-inset-bottom));
}}
[data-testid="stMainBlockContainer"]:has(.st-key-admin_bar) {{
  padding-bottom: calc(112px + env(safe-area-inset-bottom));
}}

/* 홈·달력 탭: 반씩 차지하고 위에 고정 */
.st-key-main_tab [role="tablist"] {{
  position: sticky; top: 0; z-index: 50; background: #fff; gap: 0;
  padding-top: env(safe-area-inset-top);
}}
.st-key-main_tab [role="tab"] {{ flex: 1 1 0; justify-content: center; min-height: 48px; }}
.st-key-main_tab [role="tab"] p {{ font-size: 16px; }}
.st-key-main_tab [role="tab"][aria-selected="true"] p {{ font-weight: 700; }}

/* 카드 */
[class*="st-key-card_"] {{
  border: 1px solid {LINE}; border-radius: 16px; padding: 18px 16px; background: #fff;
  box-shadow: 0 2px 10px rgba(31, 41, 51, .05);
}}
.st-key-card_today {{ background: #F3F8FF; border-color: #D5E5FF; }}
[class*="st-key-week_"] {{ border-radius: 12px; }}
[data-testid="stHtml"] h3 {{ font-size: 17px; font-weight: 700; margin: 0; padding: 0; line-height: 1.4; }}

/* 버튼과 입력창 */
[data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button {{ min-height: 48px; }}
[data-testid="stButton"] button p, [data-testid="stFormSubmitButton"] button p {{ font-size: 16px; font-weight: 700; }}
input, textarea {{ font-size: 16px !important; }}
[data-testid="stDateInput"] [role="group"], [data-testid="stDateInput"] div:has([role="group"]),
[data-testid="stNumberInputContainer"] {{ min-height: 48px; height: auto; align-items: center; }}
[data-testid="stSelectbox"] div:has([role="combobox"]) {{ min-height: 48px; height: auto; }}
[role="spinbutton"], [data-testid="stSelectbox"] * {{ font-size: 16px !important; }}
[data-testid="stDateInput"] button {{ min-width: 44px; min-height: 44px; }}
/* 좁은 화면에서도 시작·종료 입력칸이 나란히 들어가게 한다 */
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ min-width: 0; }}
hr {{ margin: 4px 0 !important; }}
/* 알림: 화면 폭에 맞추고, 탭과 저장 버튼을 가리지 않게 로고 자리에 띄운다 */
[data-testid="stToastContainer"] {{
  top: calc(6px + env(safe-area-inset-top)) !important; bottom: auto !important;
  left: 12px !important; right: 12px !important; width: auto !important;
}}
[data-testid="stToast"] {{ width: 100%; max-width: 448px; margin: 0 auto; }}
[data-testid="stCheckbox"] label {{ min-height: 44px; align-items: center; }}
[data-testid="stPills"] button, [data-testid="stButtonGroup"] button {{ min-height: 44px; min-width: 40px; }}
/* 되돌리기 어려운 동작 */
[class*="st-key-edit_"][class*="_cancel"] button, [class*="st-key-unpay_"] button {{
  color: {HOLIDAY}; border-color: #F3C6C6; background: #FFF7F7;
}}

/* 관리자 표시줄: 아래에 항상 보인다 */
.st-key-admin_bar {{
  position: fixed; left: 50%; bottom: calc(12px + env(safe-area-inset-bottom)); transform: translateX(-50%);
  width: min(448px, calc(100vw - 24px)); z-index: 60; padding: 8px 8px 8px 16px;
  background: {TEXT}; border: 0; border-radius: 16px; box-shadow: 0 6px 20px rgba(31, 41, 51, .25);
  flex-wrap: nowrap;
}}
.st-key-admin_bar p {{ color: #fff; white-space: nowrap; }}
.st-key-admin_bar > :first-child {{ margin-right: auto; }}
.st-key-admin_bar button {{ background: rgba(255, 255, 255, .14); border: 0; }}

/* 카드 안 조각 */
.head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
.badge {{ font-size: 13px; font-weight: 700; padding: 4px 10px; border-radius: 999px; white-space: nowrap; }}
.sub {{ color: {MUTED}; font-size: 14px; margin: 2px 0 0; }}
.big {{ font-size: 30px; font-weight: 700; line-height: 1.3; margin: 8px 0 0; }}
.big small {{ font-size: 15px; color: {MUTED}; margin-left: 6px; }}
.slots {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }}
.slots div {{ background: #F5F7FA; border-radius: 12px; padding: 10px 12px; }}
.st-key-card_today .slots div {{ background: #fff; }}
.slots span {{ display: block; color: {MUTED}; font-size: 13px; }}
.slots b {{ font-size: 16px; white-space: nowrap; }}
.facts {{ margin: 10px 0 0; }}
.facts > div {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; padding: 5px 0; }}
.facts span {{ color: {MUTED}; }}
.facts b {{ font-weight: 400; text-align: right; }}
.facts .strong b {{ font-size: 20px; font-weight: 700; }}
.pills {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(44px, 1fr)); gap: 6px; margin-top: 12px; }}
.pills div {{ border-radius: 12px; padding: 8px 0; text-align: center; font-size: 13px; }}
.pills b {{ display: block; font-size: 15px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.legend span {{ font-size: 13px; padding: 4px 10px; border-radius: 999px; }}
.holiday-name {{ color: {HOLIDAY}; }}
{STATE_CSS}
</style>"""


def apply() -> None:
    st.html(GLOBAL_CSS)


# 아래 함수는 모두 글자를 escape한 HTML을 돌려준다.

def badge(state: str) -> str:
    return f'<span class="badge {state}">{escape(STATE_LABELS[state])}</span>'


def head(title: str, right: str = "") -> str:
    return f'<div class="head"><h3>{escape(title)}</h3>{right}</div>'


def sub(value: str, css: str = "") -> str:
    return f'<p class="sub {css}">{escape(value)}</p>'


def hours(day: WorkDay, big: bool = True) -> str:
    extra = extra_text(day)
    small = f"<small>{escape(extra)}</small>" if extra else ""
    total = f'<p class="big">{minutes_text(day.minutes)}{small}</p>' if big else ""
    return (f'{total}<div class="slots"><div><span>오전</span><b>{range_text(day.am)}</b></div>'
            f'<div><span>오후</span><b>{range_text(day.pm)}</b></div></div>')


def facts(items: Iterable[tuple[str, str, bool]]) -> str:
    """(이름, 값, 강조 여부) 목록."""
    rows = "".join(f'<div class="{"strong" if strong else ""}"><span>{escape(k)}</span><b>{escape(v)}</b></div>'
                   for k, v, strong in items)
    return f'<div class="facts">{rows}</div>'
