---
id: T-043
title: 하네스의 컨텍스트 붙이기, 판 남기기, 스팬
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-036, T-040, T-041]
owns: [services/harness/, contracts/agent-def/, contracts/pending/agent-def/]
---

## 목표

하네스가 패키지를 읽어 모델 호출마다 정의를 골라 붙이고, 읽은 판을 남기고, 도구 결과의 판을 견주고, 어느 정의로 답했는지를 스팬에 적는다. 설계는 `docs/architecture/m2.md` 2~4절, 약속은 `contracts/harness/README.md`의 "컨텍스트 패키지", `contracts/telemetry/`, `contracts/agent-def/`, `contracts/db/`다.

## 산출물

- `contracts/pending/agent-def/agent.schema.json`을 `contracts/agent-def/`로 옮기고(내용은 바꾸지 않는다), 하네스의 사본과 `context`를 읽는 코드를 같은 PR에서 바꾼다. 옮긴 파일은 `contracts/pending/`에서 지운다.
- 시작할 때 `CONTEXT_PACKAGES_DIR`의 패키지를 모두 읽어 검사하고 `app.context_packages`에 판을 남긴다. 실패하면 계약의 로그를 남기고 뜨지 않는다.
- 모델 호출마다 그 세션의 사용자 메시지 전부에서 이름을 찾아 정의를 고르고, `context.always`의 정의와 함께 지침 뒤에 붙인다. 에이전트 정의에 `context`가 없으면 M1과 똑같이 돈다.
- 도구 결과의 판을 자기 판과 견줘 다르면 결과를 버리고 `context_mismatch`로 모델에게 돌려준다.
- 모델 호출과 도구 호출의 스팬에 정의의 id, 판, 풀린 지표와 범위를 적는다. 하네스가 고른 것과 도구 결과에서 읽은 것만 적고 모델의 출력에서 뽑지 않는다.

## 완료 기준

- 가짜 모델, `contracts/pending/tools/`의 도구를 흉내 내는 MCP 서버, 임시 패키지, 진짜 PostgreSQL로(`integration`) 아래를 확인한다.
  - AC-M2-02: 패키지의 뜻풀이에 넣은 표식 문구가 코드와 지침을 고치지 않고 모델이 받은 요청에 있다.
  - AC-M2-03: Q1과 M1의 첫 질문에서 바라는 정의가 id와 함께 붙고 바라지 않는 정의는 없다. 이름이 없는 후속 질문에도 같은 정의가 붙는다.
  - AC-M2-04의 하네스 쪽: 집행률의 정의를 지운 패키지로 띄우면 요청에 그 정의가 없다.
  - AC-M2-11: 스팬에 계약의 속성이 있고 M1의 스팬 내용은 그대로다. 가짜 모델이 답과 도구 입력에 엉뚱한 id와 판을 적어도 스팬의 값은 하네스가 고른 것과 도구 결과의 것이다. 모델에게 가는 요청에 원장의 표와 열 이름이 없다.
  - AC-M2-12의 하네스 쪽: 패키지를 바꿔 다시 띄우면 새 판이 한 줄 더 남고 앞의 판은 그대로다. 같은 판으로 다시 띄우면 줄이 늘지 않는다.
  - 흉내 내는 서버가 다른 판을 돌려주면 `context_mismatch`다. 정의의 `context`가 읽은 패키지와 맞지 않으면 그 실행이 `agent_definition_invalid`로 실패한다.
  - 패키지 없이, 틀린 패키지로, 판을 남기지 못하는 DB로 각각 뜨지 않는다.
  - 그 판의 자리에 다른 `content`나 다른 `package_id`가 먼저 들어가 있으면 뜨지 않고 `context.record_mismatch`를 남긴다. 로그에 표에 있던 내용이 없다. 같은 내용이 이미 있으면 뜬다(`contracts/context/README.md`의 "판을 남기고 되찾기", ADR-T057-01. T-057이 더했다).
  - M1의 하네스 시험이 통과한다.
- 하네스의 시험이 `packages/agent-defs/`의 실제 정의에 기대지 않는다. 지금은 그 디렉터리를 통째로 복사해 쓰고(`tests/conftest.py`) 모델이 받은 요청을 "지침의 글 그대로, 도구 셋"과 견준다(`tests/test_run.py`). T-046이 정의에 `context`와 도구 하나를 넣으면 깨진다. 시험 전용 정의를 쓰거나 기대값을 정의에서 읽게 바꾼다. 확인: 사본에서 `expense-agent`의 정의에 `context`와 `query_budget_metric`을 넣어도 `services/harness/tests/`가 통과한다.
- `make check`와 `make check-integration`이 통과한다. `architect`(계약 파일), `security-reviewer`(패키지의 글이 모델에게 가는 길), `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-02, 03, 04, 11, 12. AC-M2-13의 화면 확인은 T-053이 한다.
- `expense-agent`의 정의는 이 작업에서 고치지 않는다. T-046이 이 작업과 T-045 뒤에 한다. 먼저 고치면 계약 검사가 실패하고 M1의 실모델 기준이 흔들린다(`m2.md` 9절).
- `TOOL_TIMEOUT_SECONDS`의 순서 검사는 넣지 않는다(`m2.md` 9절).
- `query_budget_metric`을 흉내 내는 서버의 시험 자료는 도구 파일을 경로 하나로 박아 읽지 않는다. `contracts/tools/expense-ledger.json`에 `query_budget_metric`이 있으면 그것을, 없으면 `contracts/pending/tools/`의 것을 읽는다. T-042가 그 파일을 옮기는 때가 이 작업의 앞일 수도 뒤일 수도 있다.
- `contracts/pending/README.md`는 T-045의 경로다. T-045가 아직 끝나지 않았으면 README를 건드리지 않는다. T-045가 끝난 뒤에 이 작업이 마지막 파일을 옮기게 되면, 남은 README와 디렉터리를 이 PR에서 지우고 PR 설명 맨 위에 적는다.

## 결과

(끝낼 때 채운다)
