import pytest
from sqlalchemy import text

TABLES = "work_days, weekly_payments, day_memos, settings, auth_attempts"


@pytest.fixture(scope="session", autouse=True)
def environment(app_env):
    with pytest.MonkeyPatch.context() as patch:
        for name, value in app_env.items():
            patch.setenv(name, value)
        from core.config import get_config
        from core.db import get_engine

        get_config.cache_clear()
        get_engine.cache_clear()
        yield
        get_engine().dispose()


@pytest.fixture(autouse=True)
def clean_db(environment):
    from core import service
    from core.db import get_engine, init_db

    init_db()
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES}"))
    init_db()
    service.refresh()
