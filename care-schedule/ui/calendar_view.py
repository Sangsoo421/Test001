"""달력 탭: 월 달력, 월 합계, 날짜 상세. 관리자모드에서는 편집과 정산이 더해진다."""

from datetime import date

import streamlit as st

from core import payroll, service
from core.clock import today_kst
from core.holidays_kr import holidays_between
from core.payroll import COMPLETED, NONE, OFF, PAID, SCHEDULED, Settings, WorkDay
from ui import admin, style
from ui.components import calendar_grid
from ui.text import STATE_LABELS, WEEKDAYS, day_text, hours_text, minutes_text, short_hours, won

FIRST_MONTH, LAST_MONTH = date(2026, 12, 1), date(2099, 12, 1)


def _on_calendar_change() -> None:
    state = st.session_state
    event = state["calendar"]
    if event.get("pick"):
        state.cal_day = date.fromisoformat(event["pick"])
    if event.get("double"):
        state.cal_day = state.cal_double = date.fromisoformat(event["double"])
    if event.get("triple"):
        state.cal_day = state.cal_triple = date.fromisoformat(event["triple"])
    if event.get("move") in (-1, 1):
        moved, today = payroll.add_months(state.cal_month, event["move"]), today_kst()
        first, last = _month_limits(today)
        if first <= moved <= last:
            state.cal_month = moved
            state.cal_day = today if today.replace(day=1) == moved else None


def _month_limits(today: date) -> tuple[date, date]:
    """볼 수 있는 첫 달과 마지막 달. 일반모드는 앞으로의 일정을 가까운 달까지만 보여준다."""
    return FIRST_MONTH, LAST_MONTH if admin.is_admin() else service.last_open_month(today)


def show_today() -> None:
    """이번 달과 오늘을 보여준다. 탭을 옮길 때마다 불린다."""
    today = today_kst()
    st.session_state.cal_opened = today
    st.session_state.cal_month = today.replace(day=1)
    st.session_state.cal_day = today


def render() -> None:
    today = today_kst()
    if st.session_state.get("cal_opened") != today:  # 처음 열었거나, 켜 둔 채로 날짜가 바뀌었을 때
        show_today()
    first, last = _month_limits(today)
    if not first <= st.session_state.cal_month <= last:  # 관리자모드에서 다른 달을 보다가 종료했을 때
        show_today()
    month: date = st.session_state.cal_month
    selected: date | None = st.session_state.cal_day

    start, end = payroll.month_range(month.year, month.month)
    versions = service.get_settings()
    holidays = holidays_between(start, end)
    days = service.get_days(start, end)
    memos = service.get_memos(start, end)

    def state_of(day: date) -> str:
        return payroll.day_state(day, days.get(day), service.settings_for(day, versions), day in holidays)

    calendar_grid({
        "admin": admin.is_admin(),
        "prev": month > first, "next": month < last,
        "title": f"{month.year}년 {month.month}월",
        "names": [WEEKDAYS[-1], *WEEKDAYS[:-1]],  # 일요일부터
        "cells": [None] * (start.isoweekday() % 7) + [
            _cell(day, days.get(day), state_of(day), holidays.get(day), today, selected, day in memos)
            for day in payroll.date_span(start, end)
        ],
    }, _on_calendar_change)
    doubled = st.session_state.pop("cal_double", None)
    if doubled:
        rest = not payroll.is_default_workday(doubled, service.settings_for(doubled, versions), doubled in holidays)
        admin.toggle_work_by_double_tap(doubled, days.get(doubled), rest)
    tripled = st.session_state.pop("cal_triple", None)
    if tripled:
        admin.toggle_done_by_triple_tap(tripled, days.get(tripled))
    _legend()

    if selected:
        with st.container(border=True, key="card_day"):
            _detail(selected, days.get(selected), state_of(selected), holidays.get(selected),
                    service.settings_for(selected, versions))

    total = payroll.totals(days.values())
    expected = ("예상 근무", f"{total.expected_days}일 · {hours_text(total.expected_minutes)}", False)
    confirmed = ("확정 근무", f"{total.confirmed_days}일 · {hours_text(total.confirmed_minutes)}", False)
    if admin.is_admin():
        facts = [expected, ("예상 급여", won(total.expected_pay), True),
                 confirmed, ("확정 급여", won(total.confirmed_pay), True)]
    else:
        facts = [expected, confirmed]
        upcoming = service.next_payment()
        if upcoming and month == today.replace(day=1):
            on, pay = upcoming
            facts.append((f"지급 예정 급여 ({on.month}/{on.day}\u00a0{WEEKDAYS[on.weekday()]})", won(pay), True))
        facts.append(("지급된 급여", won(total.paid_pay), True))
    with st.container(border=True, key="card_month"):
        st.html(style.head(f"{month.month}월 합계") + style.facts(facts))

    if admin.is_admin():
        admin.month_tools(month)


def _legend() -> None:
    chips = "".join(f'<span class="{state}">{STATE_LABELS[state]}</span>' for state in (SCHEDULED, COMPLETED, PAID))
    st.html(f'<div class="legend">{chips}</div>')


def _cell(day: date, record: WorkDay | None, state: str, holiday: str | None, today: date,
          selected: date | None, memo: bool) -> dict:
    hours, spoken = "", ""
    off = record is not None and record.status == OFF
    if record and not off:
        spoken = minutes_text(record.minutes)
        hours = short_hours(record.minutes)
    # 근무하는 공휴일은 다른 근무일과 똑같이 보이도록 숫자를 빨갛게 하지 않는다.
    label = [f"{day.month}월 {day.day}일 {WEEKDAYS[day.weekday()]}요일", holiday, STATE_LABELS[state], spoken,
             "메모 있음" if memo else ""]
    return {
        "date": day.isoformat(), "day": day.day, "state": state, "hours": hours, "note": "휴무" if off else "",
        "holiday": holiday is not None and not hours, "today": day == today, "selected": day == selected, "memo": memo,
        "label": ", ".join(filter(None, label)),
    }


def _detail(day: date, record: WorkDay | None, state: str, holiday: str | None, settings: Settings) -> None:
    html = style.head(day_text(day), style.badge(state))
    if holiday:
        html += style.sub(holiday, "holiday-name")
    if state in (SCHEDULED, COMPLETED, PAID):
        html += style.hours(record) + style.facts([
            ("예상 급여" if state == SCHEDULED else "급여", won(record.pay), True),
        ])
    st.html(html)

    memo = service.get_memos(day, day).get(day, "")
    if memo:
        st.html(style.sub("메모"))
        st.text(memo)
    if admin.is_admin():
        admin.memo_button(day, memo)
        admin.day_editor(day, record, state, settings)
