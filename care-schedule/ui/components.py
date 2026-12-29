"""Streamlit 기본 요소로 만들기 어려운 것: 로고 연속 터치, 7열 달력, 숫자 키패드 PIN 입력,
공휴일이 보이는 날짜 선택.

컴포넌트 안에는 화면 공통 CSS가 닿지 않으므로 색을 ui/style.py에서 받아 넣는다.
"""

from collections.abc import Callable
from datetime import date

import streamlit as st

from core.holidays_kr import holidays_between
from ui.style import HOLIDAY, HOURS, HOURS_DONE, LINE, MEMO, MUTED, PRIMARY, STATE_CSS, TEXT

_logo = st.components.v2.component(
    "care_logo",
    html="<button type='button' id='logo'><img src='/app/static/icon-192.png' alt='' width='32' height='32'>선우네 돌봄 스케쥴</button>",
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
    #nav button:disabled {{ opacity: .3; cursor: default; }}
    #title {{ font-size: 20px; }}
    #names, #grid {{ display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px; }}
    #names {{ text-align: center; font-size: 13px; color: {MUTED}; padding: 12px 0 6px; }}
    #nav, #names, #grid {{ -webkit-user-select: none; user-select: none; caret-color: transparent; }}
    #grid button {{ min-width: 0; min-height: 60px; padding: 0; border-radius: 12px; display: flex;
                    flex-direction: column; align-items: center; justify-content: center; gap: 2px; }}
    #grid .num {{ font-size: 16px; }}
    #grid .hours {{ box-sizing: border-box; min-width: 26px; height: 26px; line-height: 26px; padding: 0 5px;
                    border-radius: 13px; background: {HOURS}; color: #fff; font-size: 14px; font-weight: 700; }}
    #grid .completed .hours, #grid .paid .hours {{ background: {HOURS_DONE}; }}
    #grid .note {{ font-size: 12px; line-height: 26px; white-space: nowrap; }}
    {STATE_CSS}
    #grid .none {{ box-shadow: inset 0 0 0 1px {LINE}; }}
    #grid .holiday .num {{ color: {HOLIDAY}; }}
    /* 오늘은 색 테두리, 선택한 날은 바깥쪽 진한 테두리 */
    #grid .today {{ box-shadow: inset 0 0 0 2px {PRIMARY}; }}
    #grid .today .num {{ font-weight: 700; }}
    #grid [aria-pressed="true"] {{ outline: 2px solid {TEXT}; outline-offset: 1px; }}
    /* 메모가 있는 날: 오른쪽 위 점 */
    #grid .memo {{ position: relative; }}
    #grid .memo::after {{ content: ""; position: absolute; top: 4px; right: 4px; width: 8px; height: 8px;
                          border-radius: 50%; background: {MEMO}; box-shadow: 0 0 0 1.5px #fff; }}
    #grid button:focus-visible, #nav button:focus-visible {{ outline: 3px solid {PRIMARY}; }}
    """,
    js="""
    export default function ({ parentElement, data, setTriggerValue }) {
      const DOUBLE_MS = 450;
      const find = (selector) => parentElement.querySelector(selector), grid = find("#grid");
      find("#title").textContent = data.title;
      find("#prev").disabled = !data.prev;
      find("#next").disabled = !data.next;
      find("#prev").onclick = () => setTriggerValue("move", -1);
      find("#next").onclick = () => setTriggerValue("move", 1);
      find("#names").replaceChildren(...data.names.map((name) => {
        const cell = document.createElement("span");
        cell.textContent = name;
        return cell;
      }));
      // 같은 달이면 칸을 새로 만들지 않고 내용만 바꾼다. 새로 만들면 누른 칸의 커서가 첫 칸으로 옮겨 간다.
      const old = (cell) => cell && grid.querySelector(`[data-date="${cell.date}"]`);
      const sameMonth = data.cells.some(old);
      const cells = data.cells.map((cell) => {
        if (!cell) return document.createElement("span");
        const button = old(cell) ?? document.createElement("button");
        button.type = "button";
        button.className = [cell.state, cell.holiday && "holiday", cell.today && "today", cell.memo && "memo"]
          .filter(Boolean).join(" ");
        button.dataset.date = cell.date;
        button.setAttribute("aria-label", cell.label);
        button.setAttribute("aria-pressed", String(cell.selected));
        button.replaceChildren(...[["num", cell.day], ["hours", cell.hours], ["note", cell.note]]
          .filter(([, value]) => value).map(([name, value]) => {
            const span = document.createElement("span");
            span.className = name;
            span.textContent = value;
            return span;
          }));
        button.onclick = () => {
          // 누를 때마다 이 함수가 새로 만들어지므로, 직전에 누른 날짜와 시각은 표에 기록한다.
          const now = performance.now(), last = grid.lastTap;
          const again = data.admin && last?.date === cell.date && now - last.at < DOUBLE_MS;
          const count = again ? last.count + 1 : 1;
          clearTimeout(grid.waiting);
          grid.lastTap = { date: cell.date, at: now, count };
          if (count > 3) return;  // 바뀐 뒤 이어서 누른 것은 무시한다.
          if (count === 3) return setTriggerValue(cell.state === "paid" ? "double" : "triple", cell.date);
          if (count === 1) return setTriggerValue("pick", cell.date);
          if (["scheduled", "completed", "paid"].includes(cell.state)) {  // 세 번째 누름이 올 수 있으니 잠깐 기다린다.
            grid.waiting = setTimeout(() => setTriggerValue("double", cell.date), DOUBLE_MS);
          } else {
            grid.lastTap = null;
            setTriggerValue("double", cell.date);
          }
        };
        return button;
      });
      if (!sameMonth) grid.replaceChildren(...cells);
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
    .busy input {{ opacity: .5; }}
    .busy button {{ display: flex; align-items: center; justify-content: center; gap: 10px; }}
    .busy button::before {{ content: ""; width: 18px; height: 18px; border-radius: 50%; box-sizing: border-box;
                            border: 3px solid #ffffff66; border-top-color: #fff; animation: spin .8s linear infinite; }}
    @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
    """,
    js="""
    export default function ({ parentElement, data, setTriggerValue }) {
      const find = (selector) => parentElement.querySelector(selector);
      const form = find("form"), input = find("#pin"), button = find("button");
      const setBusy = (busy) => {
        clearTimeout(form.timer);
        form.classList.toggle("busy", busy);
        input.readOnly = button.disabled = busy;
        button.textContent = busy ? "확인하는 중…" : "확인";
        if (busy) form.timer = setTimeout(() => setBusy(false), 30000);  // 연결이 끊기면 다시 누를 수 있게 한다.
      };
      if (form.tries !== data.tries) {  // 서버가 확인을 마쳤다.
        form.tries = data.tries;
        setBusy(false);
      }
      form.onsubmit = (event) => {
        event.preventDefault();
        if (button.disabled) return;
        setTriggerValue("submit", input.value);
        input.value = "";
        input.focus();
        setBusy(true);  // 서버의 답을 기다리지 않고 바로 보여준다.
      };
    }
    """,
)

_date = st.components.v2.component(
    "care_date",
    html="""
    <div id="label"></div>
    <button type="button" id="open" aria-expanded="false"></button>
    <div id="panel" hidden>
      <div id="nav">
        <button type="button" id="prev" aria-label="이전 달">‹</button>
        <strong id="title" aria-live="polite"></strong>
        <button type="button" id="next" aria-label="다음 달">›</button>
      </div>
      <div id="names" aria-hidden="true"></div>
      <div id="grid"></div>
    </div>
    """,
    css=f"""
    button {{ font: inherit; color: inherit; border: 0; cursor: pointer; touch-action: manipulation;
              -webkit-tap-highlight-color: transparent; }}
    #label {{ font-size: 14px; margin-bottom: 4px; }}
    #open {{ width: 100%; min-height: 48px; padding: 0 12px; text-align: left; font-size: 16px;
             background: #F5F7FA; border: 1px solid {LINE}; border-radius: 12px; }}
    #panel {{ margin-top: 8px; padding: 8px; border: 1px solid {LINE}; border-radius: 12px; }}
    #nav {{ display: flex; justify-content: space-between; align-items: center; }}
    #nav button {{ width: 44px; height: 44px; font-size: 24px; background: #F5F7FA; border-radius: 12px; }}
    #names, #grid {{ display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 2px; text-align: center; }}
    #names {{ font-size: 13px; color: {MUTED}; padding: 8px 0 4px; }}
    #grid button {{ min-width: 0; min-height: 44px; padding: 0; border-radius: 12px; background: none; font-size: 16px; }}
    #grid .holiday {{ color: {HOLIDAY}; font-weight: 700; }}
    #grid .today {{ box-shadow: inset 0 0 0 2px {PRIMARY}; }}
    #grid [aria-pressed="true"] {{ background: {PRIMARY}; color: #fff; font-weight: 700; }}
    button:disabled {{ opacity: .3; cursor: default; }}
    """,
    js="""
    const NAMES = "일월화수목금토";
    const iso = (y, m, d) => `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const weekday = (y, m, d) => new Date(Date.UTC(y, m - 1, d)).getUTCDay();
    export default function ({ parentElement, data, setStateValue }) {
      const find = (selector) => parentElement.querySelector(selector);
      const open = find("#open"), panel = find("#panel");
      // 화면이 다시 그려져도 고른 날짜와 보던 달을 잃지 않도록 버튼에 기록한다.
      open.picked ??= data.value;
      open.month ??= data.value.slice(0, 7);
      const show = (visible) => { panel.hidden = !visible; open.setAttribute("aria-expanded", String(visible)); };
      const draw = () => {
        const [py, pm, pd] = open.picked.split("-").map(Number);
        open.textContent = `${py}년 ${pm}월 ${pd}일 (${NAMES[weekday(py, pm, pd)]})`;
        const [y, m] = open.month.split("-").map(Number);
        find("#title").textContent = `${y}년 ${m}월`;
        find("#prev").disabled = open.month <= data.min.slice(0, 7);
        find("#next").disabled = open.month >= data.max.slice(0, 7);
        const cells = Array.from({ length: weekday(y, m, 1) }, () => document.createElement("span"));
        const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
        for (let d = 1; d <= last; d++) {
          const day = iso(y, m, d), holiday = data.holidays[day], cell = document.createElement("button");
          cell.type = "button";
          cell.textContent = d;
          cell.dataset.pick = day;
          cell.className = [holiday && "holiday", day === data.today && "today"].filter(Boolean).join(" ");
          cell.disabled = day < data.min || day > data.max;
          cell.setAttribute("aria-label", [`${m}월 ${d}일 ${NAMES[weekday(y, m, d)]}요일`, holiday].filter(Boolean).join(", "));
          cell.setAttribute("aria-pressed", String(day === open.picked));
          cell.onclick = () => { open.picked = day; show(false); draw(); setStateValue("value", day); };
          cells.push(cell);
        }
        find("#grid").replaceChildren(...cells);
      };
      const move = (step) => {
        const [y, m] = open.month.split("-").map(Number), index = y * 12 + m - 1 + step;
        open.month = iso(Math.floor(index / 12), index % 12 + 1, 1).slice(0, 7);
        draw();
      };
      find("#label").textContent = data.label;
      find("#names").replaceChildren(...[...NAMES].map((name) => {
        const cell = document.createElement("span");
        cell.textContent = name;
        return cell;
      }));
      open.onclick = () => { open.month = open.picked.slice(0, 7); draw(); show(panel.hidden); };
      find("#prev").onclick = () => move(-1);
      find("#next").onclick = () => move(1);
      draw();
    }
    """,
)


def logo() -> bool:
    """3초 안에 5번 눌렀을 때만 True."""
    return bool(_logo(key="logo", on_unlock_change=lambda: None).unlock)


def calendar_grid(data: dict, on_change) -> None:
    """날짜를 고르거나 달을 옮기면 on_change가 st.session_state["calendar"]의 pick, double, triple, move를 읽는다.

    double은 관리자모드에서 같은 날짜를 빠르게 두 번, triple은 근무 예정일이나 완료일을 세 번 눌렀을 때만 온다."""
    _calendar(key="calendar", data=data, on_pick_change=on_change, on_double_change=on_change,
              on_triple_change=on_change, on_move_change=on_change)


def pin_input(tries: int, on_submit: Callable[[], None]) -> None:
    """확인을 누르면 on_submit을 부른다. 입력값은 그 안에서 st.session_state["pin"].submit으로만 읽을 수 있다.

    tries가 바뀔 때까지 "확인하는 중"으로 보인다."""
    _pin(key="pin", data={"tries": tries}, on_submit_change=on_submit)


def date_pick(label: str, today: date, last: date, key: str) -> date:
    """오늘이 선택된 채로 열리고 한국 공휴일이 빨갛게 보이는 날짜 선택. 작년 1월 1일부터 last까지 고른다."""
    first = date(today.year - 1, 1, 1)
    picked = _date(key=key, default={"value": today.isoformat()}, on_value_change=lambda: None, data={
        "label": label, "value": today.isoformat(), "today": today.isoformat(),
        "min": first.isoformat(), "max": last.isoformat(),
        "holidays": {day.isoformat(): name for day, name in holidays_between(first, last).items()},
    }).value
    return date.fromisoformat(picked)


_device = st.components.v2.component(
    "care_device",
    html="<span></span>",
    js="""
    let done = null;  // 화면이 다시 그려져도 같은 일은 한 번만 한다.
    export default function ({ data }) {
      if (done === data.id) return;
      done = data.id;
      fetch(data.ticket ? "/session/remember" : "/session/forget",
            { method: "POST", body: data.ticket, credentials: "same-origin", keepalive: true }).catch(() => {});
    }
    """,
)


def device_sync(ticket: str) -> None:
    """표식이 있으면 이 기기를 기억하고, 비어 있으면 기억한 것을 지운다."""
    _device(key="device", data={"id": ticket or "forget", "ticket": ticket})
