# PROJECT_STATUS.md – 우리집 돌봄 스케줄

| 단계 | 상태 |
|---|---|
| STEP 1. 개발 프롬프트 작성 | 완료 (2026-12-29) |
| STEP 2. 기본 뼈대 구축 | 완료 (2026-12-29) |
| STEP 3. UX/UI 개발 | 시작 전 – 사용자 요청 대기 |
| STEP 4. 최종 검토 및 수정 | 시작 전 |

## 사용자 결정

- 지급 취소 기능 추가, 데이터베이스는 Supabase, 나머지는 기본값 (`PROMPTS.md` 2장)
- 달력은 일요일부터 시작. 정산은 월요일~일요일 유지
- 기본 시급 13,000원 (일급 78,000원, 주 5일 390,000원). PRD와 테스트 기대값에 반영

## STEP 2 기록

**만든 것**: 접속 비밀번호, 관리자 PIN, 홈·달력 탭, 일정 관리, 급여 계산, 주별 정산과 지급 취소, 기본 설정, 공휴일, 날짜별 메모

**실행한 테스트** (PostgreSQL 16, Chromium 360×800)

| 범위 | 명령 | 결과 |
|---|---|---|
| 단위 (U1~U11), DB (D1~D19) | `python -m pytest tests/unit tests/db` | 40개 통과 |
| 브라우저 전체 흐름, 로그인 없는 접근 차단 | `python -m pytest tests/e2e` | 2개 통과 |

**Supabase**: 서울 리전에 `care-schedule` 프로젝트(ref `kwvlcogcfraisvabecxh`)를 만들고 `core/schema.sql`과 같은 테이블과 초기 설정을 적용

**확인하지 못한 것**

- 앱에서 Supabase로 직접 접속. DB 비밀번호가 필요해 STEP 4에서 확인
- 실제 iPhone, Android 기기
- `render.yaml` 작성 규칙 (STEP 4)

**STEP 3에서 할 일로 남긴 것**: 디자인 전반, 오른쪽 위 Streamlit 메뉴 숨김, PIN 숫자 키패드, 홈 화면 추가

## 로컬 실행

`requirements.txt`를 설치하고 `PROMPTS.md` 3.4의 환경변수를 설정한 뒤 `streamlit run app.py`를 실행합니다.
해시와 쿠키 비밀 값은 `python scripts/hash_secret.py password|pin|cookie`로 만듭니다.
