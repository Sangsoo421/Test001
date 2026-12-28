"""홈 탭: 오늘, 다음 근무, 이번 주, 지난주 지급, 메모."""

from datetime import date, timedelta

import streamlit as st

from core import payroll, service
from core.clock import today_kst
from core.holidays_kr import holidays_between
from core.payroll import NONE, OFF, Payment, WorkDay
from ui.text import STATE_LABELS, day_text, extra_text, minutes_text, period_text, range_text, won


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


def _hours(day: WorkDay) -> None:
    st.write(f"오전 {range_text(day.am)}")
    st.write(f"오후 {range_text(day.pm)}")
    extra = extra_text(day)
    st.write(f"총 {minutes_text(day.minutes)}" + (f" ({extra})" if extra else ""))


def _today_card(today: date, record: WorkDay | None) -> None:
    holiday = holidays_between(today, today).get(today)
    settings = service.settings_for(today, service.get_settings())
    state = payroll.day_state(today, record, settings, holiday is not None)
    with st.container(border=True, key="card_today"):
        st.subheader(f"오늘 {today.year}년 {day_text(today)}")
        if holiday:
            st.write(f":red[{holiday}]")
        if state == OFF:
            st.write("오늘은 휴무예요.")
        elif state == NONE:
            st.write("오늘은 등록된 일정이 없어요.")
        else:
            st.write(f"**{STATE_LABELS[state]}**")
            _hours(record)


def _next_card(record: WorkDay | None) -> None:
    with st.container(border=True, key="card_next"):
        st.subheader("다음 근무")
        if record is None:
            st.write("예정된 근무가 없어요.")
        else:
            st.write(f"**{day_text(record.work_date)}**")
            _hours(record)


def _week_card(monday: date, sunday: date, days: list[WorkDay]) -> None:
    total = payroll.totals(days)
    with st.container(border=True, key="card_week"):
        st.subheader("이번 주")
        st.caption(period_text(monday, sunday))
        working = [d for d in days if d.status != OFF]
        if not working:
            st.write("이번 주에는 근무가 없어요.")
        for day in working:
            st.write(f"{day_text(day.work_date)} · {minutes_text(day.minutes)}")
        st.write(f"근무 {total.expected_days}일, 총 {minutes_text(total.expected_minutes)}")
        st.write(f"예상 급여 **{won(total.expected_pay)}**")
        st.write(f"확정 급여 **{won(total.confirmed_pay)}**")


def _last_week_card(monday: date, days: list[WorkDay], payment: Payment | None) -> None:
    total = payroll.totals(days)
    with st.container(border=True, key="card_last_week"):
        st.subheader("지난주 급여")
        st.caption(period_text(monday, payroll.week_end(monday)))
        if payment:
            st.write(f"**지급 완료** · {won(payment.amount)}")
            st.write(f"지급일 {day_text(payment.paid_on)}")
        elif not total.expected_days:
            st.write("지난주에는 근무가 없었어요.")
        else:
            st.write(f"**미지급** · 확정 급여 {won(total.confirmed_pay)}")
            waiting = total.expected_days - total.confirmed_days
            if waiting:
                st.write(f"완료 처리하지 않은 근무가 {waiting}일 있어요.")


def _memo_card(today: date, memos: dict[date, str]) -> None:
    with st.container(border=True, key="card_memo"):
        st.subheader("이번 주 메모")
        if not memos:
            st.write("메모가 없어요.")
        for day, memo in memos.items():
            st.write(f"**{day_text(day)}**" + (" 오늘" if day == today else ""))
            st.text(memo)  # 입력한 글자를 그대로 보여준다(HTML, 마크다운 해석 안 함).
