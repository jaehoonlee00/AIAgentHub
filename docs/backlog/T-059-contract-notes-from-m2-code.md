---
id: T-059
title: M2 구현에서 코드가 먼저 정한 것을 계약에 옮기기 (시맨틱 조회, 하네스의 견주기와 스팬)
role: architect
status: done
phase: 4
milestone: M2
depends_on: []
owns: [contracts/tools/README.md, contracts/harness/README.md, contracts/telemetry/README.md, contracts/common.md, contracts/context/README.md, docs/architecture/m2.md, docs/decisions/ADR-T057-02-context-check-decided-by-code.md, docs/backlog/inbox/]
---

## 목표

M2 구현 중에 계약의 글로 정해지지 않아 코드가 먼저 정한 것을 계약에 옮길지 정하고 적는다. 조정자가 번호를 붙여 맡겼다. 종단 시험(T-047~T-049)과 M2 검증(T-053)이 계약만 읽고 판정하므로 그 전에 글이 있어야 한다.

- `docs/backlog/inbox/T-042-semantic-query-contract-notes.md`: 원장 MCP 서버의 시맨틱 조회가 정한 것.
- PR 57(T-043)의 검토 댓글: 스팬의 경계값, 판을 견주는 범위, 파이썬이 읽지 못하는 JSON에 든 `context`를 견주지 않고 지나가는 것을 닫을지.
- `docs/architecture/m2.md`에 남은 옛 경로 `contracts/pending/tools/`.
- T-058(PR 56)이 병합되며 남긴 제안 둘(`docs/backlog/inbox/T-058-adr-t057-02-closing-note.md`, `T-058-context-internal-error-kind-in-service-logs.md`). 조정자가 도중에 더했다.

## 산출물

- 항목마다 계약에 옮길지, 코드를 고칠지를 정해 계약과 ADR에 적는다.
- 코드를 고쳐야 하는 결정은 역할과 `owns`를 갖춘 작업 파일로 만든다. M2 검증(T-053) 전에 끝나야 하면 `depends_on`을 맞춘다.
- 처리한 제안 파일을 지운다.

## 완료 기준

- 수용 기준의 뜻과 범위를 바꾸지 않는다. 바꿔야 하면 멈추고 사람에게 묻는다.
- 다른 스레드가 쓰는 경로를 건드리지 않는다. T-045(`services/gateway/`, `contracts/gateway/`, `contracts/pending/`, `infra/`, `.env.example`). T-058은 이 작업 도중에 병합돼 `contracts/context/README.md`가 풀렸다.
- `make check`가 통과한다. `code-reviewer`, `architect`(작성자와 다른 서브에이전트), `security-reviewer` 검토를 받았다.

## 결과

- 날짜: 2026-12-29
- 브랜치: `claude/project-thread-p0si56` (프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다)

**정한 것** (`docs/decisions/ADR-T059-01-semantic-query-and-harness-decided-by-code.md`)

- T-042와 T-043의 코드가 정한 것은 모두 코드대로 계약에 옮겼다. 그 가운데 코드를 고쳐야 하는 결정은 나오지 않았다.
- T-058의 제안에서 코드를 고칠 결정이 하나 나왔다. 패키지를 읽다 난 예상 밖의 예외의 종류를 `context.invalid`의 `error_type`으로 남긴다. 계약에 먼저 적고 코드는 T-061로 만들었다.
- 검사 명령이 출력의 글자를 바꿔 찍는 기준(`str.isprintable()`)은 그대로 둔다. 터미널을 지키는 것이 목적이라 규칙 1의 표와 맞출 까닭이 없다.
- `isError`를 쓰는 때를 둘에서 셋으로 넓혔다. 셋째는 "서버가 `outputSchema`에 맞는 결과를 만들지 못했다"이고, 제안의 "오류로 끝나는 경우 둘"(`OutputMismatch`, `get_budget_status`의 `NotComputable`)이 여기에 든다.
- 값의 크기에 한계를 두지 않는다. 알려진 한계로 적었다. 넘으려면 식을 고친 패키지가 병합돼야 하고, 한계를 넣으려면 도구 파일과 사본 둘을 고쳐야 하는데 M2의 수용 기준이 기대지 않는다.
- 읽히지 않는 JSON에 든 `context`를 견주지 않고 지나가는 길은 닫지 않는다. 견주기는 판이 어긋난 것을 알아채는 장치이고, 거짓말하는 도구는 닫아도 막지 못한다.
- 같은 키가 두 번 든 입력을 검사 서비스는 거부하고 원장 MCP 서버는 뒤의 값으로 읽는 것을 그대로 둔다. 게이트웨이가 두 쪽에 같은 읽기를 넘긴다는 전제에서만 안전하고, 그 전제는 확인하지 않았다. T-049의 확인에서 깨지면 서버가 거부하게 하는 쪽으로 다시 정한다.
- 연도는 정수 값의 실수(`2026.0`)도 같은 해로 읽는다.

**한 일**

- `contracts/tools/README.md`: "공통 규칙"에 `isError`의 세 가지 때, `integer` 입력, 같은 키가 두 번 든 요청, 읽히지 않는 요청을 적었다. "컨텍스트 패키지를 쓰는 도구"에 서버가 자기 패키지를 더 보는 셋과 새 절 "값을 내지 못하는 때"(값의 크기의 한계 포함)를 넣었다. `query_budget_metric`에 `scope`와 `definitions`의 순서, `scope.missing`의 범위, `undefined`와 `not_computable`에 넣지 않는 항목, `undefined`의 `name`을 다루는 법을 적었다. `get_budget_status`가 이름을 패키지로 풀지 않는다는 것과 `definitions`의 순서를 적었다.
- `contracts/harness/README.md`: "컨텍스트 패키지"에 견주는 범위(성공한 결과만), 꼴이 틀린 것도 `context_mismatch`라는 것, 견주지 않고 지나가는 것과 그 길을 닫지 않는 까닭, `tool.context_mismatch` 로그를 적었다.
- `contracts/telemetry/README.md`: "값이 비는 때"의 표를 넣었다. 속성이 없는 것과 `[]`의 뜻을 갈랐다.
- `contracts/common.md`: `CONTEXT_PACKAGES_DIR`의 빈 글과 `CONTEXT_PACKAGE`가 없을 때의 순서를 적었다.
- `docs/architecture/m2.md`: 9절의 "옮긴다" 셋을 옮긴 뒤의 글로, 10절의 옛 경로와 같은 키가 두 번 든 입력의 줄을 고쳤다. `contracts/pending/gateway/`를 가리키는 글은 T-045가 옮기기 전이라 그대로다.
- `contracts/context/README.md`: "읽는 때"에 `error_type`을 적었다. 코드가 따라올 때까지 없다고 함께 적었다.
- `docs/decisions/ADR-T057-02-context-check-decided-by-code.md`: "따를 것"에 T-058로 코드가 계약과 같아졌다는 줄을 더했다.
- 제안 파일 셋을 지웠다(T-042의 하나, T-058의 둘).

**규칙 8에는 더하지 않았다.** 서버가 자기 패키지를 더 보는 것은 `contracts/tools/README.md`에 적었다. `contracts/context/README.md`의 규칙 8에는 이미 "원장 MCP 서버는 여기에 더해"가 있어 어긋나지 않는다.

**PR 57의 제안 가운데 여기서 하지 않은 것**

- `tests/conftest.py`의 `contracts/pending/tools`로 물러나는 길 지우기와 "줄 없음"의 시험: 코드라서 `docs/backlog/T-060-harness-test-cleanup.md`로 만들었다.
- `context`가 없는 정의가 `query_budget_metric`을 쓰면 실행 전에 `agent_definition_invalid`로 잡기: 하지 않는다. `context`가 없는 에이전트는 M1과 똑같이 돈다는 것이 계약이고(`contracts/harness/README.md` "컨텍스트 패키지" 2), 기준선 구성(AC-M2-15)이 그렇게 돈다.
- `metric`과 `scope`의 꼴을 보고 옮기기: 하지 않는다. 읽는 쪽이 읽히지 않으면 없는 것으로 다룬다고 계약에 적었다.

**검증**

- `make check` 통과. 요약 줄은 `1047 passed, 1 skipped, 236 deselected`. 키트 구조 검사는 작업 61, ADR 33.
- 계약에 적은 동작은 코드를 읽어 맞췄다(`services/mcp-servers/expense-ledger/src/expense_ledger/`의 `server.py`, `context.py`, `config.py`, `metrics.py`, `services/harness/src/aiagenthub_harness/`의 `context.py`, `middleware.py`, `settings.py`). 서버나 하네스를 띄워 다시 돌려 보지는 않았다. 문서만 고쳤다.

**확인하지 못한 것**

- 게이트웨이가 도구 응답의 수를 다시 쓰는지(2^53을 넘는 값이 하네스에 그대로 오는지). 한계로만 적었다.
- 게이트웨이가 같은 키가 두 번 든 요청을 그대로 넘기는지, 다시 써서 넘기는지, 검사 서비스와 MCP 서버에 같은 읽기를 넘기는지. T-049가 서버가 실행한 값까지 본다(그 작업 파일의 "산출물"에 있다).

**새로 생긴 일**

- `docs/backlog/T-060-harness-test-cleanup.md`(`backend-dev`). T-053이 기다리지 않는다.
- `docs/backlog/T-061-context-error-type-in-service-logs.md`(`backend-dev`). `services/gateway/`가 T-045와, `services/harness/`가 T-060과 겹쳐 둘 뒤에 돈다. T-053이 기다리지 않는다. 수용 기준이 이 항목에 기대지 않는다.
- `docs/backlog/inbox/T-059-duplicate-key-check-needs-visible-value.md`(`qa-engineer`, T-049). 겹친 키의 확인에서 서버가 실행한 값을 볼 방법.
- `contracts/gateway/`에 제안할 것은 새로 나오지 않았다. 같은 키가 두 번 든 입력을 검사 서비스가 거부하는 것을 계약에 적는 일은 이미 `docs/backlog/inbox/T-044-contract-check-followups.md`에 있다.
- T-053의 `depends_on`은 고칠 것이 없다.

**작업 번호.** T-059는 조정자가 "비어 있는 다음 번호"로 만들라고 했다. T-060과 T-061은 조정자가 "코드를 바꿔야 하는 결정은 역할과 `owns`를 갖춘 작업 파일로 만들라"고 해서 이어지는 번호로 만들었다. 번호를 기획자가 붙인다는 `docs/03-workflow.md`의 규칙에서 벗어난 것은 조정자의 지시에 따른 것이다.

**첫 검토(커밋 f500f55)에서 고친 것.** 셋 모두 "수정 필요"였다.

- `code-reviewer`와 `architect`의 막는 지적: "오류 글은 고정 문구다"가 입력 오류에서 코드와 달랐다. `inputSchema`에 어긋난 입력의 글은 항목의 이름과 스키마의 조건을 적고, 그 밖의 글은 고정 문구라고 갈라 적었다.
- `security-reviewer`의 막는 지적: 같은 키가 두 번 든 입력에서 "어느 쪽이든 갈리지 않는다"는 게이트웨이가 두 쪽에 같은 읽기를 넘긴다는 전제에서만 참이었다. 전제와 확인하지 않았음을 계약, ADR, `m2.md`에 적고, 깨지면 결정을 다시 연다고 남겼다.
- 반영한 제안: 검사 명령이 서버의 세 검사 가운데 무엇을 보는지, NUL과 시간 초과가 어느 때에 드는지, `error_types`(목록)를 `error_type`(하나)으로, "값이 비는 때"의 표에 읽히지 않는 결과와 그 한계, T-061의 완료 기준(`architect` 검토, 식별자 꼴의 시험, `\ud800` 요청의 시험).

**두 번째 검토(커밋 2380b06)에서 고친 것.** `architect`와 `security-reviewer`는 "병합 가능", `code-reviewer`는 "수정 필요"였다. NUL이 든 입력을 첫째 때에 넣고서 첫째 때의 글이 고정 문구가 아니라고 적어 코드와 어긋났다. 고정 문구가 아닌 것을 `inputSchema`에 어긋난 입력의 글로 좁혔다. `security-reviewer`의 제안(T-049가 서버가 실행한 값을 볼 방법)은 `docs/backlog/inbox/T-059-duplicate-key-check-needs-visible-value.md`로 남겼다.

**사람 결정이 필요한 것.** 없다. 수용 기준과 범위를 바꾸지 않았다.
