"""홈 탭: 오늘과 다음 근무. 스크롤 없이 한 화면에 크게 보여준다."""

from datetime import date

import streamlit as st

from core import payroll, service
from core.clock import today_kst
from core.holidays_kr import holidays_between
from core.payroll import NONE, OFF, WorkDay
from ui import admin, style
from ui.text import day_text


def render() -> None:
    today = today_kst()
    _today_card(today, service.get_days(today, today).get(today), service.get_memos(today, today).get(today, ""))
    _next_card(service.get_next_work_day(today))


def _today_card(today: date, record: WorkDay | None, memo: str) -> None:
    holiday = holidays_between(today, today).get(today)
    settings = service.settings_for(today, service.get_settings())
    state = payroll.day_state(today, record, settings, holiday is not None)
    html = style.hero("오늘", day_text(today), style.badge(state))
    if holiday:
        html += style.sub(holiday, "holiday-name")
    if state == OFF:
        html += '<p class="big">쉬는 날</p>'
    elif state == NONE:
        html += style.sub("등록된 일정이 없어요.")
    else:
        html += style.hours(record)
    if memo:
        html += style.note("오늘 메모", memo)
    with st.container(key="card_today"):
        st.html(html)
        if admin.is_admin():
            admin.memo_button(today, memo)


def _next_card(record: WorkDay | None) -> None:
    if record is None:
        html = style.hero("다음 근무", "예정 없음")
    else:
        html = style.hero("다음 근무", day_text(record.work_date)) + style.hours(record, big=False)
    with st.container(key="card_next"):
        st.html(html)
