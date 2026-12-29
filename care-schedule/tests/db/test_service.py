import threading
from dataclasses import replace
from datetime import date, time, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from core import auth, payroll, service
from core.clock import now_kst
from core.db import get_engine, init_db
from core.payroll import COMPLETED, OFF, SCHEDULED
from core.service import RuleError
from tests.conftest import PIN

AM = (time(6, 30), time(9, 30))
PM = (time(15, 30), time(18, 30))
TODAY = date(2027, 1, 15)  # APP_FAKE_NOW, 금요일


def d(text_value: str) -> date:
    return date.fromisoformat(text_value)


def day(value):
    value = d(value) if isinstance(value, str) else value
    return service.get_days(value, value).get(value)


def month_totals(year, month):
    return payroll.totals(service.get_days(*payroll.month_range(year, month)).values())


def complete(*days, am=AM, pm=PM):
    for value in days:
        service.complete_day(d(value), am, pm, is_admin=True)


def payment_count():
    with get_engine().connect() as conn:
        return conn.execute(text("SELECT count(*) FROM weekly_payments")).scalar_one()


def snapshot():
    """전체 데이터. 거부된 저장이 아무것도 바꾸지 않았는지 비교할 때 쓴다."""
    with get_engine().connect() as conn:
        return [
            sorted(map(str, conn.execute(text(f"SELECT * FROM {t}")).all()))
            for t in ("work_days", "weekly_payments", "settings", "day_memos")
        ]


def current_settings(on=TODAY):
    return service.settings_for(on, service.get_settings())


def test_D1_스키마를_다시_적용해도_데이터_유지():
    service.save_settings(replace(current_settings(), effective_from=TODAY, hourly_wage=14000), is_admin=True)
    service.create_month(2027, 1, is_admin=True)
    before = snapshot()
    init_db()
    init_db()
    assert snapshot() == before


@pytest.mark.parametrize("year, month, days, pay", [
    (2027, 1, 20, 1_560_000), (2027, 2, 18, 1_404_000), (2027, 7, 21, 1_638_000),
])
def test_D2_월별_일괄_생성(year, month, days, pay):
    assert service.count_creatable(year, month) == days
    assert service.create_month(year, month, is_admin=True) == days
    t = month_totals(year, month)
    assert (t.expected_days, t.expected_minutes, t.expected_pay) == (days, days * 360, pay)
    assert t.confirmed_pay == 0


def test_D3_일괄_생성을_다시_해도_기존_일정_유지():
    service.create_month(2027, 1, is_admin=True)
    service.save_day(d("2027-01-05"), AM, None, is_admin=True)
    service.set_day_off(d("2027-01-06"), is_admin=True)
    before = snapshot()
    assert service.create_month(2027, 1, is_admin=True) == 0
    assert snapshot() == before
    service.cancel_day(d("2027-01-05"), is_admin=True)
    assert service.create_month(2027, 1, is_admin=True) == 1


def test_D4_해가_바뀌는_주_정산():
    service.create_month(2026, 12, is_admin=True)
    service.create_month(2027, 1, is_admin=True)
    complete("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31")
    paid = service.settle_week(d("2026-12-28"), TODAY, is_admin=True)
    assert (paid.total_minutes, paid.amount, paid.paid_on) == (1440, 312000, TODAY)
    assert payment_count() == 1
    assert day("2026-12-31").payment_id == paid.id
    assert day("2027-01-04").payment_id is None
    # 정산된 주에 걸친 날은 일괄 생성에서도 제외된다.
    assert service.count_creatable(2027, 1) == 0


def test_D5_여러_형태가_섞인_주_정산():
    service.create_month(2027, 1, is_admin=True)
    complete("2027-01-04")
    complete("2027-01-05", pm=(time(15, 30), time(18, 55)))
    complete("2027-01-06", pm=(time(15, 53), time(18, 30)))
    complete("2027-01-07", pm=None)
    service.set_day_off(d("2027-01-08"), is_admin=True)
    paid = service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    assert (paid.total_minutes, paid.amount) == (1262, 273434)
    assert day("2027-01-08").payment_id is None


def test_D6_정산_조건():
    monday = d("2027-01-04")
    with pytest.raises(RuleError, match="완료된 근무가 없어요"):
        service.settle_week(monday, TODAY, is_admin=True)
    service.create_month(2027, 1, is_admin=True)
    complete("2027-01-04", "2027-01-05", "2027-01-06")
    with pytest.raises(RuleError, match="2일"):
        service.settle_week(monday, TODAY, is_admin=True)
    with pytest.raises(RuleError, match="월요일"):
        service.settle_week(d("2027-01-05"), TODAY, is_admin=True)
    complete("2027-01-07", "2027-01-08")
    with pytest.raises(RuleError, match="지급일"):
        service.settle_week(monday, TODAY + timedelta(days=1), is_admin=True)
    assert payment_count() == 0


def run_together(*actions):
    """여러 작업을 동시에 시작하고, 각각의 결과나 오류를 돌려준다."""
    barrier, results = threading.Barrier(len(actions)), [None] * len(actions)

    def work(index, action):
        barrier.wait()
        try:
            results[index] = action()
        except RuleError as error:
            results[index] = error

    threads = [threading.Thread(target=work, args=item) for item in enumerate(actions)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return results


def test_D7_중복_정산_방지():
    complete("2027-01-04")
    settle = lambda: service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    results = run_together(*[settle] * 5)
    errors = [r for r in results if isinstance(r, RuleError)]
    assert len(errors) == 4 and all("이미 정산된 주" in str(e) for e in errors)
    with pytest.raises(RuleError, match="이미 정산된 주"):
        settle()
    assert payment_count() == 1


def test_D7_DB_제약으로도_중복_정산_차단():
    complete("2027-01-04")
    service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError), get_engine().begin() as conn:
        conn.execute(text("INSERT INTO weekly_payments (week_start, total_minutes, amount, paid_on)"
                          " VALUES ('2027-01-04', 1, 1, '2027-01-15')"))


def test_D8_정산된_주는_일정을_바꿀_수_없음():
    complete("2027-01-04")
    service.set_day_off(d("2027-01-05"), is_admin=True)
    service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    before = snapshot()
    for action in (
        lambda: service.save_day(d("2027-01-04"), AM, None, is_admin=True),
        lambda: service.save_day(d("2027-01-09"), AM, None, is_admin=True),
        lambda: service.complete_day(d("2027-01-06"), AM, PM, is_admin=True),
        lambda: service.reopen_day(d("2027-01-04"), is_admin=True),
        lambda: service.set_day_off(d("2027-01-10"), is_admin=True),
        lambda: service.cancel_day(d("2027-01-05"), is_admin=True),
    ):
        with pytest.raises(RuleError, match="이미 정산된 주"):
            action()
    assert snapshot() == before


def test_D9_정산과_수정이_동시에_일어나도_금액_일치():
    monday = d("2027-01-04")
    for _ in range(10):
        complete("2027-01-04", "2027-01-05")
        run_together(
            lambda: service.settle_week(monday, TODAY, is_admin=True),
            lambda: service.save_day(d("2027-01-04"), AM, None, is_admin=True),
            lambda: service.complete_day(d("2027-01-06"), AM, PM, is_admin=True),
        )
        paid = service.get_payments(monday, monday)[monday]
        days = service.get_days(monday, payroll.week_end(monday)).values()
        assert all(x.payment_id == paid.id for x in days)
        assert paid.amount == payroll.totals(days).confirmed_pay
        service.cancel_payment(paid.id, is_admin=True)


def test_D10_시급_변경은_예정_일정에만_적용():
    service.create_month(2027, 1, is_admin=True)
    complete("2027-01-11", "2027-01-12")
    new = replace(current_settings(), effective_from=d("2027-01-13"), hourly_wage=14000)
    service.save_settings(new, is_admin=True)
    assert [day(f"2027-01-{n}").pay for n in (11, 12, 13, 14, 15)] == [78000, 78000, 84000, 84000, 84000]
    week = service.get_days(d("2027-01-11"), d("2027-01-17")).values()
    assert payroll.totals(week).expected_pay == 408000


def test_D10_완료된_날은_시간을_고쳐도_처음_시급_유지():
    complete("2027-01-11", "2027-01-12")
    service.save_settings(replace(current_settings(), effective_from=d("2027-01-01"), hourly_wage=14000), is_admin=True)
    service.save_day(d("2027-01-11"), AM, None, is_admin=True)
    service.reopen_day(d("2027-01-12"), is_admin=True)
    assert (day("2027-01-11").pay, day("2027-01-12").pay) == (39000, 78000)
    assert service.settings_for(d("2027-01-11"), service.get_settings()).hourly_wage == 14000


def test_D11_정산_후_시급을_바꿔도_지급_내역_유지():
    complete("2027-01-04")
    service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    service.save_settings(replace(current_settings(), effective_from=d("2027-01-01"), hourly_wage=15000), is_admin=True)
    paid = service.get_payments(d("2027-01-04"), d("2027-01-04"))[d("2027-01-04")]
    assert paid.amount == 78000 and day("2027-01-04").pay == 78000


def test_D12_기본_근무시간_변경():
    service.create_month(2027, 1, is_admin=True)
    complete("2027-01-14")
    custom = (time(15, 30), time(19, 0))
    service.save_day(d("2027-01-18"), AM, custom, is_admin=True)
    new_pm = (time(16, 0), time(18, 0))
    service.save_settings(replace(current_settings(), effective_from=TODAY, pm=new_pm), is_admin=True)
    assert day("2027-01-13").pm == PM  # 적용 시작일 이전
    assert day("2027-01-14").pm == PM  # 완료
    assert (day("2027-01-15").pm, day("2027-01-15").minutes, day("2027-01-15").extra_minutes) == (new_pm, 300, 0)
    assert day("2027-01-18").pm == custom  # 따로 조정한 날
    assert day("2027-01-18").extra_minutes == 90


def test_D12_따로_정한_시간과_겹치면_전체_거부():
    service.create_month(2027, 1, is_admin=True)
    service.save_day(d("2027-01-20"), AM, (time(10, 0), time(12, 0)), is_admin=True)
    before = snapshot()
    with pytest.raises(RuleError, match="1월 20일"):
        service.save_settings(replace(current_settings(), effective_from=TODAY, am=(time(6, 30), time(11, 0))),
                              is_admin=True)
    assert snapshot() == before


def test_D13_잘못된_값_거부():
    before = snapshot()
    ok = d("2027-01-14")
    for am, pm in (
        ((time(9, 30), time(6, 30)), None),
        (None, (time(15, 30), time(15, 30))),
        ((time(6, 30), time(16, 0)), PM),
        (None, None),
        ((time(6, 30), None), None),
    ):
        with pytest.raises(RuleError):
            service.save_day(ok, am, pm, is_admin=True)
    with pytest.raises(RuleError, match="아직 지나지 않은"):
        service.complete_day(TODAY + timedelta(days=3), AM, PM, is_admin=True)
    for bad in (
        replace(current_settings(), hourly_wage=0),
        replace(current_settings(), work_weekdays=()),
        replace(current_settings(), am=(time(6, 30), time(16, 0))),
    ):
        with pytest.raises(RuleError):
            service.save_settings(replace(bad, effective_from=TODAY), is_admin=True)
    with pytest.raises(RuleError):
        service.save_memo(ok, "가" * 501, is_admin=True)
    assert snapshot() == before


def test_D13_완료된_근무는_바로_취소하거나_휴무로_바꿀_수_없음():
    complete("2027-01-14")
    for action in (service.cancel_day, service.set_day_off):
        with pytest.raises(RuleError, match="먼저 예정으로"):
            action(d("2027-01-14"), is_admin=True)
    service.reopen_day(d("2027-01-14"), is_admin=True)
    assert day("2027-01-14").status == SCHEDULED
    service.set_day_off(d("2027-01-14"), is_admin=True)
    assert (day("2027-01-14").status, day("2027-01-14").pay) == (OFF, 0)


def test_D14_관리자가_아니면_모든_저장_거부():
    complete("2027-01-04")
    paid = service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    before = snapshot()
    target = d("2027-01-14")
    actions = {
        "create_month": lambda a: service.create_month(2027, 1, is_admin=a),
        "save_day": lambda a: service.save_day(target, AM, PM, is_admin=a),
        "complete_day": lambda a: service.complete_day(target, AM, PM, is_admin=a),
        "reopen_day": lambda a: service.reopen_day(target, is_admin=a),
        "restore_day": lambda a: service.restore_day(target, is_admin=a),
        "complete_week": lambda a: service.complete_week(d("2027-01-11"), is_admin=a),
        "set_day_off": lambda a: service.set_day_off(target, is_admin=a),
        "cancel_day": lambda a: service.cancel_day(target, is_admin=a),
        "save_memo": lambda a: service.save_memo(target, "메모", is_admin=a),
        "save_settings": lambda a: service.save_settings(current_settings(), is_admin=a),
        "settle_week": lambda a: service.settle_week(d("2027-01-11"), TODAY, is_admin=a),
        "cancel_payment": lambda a: service.cancel_payment(paid.id, is_admin=a),
    }
    # 저장 함수를 새로 만들고 이 목록에 빠뜨리면 실패한다.
    import inspect
    writers = {n for n, f in inspect.getmembers(service, inspect.isfunction)
               if "is_admin" in inspect.signature(f).parameters and not n.startswith("_")}
    assert writers == set(actions)
    for action in actions.values():
        for not_admin in (False, None):
            with pytest.raises(service.NotAdminError):
                action(not_admin)
    assert snapshot() == before


def test_D15_PIN_실패_제한():
    now = now_kst()
    for _ in range(4):
        assert not auth.check_pin("000000", now).ok
    assert auth.check_pin(PIN, now).ok  # 맞으면 횟수가 초기화된다.
    for _ in range(4):
        assert "더 틀리면" in auth.check_pin("000000", now).message
    assert "5분" in auth.check_pin("000000", now).message
    assert "잠겼어요" in auth.check_pin(PIN, now + timedelta(minutes=4, seconds=59)).message
    assert auth.check_pin(PIN, now + timedelta(minutes=5)).ok


def test_D16_메모는_일정과_따로_유지():
    empty, worked = d("2027-01-09"), d("2027-01-04")
    service.save_memo(empty, "  토요일 메모  ", is_admin=True)
    service.save_day(worked, AM, PM, is_admin=True)
    service.save_memo(worked, "병원 방문", is_admin=True)
    service.cancel_day(worked, is_admin=True)
    assert service.get_memos(worked, empty) == {worked: "병원 방문", empty: "토요일 메모"}
    complete("2027-01-04")
    service.settle_week(worked, TODAY, is_admin=True)
    service.save_memo(worked, "정산 후 수정", is_admin=True)
    service.save_memo(empty, "", is_admin=True)
    assert service.get_memos(worked, empty) == {worked: "정산 후 수정"}


def test_D17_지급_취소():
    monday = d("2027-01-04")
    complete("2027-01-04", "2027-01-05")
    first = service.settle_week(monday, TODAY, is_admin=True)
    service.cancel_payment(first.id, is_admin=True)
    assert payment_count() == 0
    assert (day(monday).status, day(monday).payment_id) == (COMPLETED, None)
    complete("2027-01-05", pm=None)
    second = service.settle_week(monday, TODAY, is_admin=True)
    assert second.amount == 117000
    with pytest.raises(RuleError, match="이미 취소된"):
        service.cancel_payment(first.id, is_admin=True)  # 예전 화면에서 누른 취소
    assert day(monday).payment_id == second.id


def test_D18_미래부터_적용되는_설정():
    service.save_settings(replace(current_settings(), effective_from=d("2027-02-01"), hourly_wage=14000), is_admin=True)
    service.create_month(2027, 1, is_admin=True)
    service.create_month(2027, 2, is_admin=True)
    assert day("2027-01-29").hourly_wage == 13000
    assert day("2027-02-01").hourly_wage == 14000
    assert current_settings().hourly_wage == 13000


def test_D19_모든_테이블에_RLS_적용():
    with get_engine().connect() as conn:
        rows = conn.execute(text(
            "SELECT relname, relrowsecurity FROM pg_class"
            " WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")).all()
    assert len(rows) == 5 and all(enabled for _, enabled in rows)


def test_다음_근무():
    service.create_month(2027, 1, is_admin=True)
    service.set_day_off(d("2027-01-18"), is_admin=True)
    assert service.get_next_work_day(TODAY).work_date == d("2027-01-19")
    assert service.get_next_work_day(d("2027-01-29")) is None


def test_기억해_둔_데이터는_저장하면_바로_바뀜():
    target = d("2027-01-14")
    assert day(target) is None
    service.save_day(target, AM, PM, is_admin=True)
    assert day(target).status == SCHEDULED
    with get_engine().begin() as conn:  # 앱을 거치지 않고 바뀐 경우
        conn.execute(text("DELETE FROM work_days"))
    assert day(target).status == SCHEDULED
    service.refresh()  # 화면을 새로 열면 불린다.
    assert day(target) is None


def test_휴무를_근무_예정으로_되돌리기():
    target = d("2027-01-14")
    service.save_day(target, AM, (time(16, 0), time(18, 0)), is_admin=True)
    with pytest.raises(service.RuleError):  # 휴무가 아니면 시간을 덮어쓰지 않는다.
        service.restore_day(target, is_admin=True)
    assert day(target).pm == (time(16, 0), time(18, 0))
    service.set_day_off(target, is_admin=True)
    service.restore_day(target, is_admin=True)
    assert (day(target).status, day(target).am, day(target).pm) == (SCHEDULED, AM, PM)
    assert (day(target).minutes, day(target).extra_minutes, day(target).hourly_wage) == (360, 0, 13000)

    service.set_day_off(target, is_admin=True)
    complete("2027-01-12")
    service.settle_week(d("2027-01-11"), TODAY, is_admin=True)
    with pytest.raises(service.RuleError):  # 정산된 주
        service.restore_day(target, is_admin=True)


def test_저장_확정이_실패하면_오류를_알리고_기억하지_않음():
    target = d("2027-01-20")
    with get_engine().begin() as conn:
        conn.execute(text("""
            CREATE FUNCTION fail() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RAISE EXCEPTION 'x'; END$$;
            CREATE CONSTRAINT TRIGGER fail AFTER INSERT ON day_memos DEFERRABLE INITIALLY DEFERRED
                FOR EACH ROW EXECUTE FUNCTION fail()
        """))
    try:
        with pytest.raises(SQLAlchemyError):
            service.save_memo(target, "메모", is_admin=True)
        assert service.get_memos(target, target) == {}
        service.set_day_off(target, is_admin=True)  # 다음 저장은 정상으로 된다.
        assert day(target).status == OFF
    finally:
        with get_engine().begin() as conn:
            conn.execute(text("DROP FUNCTION fail CASCADE"))


def test_저장_중_연결이_끊기면_저장되지_않음():
    target = d("2027-01-20")
    service.get_settings()
    with pytest.raises(SQLAlchemyError), service._writing(True) as tx:
        service._put_days(tx.conn, [service.WorkDay(target, OFF, None, None, 0, 13000)])
        pid = tx.conn.connection.driver_connection.info.backend_pid
        with get_engine().connect() as other:
            other.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
    assert day(target) is None
    service.set_day_off(target, is_admin=True)
    assert day(target).status == OFF


def test_남은_근무를_한꺼번에_완료():
    custom = (time(16, 0), time(18, 0))
    complete("2027-01-11", pm=custom)
    service.save_day(d("2027-01-12"), AM, custom, is_admin=True)
    service.save_day(d("2027-01-14"), AM, PM, is_admin=True)
    service.save_day(d("2027-01-13"), AM, PM, is_admin=True)
    service.set_day_off(d("2027-01-13"), is_admin=True)
    before = {name: day(name).pay for name in ("2027-01-11", "2027-01-12", "2027-01-14")}

    service.save_day(d("2027-01-17"), AM, None, is_admin=True)  # 아직 오지 않은 날이 있으면 아무것도 바꾸지 않는다.
    with pytest.raises(RuleError, match="지나지 않은"):
        service.complete_week(d("2027-01-11"), is_admin=True)
    assert day("2027-01-12").status == SCHEDULED
    service.cancel_day(d("2027-01-17"), is_admin=True)

    assert service.complete_week(d("2027-01-11"), is_admin=True) == 2
    assert {name: day(name).pay for name in before} == before  # 시간과 시급은 그대로다.
    assert [day(name).status for name in before] == [COMPLETED] * 3
    assert day("2027-01-13").status == OFF
    assert service.settle_week(d("2027-01-11"), TODAY, is_admin=True).amount == sum(before.values())
    with pytest.raises(RuleError, match="정산된"):
        service.complete_week(d("2027-01-11"), is_admin=True)


def test_일반모드에서_볼_수_있는_마지막_달():
    last = lambda value: service.last_open_month(d(value)).isoformat()
    assert [last(f"2027-01-{n}") for n in ("01", "27", "28", "29", "31")] == [
        "2027-02-01", "2027-02-01", "2027-03-01", "2027-03-01", "2027-03-01"]
    assert [last(value) for value in ("2026-12-29", "2026-12-30", "2026-12-31")] == [
        "2027-01-01", "2027-02-01", "2027-02-01"]
    service.save_day(d("2027-01-29"), AM, PM, is_admin=True)
    service.set_day_off(d("2027-01-29"), is_admin=True)  # 휴무는 근무일로 세지 않는다.
    assert last("2027-01-27") == "2027-03-01"
    service.save_day(d("2027-01-30"), AM, PM, is_admin=True)  # 근무하는 토요일은 센다.
    assert (last("2027-01-27"), last("2027-01-28")) == ("2027-02-01", "2027-03-01")


def test_첫_근무_전에는_첫_근무_달까지_보임():
    service.save_day(d("2027-03-01"), AM, PM, is_admin=True)
    service.set_day_off(d("2027-03-01"), is_admin=True)  # 휴무는 첫 근무가 아니다.
    assert service.last_open_month(d("2026-12-29")) == d("2027-01-01")
    for value in ("2027-03-02", "2027-08-31"):
        service.save_day(d(value), AM, PM, is_admin=True)
    for today in ("2026-12-29", "2027-01-29", "2027-02-01", "2027-02-24"):
        assert service.last_open_month(d(today)) == d("2027-03-01"), today
    for today in ("2027-02-25", "2027-02-28", "2027-03-01", "2027-03-29"):  # 2월의 끝에서 두 번째 근무일부터 4월
        assert service.last_open_month(d(today)) == d("2027-04-01"), today
    assert service.last_open_month(d("2027-03-30")) == d("2027-05-01")


def test_지급_예정_급여():
    assert service.next_payment() is None
    service.save_day(d("2027-01-13"), AM, PM, is_admin=True)
    service.set_day_off(d("2027-01-13"), is_admin=True)  # 휴무만 있는 주는 지급할 것이 없다.
    assert service.next_payment() is None

    friday = d("2027-01-08")
    for value in ("2027-01-04", "2027-01-08"):
        service.save_day(d(value), AM, PM, is_admin=True)
    assert service.next_payment() == (friday, 0)  # 예정은 날짜만 정하고 금액에는 들어가지 않는다.
    complete("2027-01-04")
    assert service.next_payment() == (friday, 78000)
    complete("2027-01-10")  # 일요일까지 같은 주다.
    assert service.next_payment() == (friday, 156000)
    complete("2027-01-08")
    complete("2026-12-31")  # 더 이른 주가 남아 있으면 그 주가 먼저다.
    assert service.next_payment() == (d("2026-12-31"), 78000)
    service.settle_week(d("2026-12-28"), TODAY, is_admin=True)
    assert service.next_payment() == (friday, 234000)

    service.save_day(d("2027-01-22"), AM, PM, is_admin=True)
    assert service.next_payment() == (friday, 234000)  # 날짜가 지나도 지급 완료 전에는 바뀌지 않는다.
    payment = service.settle_week(d("2027-01-04"), TODAY, is_admin=True)
    assert service.next_payment() == (d("2027-01-22"), 0)  # 근무가 없는 1/11 주는 건너뛴다.
    service.cancel_payment(payment.id, is_admin=True)
    assert service.next_payment() == (friday, 234000)


def test_금요일에_쉬면_마지막_근무일이_지급일():
    for n in range(18, 23):  # 월~금
        service.save_day(d(f"2027-01-{n}"), AM, PM, is_admin=True)
    for off, expected in ((22, "2027-01-21"), (21, "2027-01-20")):
        service.set_day_off(d(f"2027-01-{off}"), is_admin=True)
        assert service.next_payment() == (d(expected), 0)
    service.save_day(d("2027-01-23"), AM, PM, is_admin=True)  # 토요일 근무는 지급일을 미루지 않는다.
    assert service.next_payment() == (d("2027-01-20"), 0)
    service.restore_day(d("2027-01-22"), is_admin=True)
    assert service.next_payment() == (d("2027-01-22"), 0)
    assert payroll.payday([d("2027-01-23"), d("2027-01-24")]) == d("2027-01-24")  # 주말에만 일한 주


def test_기기_표식(monkeypatch):
    token, ticket = auth.issue_device_token(), auth.issue_ticket()
    assert auth.is_known_device(token) and auth.is_valid_ticket(ticket)
    assert not auth.is_known_device(ticket) and not auth.is_valid_ticket(token)  # 서로 바꿔 쓸 수 없다.
    for bad in ("", ".", "..", "가.나.다", token[:-1], token + "0", "9" + token):
        assert not auth.is_known_device(bad)
    now = auth.time.time()
    monkeypatch.setattr(auth.time, "time", lambda: now + 61)
    assert auth.is_known_device(token) and not auth.is_valid_ticket(ticket)
    monkeypatch.setattr(auth.time, "time", lambda: now + auth.REMEMBER_SECONDS + 1)
    assert not auth.is_known_device(token)
    monkeypatch.undo()
    config = replace(auth.get_config(), admin_pin_hash="$argon2id$other")
    monkeypatch.setattr(auth, "get_config", lambda: config)
    assert not auth.is_known_device(token)  # PIN을 바꾸면 모든 기기에서 풀린다.
