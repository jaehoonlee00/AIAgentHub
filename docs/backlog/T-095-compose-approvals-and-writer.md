---
id: T-095
title: 승인 창구와 실행 서비스를 구성에 넣기, 네트워크, 변수 표, make reset-ledger
role: platform-dev
status: done
phase: 4
milestone: M3
depends_on: [T-092, T-093, T-094]
owns: [infra/, .env.example, contracts/common.md, Makefile, scripts/tests/test_env_example.py, contracts/policy/README.md, docs/architecture/m3.md, docs/decisions/, evals/e2e/failure_boundary/]
---

## 목표

단계 1의 구성을 끝낸다. `approvals`와 `expense-ledger-writer` 컨테이너, 네트워크 `approval`과 `ledger-write`를 넣어 `make up` 하나로 신청, 승인, 실행이 끝까지 돈다. `docs/architecture/m3.md` 9절의 차례 3의 구성이다.

## 산출물

- 컨테이너 둘과 네트워크 둘(`contracts/common.md`의 "프로세스와 네트워크"). `approvals`는 `policy`와 `approval`에, 실행 서비스는 `approval`과 `ledger-write`에 붙는다. 실행 서비스를 `db-ledger`에 붙이지 않는다. 승인 창구는 호스트의 루프백 8010에만 연다. 승인 창구의 기록 볼륨.
- 변수: `LEDGER_WRITER_DATABASE_URL`은 실행 서비스에만, `POLICY_URL`, `LEDGER_WRITER_URL`, `APPROVAL_LOG_PATH`는 승인 창구에. `runtime`에는 `AGENT_MAX_TOOL_CALLS_PER_RESPONSE`와 `AGENT_HUMAN_TEXT_TOOLS`만 준다. 실행 서비스의 시험용 변수(`contracts/approvals/README.md`)를 `contracts/common.md`의 표와 `.env.example`에 넣는다.
- `infra/tests/test_compose.py`의 `USERS`에 승인 창구와 실행 서비스를 넣는다. 표의 머리와 표 수는 T-086이 고쳤다. `opa`는 변수를 받지 않아 `USERS`에 없다(T-094). 빠진 것이 있으면 여기서 채운다.
- `make reset-ledger`(T-086의 명령을 구성에서 부른다).
- `infra/README.md`: 도구 토큰의 키를 다시 만들면 게이트웨이와 `runtime`에 더해 **원장 MCP 서버**도 다시 띄운다. 컨텍스트 패키지를 바꾸면 **실행 서비스**도 다시 띄운다(`m3.md` 4절). 단계 1의 신원은 요청에 적힌 이름이므로 진입 API와 승인 창구를 루프백 밖에 열지 않는다는 것.
- 네트워크 `policy`를 둘로 나눌지(OPA와 검사 서비스, OPA와 승인 창구) 정한다. 나누면 검사 서비스에서 단계 1의 승인 창구로 가는 길이 닫힌다. Docker의 네트워크 수 한계와 견준다. 나누지 않으면 까닭을 `infra/README.md`에 적는다.

## 완료 기준

- 구성 시험: `runtime`, 게이트웨이, 원장 MCP 서버의 컨테이너에서 `approvals`, `expense-ledger-writer`, `opa`의 이름이 풀리지 않는다. `LEDGER_WRITER_DATABASE_URL`을 받는 서비스가 하나다. 승인 창구와 검사 서비스, OPA에 DB의 비밀이 없다. OPA의 `system.authz`가 `aiagenthub/transfer/`의 세 경로만 연다.
- 띄워서: `fin-kim`이 신청한 T1을 `lead-park`이 승인 창구에서 승인하면 영업3팀의 가용 잔액이 0이 된다. `make reset-ledger` 뒤에 처음 값이다. 클라우드 세션의 구성(`infra/tools/cloud.sh`)에서도 뜬다.
- 띄우는 순서에 기대지 않는다. 어느 것이 늦게 떠도 통제를 건너뛰지 않는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(`contracts/common.md`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus. 계약이 붙일 곳과 주지 않을 것을 모두 적어 두었다.
- 채우는 수용 기준: AC-M3-06(네트워크), 22(비밀). T-083이 확인하지 못한 "Docker로 띄운 구성"을 여기서 본다.
- T-096과 함께 돈다. 경로가 겹치지 않는다.
- **`AGENT_HUMAN_TEXT_TOOLS`를 빈 글로 넘기면 하네스가 뜨지 않는다**(T-088. `config.invalid`). `${AGENT_HUMAN_TEXT_TOOLS:-}`처럼 넘기지 않는다. 기본값을 붙여 넘기거나(`${AGENT_HUMAN_TEXT_TOOLS:-get_transfer_requests}`) 값이 있을 때만 넘긴다. `AGENT_MAX_TOOL_CALLS_PER_RESPONSE`는 빈 글이면 기본값 10이다.
- AC-16 시험(`evals/e2e/failure_boundary/test_ac16_secrets.py`)이 뒤지는 출처는 서비스 로그만 저절로 늘어난다. 승인 창구와 실행 서비스를 구성에 넣을 때 두 서비스의 환경과 승인 기록(`APPROVAL_LOG_PATH`)을 그 시험의 출처에 손으로 더하는 것이 좋다(PR 99의 `security-reviewer` 제안. T-086이 전한다).
- T-092가 알린 것: 승인 창구에는 `/healthz`가 없다. 포트가 열렸는지로 본다(검사 서비스의 healthcheck와 같다). 설정이 틀리거나 기록 파일을 열 수 없으면 뜨지 않으므로 포트도 열리지 않는다. `APPROVAL_LOG_PATH`의 디렉터리는 있어야 하고 쓸 수 있어야 한다. 끝내라는 신호를 받으면 받아 둔 결정을 20초까지 기다리므로 `stop_grace_period`를 그보다 길게 둔다.
- T-092가 알린 것: 호스트에서 쓰는 명령은 `python -m aiagenthub_approvals.cli --user <이름> list`다(`contracts/approvals/README.md`의 "승인권자의 명령"). 승인 창구는 `Authorization` 헤더가 있는 요청을 401로 거부한다. 앞에 프록시를 두면 그 헤더를 붙이지 않게 한다.
- T-093이 알린 것: 실행 서비스는 `python -m expense_ledger.writer --host 0.0.0.0 --port 9104`로 띄운다. 받는 변수는 `LEDGER_WRITER_DATABASE_URL`, `CONTEXT_PACKAGES_DIR`, `CONTEXT_PACKAGE`뿐이다. `GET /healthz`가 DB에 닿으면 200, 아니면 503이다. 멈추라는 신호를 받으면 하던 결정과 실행을 20초까지 기다리므로 `stop_grace_period`를 25초보다 길게 준다(Compose의 기본 10초면 하던 실행이 끊긴다. 끊겨도 자료는 맞고 다음에 뜰 때 마친다). 로그의 `service`는 `expense-ledger-writer`다. `TEST_WRITER_PAUSE`와 `TEST_WRITER_PAUSE_SECONDS`는 종단 시험의 구성에만 넘긴다. 빈 글로 넘기면 꺼진 것이다.

## 결과

**한 일.**

- 구성에 승인 창구(`approvals`)와 실행 서비스(`expense-ledger-writer`)를 넣었다. `make up` 하나로 신청, 승인, 실행이 끝까지 돈다. `LEDGER_WRITER_DATABASE_URL`은 실행 서비스에만 간다. 승인 창구는 비밀 없이 루프백 8010(`APPROVALS_PORT`)에만 열고 기록을 볼륨 `approval-records`에 남긴다. 둘 다 `stop_grace_period`가 30초다.
- `runtime`에 `AGENT_MAX_TOOL_CALLS_PER_RESPONSE`와 `AGENT_HUMAN_TEXT_TOOLS`를 기본값과 함께 넘긴다. `TEST_WRITER_PAUSE`, `TEST_WRITER_PAUSE_SECONDS`는 종단 시험의 구성에만 넘긴다. `contracts/common.md`의 M3 표와 `.env.example`에 넣었다. 표의 머리는 T-086이 이미 되돌려 두었다.
- `make reset-ledger`가 신청과 전용을 모두 지운다.
- `docs/backlog/inbox/T-094-up-recreates-policy-engine.md`를 닫았다. `infra/tools/up.sh`가 부를 때마다 `opa`도 새로 만든다. 옛 패키지를 읽은 서비스를 다시 시작하는 일에 실행 서비스를 더했다.

**정한 것.**

- **네트워크 `policy`를 나눴다**(ADR-T095-01). `policy`에는 OPA와 검사 서비스, 새 `policy-approval`에는 OPA와 승인 창구만 붙는다. 검사 서비스에서 승인 창구로 가는 길이 닫힌다. 조정자의 동의를 받았다. 네트워크는 여덟에서 열둘이 됐다(Langfuse를 합치면 열넷).
- **`approvals-port`를 더했다.** `internal` 네트워크에만 붙은 컨테이너는 호스트에 포트를 열 수 없다. 작업 파일과 계약에 없던 네트워크다. `postgres-port`를 함께 쓰면 승인 창구가 DB에 닿아 따로 두었다.
- 실행 서비스의 healthcheck는 `/healthz`다. 비밀번호가 틀려 DB에 닿지 못하면 `make up`이 알린다. 승인 창구는 `/healthz`가 없어 포트로 본다.
- 승인 창구는 아무 서비스도 기다리지 않는다(`depends_on`이 없다).

**owns에 더한 경로와 까닭.** 네트워크를 나눈 글이 구성과 함께 바뀌어야 해서 `contracts/policy/README.md`, `docs/architecture/m3.md`(1절의 표, 6절의 "남는 위험"), `docs/decisions/`를 이 PR에서 고쳤다(조정자가 정했다). `evals/e2e/failure_boundary/`는 정책 엔진의 주소가 둘이 된 것(AC-15의 시험)과 PR 99의 제안(AC-16의 출처에 승인 창구의 기록과 두 서비스의 환경) 때문이다. T-097의 "참고"에 종단 시험의 도우미가 아직 모르는 것을 적었다.

**검증.**

- `make check`: `2413 passed, 2 skipped, 675 deselected`, 결과 통과(PR 107을 담은 `main`에 맞춘 뒤). 아래 통합 시험과 종단 시험은 맞추기 전에 돌렸다. 맞춘 뒤의 것은 CI가 본다.
- 통합 시험: 570개 통과. 나눠서 함께 돌렸다(구성 시험 밖 499, `infra/tests/` 71). `make check-integration` 한 번으로는 CI가 돌린다.
- 종단 시험: 102개 통과. 프로젝트 이름, 포트, 이미지 태그를 달리한 사본 둘에서 나눠 함께 돌렸다(50, 52).
- 클라우드 세션의 구성(`infra/tools/cloud.sh up`)에서 `fin-kim`의 T1을 게이트웨이로 접수하고 승인권자의 명령으로 결정했다. `fin-kim`의 승인은 403 `not_budget_owner`, `lead-park`의 승인은 `실행됨`이고 영업3팀의 가용 잔액이 -500,000에서 0이 됐다. `make reset-ledger` 뒤에 -500,000이다. 같은 흐름이 `infra/tests/test_compose.py`에 시험으로 있다.
- 정책 엔진이나 실행 서비스가 내려가 있는 동안의 승인은 503이고 원장이 그대로다. 정책 엔진이 없을 때의 신청은 `policy_unchecked`다. 다시 뜨면 다른 서비스를 다시 띄우지 않아도 이어진다.

**가정한 것과 확인하지 못한 것.**

- 신청은 모델을 거치지 않고 하네스의 자리에서 게이트웨이로 직접 보냈다. 대화에서 신청하는 것은 T-096과 T-097 뒤에 본다. 실제 모델은 부르지 않았다.
- 도구 토큰의 키를 다시 만든 뒤 `runtime`과 원장 MCP 서버를 다시 띄우는 절차는 코드로 본 것이고 돌려 보지 않았다.
- 구성 시험은 네트워크를 스물여섯까지 쓴다. 개발용 구성(열둘)을 띄운 채 돌리면 주소 범위가 모자란다. `infra/README.md`에 적었다.

**새로 생긴 일.** 이 작업에서 나온 것은 없다. PR 107(T-113)의 검토가 남긴 것을 병합 뒤에 받아 `docs/backlog/inbox/T-113-review-followups.md`와 T-104, T-101의 "참고"에 적었다.
