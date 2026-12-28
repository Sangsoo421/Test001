"""비밀번호나 PIN을 해시로 바꾼다. 입력값은 화면에 표시하지도, 저장하지도 않는다.

사용법:
    python scripts/hash_secret.py password   # ACCESS_PASSWORD_HASH 값
    python scripts/hash_secret.py pin        # ADMIN_PIN_HASH 값
    python scripts/hash_secret.py cookie     # COOKIE_SECRET 값 (무작위 생성)
"""

import re
import secrets
import sys
from getpass import getpass

from argon2 import PasswordHasher

PASSWORD_MIN = 8


def main() -> None:
    kind = sys.argv[1] if len(sys.argv) == 2 else ""
    if kind == "cookie":
        print(secrets.token_urlsafe(48))
        return
    if kind not in ("password", "pin"):
        sys.exit(__doc__)

    value = getpass("입력: ")
    if kind == "pin" and not re.fullmatch(r"[0-9]{6}", value):
        sys.exit("PIN은 숫자 6자리여야 합니다.")
    if kind == "password" and len(value) < PASSWORD_MIN:
        sys.exit(f"비밀번호는 {PASSWORD_MIN}자 이상이어야 합니다.")
    if value != getpass("한 번 더 입력: "):
        sys.exit("두 입력값이 다릅니다.")
    print(PasswordHasher().hash(value))


if __name__ == "__main__":
    main()
