-- 앱이 시작할 때마다 실행된다. 여러 번 실행해도 기존 데이터를 바꾸지 않는다.

-- 기본 설정. effective_from부터 다음 행 전날까지 적용된다.
CREATE TABLE IF NOT EXISTS settings (
    effective_from date PRIMARY KEY,
    hourly_wage    integer NOT NULL CHECK (hourly_wage > 0),
    am_start       time NOT NULL,
    am_end         time NOT NULL,
    pm_start       time NOT NULL,
    pm_end         time NOT NULL,
    work_weekdays  smallint[] NOT NULL
                   CHECK (work_weekdays <@ ARRAY[1, 2, 3, 4, 5, 6, 7]::smallint[]),
    holidays_off   boolean NOT NULL,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (am_start < am_end AND am_end <= pm_start AND pm_start < pm_end)
);

-- 주별 지급 내역. week_start가 유일해서 같은 주를 두 번 정산할 수 없다.
CREATE TABLE IF NOT EXISTS weekly_payments (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    week_start    date NOT NULL UNIQUE CHECK (EXTRACT(ISODOW FROM week_start) = 1),
    total_minutes integer NOT NULL CHECK (total_minutes > 0),
    amount        integer NOT NULL CHECK (amount > 0),
    paid_on       date NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- 날짜별 근무. payment_id가 있으면 지급 완료.
CREATE TABLE IF NOT EXISTS work_days (
    work_date    date PRIMARY KEY,
    status       text NOT NULL CHECK (status IN ('scheduled', 'completed', 'off')),
    am_start     time,
    am_end       time,
    pm_start     time,
    pm_end       time,
    base_minutes integer NOT NULL CHECK (base_minutes >= 0),
    hourly_wage  integer NOT NULL CHECK (hourly_wage > 0),
    payment_id   bigint REFERENCES weekly_payments (id),
    completed_at timestamptz,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CHECK ((am_start IS NULL) = (am_end IS NULL)),
    CHECK ((pm_start IS NULL) = (pm_end IS NULL)),
    CHECK (am_start < am_end),
    CHECK (pm_start < pm_end),
    CHECK (am_end <= pm_start),
    CHECK ((status = 'off') = (am_start IS NULL AND pm_start IS NULL)),
    CHECK (payment_id IS NULL OR status = 'completed')
);
CREATE INDEX IF NOT EXISTS work_days_payment_id_idx ON work_days (payment_id);

CREATE TABLE IF NOT EXISTS day_memos (
    work_date  date PRIMARY KEY,
    memo       text NOT NULL CHECK (char_length(memo) BETWEEN 1 AND 500),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS auth_attempts (
    scope        text PRIMARY KEY CHECK (scope IN ('access', 'admin')),
    fail_count   integer NOT NULL DEFAULT 0,
    locked_until timestamptz
);

-- Supabase는 public 테이블을 외부 API로도 제공한다. 정책 없이 RLS를 켜서 API 접근을 막는다.
-- 앱은 테이블 소유자로 접속하므로 영향을 받지 않는다.
ALTER TABLE settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE weekly_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE work_days ENABLE ROW LEVEL SECURITY;
ALTER TABLE day_memos ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_attempts ENABLE ROW LEVEL SECURITY;

INSERT INTO settings (effective_from, hourly_wage, am_start, am_end, pm_start, pm_end,
                      work_weekdays, holidays_off)
VALUES ('2000-01-01', 13000, '06:30', '09:30', '15:30', '18:30', '{1,2,3,4,5}', true)
ON CONFLICT (effective_from) DO NOTHING;

INSERT INTO auth_attempts (scope) VALUES ('access'), ('admin')
ON CONFLICT (scope) DO NOTHING;
