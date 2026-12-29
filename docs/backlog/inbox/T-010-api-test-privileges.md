# 진입 API 시험의 DB 권한을 실제와 맞추기

- 제안한 작업: T-010
- 필요한 역할: backend-dev
- 고칠 경로: services/api/tests/

## 무엇이 왜 필요한가

`services/api/tests/test_api.py`는 임시 역할에 `app`의 모든 표의 UPDATE를 준다. 실제 `runtime`은 `app.runs`의 네 열만 고칠 수 있다(`db/src/aiagenthub_db/grants.sql`). 시험의 역할을 실제 권한과 맞춘다.

## 이것이 없으면

진입 API가 권한 없는 표나 열을 고치게 바뀌어도 모듈 시험은 통과하고, 전체를 이어 돌리는 T-017에서야 드러난다.
