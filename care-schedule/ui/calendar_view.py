"""달력 탭: 월 달력, 월 합계, 날짜 상세. 관리자모드에서는 편집과 정산이 더해진다."""

from datetime import date

import streamlit as st

from core import payroll, service
from core.clock import today_kst
from core.holidays_kr import holidays_between
from core.payroll import COMPLETED, NONE, OFF, PAID, SCHEDULED, Settings, WorkDay
from ui import admin
from ui.components import calendar_grid
from ui.text import STATE_LABELS, WEEKDAYS, day_text, extra_text, minutes_text, range_text, won

FIRST_MONTH, LAST_MONTH = date(2020, 1, 1), date(2099, 12, 1)


def _on_calendar_change() -> None:
    state = st.session_state
    event = state["calendar"]
    if event.get("pick"):
        state.cal_day = date.fromisoformat(event["pick"])
    if event.get("move") in (-1, 1):
        month = state.cal_month
        index = month.year * 12 + month.month - 1 + event["move"]
        moved = date(index // 12, index % 12 + 1, 1)
        if FIRST_MONTH <= moved <= LAST_MONTH:
            today = today_kst()
            state.cal_month = moved
            state.cal_day = today if today.replace(day=1) == moved else None


def render() -> None:
    today = today_kst()
    st.session_state.setdefault("cal_month", today.replace(day=1))
    st.session_state.setdefault("cal_day", today)
    month: date = st.session_state.cal_month
    selected: date | None = st.session_state.cal_day

    start, end = payroll.month_range(month.year, month.month)
    versions = service.get_settings()
    holidays = holidays_between(start, end)
    days = service.get_days(start, end)

    def state_of(day: date) -> str:
        return payroll.day_state(day, days.get(day), service.settings_for(day, versions), day in holidays)

    calendar_grid({
        "title": f"{month.year}년 {month.month}월",
        "names": [WEEKDAYS[-1], *WEEKDAYS[:-1]],  # 일요일부터
        "cells": [None] * (start.isoweekday() % 7) + [
            _cell(day, days.get(day), state_of(day), holidays.get(day), today, selected)
            for day in payroll.date_span(start, end)
        ],
    }, _on_calendar_change)
    st.caption("🔵 근무 예정 · 🟢 완료·미지급 · 🟣 지급 완료 · ⚪ 휴무 · 🔴 공휴일 날짜")

    with st.container(border=True, key="card_day"):
        if selected is None:
            st.write("날짜를 선택하면 근무 내용을 볼 수 있어요.")
        else:
            _detail(selected, days.get(selected), state_of(selected), holidays.get(selected),
                    service.settings_for(selected, versions))

    total = payroll.totals(days.values())
    with st.container(border=True, key="card_month"):
        st.subheader(f"{month.month}월 합계")
        st.write(f"예상 {total.expected_days}일 · {minutes_text(total.expected_minutes)} · **{won(total.expected_pay)}**")
        st.write(f"확정 {total.confirmed_days}일 · {minutes_text(total.confirmed_minutes)} · **{won(total.confirmed_pay)}**")

    if admin.is_admin():
        admin.month_tools(month)


def _cell(day: date, record: WorkDay | None, state: str, holiday: str | None, today: date,
          selected: date | None) -> dict:
    hours, spoken = "", ""
    if record and record.status == OFF:
        hours = "휴무"
    elif record:
        spoken = minutes_text(record.minutes)
        whole, rest = divmod(record.minutes, 60)
        hours = f"{whole}:{rest:02}" if rest else f"{whole}시간"
    label = [f"{day.month}월 {day.day}일 {WEEKDAYS[day.weekday()]}요일", holiday, STATE_LABELS[state], spoken]
    return {
        "date": day.isoformat(), "day": day.day, "state": state, "hours": hours,
        "holiday": holiday is not None, "today": day == today, "selected": day == selected,
        "label": ", ".join(filter(None, label)),
    }


def _detail(day: date, record: WorkDay | None, state: str, holiday: str | None, settings: Settings) -> None:
    st.subheader(day_text(day))
    if holiday:
        st.write(f":red[{holiday}]")
    st.write(f"**{STATE_LABELS[state]}**")
    if state in (SCHEDULED, COMPLETED, PAID):
        extra = extra_text(record)
        st.write(f"오전 {range_text(record.am)}")
        st.write(f"오후 {range_text(record.pm)}")
        st.write(f"근무시간 {minutes_text(record.minutes)}" + (f" ({extra})" if extra else ""))
        label = "예상 급여" if state == SCHEDULED else "급여"
        st.write(f"{label} **{won(record.pay)}** (시급 {won(record.hourly_wage)})")
    elif state == NONE:
        st.write("등록된 일정이 없어요.")

    memo = service.get_memos(day, day).get(day, "")
    if memo:
        st.write("**메모**")
        st.text(memo)
    if admin.is_admin():
        admin.day_editor(day, record, state, settings, memo)
