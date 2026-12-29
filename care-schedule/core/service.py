"""일정, 기본 설정, 정산, 메모의 모든 조회와 저장.

저장 함수는 모두 is_admin을 받아 서버에서 권한을 확인하고, 같은 잠금을 잡아 차례로 실행된다.
"""

import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, Row, text

from core import payroll
from core.clock import now_kst, today_kst
from core.db import get_engine, lock_writes
from core.holidays_kr import holidays_between
from core.payroll import COMPLETED, OFF, SCHEDULED, Payment, Settings, TimeRange, WorkDay

MEMO_MAX = 500
WAGE_MAX = 1_000_000


class RuleError(Exception):
    """업무 규칙 위반. 메시지를 사용자에게 그대로 보여준다."""


class NotAdminError(RuleError):
    def __init__(self) -> None:
        super().__init__("관리자모드에서만 바꿀 수 있어요.")


# ── 조회 ────────────────────────────────────────────────────────────────

def _to_range(start, end) -> TimeRange | None:
    return (start, end) if start is not None else None


def _to_settings(row: Row) -> Settings:
    return Settings(
        effective_from=row.effective_from,
        hourly_wage=row.hourly_wage,
        am=(row.am_start, row.am_end),
        pm=(row.pm_start, row.pm_end),
        work_weekdays=tuple(row.work_weekdays),
        holidays_off=row.holidays_off,
    )


def _to_day(row: Row) -> WorkDay:
    return WorkDay(
        work_date=row.work_date,
        status=row.status,
        am=_to_range(row.am_start, row.am_end),
        pm=_to_range(row.pm_start, row.pm_end),
        base_minutes=row.base_minutes,
        hourly_wage=row.hourly_wage,
        payment_id=row.payment_id,
    )


def _to_payment(row: Row) -> Payment:
    return Payment(row.id, row.week_start, row.total_minutes, row.amount, row.paid_on)


def _load_settings(conn: Connection) -> list[Settings]:
    rows = conn.execute(text("SELECT * FROM settings ORDER BY effective_from"))
    return [_to_settings(row) for row in rows]


def _load_days(conn: Connection, start: date, end: date) -> dict[date, WorkDay]:
    rows = conn.execute(
        text("SELECT * FROM work_days WHERE work_date BETWEEN :start AND :end ORDER BY work_date"),
        {"start": start, "end": end},
    )
    return {row.work_date: _to_day(row) for row in rows}


def _load_payments(conn: Connection, start: date, end: date) -> dict[date, Payment]:
    rows = conn.execute(
        text("SELECT * FROM weekly_payments WHERE week_start BETWEEN :start AND :end"),
        {"start": start, "end": end},
    )
    return {row.week_start: _to_payment(row) for row in rows}


def settings_for(day: date, versions: list[Settings]) -> Settings:
    """그 날짜에 적용되는 기본 설정. versions는 적용 시작일 순서로 정렬되어 있다."""
    return [v for v in versions if v.effective_from <= day][-1]


def _load_memos(conn: Connection) -> dict[date, str]:
    return {row.work_date: row.memo for row in conn.execute(text("SELECT * FROM day_memos ORDER BY work_date"))}


# 서버(싱가포르)와 DB(서울)가 멀어 한 번 오가는 데도 시간이 걸린다. 데이터가 적으므로 전부 읽어 기억해 두고,
# 저장했을 때, 누가 화면을 새로 열었을 때, CACHE_SECONDS가 지났을 때만 다시 읽는다.
CACHE_SECONDS = 60


@dataclass(frozen=True)
class _Data:
    loaded_at: float
    settings: list[Settings]
    days: dict[date, WorkDay]
    payments: dict[date, Payment]
    memos: dict[date, str]


_data: _Data | None = None
_changes = 0


def refresh() -> None:
    """기억해 둔 데이터를 버린다. 다음 조회 때 DB에서 다시 읽는다."""
    global _data, _changes
    _changes += 1
    _data = None


def _read() -> _Data:
    global _data
    data = _data
    if data and time.monotonic() - data.loaded_at < CACHE_SECONDS:
        return data
    changes = _changes
    # AUTOCOMMIT: 조회만 하므로 트랜잭션을 열고 닫느라 DB를 더 오가지 않게 한다.
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        data = _Data(time.monotonic(), _load_settings(conn), _load_days(conn, date.min, date.max),
                     _load_payments(conn, date.min, date.max), _load_memos(conn))
    if changes == _changes:  # 읽는 사이에 저장이 있었으면 기억하지 않는다.
        _data = data
    return data


def _between(items: dict, start: date, end: date) -> dict:
    return {day: value for day, value in items.items() if start <= day <= end}


def get_settings() -> list[Settings]:
    return _read().settings


def get_days(start: date, end: date) -> dict[date, WorkDay]:
    return _between(_read().days, start, end)


def get_payments(start: date, end: date) -> dict[date, Payment]:
    """week_start가 범위 안에 있는 지급 내역."""
    return _between(_read().payments, start, end)


def get_memos(start: date, end: date) -> dict[date, str]:
    return _between(_read().memos, start, end)


def get_next_work_day(after: date) -> WorkDay | None:
    days = _read().days.values()  # 날짜 순서
    return next((d for d in days if d.work_date > after and d.status == SCHEDULED), None)


# ── 저장 공통 ───────────────────────────────────────────────────────────

@contextmanager
def _writing(is_admin: bool) -> Iterator[Connection]:
    if is_admin is not True:
        raise NotAdminError
    try:
        with get_engine().begin() as conn:
            lock_writes(conn)
            yield conn
    finally:
        refresh()


def _get_unpaid(conn: Connection, day: date) -> WorkDay | None:
    """정산된 주면 거부하고, 아니면 그 날짜의 현재 기록을 돌려준다."""
    monday = payroll.week_start(day)
    if _load_payments(conn, monday, monday):
        raise RuleError("이미 정산된 주라서 바꿀 수 없어요. 먼저 지급을 취소해 주세요.")
    return _load_days(conn, day, day).get(day)


def _check_ranges(am: TimeRange | None, pm: TimeRange | None) -> None:
    for label, value in (("오전", am), ("오후", pm)):
        if value and None in value:
            raise RuleError(f"{label} 시작과 종료 시간을 모두 입력해 주세요.")
        if value and value[0] >= value[1]:
            raise RuleError(f"{label} 종료 시간은 시작 시간보다 늦어야 해요.")
    if am and pm and am[1] > pm[0]:
        raise RuleError("오전과 오후 근무시간이 겹쳐요.")


def _put_days(conn: Connection, days: Iterable[WorkDay]) -> None:
    rows = [_day_values(day) for day in days]
    if not rows:
        return
    conn.execute(
        text("""
            INSERT INTO work_days (work_date, status, am_start, am_end, pm_start, pm_end,
                                   base_minutes, hourly_wage, completed_at)
            VALUES (:work_date, :status, :am_start, :am_end, :pm_start, :pm_end,
                    :base_minutes, :hourly_wage, :completed_at)
            ON CONFLICT (work_date) DO UPDATE SET
                status = EXCLUDED.status,
                am_start = EXCLUDED.am_start, am_end = EXCLUDED.am_end,
                pm_start = EXCLUDED.pm_start, pm_end = EXCLUDED.pm_end,
                base_minutes = EXCLUDED.base_minutes, hourly_wage = EXCLUDED.hourly_wage,
                completed_at = EXCLUDED.completed_at, updated_at = now()
        """),
        rows,
    )


def _day_values(day: WorkDay) -> dict:
    am, pm = day.am or (None, None), day.pm or (None, None)
    return {
        "work_date": day.work_date, "status": day.status,
        "am_start": am[0], "am_end": am[1], "pm_start": pm[0], "pm_end": pm[1],
        "base_minutes": day.base_minutes, "hourly_wage": day.hourly_wage,
        "completed_at": now_kst() if day.status == COMPLETED else None,
    }


def _put_working_day(conn: Connection, day: date, am: TimeRange | None, pm: TimeRange | None, status: str,
                     current: WorkDay | None) -> None:
    if am is None and pm is None:
        raise RuleError("오전과 오후 중 하나는 선택해 주세요.")
    _check_ranges(am, pm)
    settings = settings_for(day, _load_settings(conn))
    # 이미 근무로 등록된 날은 처음 저장한 시급을 유지한다.
    keeps_wage = current is not None and current.status != OFF
    _put_days(conn, [WorkDay(
        work_date=day, status=status, am=am, pm=pm,
        base_minutes=payroll.base_minutes(settings, am, pm),
        hourly_wage=current.hourly_wage if keeps_wage else settings.hourly_wage,
    )])


# ── 일정 ────────────────────────────────────────────────────────────────

def _creatable_dates(year: int, month: int, versions: list[Settings], existing: dict[date, WorkDay],
                     payments: dict[date, Payment]) -> list[date]:
    start, end = payroll.month_range(year, month)
    holidays = holidays_between(start, end)
    return [
        day for day in payroll.date_span(start, end)
        if day not in existing
        and payroll.week_start(day) not in payments
        and payroll.is_default_workday(day, settings_for(day, versions), day in holidays)
    ]


def count_creatable(year: int, month: int) -> int:
    """일괄 생성으로 새로 만들어질 일정 수."""
    data = _read()
    return len(_creatable_dates(year, month, data.settings, data.days, data.payments))


def create_month(year: int, month: int, *, is_admin: bool) -> int:
    start, end = payroll.month_range(year, month)
    with _writing(is_admin) as conn:
        versions = _load_settings(conn)
        dates = _creatable_dates(year, month, versions, _load_days(conn, start, end),
                                 _load_payments(conn, payroll.week_start(start), end))
        chosen = [(day, settings_for(day, versions)) for day in dates]
        _put_days(conn, [
            WorkDay(day, SCHEDULED, s.am, s.pm, payroll.work_minutes(s.am, s.pm), s.hourly_wage) for day, s in chosen
        ])
        return len(dates)


def save_day(day: date, am: TimeRange | None, pm: TimeRange | None, *, is_admin: bool) -> None:
    """일정을 추가하거나 시간을 고친다. 완료된 근무는 완료 상태를 유지한다."""
    with _writing(is_admin) as conn:
        current = _get_unpaid(conn, day)
        completed = current is not None and current.status == COMPLETED
        _put_working_day(conn, day, am, pm, COMPLETED if completed else SCHEDULED, current)


def complete_day(day: date, am: TimeRange | None, pm: TimeRange | None, *, is_admin: bool) -> None:
    """실제 근무시간으로 완료 처리한다."""
    with _writing(is_admin) as conn:
        current = _get_unpaid(conn, day)
        if day > today_kst():
            raise RuleError("아직 지나지 않은 날짜는 완료할 수 없어요.")
        _put_working_day(conn, day, am, pm, COMPLETED, current)


def restore_day(day: date, *, is_admin: bool) -> None:
    """휴무로 지정한 날을 기본 시간의 근무 예정으로 되돌린다."""
    with _writing(is_admin) as conn:
        current = _get_unpaid(conn, day)
        if current is None or current.status != OFF:
            raise RuleError("휴무로 지정한 날이 아니에요.")
        settings = settings_for(day, _load_settings(conn))
        _put_working_day(conn, day, settings.am, settings.pm, SCHEDULED, current)


def reopen_day(day: date, *, is_admin: bool) -> None:
    """완료된 근무를 예정으로 되돌린다."""
    with _writing(is_admin) as conn:
        current = _get_unpaid(conn, day)
        if current is None or current.status != COMPLETED:
            raise RuleError("완료된 근무가 아니에요.")
        _put_working_day(conn, day, current.am, current.pm, SCHEDULED, current)


def _reject_completed(current: WorkDay | None) -> None:
    if current is not None and current.status == COMPLETED:
        raise RuleError("완료된 근무예요. 먼저 예정으로 되돌려 주세요.")


def set_day_off(day: date, *, is_admin: bool) -> None:
    with _writing(is_admin) as conn:
        _reject_completed(_get_unpaid(conn, day))
        wage = settings_for(day, _load_settings(conn)).hourly_wage
        _put_days(conn, [WorkDay(day, OFF, None, None, 0, wage)])


def cancel_day(day: date, *, is_admin: bool) -> None:
    """일정(또는 휴무 표시)을 삭제한다."""
    with _writing(is_admin) as conn:
        current = _get_unpaid(conn, day)
        if current is None:
            raise RuleError("이미 취소된 일정이에요.")
        _reject_completed(current)
        conn.execute(text("DELETE FROM work_days WHERE work_date = :day"), {"day": day})


def save_memo(day: date, memo: str, *, is_admin: bool) -> None:
    memo = memo.strip()
    if len(memo) > MEMO_MAX:
        raise RuleError(f"메모는 {MEMO_MAX}자까지 쓸 수 있어요.")
    with _writing(is_admin) as conn:
        if memo:
            conn.execute(
                text("""
                    INSERT INTO day_memos (work_date, memo) VALUES (:day, :memo)
                    ON CONFLICT (work_date) DO UPDATE SET memo = EXCLUDED.memo, updated_at = now()
                """),
                {"day": day, "memo": memo},
            )
        else:
            conn.execute(text("DELETE FROM day_memos WHERE work_date = :day"), {"day": day})


# ── 기본 설정 ───────────────────────────────────────────────────────────

def save_settings(new: Settings, *, is_admin: bool) -> None:
    """new.effective_from 이후 전체에 적용한다. 완료되거나 지급된 근무는 바꾸지 않는다."""
    if not 0 < new.hourly_wage <= WAGE_MAX:
        raise RuleError(f"시급은 1원부터 {WAGE_MAX:,}원까지 입력할 수 있어요.")
    if not new.work_weekdays:
        raise RuleError("기본 근무요일을 하나 이상 선택해 주세요.")
    _check_ranges(new.am, new.pm)

    with _writing(is_admin) as conn:
        old_versions = _load_settings(conn)
        if new.effective_from < old_versions[0].effective_from:
            raise RuleError("적용 시작일이 너무 일러요.")
        conn.execute(text("DELETE FROM settings WHERE effective_from >= :start"), {"start": new.effective_from})
        conn.execute(
            text("""
                INSERT INTO settings (effective_from, hourly_wage, am_start, am_end, pm_start, pm_end,
                                      work_weekdays, holidays_off)
                VALUES (:effective_from, :hourly_wage, :am_start, :am_end, :pm_start, :pm_end,
                        :work_weekdays, :holidays_off)
            """),
            {
                "effective_from": new.effective_from, "hourly_wage": new.hourly_wage,
                "am_start": new.am[0], "am_end": new.am[1], "pm_start": new.pm[0], "pm_end": new.pm[1],
                "work_weekdays": sorted(new.work_weekdays), "holidays_off": new.holidays_off,
            },
        )
        _apply_to_scheduled(conn, new, old_versions)


def _apply_to_scheduled(conn: Connection, new: Settings, old_versions: list[Settings]) -> None:
    """예정 일정의 시급을 바꾸고, 기존 기본값 그대로인 시간대만 새 기본 시간으로 바꾼다."""
    changed = []
    for day, current in _load_days(conn, new.effective_from, date.max).items():
        if current.status != SCHEDULED:
            continue
        old = settings_for(day, old_versions)
        am = new.am if current.am == old.am else current.am
        pm = new.pm if current.pm == old.pm else current.pm
        if am and pm and am[1] > pm[0]:
            raise RuleError(f"{day.month}월 {day.day}일에 따로 정한 시간과 겹쳐요. 그 일정을 먼저 고쳐 주세요.")
        changed.append(WorkDay(day, SCHEDULED, am, pm, payroll.base_minutes(new, am, pm), new.hourly_wage))
    _put_days(conn, changed)


# ── 정산 ────────────────────────────────────────────────────────────────

def settle_week(week_start: date, paid_on: date, *, is_admin: bool) -> Payment:
    if week_start != payroll.week_start(week_start):
        raise RuleError("정산은 월요일부터 일요일까지 한 주 단위로 할 수 있어요.")
    if paid_on > today_kst():
        raise RuleError("지급일은 오늘보다 늦을 수 없어요.")
    with _writing(is_admin) as conn:
        week_end = payroll.week_end(week_start)
        days = _load_days(conn, week_start, week_end).values()
        reason = payroll.settle_block_reason(days, _load_payments(conn, week_start, week_start).get(week_start))
        if reason:
            raise RuleError(reason)
        total = payroll.totals(days)
        row = conn.execute(
            text("""
                INSERT INTO weekly_payments (week_start, total_minutes, amount, paid_on)
                VALUES (:week_start, :minutes, :amount, :paid_on) RETURNING *
            """),
            {"week_start": week_start, "minutes": total.confirmed_minutes,
             "amount": total.confirmed_pay, "paid_on": paid_on},
        ).one()
        conn.execute(
            text("""
                UPDATE work_days SET payment_id = :id, updated_at = now()
                WHERE work_date BETWEEN :start AND :end AND status = 'completed'
            """),
            {"id": row.id, "start": week_start, "end": week_end},
        )
        return _to_payment(row)


def cancel_payment(payment_id: int, *, is_admin: bool) -> None:
    """지급 기록을 지우고 근무일을 완료(미지급)로 되돌린다."""
    with _writing(is_admin) as conn:
        conn.execute(
            text("UPDATE work_days SET payment_id = NULL, updated_at = now() WHERE payment_id = :id"),
            {"id": payment_id},
        )
        deleted = conn.execute(text("DELETE FROM weekly_payments WHERE id = :id"), {"id": payment_id})
        if deleted.rowcount != 1:
            raise RuleError("이미 취소된 지급이에요. 화면을 새로고침해 주세요.")
