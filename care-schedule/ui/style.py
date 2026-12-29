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
HOURS = "#1D4ED8"  # 달력 칸의 근무시간 동그라미
HOURS_DONE = "#0F4A26"  # 근무 완료와 급여 지급 완료 날의 동그라미
MEMO = "#F07800"  # 메모가 있는 날의 점
PRIMARY = "#2F62D9"  # .streamlit/config.toml의 primaryColor와 같은 값

# 상태: (글자, 배경). 모두 대비 4.5:1 이상.
STATE_COLORS = {
    SCHEDULED: ("#1D4ED8", "#E3EEFF"),
    COMPLETED: ("#166534", "#DDF5E6"),
    PAID: ("#0B3D1E", "#7FCF98"),
    OFF: (MUTED, "#F1F3F5"),
    NONE: (MUTED, "#FFFFFF"),
}
STATE_CSS = "\n".join(f".{name} {{ color: {fg}; background: {bg}; }}" for name, (fg, bg) in STATE_COLORS.items())

GLOBAL_CSS = f"""<style>
/* Streamlit 기본 요소 숨기기 */
[data-testid="stHeader"], [data-testid="stSidebar"], footer {{ display: none; }}
[data-testid="stHeaderActionElements"], [data-testid="InputInstructions"] {{ display: none; }}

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
/* 주별 정산: 바깥은 달력의 근무 완료 색, 안의 주별 상자는 흰색, 버튼은 완료일 동그라미 색 */
.st-key-card_settle {{ background: {STATE_COLORS[COMPLETED][1]}; border-color: #BFE6CD; }}
[class*="st-key-week_"] {{ border-radius: 12px; background: #fff; border-color: #CBE9D6; }}
[data-testid="stHtml"] h3 {{ font-size: 17px; font-weight: 700; margin: 0; padding: 0; line-height: 1.4; }}

/* 버튼과 입력창 */
[data-testid="stButton"] button, [data-testid="stFormSubmitButton"] button {{ min-height: 48px; }}
[data-testid="stButton"] button p, [data-testid="stFormSubmitButton"] button p {{ font-size: 16px; font-weight: 700; }}
input, textarea {{ font-size: 16px !important; }}
[data-testid="stNumberInputContainer"] {{ min-height: 48px; height: auto; align-items: center; }}
[data-testid="stSelectbox"] div:has([role="combobox"]) {{ min-height: 48px; height: auto; }}
[data-testid="stSelectbox"] * {{ font-size: 16px !important; }}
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
.st-key-memo_open button {{ background: #FFF6DB; border-color: #F0DFA8; color: #7A5B00; }}
/* 기다리는 동안 창이 흐려지면 "확인하는 중" 표시가 잘 안 보인다. */
[role="dialog"] [data-stale="true"], [data-stale="true"]:has([aria-busy="true"]) {{ opacity: 1 !important; }}
/* 누른 버튼의 대기 표시. ui/busy.js가 aria-busy를 붙인다. */
button[aria-busy="true"] {{ position: relative; cursor: wait; }}
button[aria-busy="true"] > * {{ visibility: hidden; }}
button[aria-busy="true"]::before {{
  content: ""; position: absolute; top: calc(50% - 9px); left: calc(50% - 53px); width: 18px; height: 18px;
  box-sizing: border-box; border: 3px solid currentColor; border-top-color: transparent; border-radius: 50%;
  animation: busy-spin .8s linear infinite;
}}
button[aria-busy="true"]::after {{
  content: "잠시만요…"; position: absolute; inset: 0; padding-left: 28px; font-size: 16px; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
}}
.st-key-admin_bar button[aria-busy="true"]::before {{ left: calc(50% - 9px); }}
.st-key-admin_bar button[aria-busy="true"]::after {{ content: none; }}
@keyframes busy-spin {{ to {{ transform: rotate(360deg); }} }}
:is([class*="st-key-settle_"], .st-key-complete_week_yes, .st-key-confirm_settle) button:not(:disabled) {{ background: {HOURS_DONE}; border-color: {HOURS_DONE}; color: #fff; }}
:is([class*="st-key-settle_"], .st-key-complete_week_yes, .st-key-confirm_settle) button:not(:disabled):is(:hover, :active) {{ background: #0B3A1D; border-color: #0B3A1D; }}
/* 되돌리기 어려운 동작 */
[class*="st-key-edit_"][class*="_cancel"] button, [class*="st-key-unpay_"] button {{
  color: {HOLIDAY}; border-color: #F3C6C6; background: #FFF7F7;
}}

.st-key-device_sync {{ display: none; }}
/* 안내 문구: 낱말 중간에서 줄이 바뀌지 않게 한다. */
[data-testid=stMarkdownContainer] p {{ word-break: keep-all; overflow-wrap: anywhere; }}
/* 홈: 두 카드가 화면 높이를 나눠 채운다. 글자는 화면 크기에 맞춰 커진다. */
[data-testid="stMainBlockContainer"]:has(.st-key-card_today) {{ padding-bottom: calc(16px + env(safe-area-inset-bottom)); }}
[data-testid="stMainBlockContainer"]:has(.st-key-card_today):has(.st-key-admin_bar) {{
  padding-bottom: calc(92px + env(safe-area-inset-bottom));
}}
.stApp {{ --bar: 0px; }}
.stApp:has(.st-key-admin_bar) {{ --bar: 76px; }}
.st-key-card_today, .st-key-card_next {{
  --free: calc(100dvh - 168px - var(--bar) - env(safe-area-inset-top) - env(safe-area-inset-bottom));
  justify-content: center;
}}
.st-key-card_today {{ min-height: calc(var(--free) * .58); }}
.st-key-card_next {{ min-height: calc(var(--free) * .42); }}
.st-key-card_today .big small {{ white-space: nowrap; }}
@media (max-height: 640px) {{
  .st-key-card_today, .st-key-card_next {{ padding: 8px 14px; }}
  .st-key-main_tab, .st-key-main_tab [role="tabpanel"] [data-testid="stVerticalBlock"] {{ gap: 8px; }}
  .hero h3 {{ line-height: 1.25; }}
}}
.hero .label {{ font-size: clamp(15px, 2.6vh, 20px); font-weight: 700; color: {MUTED}; }}
.hero .badge {{ font-size: clamp(14px, 2.2vh, 17px); padding: 5px 12px; }}
.hero h3 {{ font-size: clamp(22px, 4.2vh, 34px); margin-top: 2px; }}
.st-key-card_today .big {{ font-size: clamp(30px, min(7vh, 11.5vw), 56px); line-height: 1.2; margin-top: 1vh; }}
.st-key-card_today .big small {{ font-size: clamp(15px, 2.4vh, 20px); }}
.st-key-card_today .sub {{ font-size: clamp(15px, 2.6vh, 20px); }}
.st-key-card_today .slots, .st-key-card_next .slots {{ margin-top: clamp(8px, 1.8vh, 18px); }}
.st-key-card_today .slots div {{ background: #fff; }}
.st-key-card_today .slots div, .st-key-card_next .slots div {{ padding: clamp(8px, 1.8vh, 18px) 8px; text-align: center; }}
.st-key-card_today .slots span, .st-key-card_next .slots span {{ font-size: clamp(14px, 2.2vh, 17px); }}
.st-key-card_today .slots b, .st-key-card_next .slots b {{ font-size: clamp(16px, 5.4vw, 23px); }}

/* 오늘 메모: 있을 때만 빈칸에 나온다. 길면 줄이고 전체는 달력에서 본다. */
.note {{ background: #FFF6DB; border-radius: 12px; padding: 10px 14px; margin-top: clamp(6px, 1.4vh, 14px); }}
.note span {{ font-size: 13px; font-weight: 700; color: #7A5B00; }}
.note p {{ margin: 0; font-size: clamp(16px, 2.2vh, 18px); line-height: 1.4; white-space: pre-line; overflow-wrap: anywhere;
           display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }}
.stApp:has(.note) .st-key-card_next {{ min-height: calc(var(--free) * .34); }}
@media (max-height: 800px) {{
  .stApp:has(.note) .st-key-card_next .hero {{ display: flex; justify-content: space-between; align-items: center; }}
  .note p {{ -webkit-line-clamp: 2; }}
}}
@media (max-height: 700px) {{
  .stApp:has(.note) .st-key-main_tab {{ margin-top: -16px; }}
  .note {{ display: flex; gap: 10px; align-items: baseline; padding: 6px 12px; }}
  .note span {{ white-space: nowrap; }}
  .note p {{ font-size: 16px; -webkit-line-clamp: 1; }}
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
.slots span {{ display: block; color: {MUTED}; font-size: 13px; }}
.slots b {{ font-size: 16px; white-space: nowrap; }}
.facts {{ margin: 10px 0 0; }}
.facts > div {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; padding: 5px 0; }}
.facts span {{ color: {MUTED}; }}
.facts b {{ font-weight: 400; text-align: right; }}
.facts .strong b {{ font-size: 20px; font-weight: 700; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.legend span {{ font-size: 14px; font-weight: 700; padding: 5px 12px; border-radius: 999px; }}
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


def hero(label: str, title: str, right: str = "") -> str:
    """홈 카드의 머리: 작은 이름표와 배지, 그 아래 큰 날짜."""
    return (f'<div class="hero"><div class="head"><span class="label">{escape(label)}</span>{right}</div>'
            f"<h3>{escape(title)}</h3></div>")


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


def note(label: str, value: str) -> str:
    return f'<div class="note"><span>{escape(label)}</span><p>{escape(value)}</p></div>'
