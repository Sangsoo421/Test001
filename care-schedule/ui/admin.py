"""관리자모드: PIN 입력, 기본 설정, 일정 편집, 일괄 생성, 정산.

권한은 core/service.py에서 다시 검사한다. 여기서는 화면을 보여줄지만 정한다.
"""

import logging
import re
from collections.abc import Callable
from datetime import date, time, timedelta

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from core import auth, payroll, service
from core.clock import today_kst
from core.payroll import COMPLETED, OFF, PAID, SCHEDULED, Settings, TimeRange, WorkDay
from core.service import RuleError
from ui import style
from ui.components import date_pick, device_sync, pin_input
from ui.text import WEEKDAYS, day_text, hours_text, lines, period_text, range_text, won


def is_admin() -> bool:
    return st.session_state.get("is_admin") is True


# ── 알림과 저장 공통 ────────────────────────────────────────────────────

def show_flash() -> None:
    message = st.session_state.pop("flash", None)
    if message:
        st.toast(message, icon="✅")


def _submit(action: Callable[[], object], success: str) -> None:
    """저장하고 화면을 새로 그린다. 실패하면 그 자리에 이유를 보여준다."""
    try:
        action()
    except RuleError as error:
        st.error(lines(str(error)))
        return
    except SQLAlchemyError:
        logging.getLogger("care").exception("저장 오류")
        st.error(lines("저장하지 못했어요. 잠시 후 다시 시도해 주세요."))
        return
    st.session_state.flash = success
    st.rerun()


@st.dialog("확인해 주세요")
def _confirm(message: str, button: str, action: Callable[[], object], success: str) -> None:
    st.write(lines(message, gap=True))
    if st.button(button, type="primary", width="stretch", key="confirm_yes"):
        _submit(action, success)


# ── 진입과 종료 ─────────────────────────────────────────────────────────

def open_pin_dialog() -> None:
    if not is_admin():
        st.session_state.pin_error = ""
        _pin_dialog()


def _check_pin(pin: str) -> str:
    """맞으면 관리자모드로 바꾸고 빈 글자를, 아니면 이유를 돌려준다."""
    if not re.fullmatch(r"[0-9]{6}", pin):
        return "숫자 6자리를 입력해 주세요."
    try:
        result = auth.check_pin(pin)
    except SQLAlchemyError:
        logging.getLogger("care").exception("PIN 확인 오류")
        return "확인하지 못했어요. 잠시 후 다시 시도해 주세요."
    if result.ok:
        st.session_state.is_admin = True
        st.session_state.device_task = auth.issue_ticket()
        st.session_state.flash = "관리자모드를 시작했어요."
    return result.message


def _on_pin_submit() -> None:
    state = st.session_state
    state.pin_error = _check_pin(state["pin"].submit or "")
    state.pin_tries = state.get("pin_tries", 0) + 1


@st.dialog("관리자 인증")
def _pin_dialog() -> None:
    if is_admin():  # 창이 닫힐 때까지 "확인하는 중"을 그대로 둔다.
        st.rerun()
    pin_input(st.session_state.get("pin_tries", 0), _on_pin_submit)
    if st.session_state.pin_error:
        st.error(lines(st.session_state.pin_error))
    st.caption(lines("한 번 입력하면 이 기기에서 계속 유지돼요. 그만 쓰려면 '종료'를 눌러 주세요."))


def _exit_admin() -> None:
    st.session_state.is_admin = False
    st.session_state.device_task = ""  # 이 기기에서 기억한 것도 지운다.


def restore_device() -> None:
    """전에 PIN을 맞힌 기기면 화면을 열 때 바로 관리자모드로 시작한다."""
    if auth.is_known_device(st.context.cookies.get(auth.COOKIE, "")):
        st.session_state.is_admin = True


def sync_device() -> None:
    """관리자모드를 시작하거나 종료했으면 이 기기의 쿠키에 반영한다."""
    task = st.session_state.get("device_task")
    if task is not None:
        with st.container(key="device_sync"):
            device_sync(task)


def admin_bar() -> None:
    if not is_admin():
        return
    with st.container(horizontal=True, wrap=False, vertical_alignment="center", key="admin_bar"):
        st.write("**관리자모드**")
        if st.button("기본 설정", key="open_settings"):
            _settings_dialog()
        st.button("종료", key="exit_admin", on_click=_exit_admin)


# ── 입력 도구 ───────────────────────────────────────────────────────────

HALF_HOURS = [time(hour, minute) for hour in range(24) for minute in (0, 30)]
TIME_LIMITS = {"오전": (time(6, 30), time(12, 0)), "오후": (time(12, 0), time(21, 0))}  # 고를 수 있는 범위


def _time_select(label: str, value: time, choices: list[time], key: str) -> time:
    """이미 저장된 값이 목록에 없으면(범위 밖이거나 30분 단위가 아님) 그 값도 넣어 유지한다."""
    options = sorted({*choices, value})
    return st.selectbox(label, options, options.index(value), format_func=lambda t: f"{t:%H:%M}",
                        filter_mode=None, key=key)


def _time_range(label: str, value: TimeRange, key: str) -> TimeRange:
    first, last = TIME_LIMITS[label]
    choices = [t for t in HALF_HOURS if first <= t <= last]
    left, right = st.columns(2, wrap=False)
    with left:
        start = _time_select(f"{label} 시작", value[0], choices[:-1], f"{key}_start")
    with right:
        end = _time_select(f"{label} 종료", value[1], choices[1:], f"{key}_end")
    return start, end


# ── 기본 설정 ───────────────────────────────────────────────────────────

@st.dialog("기본 설정")
def _settings_dialog() -> None:
    today = today_kst()
    versions = service.get_settings()
    now = service.settings_for(today, versions)
    for later in versions:
        if later.effective_from > today:
            st.info(lines(f"{later.effective_from:%Y-%m-%d}부터 시급 {won(later.hourly_wage)}, "
                          f"오전 {range_text(later.am)}, 오후 {range_text(later.pm)}으로 예약되어 있어요. "
                          "그보다 이른 날짜부터 새로 저장하면 이 예약은 없어져요."))
    start = date_pick("적용 시작일", today, date(today.year + 2, 12, 31), key="set_from")
    with st.form("settings_form", border=False):
        wage = st.number_input("시급 (원)", 1, service.WAGE_MAX, now.hourly_wage, step=10, key="set_wage")
        am = _time_range("오전", now.am, "set_am")
        pm = _time_range("오후", now.pm, "set_pm")
        weekdays = st.pills("기본 근무요일", range(1, 8), selection_mode="multi", default=now.work_weekdays,
                            format_func=lambda n: WEEKDAYS[n - 1], key="set_weekdays")
        holidays_off = st.checkbox("공휴일은 기본 휴무", now.holidays_off, key="set_holidays_off")
        st.caption(lines("시작일 이후의 예정 일정에 새 시급과 시간이 적용돼요. 완료되거나 지급된 근무는 바뀌지 않아요."))
        submitted = st.form_submit_button("저장", type="primary", width="stretch")
    if submitted:
        new = Settings(start, int(wage), am, pm, tuple(sorted(weekdays)), holidays_off)
        _submit(lambda: service.save_settings(new, is_admin=is_admin()), "기본 설정을 저장했어요.")


# ── 날짜별 편집 ─────────────────────────────────────────────────────────

def day_editor(day: date, record: WorkDay | None, state: str, settings: Settings) -> None:
    st.divider()
    if state == PAID:
        _payment_info(day)
    else:
        _schedule_editor(day, record, settings)


@st.dialog("지금은 바꿀 수 없어요")
def _cannot_change_dialog(message: str) -> None:
    st.write(lines(message, gap=True))
    if st.button("확인", type="primary", width="stretch", key="cannot_change_ok"):
        st.rerun()


def toggle_work_by_double_tap(day: date, record: WorkDay | None, rest: bool) -> None:
    """달력에서 두 번 누르면 근무 예정과 휴무를 서로 바꾼다. 완료되거나 정산된 날은 안내만 한다.

    rest는 원래 쉬는 날(주말, 공휴일)인지. 이런 날의 근무는 휴무로 남기지 않고 지워서 원래 모습으로 되돌린다."""
    if not is_admin():
        return
    monday = payroll.week_start(day)
    if record and record.payment_id:
        _cannot_change_dialog(f"{day_text(day)}은 급여 지급까지 끝난 날이에요. "
                              "아래에서 '지급 취소'를 먼저 눌러 주세요.")
    elif service.get_payments(monday, monday):
        _cannot_change_dialog("이미 정산된 주예요. 지급된 날짜에서 '지급 취소'를 눌러 주세요.")
    elif record is None:
        _submit(lambda: service.restore_day(day, is_admin=is_admin()), f"{day_text(day)}에 근무를 추가했어요.")
    elif record.status == COMPLETED:
        _cannot_change_dialog(f"{day_text(day)}은 근무 완료된 날이에요. "
                              "빠르게 세 번 누르면 예정으로 돌아가요.")
    elif record.status == OFF:
        _submit(lambda: service.restore_day(day, is_admin=is_admin()), f"{day_text(day)}을 근무 예정으로 되돌렸어요.")
    elif rest:
        _submit(lambda: service.cancel_day(day, is_admin=is_admin()), f"{day_text(day)}을 원래 쉬는 날로 되돌렸어요.")
    else:
        _submit(lambda: service.set_day_off(day, is_admin=is_admin()), f"{day_text(day)}을 휴무로 바꿨어요.")


def toggle_done_by_triple_tap(day: date, record: WorkDay | None) -> None:
    """달력에서 세 번 누르면 시간은 그대로 두고 근무 예정과 근무 완료를 서로 바꾼다."""
    if not is_admin() or record is None or record.payment_id:
        return
    if record.status == COMPLETED:
        _submit(lambda: service.reopen_day(day, is_admin=is_admin()), f"{day_text(day)}을 근무 예정으로 되돌렸어요.")
    elif record.status == SCHEDULED and day > today_kst():
        _cannot_change_dialog(f"{day_text(day)}은 아직 오지 않은 날이에요. 근무한 뒤에 완료할 수 있어요.")
    elif record.status == SCHEDULED:
        _submit(lambda: service.complete_day(day, record.am, record.pm, is_admin=is_admin()),
                f"{day_text(day)}을 근무 완료로 처리했어요.")


def _schedule_editor(day: date, record: WorkDay | None, settings: Settings) -> None:
    working = record is not None and record.status != OFF
    completed = working and record.status == COMPLETED
    # 저장된 내용이 바뀌면 key도 바뀌어 입력창이 최신 값으로 다시 채워진다.
    key = f"edit_{day}_{record.status}_{range_text(record.am)}_{range_text(record.pm)}" if record else f"edit_{day}"

    with st.form(f"{key}_form", border=False):
        use_am = st.checkbox("오전 근무", record.am is not None if working else True, key=f"{key}_use_am")
        am = _time_range("오전", (record.am if working else None) or settings.am, f"{key}_am")
        use_pm = st.checkbox("오후 근무", record.pm is not None if working else True, key=f"{key}_use_pm")
        pm = _time_range("오후", (record.pm if working else None) or settings.pm, f"{key}_pm")
        save_label = "수정 저장" if working else "일정 추가"
        save = st.form_submit_button(save_label, width="stretch", key=f"{key}_save")
        complete = False
        if not completed and day <= today_kst():
            st.caption("실제 근무한 시간으로 고친 뒤 완료를 눌러 주세요.")
            complete = st.form_submit_button("근무 완료", type="primary", width="stretch", key=f"{key}_complete")

    ranges = (am if use_am else None, pm if use_pm else None)
    if save:
        _submit(lambda: service.save_day(day, *ranges, is_admin=is_admin()), "일정을 저장했어요.")
    if complete:
        _submit(lambda: service.complete_day(day, *ranges, is_admin=is_admin()), "근무를 완료 처리했어요.")

    if completed:
        if st.button("예정으로 되돌리기", width="stretch", key=f"{key}_reopen"):
            _submit(lambda: service.reopen_day(day, is_admin=is_admin()), "예정으로 되돌렸어요.")
        return
    if (record is None or working) and st.button("휴무로 설정", width="stretch", key=f"{key}_off"):
        _submit(lambda: service.set_day_off(day, is_admin=is_admin()), "휴무로 설정했어요.")
    if record is not None:
        label = "일정 취소" if working else "휴무 해제"
        if st.button(label, width="stretch", key=f"{key}_cancel"):
            _confirm(f"{day_text(day)} {'일정을 취소할까요?' if working else '휴무를 해제할까요?'}", label,
                     lambda: service.cancel_day(day, is_admin=is_admin()),
                     "일정을 취소했어요." if working else "휴무를 해제했어요.")


def memo_button(day: date, memo: str) -> None:
    """홈의 오늘 카드와 달력의 날짜 카드에 함께 쓴다."""
    if st.button("메모 고치기" if memo else "메모 쓰기", icon=":material/edit_note:", width="stretch", key="memo_open"):
        _memo_dialog(day, memo)


@st.dialog("메모")
def _memo_dialog(day: date, memo: str) -> None:
    with st.form("memo_form", border=False):
        value = st.text_area(day_text(day), memo, height=180, max_chars=service.MEMO_MAX,
                             placeholder="선생님께 전할 내용을 적어 주세요.", key=f"memo_{day}")
        saved = st.form_submit_button("메모 저장", type="primary", width="stretch")
        cleared = bool(memo) and st.form_submit_button("메모 지우기", width="stretch")
    if saved:
        _submit(lambda: service.save_memo(day, value, is_admin=is_admin()), "메모를 저장했어요.")
    if cleared:
        _submit(lambda: service.save_memo(day, "", is_admin=is_admin()), "메모를 지웠어요.")


# ── 월별 생성과 주별 정산 ───────────────────────────────────────────────

def month_tools(month: date) -> None:
    """할 일이 있는 상자만 보여준다. 만들 일정이 없거나 정산이 끝난 주는 숨긴다.

    숨긴 상자의 자리도 st.empty로 잡아 둔다. 자리가 밀리면 바뀌는 동안 같은 상자가 두 개로 보인다."""
    create_slot, settle_slot = st.empty(), st.empty()
    count = service.count_creatable(month.year, month.month)
    if count:
        with create_slot.container(border=True, key="card_create"):
            st.html(style.head("월별 기본 일정"))
            st.write(f"일정이 없는 기본 근무일 {count}일에 예정 일정을 만들어요.")
            if st.button(f"{month.month}월 일정 {count}일 만들기", width="stretch", key="create_month"):
                _submit(lambda: service.create_month(month.year, month.month, is_admin=is_admin()),
                        f"{month.month}월 기본 일정을 만들었어요.")

    start, end = payroll.month_range(month.year, month.month)
    first_monday = payroll.week_start(start)
    days = service.get_days(first_monday, payroll.week_end(end)).values()
    payments = service.get_payments(first_monday, end)
    # 두 달에 걸친 주는 지급 예정일이 있는 달에만 보여준다.
    week_days = {}
    for monday in payroll.date_span(first_monday, end)[::7]:
        week = [d for d in days if payroll.week_start(d.work_date) == monday]
        working = [d.work_date for d in week if d.status != OFF]
        if start <= payroll.payday(working or [monday + timedelta(days=4)]) <= end:
            week_days[monday] = week
    mondays = list(week_days)
    if all(monday in payments for monday in mondays):
        return
    with settle_slot.container(border=True, key="card_settle"):
        st.html(style.head("주별 정산"))
        for monday in mondays:
            slot = st.empty()
            if monday in payments:
                continue
            with slot.container(border=True, key=f"week_{monday}"):
                _week_row(monday, week_days[monday])

    completed = st.session_state.pop("settle_next", None)  # 방금 남은 근무를 완료 처리한 주
    if completed in week_days and completed not in payments:
        _settle_dialog(completed, week_days[completed])


def _payment_info(day: date) -> None:
    """지급 완료된 날짜 아래에 그 주의 지급 내역과 취소 버튼을 보여준다."""
    monday = payroll.week_start(day)
    payment = service.get_payments(monday, monday)[monday]
    st.html(style.head("이 주의 급여 지급") + style.sub(period_text(monday, payroll.week_end(monday))) + style.facts([
        ("근무시간", hours_text(payment.total_minutes), False),
        ("지급일", day_text(payment.paid_on), False),
        ("지급 금액", won(payment.amount), True),
    ]))
    st.caption("근무 내용을 고치려면 지급을 먼저 취소해 주세요.")
    if st.button("지급 취소", width="stretch", key=f"unpay_{monday}"):
        _confirm(f"{won(payment.amount)} 지급 완료를 취소할까요? 그 주의 근무일은 모두 근무 완료 상태로 돌아가요.",
                 "지급 취소", lambda: service.cancel_payment(payment.id, is_admin=is_admin()),
                 "지급을 취소했어요.")


def _week_row(monday: date, week: list[WorkDay]) -> None:
    period = period_text(monday, payroll.week_end(monday))
    total = payroll.totals(week)
    rows = [
        ("완료한 근무", f"{total.confirmed_days}일 / {total.expected_days}일", False),
        ("확정 급여", won(total.confirmed_pay), True),
    ] if total.expected_days else []
    st.html(style.head(period) + style.facts(rows))
    left = [d for d in week if d.status == SCHEDULED]
    coming = sum(d.work_date > today_kst() for d in left)
    if coming:
        reason = f"아직 지나지 않은 근무가 {coming}일 있어요."
    elif left:
        reason = None  # 누르면 남은 근무를 완료 처리할지 먼저 묻는다.
        st.caption(f"완료 처리하지 않은 근무가 {len(left)}일 있어요.")
    else:
        reason = payroll.settle_block_reason(week, None)
    if reason:
        st.caption(reason)
    if st.button("정산하기", type="primary", disabled=reason is not None, width="stretch", key=f"settle_{monday}"):
        if left:
            _complete_week_dialog(monday, left)
        else:
            _settle_dialog(monday, week)


@st.dialog("근무 완료 확인")
def _complete_week_dialog(monday: date, left: list[WorkDay]) -> None:
    st.write(lines(f"아직 완료 처리하지 않은 근무가 {len(left)}일 있어요. "
                   "아래 시간 그대로 근무 완료로 처리할까요?", gap=True))
    st.html(style.facts([(day_text(d.work_date), f"{hours_text(d.minutes)} · {won(d.pay)}", False) for d in left]))
    st.caption("시간이 달랐거나 쉰 날이 있으면 '아니요'를 누르고 그 날짜를 먼저 고쳐 주세요.")
    if st.button("네, 완료 처리할게요", type="primary", width="stretch", key="complete_week_yes"):
        st.session_state.settle_next = monday  # 이어서 정산 창을 연다.
        _submit(lambda: service.complete_week(monday, is_admin=is_admin()), f"{len(left)}일을 근무 완료로 처리했어요.")
        del st.session_state.settle_next  # 저장하지 못했을 때만 여기까지 온다.
    if st.button("아니요", width="stretch", key="complete_week_no"):
        st.rerun()


@st.dialog("주별 정산")
def _settle_dialog(monday: date, week: list[WorkDay]) -> None:
    total = payroll.totals(week)
    today = today_kst()
    st.html(style.head(period_text(monday, payroll.week_end(monday))) + style.facts([
        ("근무", f"{total.confirmed_days}일 · {hours_text(total.confirmed_minutes)}", False),
        ("지급 금액", won(total.confirmed_pay), True),
    ]))
    paid_on = date_pick("지급일", today, today, key="paid_on")
    st.caption("계좌이체는 따로 진행하고, 여기서는 지급 완료 기록만 남겨요.")
    if st.button("지급 완료 처리", type="primary", width="stretch", key="confirm_settle"):
        _submit(lambda: service.settle_week(monday, paid_on, is_admin=is_admin()), "지급 완료로 기록했어요.")
