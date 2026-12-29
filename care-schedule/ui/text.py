"""날짜, 시간, 금액을 화면에 보여줄 글자로 바꾼다."""

import re
from datetime import date

from core.payroll import COMPLETED, NONE, OFF, PAID, SCHEDULED, TimeRange, WorkDay

WEEKDAYS = "월화수목금토일"
STATE_LABELS = {
    SCHEDULED: "근무 예정",
    COMPLETED: "근무 완료",
    PAID: "급여 지급 완료",
    OFF: "휴무",
    NONE: "일정 없음",
}


def day_text(day: date) -> str:
    return f"{day.month}월 {day.day}일 ({WEEKDAYS[day.weekday()]})"


def period_text(start: date, end: date) -> str:
    return f"{start.month}월 {start.day}일 ~ {end.month}월 {end.day}일"


def minutes_text(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest}분"
    return f"{hours}시간 {rest}분" if rest else f"{hours}시간"


def short_hours(minutes: int) -> str:
    """달력 칸의 동그라미 안에 쓰는 표시: 6, 6.5, 7.5"""
    return f"{round(minutes / 60, 2):g}"


def hours_text(minutes: int) -> str:
    """합계에 쓰는 표시: 0시간, 10.5시간"""
    return f"{short_hours(minutes)}시간"


def won(amount: int) -> str:
    return f"{amount:,}원"


def range_text(value: TimeRange | None) -> str:
    return f"{value[0]:%H:%M}~{value[1]:%H:%M}" if value else "근무 없음"


def extra_text(day: WorkDay) -> str:
    if day.extra_minutes > 0:
        return f"연장 {minutes_text(day.extra_minutes)}"
    if day.extra_minutes < 0:
        return f"단축 {minutes_text(-day.extra_minutes)}"
    return ""


def lines(message: str, gap: bool = False) -> str:
    """문장마다 줄을 바꾼다. gap이면 문장 사이를 조금 띄운다(안내창용). st.write 같은 Markdown 출력에 쓴다."""
    return re.sub(r"(?<=[.?]) +", "\n\n" if gap else "  \n", message)
