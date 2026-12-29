"""홈 탭: 오늘, 다음 근무, 이번 주, 지난주 지급, 메모."""

from datetime import date, timedelta

import streamlit as st

from core import payroll, service
from core.clock import today_kst
from core.holidays_kr import holidays_between
from core.payroll import NONE, OFF, PAID, Payment, WorkDay
from ui import style
from ui.text import WEEKDAYS, day_text, minutes_text, period_text, short_minutes, won


def render() -> None:
    today = today_kst()
    monday, sunday = payroll.week_start(today), payroll.week_end(today)
    last_monday = monday - timedelta(days=7)
    days = service.get_days(last_monday, sunday)
    memos = service.get_memos(monday, sunday)

    _today_card(today, days.get(today))
    _next_card(service.get_next_work_day(today))
    _week_card(monday, sunday, [d for d in days.values() if d.work_date >= monday])
    _last_week_card(last_monday, [d for d in days.values() if d.work_date < monday],
                    service.get_payments(last_monday, last_monday).get(last_monday))
    _memo_card(today, memos)


def _today_card(today: date, record: WorkDay | None) -> None:
    holiday = holidays_between(today, today).get(today)
    settings = service.settings_for(today, service.get_settings())
    state = payroll.day_state(today, record, settings, holiday is not None)
    html = style.head(f"오늘 {today.year}년 {day_text(today)}", style.badge(state))
    if holiday:
        html += style.sub(holiday, "holiday-name")
    if state == OFF:
        html += '<p class="big">오늘은 쉬는 날</p>'
    elif state == NONE:
        html += style.sub("오늘은 등록된 일정이 없어요.")
    else:
        html += style.hours(record)
    with st.container(key="card_today"):
        st.html(html)


def _next_card(record: WorkDay | None) -> None:
    if record is None:
        html = style.head("다음 근무") + style.sub("예정된 근무가 없어요.")
    else:
        html = style.head("다음 근무", f"<b>{day_text(record.work_date)}</b>") + style.hours(record, big=False)
    with st.container(key="card_next"):
        st.html(html)


def _week_card(monday: date, sunday: date, days: list[WorkDay]) -> None:
    total = payroll.totals(days)
    html = style.head("이번 주") + style.sub(period_text(monday, sunday))
    working = [d for d in days if d.status != OFF]
    if working:
        pills = "".join(
            f'<div class="{PAID if d.payment_id else d.status}">{WEEKDAYS[d.work_date.weekday()]}'
            f"<b>{short_minutes(d.minutes)}</b></div>" for d in working)
        html += f'<div class="pills">{pills}</div>' + style.facts([
            ("근무", f"{total.expected_days}일 · 총 {minutes_text(total.expected_minutes)}", False),
            ("예상 급여", won(total.expected_pay), True),
            ("확정 급여", won(total.confirmed_pay), True),
        ])
    else:
        html += style.sub("이번 주에는 근무가 없어요. 예상 급여와 확정 급여는 0원이에요.")
    with st.container(key="card_week"):
        st.html(html)


def _last_week_card(monday: date, days: list[WorkDay], payment: Payment | None) -> None:
    total = payroll.totals(days)
    tag, rows, note = "", [], ""
    if payment:
        tag = style.badge(PAID)
        rows = [("지급 금액", won(payment.amount), True), ("지급일", day_text(payment.paid_on), False)]
    elif total.expected_days:
        tag = '<span class="badge completed">미지급</span>'
        rows = [("확정 급여", won(total.confirmed_pay), True)]
        waiting = total.expected_days - total.confirmed_days
        if waiting:
            note = f"완료 처리하지 않은 근무가 {waiting}일 있어요."
    else:
        note = "지난주에는 근무가 없었어요."
    html = style.head("지난주 급여", tag) + style.sub(period_text(monday, payroll.week_end(monday)))
    if rows:
        html += style.facts(rows)
    if note:
        html += style.sub(note)
    with st.container(key="card_last_week"):
        st.html(html)


def _memo_card(today: date, memos: dict[date, str]) -> None:
    with st.container(key="card_memo"):
        st.html(style.head("이번 주 메모") + ("" if memos else style.sub("메모가 없어요.")))
        for day, memo in memos.items():
            st.html(style.sub(day_text(day) + (" · 오늘" if day == today else "")))
            st.text(memo)  # 입력한 글자를 그대로 보여준다(HTML, 마크다운 해석 안 함).
