"""근무시간과 급여 계산. DB와 화면을 전혀 모르는 순수 함수만 둔다."""

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, time, timedelta

TimeRange = tuple[time, time]

# work_days.status 값
SCHEDULED = "scheduled"
COMPLETED = "completed"
OFF = "off"

# 화면 상태. 위 세 값에 아래 두 가지가 더해진다.
PAID = "paid"
NONE = "none"


@dataclass(frozen=True)
class Settings:
    effective_from: date
    hourly_wage: int
    am: TimeRange
    pm: TimeRange
    work_weekdays: tuple[int, ...]  # 월=1 … 일=7
    holidays_off: bool


@dataclass(frozen=True)
class WorkDay:
    work_date: date
    status: str
    am: TimeRange | None
    pm: TimeRange | None
    base_minutes: int
    hourly_wage: int
    payment_id: int | None = None

    @property
    def minutes(self) -> int:
        return work_minutes(self.am, self.pm)

    @property
    def pay(self) -> int:
        return day_pay(self.minutes, self.hourly_wage)

    @property
    def extra_minutes(self) -> int:
        """기본보다 더 일했으면 양수(연장), 덜 일했으면 음수(단축)."""
        return self.minutes - self.base_minutes


@dataclass(frozen=True)
class Payment:
    id: int
    week_start: date
    total_minutes: int
    amount: int
    paid_on: date


@dataclass(frozen=True)
class Totals:
    expected_days: int
    expected_minutes: int
    expected_pay: int
    confirmed_days: int
    confirmed_minutes: int
    confirmed_pay: int
    paid_pay: int


def range_minutes(value: TimeRange | None) -> int:
    if value is None:
        return 0
    start, end = value
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)


def work_minutes(am: TimeRange | None, pm: TimeRange | None) -> int:
    return range_minutes(am) + range_minutes(pm)


def day_pay(minutes: int, hourly_wage: int) -> int:
    """근무분 × 시급 ÷ 60, 원 미만 반올림. 오차를 피하려고 정수로만 계산한다."""
    return (minutes * hourly_wage + 30) // 60


def base_minutes(settings: Settings, am: TimeRange | None, pm: TimeRange | None) -> int:
    """근무하는 시간대의 기본 근무시간 합."""
    return work_minutes(settings.am if am else None, settings.pm if pm else None)


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def payday(work_dates: list[date]) -> date:
    """한 주의 근무일로 정한 지급일. 금요일이고, 금요일에 근무가 없으면 그 전 마지막 근무일이다."""
    return max([d for d in work_dates if d.isoweekday() <= 5] or work_dates)  # 주말에만 일했으면 그날


def week_end(day: date) -> date:
    return week_start(day) + timedelta(days=6)


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def date_span(start: date, end: date) -> list[date]:
    return [start + timedelta(days=n) for n in range((end - start).days + 1)]


def totals(days: Iterable[WorkDay]) -> Totals:
    """예상 = 예정 + 완료, 확정 = 완료(지급 포함), 지급 = 정산까지 끝난 근무."""
    expected = [d for d in days if d.status in (SCHEDULED, COMPLETED)]
    confirmed = [d for d in expected if d.status == COMPLETED]
    return Totals(
        expected_days=len(expected),
        expected_minutes=sum(d.minutes for d in expected),
        expected_pay=sum(d.pay for d in expected),
        confirmed_days=len(confirmed),
        confirmed_minutes=sum(d.minutes for d in confirmed),
        confirmed_pay=sum(d.pay for d in confirmed),
        paid_pay=sum(d.pay for d in confirmed if d.payment_id is not None),
    )


def is_default_workday(day: date, settings: Settings, is_holiday: bool) -> bool:
    if is_holiday and settings.holidays_off:
        return False
    return day.isoweekday() in settings.work_weekdays


def day_state(day: date, record: WorkDay | None, settings: Settings, is_holiday: bool) -> str:
    if record is None:
        return NONE if is_default_workday(day, settings, is_holiday) else OFF
    if record.status == COMPLETED and record.payment_id is not None:
        return PAID
    return record.status


def settle_block_reason(days: Iterable[WorkDay], payment: Payment | None) -> str | None:
    """정산할 수 없는 이유. 정산할 수 있으면 None."""
    days = list(days)
    if payment is not None:
        return "이미 정산된 주예요."
    scheduled = sum(d.status == SCHEDULED for d in days)
    if scheduled:
        return f"완료 처리하지 않은 근무가 {scheduled}일 있어요."
    if not any(d.status == COMPLETED for d in days):
        return "완료된 근무가 없어요."
    return None
