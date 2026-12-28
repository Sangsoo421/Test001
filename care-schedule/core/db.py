"""PostgreSQL 연결. 앱 전체가 엔진 하나를 함께 쓴다."""

from functools import lru_cache
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, text

from core.config import get_config

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
WRITE_LOCK_KEY = 7_202_612  # 이 앱만 쓰는 임의의 잠금 번호


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(
        get_config().database_url,
        pool_size=3,
        max_overflow=5,
        pool_pre_ping=True,  # Supabase가 쉬는 연결을 끊어도 다시 연결한다.
        pool_recycle=300,
        hide_parameters=True,
        # prepare_threshold=None: 연결 풀러(pooler)를 거쳐도 안전하게 동작한다.
        connect_args={"connect_timeout": 10, "prepare_threshold": None},
    )


def lock_writes(conn: Connection) -> None:
    """저장 작업을 한 번에 하나씩 처리한다. 트랜잭션이 끝나면 풀린다."""
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": WRITE_LOCK_KEY})


def init_db() -> None:
    with get_engine().begin() as conn:
        lock_writes(conn)
        conn.exec_driver_sql(SCHEMA_FILE.read_text(encoding="utf-8"))
