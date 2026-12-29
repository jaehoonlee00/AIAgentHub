---
id: T-001
title: 개발 환경과 CI 부트스트랩
role: platform-dev
status: done
phase: 0
milestone: M1
depends_on: []
owns: [scripts/, .github/, Makefile, infra/, .env.example, pyproject.toml]
---

## 목표

다른 에이전트가 `make check` 하나로 자기 작업을 확인하고, 명령 하나로 로컬 실행 구성을 띄울 수 있게 한다. 병합까지 자율로 가는 방식은 이 바닥이 있어야 성립한다.

## 산출물

- 파이썬 도구 구성: 버전, 패키지 관리, 린트, 타입 검사, 테스트 도구. 허용 라이선스 안에서 스스로 정하고 PR 설명에 적는다.
- `scripts/code-checks.sh`: 린트, 타입 검사, 테스트를 돌린다. 실행 권한을 준다. 외부 모델이나 외부 서비스 없이 돈다.
- CI가 PR과 `main` 푸시에서 `make check`를 돌리는지 확인한다. `.github/workflows/check.yml`이 이미 있으면 그대로 쓰고, 필요한 준비 단계만 추가한다.
- 로컬 실행 구성의 뼈대(`infra/`): PostgreSQL 하나만 띄운다. 다른 구성요소는 필요한 작업에서 추가한다.
- `.env.example`: 모델 엔드포인트 주소, 모델 이름, 키의 변수 이름을 정한다(값은 비운다).
- `make` 대상: `check`, 로컬 실행 구성을 띄우고 내리는 대상.

## 완료 기준

- 빈 테스트 하나를 포함해 `make check`가 로컬에서 통과하고, 일부러 실패하는 테스트를 넣으면 실패한다(확인 뒤 지운다).
- PR에서 CI가 돌고 결과가 PR에 표시된다.
- 로컬 실행 구성을 띄우면 PostgreSQL에 접속된다.

## 사람에게 요청할 수 있는 것

워크플로 파일 푸시가 권한 문제로 거부되거나 저장소 설정이 필요하면, 무엇을 어디서 해야 하는지 적어 사람에게 요청하고 나머지를 계속한다.

## 결과

PR #2.

**한 일**

- `make check`: ruff(린트·형식), ty(타입), pytest(테스트)를 돌린다. Python 3.13과 uv를 쓰고 버전은 `uv.lock`에 고정한다. 의존성을 바꾸면 `uv lock`을 돌려 함께 커밋한다.
- `make up` / `make down`: PostgreSQL 18.7을 `127.0.0.1:5432`에 띄우고 내린다. 데이터는 볼륨에 남는다.
- 모델 변수 이름: `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`.
- CI: 기존 `check.yml`에 uv 설치와 읽기 전용 권한을 더하고, 체크아웃에 토큰을 남기지 않게 했다.
- `scripts/code-checks.sh`가 없으면 `make check`가 실패한다. 전에는 경고만 내고 통과했다.

**검증**

- `make check`가 통과한다. 실패하는 테스트, 린트 위반, 타입 오류, 낡은 잠금 파일을 사본에 하나씩 넣었을 때 모두 실패했다.
- `make up` 뒤 `psql` 접속, 쓰기, 읽기가 됐다. 틀린 비밀번호는 거부됐고, 내렸다 다시 띄워도 데이터가 남았다.

**확인하지 못한 것**

- 내부 레지스트리와 내부 패키지 저장소만 있는 폐쇄망에서는 돌려 보지 않았다. 이미지 주소는 `POSTGRES_IMAGE`로 바뀌는 것까지 확인했다.
- 모델 엔드포인트는 부르지 않았다. 변수 이름만 정했다.

**사람 결정이 필요한 것**

- `typing_extensions`(PSF-2.0)는 라이선스 허용 목록 밖이다. 이 작업에서는 mypy 대신 ty를 써서 피했지만, FastAPI가 쓰는 Pydantic이 이것을 필요로 하므로 진입 API를 만들기 전에 정해야 한다.
