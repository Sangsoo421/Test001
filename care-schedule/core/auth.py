"""접속 비밀번호와 관리자 PIN 확인, 로그인 쿠키."""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import text

from core.clock import now_kst
from core.config import get_config
from core.db import get_engine

COOKIE_NAME = "care_session"
COOKIE_MAX_AGE = 90 * 24 * 60 * 60  # 90일

ACCESS = "access"
ADMIN = "admin"
# scope: (연속 실패 허용 횟수, 잠금 시간)
LIMITS = {
    ACCESS: (10, timedelta(minutes=1)),
    ADMIN: (5, timedelta(minutes=5)),
}


@dataclass(frozen=True)
class AuthResult:
    ok: bool
    message: str = ""


def _matches(scope: str, secret: str) -> bool:
    config = get_config()
    stored = config.access_password_hash if scope == ACCESS else config.admin_pin_hash
    try:
        return PasswordHasher().verify(stored, secret)
    except (VerificationError, InvalidHashError):
        return False


def check_secret(scope: str, secret: str, now: datetime | None = None) -> AuthResult:
    """비밀 값을 확인하고 실패 횟수를 DB에 기록한다."""
    now = now or now_kst()
    max_fails, lock_time = LIMITS[scope]
    with get_engine().begin() as conn:
        # 행을 잠가서 여러 요청이 동시에 와도 횟수를 정확히 센다.
        row = conn.execute(
            text("SELECT fail_count, locked_until FROM auth_attempts WHERE scope = :scope FOR UPDATE"),
            {"scope": scope},
        ).one()
        if row.locked_until and now < row.locked_until:
            minutes = -(-int((row.locked_until - now).total_seconds()) // 60) or 1
            return AuthResult(False, f"여러 번 틀려서 잠겼어요. {minutes}분 뒤에 다시 시도해 주세요.")

        ok = _matches(scope, secret)
        fails = 0 if ok else row.fail_count + 1
        locked_until = now + lock_time if fails >= max_fails else None
        conn.execute(
            text("UPDATE auth_attempts SET fail_count = :fails, locked_until = :until WHERE scope = :scope"),
            {"fails": 0 if locked_until else fails, "until": locked_until, "scope": scope},
        )
    if ok:
        return AuthResult(True)
    if locked_until:
        minutes = int(lock_time.total_seconds() // 60)
        return AuthResult(False, f"{max_fails}번 틀려서 {minutes}분 동안 잠겼어요.")
    return AuthResult(False, f"맞지 않아요. {max_fails - fails}번 더 틀리면 잠겨요.")


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_config().cookie_secret, salt="care-access")


def _fingerprint() -> str:
    """접속 비밀번호가 바뀌면 이 값도 바뀌어 예전 쿠키가 모두 무효가 된다."""
    return hashlib.sha256(get_config().access_password_hash.encode()).hexdigest()[:16]


def make_cookie() -> str:
    return _serializer().dumps(_fingerprint())


def is_valid_cookie(value: str | None) -> bool:
    if not value:
        return False
    try:
        return _serializer().loads(value, max_age=COOKIE_MAX_AGE) == _fingerprint()
    except BadSignature:  # 만료(SignatureExpired)도 여기에 포함된다.
        return False
