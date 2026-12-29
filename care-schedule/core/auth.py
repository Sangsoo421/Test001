"""관리자 PIN 확인과 실패 횟수 제한."""

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import text

from core.clock import now_kst
from core.config import get_config
from core.db import get_engine

MAX_FAILS = 5  # 연속으로 이만큼 틀리면
LOCK_TIME = timedelta(minutes=5)  # 이 시간 동안 잠근다.


@dataclass(frozen=True)
class AuthResult:
    ok: bool
    message: str = ""


# 해시 확인은 일부러 느리게 만든 계산이라 무료 서버에서 오래 걸린다. 한 번 맞은 PIN은 서버가 켜져 있는 동안
# 다시 계산하지 않도록, 이 서버만 아는 임의의 키로 만든 표식만 메모리에 남긴다. PIN 자체는 남기지 않는다.
_KEY = secrets.token_bytes(32)
_known: tuple[str, bytes] | None = None  # (해시, 맞은 PIN의 표식)


def _matches(pin: str) -> bool:
    global _known
    pin_hash, mark = get_config().admin_pin_hash, hmac.digest(_KEY, pin.encode(), "sha256")
    if _known and _known[0] == pin_hash and hmac.compare_digest(_known[1], mark):
        return True
    try:
        PasswordHasher().verify(pin_hash, pin)
    except (VerificationError, InvalidHashError):
        return False
    _known = (pin_hash, mark)
    return True


def check_pin(pin: str, now: datetime | None = None) -> AuthResult:
    """PIN을 확인하고 실패 횟수를 DB에 기록한다."""
    now = now or now_kst()
    with get_engine().begin() as conn:
        # 행을 잠가서 여러 요청이 동시에 와도 횟수를 정확히 센다.
        row = conn.execute(
            text("SELECT fail_count, locked_until FROM auth_attempts WHERE scope = 'admin' FOR UPDATE")
        ).one()
        if row.locked_until and now < row.locked_until:
            minutes = -(-int((row.locked_until - now).total_seconds()) // 60) or 1
            return AuthResult(False, f"여러 번 틀려서 잠겼어요. {minutes}분 뒤에 다시 시도해 주세요.")

        ok = _matches(pin)
        fails = 0 if ok else row.fail_count + 1
        locked_until = now + LOCK_TIME if fails >= MAX_FAILS else None
        if ok and not row.fail_count and not row.locked_until:
            return AuthResult(True)  # 바꿀 기록이 없다.
        conn.execute(
            text("UPDATE auth_attempts SET fail_count = :fails, locked_until = :until WHERE scope = 'admin'"),
            {"fails": 0 if locked_until else fails, "until": locked_until},
        )
    if ok:
        return AuthResult(True)
    if locked_until:
        minutes = int(LOCK_TIME.total_seconds() // 60)
        return AuthResult(False, f"{MAX_FAILS}번 틀려서 {minutes}분 동안 잠겼어요.")
    return AuthResult(False, f"맞지 않아요. {MAX_FAILS - fails}번 더 틀리면 잠겨요.")
