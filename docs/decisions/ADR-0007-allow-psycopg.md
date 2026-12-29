# ADR-0007: psycopg의 LGPL-3.0을 허용한다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: 프로젝트 소유자
- 수준: L0

## 맥락

LangGraph의 공식 PostgreSQL 체크포인터(`langgraph-checkpoint-postgres`)는 `psycopg`와 `psycopg-pool`을 필수로 요구한다. 둘의 라이선스인 LGPL-3.0은 허용 목록에 없었다(T-003에서 발견).

## 결정

psycopg만 허용한다. `psycopg`, `psycopg-binary`, `psycopg-pool`이 여기에 든다.

## 버린 대안

- LGPL-3.0 전체 허용: 다른 패키지까지 한꺼번에 열린다.
- 허용하지 않음: 다른 드라이버로 체크포인터를 직접 만들고 유지해야 한다.

## 따를 것

- psycopg는 고치지 않고 라이브러리로 불러 쓴다.
- LGPL의 다른 패키지는 다시 사람에게 묻는다.
