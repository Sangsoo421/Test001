"""Streamlit 기본 요소로 만들기 어려운 것: 로고 연속 터치, 7열 달력, 숫자 키패드 PIN 입력.

컴포넌트 안에는 화면 공통 CSS가 닿지 않으므로 색을 ui/style.py에서 받아 넣는다.
"""

import streamlit as st

from ui.style import HOLIDAY, LINE, MUTED, PRIMARY, STATE_CSS, TEXT

_logo = st.components.v2.component(
    "care_logo",
    html="<button type='button' id='logo'><img src='/app/static/icon-192.png' alt='' width='32' height='32'>우리집 돌봄 스케줄</button>",
    css="""
    #logo { display: flex; align-items: center; gap: 10px; border: 0; background: none; padding: 0;
            min-height: 48px; color: inherit; font: inherit; font-size: 19px; font-weight: 700;
            touch-action: manipulation; user-select: none; -webkit-user-select: none;
            -webkit-tap-highlight-color: transparent; }
    """,
    js="""
    const TAPS = 5, WITHIN_MS = 3000;
    export default function ({ parentElement, setTriggerValue }) {
      const button = parentElement.querySelector("#logo");
      // 화면이 다시 그려져도 세던 횟수를 잃지 않도록 버튼에 기록한다.
      button.taps ??= [];
      button.onclick = () => {
        const now = performance.now();
        button.taps = [...button.taps, now].slice(-TAPS);
        if (button.taps.length === TAPS && now - button.taps[0] <= WITHIN_MS) {
          button.taps = [];
          setTriggerValue("unlock", Date.now());
        }
      };
    }
    """,
)

_calendar = st.components.v2.component(
    "care_calendar",
    html="""
    <div id="nav">
      <button type="button" id="prev" aria-label="이전 달">‹</button>
      <strong id="title" aria-live="polite"></strong>
      <button type="button" id="next" aria-label="다음 달">›</button>
    </div>
    <div id="names" aria-hidden="true"></div>
    <div id="grid"></div>
    """,
    css=f"""
    button {{ font: inherit; color: inherit; border: 0; cursor: pointer; touch-action: manipulation;
              -webkit-tap-highlight-color: transparent; }}
    #nav {{ display: flex; justify-content: space-between; align-items: center; }}
    #nav button {{ width: 48px; height: 48px; font-size: 26px; background: #F5F7FA; border-radius: 14px; }}
    #title {{ font-size: 20px; }}
    #names, #grid {{ display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }}
    #names {{ text-align: center; font-size: 13px; color: {MUTED}; padding: 12px 0 6px; }}
    #grid button {{ min-width: 0; min-height: 60px; padding: 0; border-radius: 12px; display: flex;
                    flex-direction: column; align-items: center; justify-content: center; gap: 2px; }}
    #grid .num {{ font-size: 16px; }}
    #grid .hours {{ box-sizing: border-box; min-width: 26px; height: 26px; line-height: 26px; padding: 0 5px;
                    border-radius: 13px; background: rgba(255, 255, 255, .85); font-size: 14px; font-weight: 700; }}
    #grid .note {{ font-size: 12px; line-height: 26px; white-space: nowrap; }}
    {STATE_CSS}
    #grid .none {{ box-shadow: inset 0 0 0 1px {LINE}; }}
    #grid .holiday .num {{ color: {HOLIDAY}; }}
    /* 오늘은 색 테두리, 선택한 날은 바깥쪽 진한 테두리 */
    #grid .today {{ box-shadow: inset 0 0 0 2px {PRIMARY}; }}
    #grid .today .num {{ font-weight: 700; }}
    #grid [aria-pressed="true"] {{ outline: 2px solid {TEXT}; outline-offset: 1px; }}
    #grid button:focus-visible, #nav button:focus-visible {{ outline: 3px solid {PRIMARY}; }}
    """,
    js="""
    export default function ({ parentElement, data, setTriggerValue }) {
      const find = (selector) => parentElement.querySelector(selector);
      find("#title").textContent = data.title;
      find("#prev").onclick = () => setTriggerValue("move", -1);
      find("#next").onclick = () => setTriggerValue("move", 1);
      find("#names").replaceChildren(...data.names.map((name) => {
        const cell = document.createElement("span");
        cell.textContent = name;
        return cell;
      }));
      find("#grid").replaceChildren(...data.cells.map((cell) => {
        if (!cell) return document.createElement("span");
        const button = document.createElement("button");
        button.type = "button";
        button.className = [cell.state, cell.holiday && "holiday", cell.today && "today"].filter(Boolean).join(" ");
        button.dataset.date = cell.date;
        button.setAttribute("aria-label", cell.label);
        button.setAttribute("aria-pressed", String(cell.selected));
        for (const [name, value] of [["num", cell.day], ["hours", cell.hours], ["note", cell.note]]) {
          if (!value) continue;
          const span = document.createElement("span");
          span.className = name;
          span.textContent = value;
          button.append(span);
        }
        button.onclick = () => setTriggerValue("pick", cell.date);
        return button;
      }));
    }
    """,
)


_pin = st.components.v2.component(
    "care_pin",
    html="""
    <form>
      <label for="pin">PIN 6자리</label>
      <input id="pin" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="6" autocomplete="off">
      <button type="submit">확인</button>
    </form>
    """,
    css=f"""
    label {{ font-size: 14px; }}
    input, button {{ display: block; width: 100%; box-sizing: border-box; min-height: 52px; border-radius: 12px;
                     font: inherit; font-size: 16px; }}
    input {{ margin: 6px 0 12px; border: 1px solid #C9D2DE; text-align: center; font-size: 24px;
             letter-spacing: 8px; color: {TEXT}; background: #fff; }}
    button {{ border: 0; background: {PRIMARY}; color: #fff; font-weight: 700; }}
    """,
    js="""
    export default function ({ parentElement, setTriggerValue }) {
      const input = parentElement.querySelector("#pin");
      parentElement.querySelector("form").onsubmit = (event) => {
        event.preventDefault();
        setTriggerValue("submit", input.value);
        input.value = "";
        input.focus();
      };
    }
    """,
)


def logo() -> bool:
    """3초 안에 5번 눌렀을 때만 True."""
    return bool(_logo(key="logo", on_unlock_change=lambda: None).unlock)


def calendar_grid(data: dict, on_change) -> None:
    """날짜를 고르거나 달을 옮기면 on_change가 st.session_state["calendar"]의 pick, move를 읽는다."""
    _calendar(key="calendar", data=data, on_pick_change=on_change, on_move_change=on_change)


def pin_input() -> str | None:
    """확인을 눌렀을 때만 입력값을 돌려준다. 값은 세션에 남지 않는다."""
    return _pin(key="pin", on_submit_change=lambda: None).submit
