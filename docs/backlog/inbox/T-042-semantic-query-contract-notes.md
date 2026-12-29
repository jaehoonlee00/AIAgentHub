# 도구 계약에 T-042가 코드로 정한 것 적기

- 제안한 작업: T-042
- 필요한 역할: architect
- 고칠 경로: contracts/tools/README.md, contracts/context/README.md

## 무엇이 왜 필요한가

원장 MCP 서버에 시맨틱 조회를 넣으면서 계약의 글만으로는 정해지지 않는 곳을 코드가 정했다. 계약이 원본이므로 맞으면 계약에 옮기고, 틀리면 코드를 고칠 작업을 만든다.

- 서버는 `CONTEXT_PACKAGE`의 패키지에서 `tool_outputs`가 가리키는 지표의 단위가 `krw`가 아니면 `context.invalid`로 뜨지 않는다. `get_budget_status`의 출력이 원 단위 정수라서다. 검사 명령(규칙 8)은 이것을 보지 않는다.
- 서버는 `CONTEXT_PACKAGE`의 패키지에서 기초 지표의 `source`가 `bindings.json`에서 다른 서버의 자료를 가리켜도 `context.invalid`로 뜨지 않는다. 지금의 `bindings.json`에는 그런 이름이 없다.
- 패키지의 식으로 낸 결과가 도구의 `outputSchema`에 맞지 않으면(예: 편성을 음수가 나오는 식으로 바꾼 패키지) 그 값을 돌려주지 않고 `isError`로 끝낸다. `tool.failed`에 `error_type: OutputMismatch`가 남는다. `get_budget_status`의 식이 0으로 나누게 될 때도 `isError`이고 `error_type: NotComputable`이 남는다. 이 도구의 출력에는 `not_computable`의 자리가 없다.
- `year`는 `inputSchema`의 `integer`가 받는 `2026.0` 같은 정수 값의 실수도 같은 해로 읽는다.
- 값의 크기에 위쪽 한계가 없다. 식을 고친 패키지로는 2^53을 넘는 `value`가 `ok`로 나갈 수 있고, JSON의 수를 배정밀도로 읽는 쪽에서는 값이 달라진다. 조항의 금액은 2^53 미만으로 묶여 있는데 그 조항이 견주는 이 값은 묶여 있지 않다(`security-reviewer`의 제안). `outputSchema`에 한계를 둘지는 계약이 정한다.
- `undefined`의 `name`은 계약대로 받은 글 그대로라 NUL, 줄 바꿈, 폭 없는 글자도 그대로 나간다. 하네스(T-043)와 검사 서비스(T-044)가 이 항목을 스팬이나 로그에 옮길 때는 신뢰하지 않는 글로 다룬다(`security-reviewer`의 제안).
- `status: undefined`의 결과에는 `message`, `undefined`, `context`만 넣는다. 풀린 이름이 있어도 `metric`, `scope`, `definitions`를 넣지 않는다. 스키마는 넣어도 받는다.
- `not_computable`에는 `group_by`를 주었어도 `breakdown`을 넣지 않는다. 스키마는 넣어도 받는다. 합계는 나눌 수 있고 어느 줄만 나눌 수 없으면 `ok`이고 그 줄에만 `value`가 없다.
- `not_found`의 `scope.missing`에는 범위의 칸이 모두 든다.
- `definitions`의 순서는 풀린 지표, 그 식의 기초 지표(식에 나온 순서), 거친 말, 조직의 묶음, 비목의 묶음, 기간이다. `get_budget_status`는 `tool_outputs`에 적힌 순서의 지표와 그 기초 지표다.
- `scope`의 부서와 비목은 묶음의 `members`에 적힌 순서, 분기는 기간의 `quarters`에 적힌 순서다. 줄(`breakdown.rows`)만 계약대로 `values`의 순서와 이른 분기의 순서다.
- 같은 키가 두 번 든 JSON 입력은 **뒤의 값**으로 읽는다(`name`, `arguments`, 그 안의 항목 모두). 시험이 고정한다. 검사 서비스(T-044)가 게이트웨이에서 받는 값과 같은지는 T-044의 "결과"와 맞춘다.
- 짝 없는 대리 문자(`\ud800`)가 든 요청은 MCP SDK가 JSON-RPC의 Parse error로 끝낸다. 도구 호출로 세지 않아 `tool.received`가 남지 않는다.
- `CONTEXT_PACKAGES_DIR`를 빈 글로 주면 기본값(`packages/context`)이다. `CONTEXT_PACKAGE`가 없으면 디렉터리를 읽기 전에 `config.invalid`로 끝나서, 이때는 틀린 패키지의 `context.invalid`가 함께 남지 않는다.
- `get_budget_status`의 부서, 비목, 분기는 M1처럼 원장의 칸과 글자 그대로 견준다. 패키지의 축에 없는 부서의 칸도 원장에 있으면 답한다.

## 이것이 없으면

막히는 작업은 없다. 하네스(T-043)와 검사 서비스(T-044)는 도구 파일의 `outputSchema`만으로 읽을 수 있다. 계약과 코드가 말하는 범위가 조금 다른 채로 남는다.
