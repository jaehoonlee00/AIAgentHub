# 도구 계약

MCP 서버 하나가 파일 하나다. `tools`의 각 항목은 MCP의 도구 정의(`name`, `description`, `inputSchema`, `outputSchema`, `annotations`)다.

- **MCP 서버**는 이 도구를 구현한다. 시험에서 서버가 알리는 도구의 이름과 입력 항목(이름, 형식, 필수 여부)이 여기와 같은지, 결과의 `structuredContent`가 `outputSchema`에 맞는지 검사한다.
- **하네스**는 이 파일에서 도구 정의를 읽어 모델에게 준다. 게이트웨이에 목록을 묻지 않는다(ADR-T004-03).
- 도구 이름은 서버가 달라도 겹치지 않게 짓는다.

## 공통 규칙

- 조회 도구는 `(부서, 비목, 분기)`가 정확히 일치하는 예산이 있을 때만 `found: true`다. 예산은 있고 지출이 없으면 `found: true`에 합계 0과 빈 목록이다.
- 자료가 없는 것은 오류가 아니다. `isError`는 세 가지 때만 쓴다. 입력이 형식에 맞지 않는다. DB에 닿지 못했다. 서버가 `outputSchema`에 맞는 결과를 만들지 못했다(M2부터. 아래 "값을 내지 못하는 때"). `inputSchema`는 지나지만 DB의 글이 될 수 없는 입력(NUL이 든 이름)은 첫째에, 15초를 넘긴 조회와 조회 중의 그 밖의 예외는 둘째에 든다.
- 오류 글에 받은 값, 접속 정보, SQL, 계산한 값을 넣지 않는다. `inputSchema`에 어긋난 입력의 글만 고정 문구가 아니다. 모델이 읽고 고칠 수 있게 어긋난 곳마다 항목의 이름과 스키마의 조건(빠진 항목, 쓸 수 있는 항목, 어긴 규칙)을 적는다. 지금의 도구 파일에서는 스키마에 있는 글만으로 만들어진다. 그 밖의 글은 모두 고정 문구다. `inputSchema`는 지나지만 DB의 글이 될 수 없는 입력, 둘째 때, 셋째 때가 그렇다.
- 금액은 원 단위 정수다. 계산은 도구가 끝낸다.
- 서버는 `tools/call`을 받으면 **입력을 검증하기 전에** `tool.received` 로그를 한 줄 남긴다(`contracts/common.md`). 도구 함수 안이 아니라 요청 처리 단계에서 남긴다. MCP SDK는 입력이 틀리면 함수를 부르지 않는다. 수용 기준은 이 줄을 세어 확인한다.
- 입력은 `inputSchema` 그대로 검증한다. 정의에 없는 항목이 있어도 `isError`로 거부한다.
- `inputSchema`의 `integer`는 JSON Schema대로 정수 값의 실수(`2026.0`, `2.026e3`)도 받는다. 서버는 그것을 같은 정수로 읽는다. 받은 글자를 다른 글에 그대로 이어 붙이지 않는다(`2026.0-Q3` 같은 분기가 생긴다).
- 같은 키가 두 번 든 JSON 요청은 **뒤의 값**으로 읽는다(`params`의 `name`, `arguments`, 그 안의 항목 모두). MCP SDK가 요청을 읽는 방식이다. 서버는 이런 요청을 스스로 거부하지 않는다. 검사 서비스는 같은 요청을 어느 값으로도 읽지 않고 막는다(`services/gateway/contract-check/README.md`). 두 서비스가 다르게 읽어도 되는 것은 **게이트웨이가 검사 서비스에 주는 요청과 서버에 넘기는 요청이 같은 읽기일 때**다. 그때는 겹친 키가 그대로 와서 검사 서비스가 막거나, 두 쪽이 같은 값으로 접힌 요청을 본다. 이 전제는 확인하지 않았다. 게이트웨이가 검사 서비스에는 다시 쓴 요청을 주고 서버에는 받은 글을 그대로 넘기거나 두 쪽에 다르게 접어 준다면, 조항이 본 값과 실행되는 값이 갈릴 수 있다. 진짜 게이트웨이에 두 값이 다른 겹친 키를 보내, 막히거나 검사 서비스가 본 값과 서버가 실행한 값이 같은지를 T-049가 본다. 겹친 키가 검사 서비스에 오지 않는다는 것만으로는 확인이 끝나지 않는다. 다르게 나오면 서버가 스스로 거부하게 한다(ADR-T059-01).
- JSON으로 읽히지 않는 요청(짝 없는 대리 문자 `\ud800`이 든 것 등)은 MCP SDK가 JSON-RPC의 Parse error로 끝낸다. `tools/call`로 읽히기 전이라 도구 호출로 세지 않고 `tool.received`도 남지 않는다.
- 도구의 일은 15초 안에 끝내거나 그 안에 `isError`로 돌려준다. 게이트웨이와 하네스의 제한보다 먼저 끝나야 한다(`contracts/common.md`의 "시간 제한").
- 접속은 Streamable HTTP이고 경로는 `/mcp`다. 진행 중인 호출의 상태를 서버에 두지 않는다.
- 시험용으로 응답을 미루는 기능은 환경 변수 `TEST_DELAY_TOOL`(도구 이름)과 `TEST_DELAY_SECONDS`로만 켠다. 로그를 남긴 뒤에 미룬다.

## 컨텍스트 패키지를 쓰는 도구

M2에서 더했다(T-042). 패키지의 형식과 이름을 푸는 규칙, 식의 계산은 `contracts/context/README.md`에 있다.

- 패키지의 정의로 값을 계산한 도구는 결과의 맨 위에 `context`(패키지의 id와 판)와 `definitions`(쓴 정의의 `id@해시`)를 돌려준다. 하네스는 `context.version`을 자기가 읽은 판과 견주고, 다르면 그 결과를 모델에게 주지 않는다(`contracts/harness/README.md`). 하네스는 이 두 항목을 스팬에 옮겨 적는다(`contracts/telemetry/`).
- 서버는 시작할 때 패키지를 읽는다(`CONTEXT_PACKAGES_DIR`, `CONTEXT_PACKAGE`). 읽지 못하거나 검사에 실패하면 뜨지 않는다. 도는 동안에는 다시 읽지 않는다.
- 서버는 자기가 쓰는 패키지(`CONTEXT_PACKAGE`)를 검사 명령보다 더 본다. 아래 가운데 하나라도 어기면 `context.invalid`(`problems`는 어긴 곳의 수)를 남기고 뜨지 않는다. 검사 명령(`make check`)은 이 가운데 일부만 본다. 그래서 패키지가 검사 명령을 지나고도 서버가 뜨지 않을 수 있다.
  - `bindings.json`의 `tool_outputs`가 가리키는 지표를 모두 갖는다(`contracts/context/README.md`의 규칙 8). 검사 명령은 하나라도 가진 패키지가 모두 갖는지만 보고, 하나도 없는 패키지는 지나게 둔다.
  - 그 지표의 단위가 모두 `krw`다. `get_budget_status`의 출력이 원 단위 정수라서다. 검사 명령은 보지 않는다.
  - 기초 지표의 `source`가 모두 `bindings.json`에서 `server`가 이 서버인 이름이다. 검사 명령은 `sources`에 있는 이름인지만 보고 어느 서버의 것인지는 보지 않는다. 지금의 `bindings.json`에는 다른 서버의 이름이 없다.
- 지표의 뜻과 식은 패키지에만 둔다. 도구의 설명, 출력 항목의 설명, 서버의 코드에 식을 적지 않는다. 서버의 코드에는 부서, 본부, 비목군의 이름이 없다.
- 원장에서 읽는 값은 `contracts/context/bindings.json`의 `sources`에 있는 이름뿐이다. 이름마다 읽는 SQL은 서버의 코드에 있고, 패키지의 글이나 모델이 보낸 글을 SQL에 이어 붙이지 않는다. 부서, 비목, 분기는 값으로만 넘긴다.
- 조회는 읽기 전용 역할(`ledger_reader`)로, 한 시점의 자료에서 한다. 여러 문장으로 읽으면 M1처럼 `REPEATABLE READ` 한 트랜잭션에 넣는다.

### 값을 내지 못하는 때

패키지의 식은 파일만 고쳐 바꿀 수 있어서, 식이 도구의 약속 밖의 값을 낼 수 있다. 서버는 `outputSchema`에 맞지 않는 `structuredContent`를 내보내지 않는다. 계산한 결과를 내보내기 전에 `outputSchema`와 견주고, 맞지 않으면 그 값을 버리고 `isError`로 끝낸다.

| 때 | 부른 쪽이 받는 것 | 서버의 로그 |
|---|---|---|
| 계산한 결과가 `outputSchema`에 맞지 않는다. 예: 편성이 음수가 되게 식을 바꾼 패키지 | `isError`. 값이 없는 고정 문구 | `tool.failed`(`error`)에 `tool`과 `error_type: OutputMismatch` |
| `get_budget_status`의 값을 내는 식이 0으로 나누게 된다 | `isError`. 값이 없는 고정 문구 | `tool.failed`(`error`)에 `tool`과 `error_type: NotComputable` |

- `get_budget_status`의 출력에는 `not_computable`의 자리가 없다. M1의 출력을 깨지 않으려고 자리를 더하지 않았다. `query_budget_metric`은 같은 때에 `status: not_computable`로 답하고 `isError`가 아니다.
- 지금의 패키지(`finance-budget`)와 합성 데이터에서는 둘 다 나지 않는다. 패키지를 고친 사람이 알아채게 하는 막이다. 하네스에게는 다른 `isError`와 같다. 글을 모델에게 그대로 돌려준다.
- **값의 크기에는 위쪽 한계가 없다**(ADR-T059-01). `value`와 `base`는 2^53을 넘을 수 있고 그때도 `ok`다. 서버와 검사 서비스는 JSON의 정수를 자리수대로 읽고(검사 서비스는 게이트웨이를 거치지 않고 서버에 묻는다), 하네스는 결과의 글을 고치지 않고 모델에게 준다. 수를 배정밀도 실수로 읽는 쪽에서는 값이 달라질 수 있다. 브라우저가 그렇고, 게이트웨이가 응답의 수를 다시 쓰는지는 확인하지 않았다. 원장에 합성 데이터만 있는 지금은 식을 고친 패키지로만 닿는다. 그런 값을 쓰게 되면 도구 파일의 `outputSchema`에 한계를 넣는다. 서버는 이미 `outputSchema` 밖의 결과를 내보내지 않으므로 코드는 그대로 따라온다.

### `query_budget_metric`

지표 하나를 조직, 비목, 기간의 범위로 조회한다(지점 D). 모델은 식이나 SQL을 보내지 않고 이름만 보낸다.

| `status` | 뜻 | 결과에 있는 것 |
|---|---|---|
| `ok` | 범위 안에 예산이 한 칸이라도 있다 | `metric`, `value`, `base`, `scope`, `definitions`. `group_by`를 주었으면 `breakdown` |
| `undefined` | 받은 이름 가운데 정의에 없는 것이 있다 | `message`, `undefined`(종류와 받은 이름). 금액 없음 |
| `not_found` | 이름은 모두 정의에 있는데 범위 안에 예산이 한 칸도 없다 | `message`, `metric`, `scope`, `definitions`. 금액 없음 |
| `not_computable` | 0으로 나누게 된다 | `message`, `metric`, `base`, `scope`, `definitions`. `value` 없음 |

어느 `status`에나 `context`가 있다. 상태마다 반드시 있는 항목의 원본은 도구 파일의 `outputSchema`다. 이 표와 다르면 도구 파일이 맞다.

- 네 `status`는 어느 것도 `isError`가 아니다. `isError`는 "공통 규칙"의 세 가지 때만 쓴다.
- `scope`는 정의가 가리킨 부서, 비목, 분기다. 그 조합 가운데 예산이 없는 칸은 `scope.missing`에 적고 합계에서 뺀다. 0원으로 더하지 않는다. 일부 칸만 있어도 `ok`다.
- 지표를 말("잔액")로 받았으면 `metric.via`에 그 말의 id를, `metric.ref`와 `metric.label`에 풀린 지표를 돌려준다.
- `base`는 범위 안 기초 값의 합계다. 기초 지표를 조회해도 있다.
- `breakdown.rows`는 부서나 비목이면 패키지의 `values`에 적힌 순서, 분기면 이른 순서다. 예산이 한 칸도 없는 값은 줄이 없다. 합계는 낼 수 있는데 어느 줄만 0으로 나누게 되면 `ok`이고 그 줄에만 `value`가 없다.
- `scope`의 부서와 비목은 이름이 묶음으로 풀렸으면 그 묶음의 `members`에 적힌 순서다. 분기는 기간의 `quarters`에 적힌 순서이고, 기간을 뺐으면 Q1부터다. 줄(`breakdown.rows`)의 순서와 다를 수 있다.
- `scope.missing`은 범위의 칸 가운데 예산이 없는 것 전부다. `not_found`면 범위의 칸이 모두 든다.
- `definitions`에는 풀린 지표, 그 식의 기초 지표, 거친 말, 쓴 묶음과 기간이 든다. 순서는 풀린 지표, 그 식의 기초 지표(식에 나온 순서), 거친 말, 조직의 묶음, 비목의 묶음, 기간이다. 같은 입력과 같은 패키지면 늘 같은 순서다.
- `undefined`의 결과에는 `message`, `undefined`, `context`만 넣는다. 받은 이름 가운데 풀린 것이 있어도 `metric`, `scope`, `definitions`를 넣지 않는다. 조회하지 않았으므로 "풀린 범위"라고 내놓을 것이 없다.
- `not_computable`의 결과에는 `group_by`를 주었어도 `breakdown`을 넣지 않는다.
- 위 두 줄은 서버가 넣지 않는다는 약속이다. 도구 파일의 `outputSchema`는 그 항목이 있어도 받는다. 읽는 쪽은 그 항목이 없다고 보고 쓴다.
- 입력의 이름은 50자까지라 `undefined`의 `name`에 그대로 돌려준다. 그 밖의 오류 글에는 M1처럼 받은 값을 되돌려 적지 않는다. `name`은 보낸 쪽이 지은 글이다. NUL, 줄 바꿈, 폭 없는 글자도 그대로 든다. 이 값을 로그나 화면에 옮기는 쪽은 믿지 않는 글로 다룬다. 로그에는 JSON의 값으로만 넣고, 줄이나 키를 만드는 데 쓰지 않는다.

### M1의 도구

| 도구 | M2에서 | 이유 |
|---|---|---|
| `get_budget_status` | 다섯 값을 `bindings.json`의 `tool_outputs`가 가리키는 지표로, 패키지의 식으로 계산한다. `found`가 `true`면 `context`와 `definitions`를 돌려준다. 입력은 그대로다. 부서, 비목, 분기는 M1처럼 원장의 칸과 글자 그대로 견준다 | 가용 잔액과 초과 집행액의 식이 코드와 도구 설명에도 있었다. 이제 패키지에만 있다 |
| `list_expenses` | 그대로 | 지출 건을 늘어놓고 출장별로 더한 것이다. 지표가 아니다 |
| `check_expense_policy` | 그대로 | 규정 초과액의 계산은 건마다의 규칙이라 식의 문법 밖이다. 패키지에는 뜻풀이만 둔다(`prd-m2.md` 4.3절) |
| `request_budget_transfer` | 그대로. 기록만 남기는 모의 도구다 | 행동 계약은 서버가 아니라 도구 경계가 본다(`contracts/gateway/README.md`) |

- `get_budget_status`의 `available`은 말(`term.balance`)이 아니라 지표 `available_balance`에 묶여 있다. "잔액"의 뜻을 바꿔도 이 값은 바뀌지 않는다. 지표의 식을 바꾸면 바뀐다.
- `get_budget_status`는 이름을 패키지로 풀지 않는다. 패키지의 축에 없는 부서나 비목이어도 원장에 그 칸이 있으면 답한다. 본부나 비목군의 이름은 원장의 칸이 아니라서 `found: false`다. 묶은 이름으로 묻는 것은 `query_budget_metric`의 일이다.
- `get_budget_status`의 `definitions`는 `tool_outputs`에 적힌 순서의 지표와, 지표마다 그 뒤에 그 식의 기초 지표다. 한 번 든 정의는 다시 넣지 않는다.
