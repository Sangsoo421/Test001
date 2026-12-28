"""Streamlit 기본 요소로 만들기 어려운 두 가지: 로고 연속 터치, 7열 달력."""

import streamlit as st

_logo = st.components.v2.component(
    "care_logo",
    html="<button type='button' id='logo'>🗓️ 우리집 돌봄 스케줄</button>",
    css="""
    #logo { border: 0; background: none; padding: 0; min-height: 48px; color: inherit;
            font: inherit; font-size: 1.25rem; font-weight: 700; touch-action: manipulation; }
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
    css="""
    #nav { display: flex; justify-content: space-between; align-items: center; }
    #nav button { width: 48px; height: 48px; font-size: 1.5rem; }
    #names, #grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 3px; }
    #names { text-align: center; font-size: 13px; padding: 6px 0; }
    button { font: inherit; color: inherit; background: #fff; border: 1px solid #ddd; border-radius: 8px;
             cursor: pointer; touch-action: manipulation; }
    #grid button { min-width: 0; min-height: 54px; padding: 4px 0; display: flex; flex-direction: column;
                   align-items: center; justify-content: center; gap: 2px; }
    #grid .hours { font-size: 11px; white-space: nowrap; min-height: 14px; }
    #grid .scheduled { background: #E3EEFF; color: #1D4ED8; }
    #grid .completed { background: #DDF5E6; color: #166534; }
    #grid .paid { background: #EDE4FF; color: #6D28D9; }
    #grid .off { background: #F1F3F5; color: #5B6470; }
    #grid .holiday .num { color: #C81E1E; }
    #grid .today .num { font-weight: 700; text-decoration: underline; }
    #grid .today { border: 2px solid currentColor; }
    #grid [aria-pressed="true"] { outline: 2px solid #1F2933; outline-offset: -1px; }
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
        for (const [name, value] of [["num", cell.day], ["hours", cell.hours]]) {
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


def logo() -> bool:
    """3초 안에 5번 눌렀을 때만 True."""
    return bool(_logo(key="logo", on_unlock_change=lambda: None).unlock)


def calendar_grid(data: dict, on_change) -> None:
    """날짜를 고르거나 달을 옮기면 on_change가 st.session_state["calendar"]의 pick, move를 읽는다."""
    _calendar(key="calendar", data=data, on_pick_change=on_change, on_move_change=on_change)
