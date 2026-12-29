"""관리자 PIN을 ADMIN_PIN_HASH에 넣을 해시로 바꾼다. 입력값은 화면에 표시하지도, 저장하지도 않는다.

사용법: python scripts/hash_secret.py
"""

import re
import sys
from getpass import getpass

from argon2 import PasswordHasher


def main() -> None:
    pin = getpass("PIN 6자리: ")
    if not re.fullmatch(r"[0-9]{6}", pin):
        sys.exit("PIN은 숫자 6자리여야 합니다.")
    if pin != getpass("한 번 더 입력: "):
        sys.exit("두 입력값이 다릅니다.")
    print(PasswordHasher().hash(pin))


if __name__ == "__main__":
    main()
