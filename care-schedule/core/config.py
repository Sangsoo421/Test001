"""환경변수 읽기. 값이 빠졌으면 이름만 알리고 시작을 멈춘다."""

import os
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
COOKIE_SECRET_MIN = 32


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    # repr=False: 오류 기록 등에 비밀 값이 찍히지 않게 한다.
    database_url: str = field(repr=False)
    access_password_hash: str = field(repr=False)
    admin_pin_hash: str = field(repr=False)
    cookie_secret: str = field(repr=False)
    is_test: bool
    fake_now: datetime | None


def normalize_database_url(url: str) -> str:
    """Supabase와 Render가 주는 주소를 psycopg 3 드라이버용으로 바꾼다."""
    scheme, sep, rest = url.strip().partition("://")
    if not sep or scheme not in ("postgres", "postgresql", "postgresql+psycopg"):
        raise ConfigError("DATABASE_URL은 postgresql:// 로 시작해야 합니다.")
    url = f"postgresql+psycopg://{rest}"
    if "supabase.co" in rest and "sslmode=" not in rest:
        url += ("&" if "?" in rest else "?") + "sslmode=require"
    return url


@lru_cache(maxsize=1)
def get_config() -> Config:
    names = ("DATABASE_URL", "ACCESS_PASSWORD_HASH", "ADMIN_PIN_HASH", "COOKIE_SECRET")
    values = {name: os.environ.get(name, "").strip() for name in names}
    missing = [name for name in names if not values[name]]
    if missing:
        raise ConfigError(f"환경변수가 설정되지 않았습니다: {', '.join(missing)}")
    for name in ("ACCESS_PASSWORD_HASH", "ADMIN_PIN_HASH"):
        if not values[name].startswith("$argon2id$"):
            raise ConfigError(f"{name}는 scripts/hash_secret.py로 만든 해시여야 합니다.")
    if len(values["COOKIE_SECRET"]) < COOKIE_SECRET_MIN:
        raise ConfigError(f"COOKIE_SECRET은 {COOKIE_SECRET_MIN}자 이상이어야 합니다.")

    is_test = os.environ.get("APP_ENV", "production").strip() == "test"
    fake = os.environ.get("APP_FAKE_NOW", "").strip() if is_test else ""
    return Config(
        database_url=normalize_database_url(values["DATABASE_URL"]),
        access_password_hash=values["ACCESS_PASSWORD_HASH"],
        admin_pin_hash=values["ADMIN_PIN_HASH"],
        cookie_secret=values["COOKIE_SECRET"],
        is_test=is_test,
        fake_now=datetime.fromisoformat(fake).replace(tzinfo=KST) if fake else None,
    )
