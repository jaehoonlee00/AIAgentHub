---
id: T-009
title: Compose의 네트워크, 비밀, 이미지
role: platform-dev
status: todo
phase: 4
milestone: M1
depends_on: [T-006]
owns: [infra/compose.yaml, infra/images/, infra/tools/, infra/tests/, infra/README.md, .env.example, .gitignore, Makefile, scripts/tests/]
---

## 목표

모듈이 다 만들어지기 전에 띄우는 틀을 만든다. 도구 경계를 돌아가는 길을 네트워크와 접속 정보에서 막는 것이 핵심이다(`docs/architecture/m1.md` 5절).

## 산출물

- `infra/compose.yaml`에 `docs/architecture/m1.md` 5절의 네트워크 여섯, 루프백 포트를 위한 네트워크, 서비스 `postgres`, `migrate`, `runtime`, `gateway`, `expense-ledger`. 서비스마다 `contracts/common.md` 표의 "쓰는 곳"에 맞는 변수만 하나씩 넘긴다. `SESSION_KEY`가 없으면 뜨지 않는다. `internal` 네트워크에만 붙은 컨테이너는 포트를 열 수 없으므로 `postgres`의 포트용 네트워크를 따로 두고, `runtime`과 `expense-ledger`는 이를 함께 쓰지 않는다.
- 이미지. `runtime`, `expense-ledger`, `migrate`가 쓰는 파이썬 이미지와 agentgateway 이미지. 버전과 SHA-256은 T-006이 정한 파일을 읽는다. 바탕 이미지와 패키지 저장소의 주소를 바꿀 수 있고, 실행 중에 내려받는 것이 없다. root가 아닌 사용자로 돈다.
- 서명 키, DB 비밀번호, `SESSION_KEY`를 만드는 명령. 출력 디렉터리를 받는다(기본 `infra/.local/`, 시험 키는 `infra/.local/test-keys/`). 이미 있으면 덮어쓰지 않는다. `infra/.local/`은 `.gitignore`에 넣는다.
- PostgreSQL 관리 역할의 기본 비밀번호(`local-only`)를 없앤다. 관리 접속 정보는 `postgres`와 `migrate`에만 준다.
- `runtime`에 `packages/agent-defs/`와 `contracts/`를 읽기 전용으로 붙인다. 정의를 고치면 이미지를 다시 만들지 않아도 반영된다(AC-02).
- 게이트웨이. 파일은 T-011이 만들고, 두 작업의 약속은 아래와 같다. 감사 기록 파일은 볼륨에 남긴다.
  - 시작 명령은 `services/gateway/entrypoint.sh`이고 표준 출력과 `AUDIT_LOG_PATH`에 함께 쓴다. 이미지에 셸이 있어야 한다.
  - `entrypoint.sh`와 `config.yaml`은 이미지에 넣지 않고 하나씩 읽기 전용으로 붙인다.
  - 컨테이너의 작업 디렉터리는 `/etc/agentgateway`다. `config.yaml`, `jwks.json`, `entrypoint.sh`가 모두 그 자리에 놓인다. 시험 설정도 `config.yaml`이라는 이름으로 붙인다.
- `.env.example`에 `contracts/common.md`의 변수를 넣는다. 비밀은 빈 값으로 둔다.
- `make up`은 비밀을 만드는 명령을 먼저 부른다. 지금 뜰 수 있는 것까지 띄우고, 아직 구현되지 않은 서비스는 Compose 프로필로 나눠 둔다. 전체를 띄우는 일은 T-017이다.

## 완료 기준

- `make up`으로 새 볼륨에서 `postgres`가 뜨고, 이미지가 모두 만들어진다.
- 아래 두 시험은 Docker가 필요하므로 `integration` 표시를 붙이고 `make check-integration`에서 통과한다.
- 네트워크 시험. 각 서비스의 네트워크에 임시 컨테이너를 붙여 확인한다. `runtime` 자리에서 `expense-ledger` 자리에 연결되지 않고 `gateway` 자리에는 연결된다. `boundary`, `tools`, `db-*`에서 바깥으로 나가지 못한다.
- Compose를 풀어 쓴 결과(`docker compose config`)를 검사하는 시험이 있다. `runtime`에 `ledger_reader`나 관리 역할의 값이 없고, 밖에 연 포트가 모두 `127.0.0.1`이다.
- 만든 키로 JWT를 서명하고 `jwks.json`으로 검증하는 시험이 있다. 개인 키 파일은 `runtime`의 실행 사용자만 읽는다.
- `security-reviewer` 검토를 받았다. `make check`가 통과한다.

## 참고

- 채우는 수용 기준: AC-15, AC-16의 바탕.
- 이미 만들어진 `postgres-data` 볼륨은 예전 비밀번호를 쓴다. 볼륨을 스스로 지우지 말고 지우는 법을 `infra/README.md`에 적는다.
- 클라우드 세션에서 `docker build` 안의 내려받기는 프록시 인증서가 필요하다. `~/.ccr/README.md`의 "docker build / docker run"을 본다. 그 설정을 저장소에 고정하지 않고 빌드 인자나 빌드 비밀로 받는다.

## 결과

(끝낼 때 채운다)
