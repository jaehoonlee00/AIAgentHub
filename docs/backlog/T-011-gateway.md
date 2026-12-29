---
id: T-011
title: 도구 경계의 설정과 검사
role: backend-dev
status: done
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
- `services/gateway/entrypoint.sh`. `contracts/gateway/README.md`의 게이트웨이 컨테이너 약속(T-006이 더한다)을 따른다.
- `integration` 시험. 실제 agentgateway를 띄우고, 도구 이름만 같은 MCP 서버와 시험 키로 만든 토큰을 쓴다. 설정은 대상 주소와 파일 경로만 바꾼 사본을 쓰고 정책은 그대로 둔다.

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

- `services/gateway/`에 운영 설정, 시험 설정, 설정 검사(`check_config.py`), `entrypoint.sh`와 시험을 만들었다. 운영 설정은 기준 설정의 값과 규칙을 그대로 쓴다.
- 설정 검사는 `make check`의 pytest(`tests/test_check_config.py`)가 부른다. 따로 돌리려면 `uv run python services/gateway/check_config.py`를 쓴다. 계약의 항목에 더해, `allow` 말고는 기준 설정과 같은지, 환경 변수로 바뀌는 글(`$이름`)이 없는지도 본다. 기준 설정을 고치면 두 설정도 함께 고쳐야 한다.
- 에이전트를 더할 때는 `config.yaml`과 `config.test.yaml`에 같은 `allow` 한 줄을 넣는다.
- 돌려 보고 알게 된 것: agentgateway에는 설정 파일보다 앞서는 환경 변수가 있다(`ADMIN_ADDR`는 관리 포트를 열고, `RUST_LOG=off`는 감사 기록을 끄고, `LOCAL_XDS_PATH`는 다른 설정으로 띄운다). 그래서 `entrypoint.sh`는 `PATH`, `SESSION_KEY`, `IPV6_ENABLED`만 넘긴다. 또 설정 글의 `$이름`과 `${이름:-값}`을 주석까지 환경 변수로 바꾸므로 설정에 쓰지 못하게 검사한다(보안 검토에서 발견).
- 검증: 실제 agentgateway 1.8.1로 완료 기준을 모두 확인했다. 설정을 일부러 약하게 고치면(`mode: optional`, 모두 허용, 세션 id나 호출 id 조건 삭제, 관리 포트 열기) 통합 시험이 실패하는 것도 확인했다. `entrypoint.sh`는 데비안(dash, 읽기 전용 루트, root가 아닌 사용자)에서 실제 실행 파일로, 알파인(busybox)에서 가짜 실행 파일로 돌려 봤다.
- `entrypoint.sh`를 띄우자마자 임의 시점에 SIGTERM을 보내는 일을 dash에서 1,500번, busybox에서 400번 되풀이해 멈추지 않는 경우가 없었다. bash(`--posix`)에서는 1,500번 중 한 번 멈추지 않았다. `/bin/sh`가 bash인 이미지를 쓰면 `docker stop`이 드물게 제한 시간까지 걸릴 수 있다.
- 통합 시험은 설정의 포트 9102를 그대로 쓴다. 그 포트를 쓰는 것이 떠 있으면 이유를 밝히고 실패한다.
- 확인하지 못한 것: T-009의 이미지와 Compose로 띄우는 것(T-017), 하네스가 만든 실제 호출(T-018).
