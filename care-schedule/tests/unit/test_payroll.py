from datetime import UTC, date, datetime, time

import pytest

from core import payroll as p
from core.clock import to_kst_date
from core.config import ConfigError, normalize_database_url
from core.holidays_kr import holidays_between
from ui.text import lines

AM = (time(6, 30), time(9, 30))
PM = (time(15, 30), time(18, 30))
SETTINGS = p.Settings(date(2000, 1, 1), 13000, AM, PM, (1, 2, 3, 4, 5), True)


def day(d, status=p.SCHEDULED, am=AM, pm=PM, wage=13000, payment_id=None):
    return p.WorkDay(d, status, am, pm, 360, wage, payment_id)


def test_U1_기본_근무():
    d = day(date(2027, 1, 4))
    assert (d.minutes, d.pay, d.extra_minutes) == (360, 78000, 0)


def test_U2_연장과_단축():
    longer = day(date(2027, 1, 5), pm=(time(15, 30), time(18, 55)))
    shorter = day(date(2027, 1, 6), pm=(time(15, 53), time(18, 30)))
    assert (longer.minutes, longer.pay, longer.extra_minutes) == (385, 83417, 25)
    assert (shorter.minutes, shorter.pay, shorter.extra_minutes) == (337, 73017, -23)


def test_U3_오전만_근무와_1분_근무():
    assert day(date(2027, 1, 7), pm=None).pay == 39000
    assert p.base_minutes(SETTINGS, AM, None) == 180
    assert p.day_pay(1, 13000) == 217


@pytest.mark.parametrize("minutes, expected", [(361, 74276), (362, 74482), (365, 75099)])
def test_U4_원_미만_반올림(minutes, expected):
    assert p.day_pay(minutes, 12345) == expected


def test_U5_하루_단위로_반올림해서_합산():
    pm = (time(15, 30), time(18, 31))
    days = [day(date(2027, 1, n), p.COMPLETED, pm=pm, wage=12345) for n in (4, 5, 6)]
    assert p.totals(days).confirmed_pay == 222828


def test_U6_주_시작일():
    assert p.week_start(date(2027, 1, 1)) == date(2026, 12, 28)
    assert p.week_start(date(2027, 1, 3)) == date(2026, 12, 28)
    assert p.week_start(date(2027, 1, 4)) == date(2027, 1, 4)
    assert p.week_end(date(2027, 1, 1)) == date(2027, 1, 3)


def test_U7_U8_공휴일():
    found = holidays_between(date(2027, 1, 1), date(2027, 12, 31))
    for d in [(2, 9), (5, 3), (7, 19), (10, 11)]:
        assert "대체" in found[date(2027, *d)]
    assert date(2027, 6, 7) not in found
    assert date(2027, 1, 1) in holidays_between(date(2026, 12, 28), date(2027, 1, 3))


def test_U9_화면_상태():
    d = date(2027, 1, 4)
    assert p.day_state(d, day(d, p.COMPLETED, payment_id=1), SETTINGS, False) == p.PAID
    assert p.day_state(d, day(d, p.COMPLETED), SETTINGS, False) == p.COMPLETED
    assert p.day_state(d, day(d), SETTINGS, False) == p.SCHEDULED
    assert p.day_state(d, day(d, p.OFF, None, None), SETTINGS, False) == p.OFF
    assert p.day_state(d, None, SETTINGS, True) == p.OFF
    assert p.day_state(date(2027, 1, 9), None, SETTINGS, False) == p.OFF
    assert p.day_state(d, None, SETTINGS, False) == p.NONE


def test_U10_예상과_확정_급여():
    days = [day(date(2027, 1, n), p.COMPLETED) for n in (4, 5, 6)]
    days += [day(date(2027, 1, n)) for n in (7, 8)]
    days += [day(date(2027, 1, 9), p.OFF, None, None)]
    t = p.totals(days)
    assert (t.expected_days, t.expected_minutes, t.expected_pay) == (5, 1800, 390000)
    assert (t.confirmed_days, t.confirmed_minutes, t.confirmed_pay) == (3, 1080, 234000)


def test_U11_한국_시간_기준_날짜():
    assert to_kst_date(datetime(2026, 12, 31, 15, 0, tzinfo=UTC)) == date(2027, 1, 1)
    assert to_kst_date(datetime(2026, 12, 31, 14, 59, tzinfo=UTC)) == date(2026, 12, 31)


def test_DB_주소_변환():
    assert normalize_database_url("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    pooler = normalize_database_url("postgresql://u:p@x.pooler.supabase.com:5432/postgres")
    assert pooler.endswith("/postgres?sslmode=require")
    with pytest.raises(ConfigError):
        normalize_database_url("mysql://u:p@h/d")


def test_문장마다_줄_바꿈():
    assert lines("끝난 날이에요. 6.5시간을 먼저 고쳐 주세요.") == "끝난 날이에요.  \n6.5시간을 먼저 고쳐 주세요."
    assert lines("취소할까요? 상태로 돌아가요.", gap=True) == "취소할까요?\n\n상태로 돌아가요."
    assert lines("한 문장이에요.") == "한 문장이에요."
