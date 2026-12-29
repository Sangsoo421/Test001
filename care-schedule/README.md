# 선우네 돌봄 스케쥴

부모와 돌봄 선생님이 근무 일정과 주별 급여 지급 내역을 함께 보는 모바일 웹앱입니다.
화면은 Streamlit, 데이터는 Supabase(PostgreSQL), 서버는 Render를 씁니다.

![홈, 달력, 관리자모드](docs/screens.png)

## 접속

접속 비밀번호가 없습니다. **주소를 아는 사람은 누구나 근무 일정, 급여, 메모를 볼 수 있으므로** 주소는 부모와 돌봄 선생님만 공유하세요. 검색 엔진에는 나오지 않도록 요청하는 표시를 넣었습니다. 수정과 정산은 관리자 PIN이 있어야 합니다.

## 관리자 사용법

상단 로고를 3초 안에 5번 누르고 PIN을 입력하면 관리자모드가 켜집니다. 한 번 켜면 그 기기(브라우저)에서는 계속 유지되고, "종료"를 누르면 일반모드로 돌아갑니다. PIN을 바꾸면 모든 기기에서 풀립니다.

1. **월초**: 달력 탭 아래의 "○월 일정 ○일 만들기"를 누릅니다. 주말과 공휴일은 빠집니다.
2. **변경이 있을 때**: 날짜를 눌러 시간을 고치거나, 휴무로 설정하거나, 일정을 취소합니다. 근무 예정일은 빠르게 두 번 누르면 바로 휴무가 되고, 휴무를 두 번 누르면 기본 시간의 근무 예정으로 돌아옵니다. 주말과 공휴일도 두 번 누르면 근무가 추가되고, 다시 두 번 누르면 원래대로 돌아갑니다. 빠르게 세 번 누르면 근무 예정은 근무 완료로, 근무 완료는 근무 예정으로 바뀝니다.
3. **전할 말**: 홈의 오늘 카드나 달력의 날짜에서 "메모 쓰기"를 누릅니다. 오늘 메모는 홈에 보입니다.
4. **근무 후**: 날짜를 눌러 실제 시간을 확인하고 "근무 완료"를 누릅니다. 완료한 근무만 확정 급여에 들어갑니다.
5. **주말**: 계좌이체를 한 뒤 "주별 정산"에서 "정산하기"를 누릅니다. 완료하지 않은 근무가 있으면 한꺼번에 완료 처리할지 먼저 묻습니다. 한 주는 월요일~일요일입니다.

정산한 주는 목록에서 사라집니다. 잘못 정산했으면 달력에서 그 주의 날짜를 눌러 "지급 취소"를 누르고 고친 뒤 다시 정산합니다.
시급과 기본 근무시간은 아래 표시줄의 "기본 설정"에서 적용 시작일을 정해 바꿉니다.

## 홈 화면에 추가

- **iPhone**: Safari로 접속 → 공유 버튼 → "홈 화면에 추가"
- **Android**: Chrome으로 접속 → 오른쪽 위 메뉴 → "홈 화면에 추가"

## 환경변수

| 이름 | 내용 |
|---|---|
| `DATABASE_URL` | Supabase의 Session pooler 주소 |
| `ADMIN_PIN_HASH` | 관리자 PIN(숫자 6자리)의 해시 |

PIN과 DB 주소는 저장소나 채팅에 남기지 마세요.

### PIN 해시 만들기

Python이 있는 컴퓨터에서:

```bash
pip install argon2-cffi
python scripts/hash_secret.py
```

Python이 없으면 [Google Colab](https://colab.research.google.com)의 새 노트북에서 아래를 실행합니다.

```python
!pip -q install argon2-cffi
from getpass import getpass
from argon2 import PasswordHasher
print(PasswordHasher().hash(getpass("입력: ")))
```

`$argon2id$`로 시작하는 결과 전체를 `ADMIN_PIN_HASH`에 넣습니다. PIN은 숫자 6자리여야 합니다.

PIN을 바꿀 때도 새 해시를 만들어 Render의 환경변수를 교체하면 됩니다.

## Render에 배포

1. Supabase의 `care-schedule` 프로젝트에서 DB 비밀번호를 재설정합니다.
2. 같은 프로젝트의 **Connect** 버튼에서 **Session pooler** 주소(포트 5432)를 복사하고, 비밀번호 자리에 방금 정한 값을 넣습니다. 비밀번호에 `@`, `/`, `#` 같은 기호가 있으면 주소가 깨지므로 영문과 숫자로만 만드는 것이 편합니다. Direct connection 주소는 Render에서 연결되지 않습니다.
3. Render에서 **New → Blueprint**를 누르고 이 GitHub 저장소와 브랜치를 고릅니다. 저장소 루트의 `render.yaml`을 읽어 무료 웹 서비스를 만듭니다.
4. `DATABASE_URL`과 `ADMIN_PIN_HASH`를 입력하고 배포합니다.

테이블은 앱이 시작할 때 자동으로 만들어지고, 기존 데이터는 바뀌지 않습니다.

무료 웹 서비스는 15분간 접속이 없으면 꺼지고, 다음 접속 때 켜지는 데 약 1분이 걸립니다. 데이터는 Supabase에 그대로 있습니다.

## 운영

- **Supabase 일시 정지**: 무료 프로젝트는 7일간 사용이 적으면 멈출 수 있습니다. Supabase 대시보드에서 프로젝트를 열고 복원(Restore) 버튼을 누르세요.
- **임시공휴일**: 새로 지정된 날은 관리자모드에서 "휴무로 설정"합니다. 달력의 빨간 숫자까지 반영하려면 `requirements.txt`의 `holidays`를 새 버전으로 올려 다시 배포합니다.
- **백업**: PostgreSQL 도구(17 이상)가 있는 컴퓨터에서 `DATABASE_URL`을 설정한 뒤 실행합니다.

  ```bash
  pg_dump "$DATABASE_URL" --schema=public --no-owner --no-privileges --data-only -f backup.sql
  ```

- **복원**: 새 DB에 앱을 한 번 실행해 테이블을 만든 뒤, 초기 행을 비우고 넣습니다. 아래 명령은 그 DB의 기존 데이터를 모두 지웁니다.

  ```bash
  psql "$DATABASE_URL" -c "TRUNCATE work_days, weekly_payments, day_memos, settings, auth_attempts"
  psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f backup.sql
  ```

## 로컬 실행

Python 3.13과 PostgreSQL이 필요합니다.

```bash
cd care-schedule
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL='postgresql://사용자:비밀번호@localhost:5432/care'
export ADMIN_PIN_HASH='해시'   # $가 들어 있으므로 작은따옴표로 감쌉니다
streamlit run app.py
```

## 테스트

```bash
pip install -r requirements-dev.txt
playwright install chromium
python -m pytest tests/unit tests/db
python -m pytest tests/e2e
```

PostgreSQL이 설치되어 있으면 임시 DB를 자동으로 띄웁니다. 다른 DB를 쓰려면 이름이 `_test`로 끝나는 DB의 주소를 `TEST_DATABASE_URL`에 넣습니다. 테스트는 그 DB의 데이터를 모두 지웁니다.
