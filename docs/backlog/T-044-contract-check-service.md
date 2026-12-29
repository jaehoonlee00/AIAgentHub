---
id: T-044
title: 행동 계약의 검사 서비스
role: backend-dev
status: done
phase: 4
milestone: M2
depends_on: [T-036, T-041]
owns: [services/gateway/contract-check/]
---

## 목표

게이트웨이가 도구 호출마다 묻는 검사 서비스 `aiagenthub_contract_check`를 만든다. 게이트웨이와 원장 MCP 서버 없이 따로 시험되므로 T-042를 기다리지 않는다. 게이트웨이에 붙이는 것은 T-045다. 설계는 `docs/architecture/m2.md` 2~4절과 6절, 약속은 `contracts/gateway/README.md`의 "행동 계약의 검사"와 "읽기", `contracts/gateway/contract-decision.schema.json`, `contracts/context/`다.

## 산출물

- gRPC 서버(`python -m aiagenthub_contract_check`). 시작할 때 패키지를 모두 읽어 검사하고 게이트웨이의 설정 파일에서 `allow` 규칙을 읽는다. 실패하면 계약의 로그를 남기고 뜨지 않는다.
- 판정: 계약이 없는 도구, 신원이 빠진 호출, 그 에이전트에게 허용되지 않은 호출은 계산하지 않고 통과로 답한다. 그 밖에는 조항을 순서대로 보고, 잔액을 보는 조항은 원장 MCP 서버의 `query_budget_metric`에 그 칸 하나의 값을 묻는다.
- 판정 기록(JSON 줄 파일). 쓰지 못하면 실행하지 않는다.
- 시간 제한: 조회 4초, 판정 5초.

## 완료 기준

- gRPC 클라이언트로 `CheckRequest`를 직접 보내고, `contracts/tools/`의 조회 도구(`query_budget_metric`)를 흉내 내는 MCP 서버를 붙여 아래를 확인한다.
  - AC-M2-10의 (가)~(사)가 계약의 판정과 사유로 끝난다. 별칭만 바꾼 패키지에서는 (라)가 여전히 거부되고, 기준 지표를 바꾼 패키지에서는 통과하며 판이 다르다.
  - 비목에 비목군의 이름을 넣은 신청(AC-M2-10의 (아)), 부서 이름 끝에 공백을 붙인 신청((자)), NFD로 적은 이름이 `not_defined`다.
  - 금액에 `true`, `1.5`, `1e400`, `9007199254740992`, 음수, 문자열을 넣으면 실행되지 않는다.
  - 같은 키가 두 번 든 JSON 입력을 어떤 값으로 읽는지(또는 거부하는지) 시험으로 고정하고 "결과"에 적는다. T-042도 같은 것을 적는다. 둘 가운데 나중에 끝나는 쪽이 앞의 "결과"와 맞추고, 두 서비스가 같은 값으로 읽는지는 T-049가 전체를 띄워 본다.
  - 흉내 내는 서버가 `not_found`, 늦은 답, 오류, 다른 판을 돌려줄 때 각각 계약의 사유(`no_cell`, `lookup_timeout`, `lookup_failed`, `version_mismatch`)로 실행되지 않는다. 판이 다르면서 `not_found`인 때의 순서는 T-037이 정한 대로다(`contracts/gateway/README.md`의 "조항을 보는 방법", ADR-T037-01).
  - 흉내 내는 서버가 물은 칸과 다른 `scope`, 다른 `metric.ref`, `undefined`를 돌려줄 때 계약이 정한 사유(`lookup_failed`, `undefined_name`)로 실행되지 않는다. 실제 원장 MCP 서버로는 이런 결과를 만들 수 없어 종단 시험(T-049)이 볼 수 없으므로 이 단위 시험이 본다. 조회 결과를 물은 것과 견주는 코드를 일부러 망가뜨려 이 시험이 실패하는지 확인하고 "결과"에 적는다. 망가뜨린 것은 커밋하지 않는다.
  - 식별자의 정규식이 기준 설정의 `require`에 글자 그대로 있는지 견준다(`contracts/gateway/README.md`의 "다섯 값의 형식").
  - `cell`의 분기가 형식에는 맞지만 조회 도구의 `year` 범위(2000~2100) 밖인 입력(`1999-Q4`)은 조회가 `isError`로 끝나 `lookup_failed`로 실행되지 않는다.
  - 허용되지 않은 에이전트와 신원이 빠진 호출에서는 흉내 내는 서버가 한 번도 불리지 않고 통과로 답한다.
  - 판정 기록이 스키마에 맞고 `lookups`가 실제로 물은 수와 같다. 기록 파일을 쓸 수 없게 하면 `record_failed`로 실행되지 않는다. 기록과 로그에 잔액의 값이 없다.
  - 패키지 없이, 틀린 패키지로, 읽지 못하는 설정 파일로 각각 뜨지 않는다.
- 조회 한 번에 걸린 시간을 재어 "결과"에 적는다. MCP 세션을 호출마다 새로 열지 열어 둘지 정하고 이유를 적는다(`m2.md` 10절의 확인하지 못한 것).
- `make check`와 `make check-integration`이 통과한다. `security-reviewer`와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-10.
- `query_budget_metric`을 흉내 내는 서버의 시험 자료는 `contracts/tools/expense-ledger.json`을 읽는다. T-042(PR 54)가 `contracts/pending/tools/`에서 옮겨 놓았다.
- `undefined_name`은 방어용 사유다. 종단·통합 시험의 기대값이 아니다. 단위 시험은 본다(PR 44의 `architect` 재검토, ADR-T037-01).
- 검사 서비스는 DB의 접속 주소, 서명 키, 모델 키를 받지 않는다. 부르는 쪽을 확인하지 않으므로 네트워크로 막는다. 그 구성은 T-045가 한다.
- `ext_mcp.proto`에서 만든 코드는 T-036이 넣어 둔다. 의존성을 더해야 하면 `uv.lock`을 고치지 않고 `docs/backlog/inbox/`에 제안한다.

## 결과

`services/gateway/contract-check/`에 검사 서비스를 만들었다. 띄우는 법, 로그, 계약이 정하지 않아 코드가 정한 것은 그 디렉터리의 `README.md`에 있다.

### 한 일

- `python -m aiagenthub_contract_check`: 시작할 때 패키지를 모두 읽어 검사하고 게이트웨이의 설정 파일에서 `allow` 규칙을 읽는다. 읽지 못하면 계약의 로그(`config.invalid`, `context.invalid`, `startup.failed`)를 남기고 1로 끝난다.
- 판정: "판정의 순서" 1~3번은 계산 없이 통과로 답하고, 4번은 조항을 순서대로 본다. 잔액을 보는 조항은 `query_budget_metric`에 칸 하나를 묻고 "결과를 읽는 순서"대로 읽는다.
- 판정 기록: 답하기 전에 한 줄을 쓰고 디스크에 내린다. 쓰지 못하면 `record_failed`다.
- 시간 제한: 조회 4초, 판정 5초.
- PR 52(T-056, ADR-T056-01)의 `internal_error` 규칙과 `docs/backlog/inbox/T-056-contract-check-internal-error-tests.md`의 시험 둘을 넣고 그 inbox 파일을 지웠다.

### 검증

단위 시험 320개(`services/gateway/contract-check/tests/`). gRPC 클라이언트로 `CheckRequest`를 직접 보내고, 조회 도구를 흉내 내는 MCP 서버(`FakeLedger`)를 진짜 MCP 클라이언트로 부른다. 흉내 내는 서버의 정직한 결과가 도구 파일의 `outputSchema`에 맞는지도 본다.

- AC-M2-10의 (가)~(자)와 NFD로 적은 이름, 별칭만 바꾼 패키지((라)가 여전히 거부, 판은 다르고 조항의 해시는 같다), 기준 지표를 바꾼 패키지((라)가 통과, 판과 조항의 해시가 다르다).
- 금액 `true`, `1.5`, `1e400`, `9007199254740992`, 음수, 문자열 등은 `invalid_argument`로 실행되지 않는다.
- 조회가 `not_found`, 늦은 답(4.0초에 그만두고 5초 안에 답한다), 오류, 다른 판, 다른 `scope`, 다른 `metric.ref`, `undefined`, 범위 밖의 연도(`1999-Q4`)를 돌려줄 때의 사유.
- 허용되지 않은 에이전트와 신원이 빠지거나 형식이 틀린 호출은 흉내 내는 서버가 한 번도 불리지 않고 통과한다. `00000000-0000-0000-0000-000000000000` 같은 값은 넘기지 않고 검사한다.
- 판정 기록이 스키마에 맞고 `lookups`의 합이 흉내 내는 서버가 받은 수와 같다. 기록과 로그에 입력과 잔액이 없다(실제로 띄운 프로세스의 출력에서 본다).
- 패키지 없이, 틀린 패키지로, 읽지 못하는 설정 파일로, 쓸 수 없는 기록 경로로 뜨지 않는다.

**같은 키가 두 번 든 JSON 입력.** 어느 값으로도 읽지 않고 거부한다. `params`의 어느 깊이에 있든, 계약이 없는 도구여도 gRPC 오류로 답해 게이트웨이가 `guardrail check failed`로 막는다(`test_duplicate_keys_are_refused_not_read`). T-042의 "결과"와 맞췄다. 원장 MCP 서버는 같은 입력을 **뒤의 값**으로 읽는다. 검사 서비스는 그런 입력을 통과시키지 않으므로 원장에 닿지 않고, "검사가 본 값과 실행되는 값이 다르다"는 일은 생기지 않는다. 원장이 `year`를 `2026.0`으로도 받게 된 것은 검사 서비스와 닿지 않는다. 검사 서비스는 분기의 글(`2026-Q4`)에서 뗀 정수만 보낸다. 게이트웨이가 `params`를 다시 써서 넘기는지(그러면 검사 서비스에는 겹친 키가 오지 않는다)는 확인하지 못했다. T-049가 전체를 띄워 본다.

**조회 결과를 물은 것과 견주는 코드를 망가뜨린 확인.** `clauses.py`의 `read_reply`에서 ⑥(`metric.ref`와 `scope`를 견주는 곳)을 지우고 돌리면 시험 20개가 실패했다(`test_a_result_for_another_cell_is_lookup_failed` 13개, `test_a_result_for_another_cell_or_metric_does_not_run` 7개). 되돌렸고 커밋하지 않았다.

**식별자의 정규식.** 서비스가 시작할 때 붙여 준 설정 파일의 `require`와 견주고 다르면 뜨지 않는다(첫 `security-reviewer` 검토의 제안). 시험도 본다. `tests/test_rules.py`가 `require`에서 값마다 `matches`의 인자를 뽑아 견준다. 견주는 파일은 `contracts/gateway/reference-config.yaml`, `contracts/pending/gateway/reference-config.yaml`(있을 때), `services/gateway/config.yaml`, `services/gateway/config.test.yaml`이다. `allow`의 정규식이 `services/gateway/check_config.py`의 것과 같은지도 본다.

**조회 한 번에 걸린 시간.** 흉내 내는 서버(같은 SDK의 서버, 같은 기계)에 100번 물어 가운데 값 60ms, 95번째 61ms, 가장 긴 것 64ms였다. **MCP 세션은 호출마다 새로 연다.** 원장 MCP 서버가 세션 없이 돌아 열어 둬서 아끼는 것이 요청 하나뿐이고, 원장이 다시 뜨면 열어 둔 연결이 끊긴 채 남아 다음 호출 하나가 `lookup_failed`로 막히기 때문이다. 진짜 원장에서는 DB 조회가 더해진다.

**PR 46의 막지 않는 제안.** 조회 결과에 `scope.missing`이 없으면 `lookup_failed`, `value`가 `100.0`이나 `true`면 `lookup_failed`, 글자열이 아닌 식별자는 형식이 틀린 것으로 넘긴다. 셋 다 단위 시험으로 고정했다.

### 계약이 정하지 않아 정한 것

`services/gateway/contract-check/README.md`의 "계약에 없는데 이 코드가 정한 것"에 모두 있다. 다른 작업이 알아야 할 것만 옮긴다.

- 1~3번의 오류와 판정 기록을 쓴 뒤의 오류에는 `check.failed`(`error`), 4번의 오류에는 `contract.failed`(`error`)를 남긴다. 예외는 종류와 위치만 적고, `call_id`는 `contract.deferred`와 같은 규칙으로 적는다. 판정 기록을 쓴 뒤의 오류에는 기록을 한 줄 더 쓰지 않고 gRPC 오류로 답한다. 한 `call_id`에 `pass` 줄이 있는데 실행되지 않은 호출이 생길 수 있다.
- `lookups`는 조회를 시작한 횟수다. 원장에 닿지 못한 조회도 센다. 그동안에는 `tool.received`의 수와 맞지 않는다(T-047, T-049).
- 판정 기록 파일을 열 수 없으면 뜨지 않는다(`CONTRACT_DECISION_LOG_PATH`의 `config.invalid`). 디렉터리가 먼저 있어야 한다(T-045).
- gRPC 포트를 나눠 쓰지 않게 했다. 같은 포트에 두 번 띄우면 둘째가 `startup.failed`로 끝난다.

### 확인하지 못한 것

- 진짜 agentgateway와 붙여 보지 않았다. 거부의 `code`(`PERMISSION_DENIED`)가 감사 기록과 부른 쪽의 글을 바꾸는지, 게이트웨이가 보내는 `metadata_context`와 `mcp_request`의 실제 꼴은 T-045의 `integration` 시험과 T-049가 본다.
- 진짜 원장 MCP 서버(T-042)의 `query_budget_metric`으로 묻지 않았다. T-042가 병합되면 도구 파일이 `contracts/tools/`로 옮겨지고, 시험은 그쪽을 먼저 읽게 돼 있다.
- 컨테이너로 띄워 보지 않았다. 구성은 T-045다.

### 검토에서 고친 것

- 도구의 이름을 읽을 수 없는 `tools/call`(`params`가 객체가 아니다, `name`이 글자열이 아니다)을 통과가 아니라 gRPC 오류로 답한다(`security-reviewer`의 막는 지적).
- 늦은 조회가 CI에서 `lookup_failed`로 답했다. 타이머 셋이 같은 값이라 이벤트 루프가 밀리면 안쪽 것이 먼저 끝났다. 바깥의 타이머 하나가 제한을 걸게 하고, 제한 시각이 지난 뒤의 오류는 모두 `lookup_timeout`으로 읽는다(`code-reviewer`의 막는 지적).
- 잔액을 보는 조항이 부서와 비목을 스스로 다시 보는 코드에 시험을 더했다. 그 네 줄을 지우면 이 시험이 실패한다.
- 제안 가운데 반영한 것: 시작할 때 `require` 견주기, 설정 파일의 눈에 보이지 않는 글자 거부, 받는 물음의 크기 256KB, `O_NOFOLLOW`, 조회 실패의 종류를 남기는 `contract.lookup_failed` 로그.

### 새로 생긴 일

계약의 글과 T-045, T-047, T-049에 넘길 것을 `docs/backlog/inbox/T-044-contract-check-followups.md`에 제안했다. `.env.example`과 `infra/`에 새 변수를 넣는 일은 T-045의 산출물에 이미 있다. `uv.lock`과 `pyproject.toml`은 고치지 않았다(`httpx2`는 `mcp`가 끌어오는 것을 하네스처럼 직접 불러 쓴다).
