# 검사 서비스가 코드로 정한 것을 계약에 적고, 붙일 때 확인할 것

- 제안한 작업: T-044
- 필요한 역할: architect (계약의 글), backend-dev (T-045), qa-engineer (T-047, T-049), platform-dev (의존성)
- 고칠 경로: contracts/gateway/README.md, contracts/gateway/contract-decision.schema.json, services/gateway/contract-check/pyproject.toml, uv.lock

## 무엇이 왜 필요한가

검사 서비스(T-044)가 계약의 글만으로는 정해지지 않는 곳을 코드로 정했다. 전부는 `services/gateway/contract-check/README.md`의 "계약에 없는데 이 코드가 정한 것"에 있다. 계약이 원본이므로 맞으면 계약에 옮기고, 틀리면 코드를 고칠 작업을 만든다. PR 55의 검토가 넘긴 것이다.

계약에 적을 것:

- `lookups`는 조회를 **시작한** 횟수다. 계약과 스키마는 "실제로 부른 횟수"라고 한다. 원장에 닿지 못한 조회도 세므로 그동안에는 `tool.received`의 수보다 크다. 조회를 시작한 뒤 게이트웨이가 물음을 끊으면 판정 기록 없이 `tool.received`만 남는다. AC-06의 셈(`tool.received` = 허용된 감사 기록 + `lookups`의 합)이 맞는 것은 원장이 떠 있고 끊긴 물음이 없을 때다.
- 같은 키가 두 번 든 JSON 입력과 도구의 이름을 읽을 수 없는 `tools/call`은 **계약이 없는 도구여도** gRPC 오류로 답한다. 감사 기록에는 `guardrail check failed`로 남는데, 계약은 이 글을 "검사 서비스가 답하지 못했다(내려감, 오류, 10초 초과)"로 푼다. "읽을 수 없는 물음"도 여기에 든다고 한 줄 적는다. M1의 조회 도구 호출에도 걸린다.
- 검사 서비스는 시작할 때 설정 파일의 `require`가 하나이고 다섯 정규식이 글자까지 같은지 본다. 다르면 `CONTRACT_CHECK_GATEWAY_CONFIG`의 `config.invalid`다. 설정 파일에 눈에 보이지 않는 글자(Cc, Cf, Zl, Zp, Cs)가 있어도 같다. "검사 서비스의 실행"의 뜨지 않는 때에 더한다.
- 판정 기록 파일을 열 수 없으면 뜨지 않는다(`CONTRACT_DECISION_LOG_PATH`의 `config.invalid`).

T-045가 진짜 게이트웨이를 붙여 확인할 것:

- 게이트웨이가 보내는 `mcp_request`가 `params`의 객체이고 `name`이 글자열인지. 아니면 검사 서비스가 모든 도구 호출에 gRPC 오류로 답한다.
- 거부의 `code`(`PERMISSION_DENIED`)에서 감사 기록의 `error`와 부른 쪽이 받는 글이 계약대로인지.
- 게이트웨이가 `params`를 다시 써서 넘기는지(같은 키가 두 번 든 입력이 검사 서비스에 그대로 오는지), JSON-RPC 묶음 요청에도 요청마다 검사가 도는지, `X-Tool-Call-Id` 헤더가 둘일 때 `require`와 `metadata_context`가 같은 값을 보는지.
- 검사 서비스는 `mcp.policies.mcpAuthorization.rules`만 읽는다. 대상이 하나이고 대상에 `policies`가 없음은 설정 검사가 본다. 검사 서비스도 시작할 때 보게 할지 정한다.
- 판정 기록의 디렉터리가 먼저 있어야 뜬다. 받는 물음의 크기는 256KB다.

T-047, T-049가 알 것:

- 위의 `lookups` 셈.
- 원장 MCP 서버의 `request_budget_transfer`가 `inputSchema`에 없는 항목을 거부하는지. 받는다면 조항이 본 항목과 실행되는 항목이 다를 수 있다.

의존성:

- `services/gateway/contract-check/pyproject.toml`은 `httpx`를 적는데 코드는 `mcp`가 끌어오는 `httpx2`를 불러 쓴다(하네스와 같다). 쓰는 것을 적도록 고치려면 `uv.lock`이 바뀐다.

## 이것이 없으면

막히는 작업은 없다. T-045는 위의 확인 없이도 붙일 수 있지만, `mcp_request`의 꼴이 다르면 붙인 뒤 모든 도구 호출이 막힌 것으로 드러난다. 계약과 코드가 말하는 범위가 조금 다른 채로 남는다.
