---
id: T-011
title: 도구 경계의 설정과 검사
role: backend-dev
status: todo
phase: 4
milestone: M1
depends_on: [T-006]
owns: [services/gateway/]
---

## 목표

agentgateway의 설정으로 토큰 확인, 에이전트별 허용 도구, 감사 기록을 집행한다. 코드는 만들지 않고 설정과 검사만 둔다.

## 산출물

- `services/gateway/config.yaml`: 운영 설정. `contracts/gateway/reference-config.yaml`에서 출발한다.
- `services/gateway/config.test.yaml`: 운영 설정에 `expense-tester`의 `allow` 한 줄을 더한 것.
- 설정 검사(`make check`에 포함). `contracts/gateway/README.md`의 "허용"에 적힌 항목을 모두 본다. 시험 설정이 운영 설정과 그 한 줄만 다른지도 본다.
- `services/gateway/entrypoint.sh`. T-009와의 약속은 아래와 같다.
  - 시작 명령은 `services/gateway/entrypoint.sh`이고 표준 출력과 `AUDIT_LOG_PATH`에 함께 쓴다. 이미지에 셸이 있어야 한다.
  - `entrypoint.sh`와 `config.yaml`은 이미지에 넣지 않고 하나씩 읽기 전용으로 붙인다.
  - 컨테이너의 작업 디렉터리는 `/etc/agentgateway`다. `config.yaml`, `jwks.json`, `entrypoint.sh`가 모두 그 자리에 놓인다. 시험 설정도 `config.yaml`이라는 이름으로 붙인다.
- `integration` 시험. 실제 agentgateway를 띄우고, 도구 이름만 같은 MCP 서버와 시험 키로 만든 토큰을 쓴다.

## 완료 기준

- `make check-integration`에서 아래를 확인한다.
  - `expense-agent`의 조회 도구 셋은 성공하고 `request_budget_transfer`는 거부된다. 시험 설정의 `expense-tester`는 넷 다 성공한다.
  - 사용자, 에이전트, 세션, 실행, 호출 id가 하나씩 빠진 호출, 등록되지 않은 에이전트, 토큰 없음, 만료, 틀린 서명, 다른 발급자나 대상이 모두 거부되고 도구가 실행되지 않는다.
  - 성공, 거부, 도구 오류의 기록이 `contracts/gateway/audit-record.schema.json`에 맞고, 계약의 읽는 표대로 허용 여부와 성공 여부가 나온다.
  - 게이트웨이를 다시 띄워도 앞선 감사 기록이 남는다. 관리 포트가 열려 있지 않다.
- 설정 검사의 항목마다 어긋난 설정을 넣으면 실패하는 시험이 있다.
- `security-reviewer` 검토를 받았다. `make check`가 통과한다.

## 참고

- 채우는 수용 기준: AC-06, AC-08, AC-13, AC-15.
- `packages/agent-defs/`가 비어 있어도 검사가 돌아야 한다. T-007이 먼저 병합된다는 보장이 없다.
- 이미지는 T-009가 `infra/images/`에 만든다. 이 작업의 시험은 이미지 없이 실행 파일(`AGENTGATEWAY_BIN`)로 `entrypoint.sh`를 돌린다.
- 클라우드 세션에는 IPv6가 없어 `IPV6_ENABLED=false`로 띄운다.

## 결과

(끝낼 때 채운다)
