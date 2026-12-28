"""대한민국 공휴일 (대체공휴일, 선거일 포함)."""

from datetime import date
from functools import lru_cache

import holidays


@lru_cache(maxsize=32)
def _year(year: int) -> dict[date, str]:
    return dict(holidays.KR(years=year, language="ko").items())


def holidays_between(start: date, end: date) -> dict[date, str]:
    return {
        day: name
        for year in range(start.year, end.year + 1)
        for day, name in _year(year).items()
        if start <= day <= end
    }
