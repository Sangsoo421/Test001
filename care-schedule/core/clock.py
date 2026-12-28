"""한국 시간 기준 현재 시각과 오늘 날짜."""

from datetime import date, datetime

from core.config import KST, get_config


def now_kst() -> datetime:
    return get_config().fake_now or datetime.now(KST)


def to_kst_date(moment: datetime) -> date:
    return moment.astimezone(KST).date()


def today_kst() -> date:
    return to_kst_date(now_kst())
