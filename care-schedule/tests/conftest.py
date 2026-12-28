"""테스트용 PostgreSQL 준비.

TEST_DATABASE_URL이 있으면 그 DB를 쓰고(이름이 _test로 끝나야 함), 없으면 임시 서버를 띄운다.
"""

import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from argon2 import PasswordHasher

PASSWORD = "test-password"
PIN = "135790"
PG_BIN_DIRS = [shutil.which("initdb") and Path(shutil.which("initdb")).parent,
               *sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def database_url():
    given = os.environ.get("TEST_DATABASE_URL")
    if given:
        # 테스트는 데이터를 모두 지우므로 실제 DB에 실행되지 않게 막는다.
        assert given.split("?")[0].endswith("_test"), "TEST_DATABASE_URL의 DB 이름은 _test로 끝나야 합니다."
        yield given
        return

    bin_dir = next((d for d in PG_BIN_DIRS if d and (d / "pg_ctl").exists()), None)
    if bin_dir is None:
        pytest.fail("PostgreSQL이 없습니다. 설치하거나 TEST_DATABASE_URL을 지정하세요.")
    root = Path(tempfile.mkdtemp(prefix="care_pg_"))
    run_as = {}
    if os.geteuid() == 0:  # PostgreSQL은 root로 실행되지 않는다.
        shutil.chown(root, "postgres", "postgres")
        run_as = {"user": "postgres", "group": "postgres", "extra_groups": []}

    def run(*args):
        subprocess.run([str(a) for a in args], check=True, cwd=root, stdout=subprocess.DEVNULL, **run_as)

    port = free_port()
    run(bin_dir / "initdb", "-D", root / "data", "-A", "trust", "-U", "care", "-E", "UTF8")
    run(bin_dir / "pg_ctl", "-D", root / "data", "-w", "-l", root / "log",
        "-o", f"-p {port} -k {root} -c listen_addresses=127.0.0.1", "start")
    run(bin_dir / "createdb", "-h", "127.0.0.1", "-p", port, "-U", "care", "care_test")
    yield f"postgresql://care@127.0.0.1:{port}/care_test"
    run(bin_dir / "pg_ctl", "-D", root / "data", "-m", "immediate", "stop")
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="session")
def app_env(database_url) -> dict[str, str]:
    """앱 실행에 필요한 환경변수. 모두 테스트 전용 값이다."""
    hasher = PasswordHasher(time_cost=1, memory_cost=1024)
    return {
        "DATABASE_URL": database_url,
        "ACCESS_PASSWORD_HASH": hasher.hash(PASSWORD),
        "ADMIN_PIN_HASH": hasher.hash(PIN),
        "COOKIE_SECRET": "test-only-cookie-secret-0123456789abcdef",
        "APP_ENV": "test",
        "APP_FAKE_NOW": "2027-01-15T10:00:00",  # 금요일
    }
