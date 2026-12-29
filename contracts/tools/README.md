# 도구 계약

MCP 서버 하나가 파일 하나다. `tools`의 각 항목은 MCP의 도구 정의(`name`, `description`, `inputSchema`, `outputSchema`, `annotations`)다.

- **MCP 서버**는 이 도구를 구현한다. 시험에서 서버가 알리는 도구의 이름과 입력 항목(이름, 형식, 필수 여부)이 여기와 같은지, 결과의 `structuredContent`가 `outputSchema`에 맞는지 검사한다.
- **하네스**는 이 파일에서 도구 정의를 읽어 모델에게 준다. 게이트웨이에 목록을 묻지 않는다(ADR-T004-03).
- 도구 이름은 서버가 달라도 겹치지 않게 짓는다.

## 공통 규칙

- 조회 도구는 `(부서, 비목, 분기)`가 정확히 일치하는 예산이 있을 때만 `found: true`다. 예산은 있고 지출이 없으면 `found: true`에 합계 0과 빈 목록이다.
- 자료가 없는 것은 오류가 아니다. `isError`는 입력이 형식에 맞지 않거나 DB에 닿지 못한 때만 쓴다. 오류 글에 접속 정보나 SQL을 넣지 않는다.
- 금액은 원 단위 정수다. 계산은 도구가 끝낸다.
- 서버는 `tools/call`을 받으면 **입력을 검증하기 전에** `tool.received` 로그를 한 줄 남긴다(`contracts/common.md`). 도구 함수 안이 아니라 요청 처리 단계에서 남긴다. MCP SDK는 입력이 틀리면 함수를 부르지 않는다. 수용 기준은 이 줄을 세어 확인한다.
- 입력은 `inputSchema` 그대로 검증한다. 정의에 없는 항목이 있어도 `isError`로 거부한다.
- 도구의 일은 15초 안에 끝내거나 그 안에 `isError`로 돌려준다. 게이트웨이와 하네스의 제한보다 먼저 끝나야 한다(`contracts/common.md`의 "시간 제한").
- 접속은 Streamable HTTP이고 경로는 `/mcp`다. 진행 중인 호출의 상태를 서버에 두지 않는다.
- 시험용으로 응답을 미루는 기능은 환경 변수 `TEST_DELAY_TOOL`(도구 이름)과 `TEST_DELAY_SECONDS`로만 켠다. 로그를 남긴 뒤에 미룬다.

## 컨텍스트 패키지를 쓰는 도구

M2에서 더한다. 아래는 `contracts/pending/tools/expense-ledger.json`이 이 디렉터리로 옮겨진 뒤의 약속이다. 패키지의 형식과 이름을 푸는 규칙, 식의 계산은 `contracts/context/README.md`에 있다.

- 패키지의 정의로 값을 계산한 도구는 결과의 맨 위에 `context`(패키지의 id와 판)와 `definitions`(쓴 정의의 `id@해시`)를 돌려준다. 하네스는 `context.version`을 자기가 읽은 판과 견주고, 다르면 그 결과를 모델에게 주지 않는다(`contracts/harness/README.md`). 하네스는 이 두 항목을 스팬에 옮겨 적는다(`contracts/telemetry/`).
- 서버는 시작할 때 패키지를 읽는다(`CONTEXT_PACKAGES_DIR`, `CONTEXT_PACKAGE`). 읽지 못하거나 검사에 실패하면 뜨지 않는다. 도는 동안에는 다시 읽지 않는다.
- 지표의 뜻과 식은 패키지에만 둔다. 도구의 설명, 출력 항목의 설명, 서버의 코드에 식을 적지 않는다. 서버의 코드에는 부서, 본부, 비목군의 이름이 없다.
- 원장에서 읽는 값은 `contracts/context/bindings.json`의 `sources`에 있는 이름뿐이다. 이름마다 읽는 SQL은 서버의 코드에 있고, 패키지의 글이나 모델이 보낸 글을 SQL에 이어 붙이지 않는다. 부서, 비목, 분기는 값으로만 넘긴다.
- 조회는 읽기 전용 역할(`ledger_reader`)로, 한 시점의 자료에서 한다. 여러 문장으로 읽으면 M1처럼 `REPEATABLE READ` 한 트랜잭션에 넣는다.

### `query_budget_metric`

지표 하나를 조직, 비목, 기간의 범위로 조회한다(지점 D). 모델은 식이나 SQL을 보내지 않고 이름만 보낸다.

| `status` | 뜻 | 결과에 있는 것 |
|---|---|---|
| `ok` | 범위 안에 예산이 한 칸이라도 있다 | `metric`, `value`, `base`, `scope`, `definitions`. `group_by`를 주었으면 `breakdown` |
| `undefined` | 받은 이름 가운데 정의에 없는 것이 있다 | `message`, `undefined`(종류와 받은 이름). 금액 없음 |
| `not_found` | 이름은 모두 정의에 있는데 범위 안에 예산이 한 칸도 없다 | `message`, `metric`, `scope`, `definitions`. 금액 없음 |
| `not_computable` | 0으로 나누게 된다 | `message`, `metric`, `base`, `scope`, `definitions`. `value` 없음 |

어느 `status`에나 `context`가 있다. 상태마다 반드시 있는 항목의 원본은 도구 파일의 `outputSchema`다. 이 표와 다르면 도구 파일이 맞다.

- 어느 것도 `isError`가 아니다. `isError`는 M1처럼 입력이 형식에 맞지 않거나 DB에 닿지 못한 때만 쓴다.
- `scope`는 정의가 가리킨 부서, 비목, 분기다. 그 조합 가운데 예산이 없는 칸은 `scope.missing`에 적고 합계에서 뺀다. 0원으로 더하지 않는다. 일부 칸만 있어도 `ok`다.
- 지표를 말("잔액")로 받았으면 `metric.via`에 그 말의 id를, `metric.ref`와 `metric.label`에 풀린 지표를 돌려준다.
- `base`는 범위 안 기초 값의 합계다. 기초 지표를 조회해도 있다.
- `breakdown.rows`는 부서나 비목이면 패키지의 `values`에 적힌 순서, 분기면 이른 순서다. 예산이 한 칸도 없는 값은 줄이 없다.
- `definitions`에는 풀린 지표, 그 식의 기초 지표, 거친 말, 쓴 묶음과 기간이 든다.
- 입력의 이름은 50자까지라 `undefined`의 `name`에 그대로 돌려준다. 그 밖의 오류 글에는 M1처럼 받은 값을 되돌려 적지 않는다.

### M1의 도구

| 도구 | M2에서 | 이유 |
|---|---|---|
| `get_budget_status` | 다섯 값을 `bindings.json`의 `tool_outputs`가 가리키는 지표로, 패키지의 식으로 계산한다. `found`가 `true`면 `context`와 `definitions`를 돌려준다. 입력은 그대로다 | 가용 잔액과 초과 집행액의 식이 코드와 도구 설명에도 있었다. 이제 패키지에만 있다 |
| `list_expenses` | 그대로 | 지출 건을 늘어놓고 출장별로 더한 것이다. 지표가 아니다 |
| `check_expense_policy` | 그대로 | 규정 초과액의 계산은 건마다의 규칙이라 식의 문법 밖이다. 패키지에는 뜻풀이만 둔다(`prd-m2.md` 4.3절) |
| `request_budget_transfer` | 그대로. 기록만 남기는 모의 도구다 | 행동 계약은 서버가 아니라 도구 경계가 본다(`contracts/gateway/README.md`) |

- `get_budget_status`의 `available`은 말(`term.balance`)이 아니라 지표 `available_balance`에 묶여 있다. "잔액"의 뜻을 바꿔도 이 값은 바뀌지 않는다. 지표의 식을 바꾸면 바뀐다.
