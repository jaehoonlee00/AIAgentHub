---
id: T-027
title: 도구 호출의 시간 제한을 게이트웨이까지 맞추기
role: architect
status: done
phase: 6
milestone: M1
depends_on: [T-021]
owns: [contracts/gateway/, contracts/common.md, services/gateway/]
---

## 목표

agentgateway 1.8.1은 MCP 서버의 응답을 10초까지만 기다린다. 우리 설정과 계약에는 이 값이 없어서, 하네스의 `TOOL_TIMEOUT_SECONDS`(기본 60초)가 듣지 않는다(`docs/prd/m1-verification.md`의 "찾은 것"). 원장의 조회 제한(15초)도 10초보다 길어 듣지 않을 것으로 본다. 세 제한의 크기 순서를 계약에 정하고 게이트웨이 설정을 거기에 맞춘다.

## 산출물

- 게이트웨이가 MCP 서버를 기다리는 시간을 설정으로 정할 수 있는지 실제 agentgateway로 확인한 결과. 방법은 T-021에서 확인하지 않았다.
- `contracts/common.md`와 `contracts/gateway/README.md`에 세 제한의 값과 순서(도구 < 게이트웨이 < 하네스), 게이트웨이가 끊었을 때 감사 기록과 하네스에 보이는 모습.
- `contracts/gateway/reference-config.yaml`과 `services/gateway/`의 두 설정에 그 값. 설정 검사가 이 값도 본다.
- 정한 제한 바로 아래의 지연은 성공하고 위의 지연은 실패하는 `integration` 시험.

## 완료 기준

- 위의 시험이 실제 agentgateway로 통과한다. 제한을 넘긴 호출의 감사 기록이 `contracts/gateway/README.md`의 "읽기" 표대로 읽힌다.
- 설정으로 바꿀 수 없으면 그렇게 적고, 10초를 계약의 값으로 삼아 `TOOL_TIMEOUT_SECONDS`와 원장의 조회 제한을 그 아래로 맞추는 제안을 `docs/backlog/inbox/`에 낸다. 게이트웨이를 고쳐 쓰거나 다른 것으로 바꾸지 않는다.
- `architect`(작성자와 다른 맥락)와 `security-reviewer`의 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- **계약과 설정을 한 PR에 담는다.** `services/gateway/check_config.py`가 두 설정을 기준 설정과 비교하므로, 기준 설정만 고친 PR은 `make check`를 통과하지 못한다. `docs/03-workflow.md`의 "계약 먼저"에서 DB의 표 정의를 예외로 둔 것과 같은 이유다.
- T-021이 본 것: `list_expenses`를 45초 미루고 부르면 10.0초에 실패하고, 감사 기록에 `reason: MCP`, `error: mcp: failed to send message: http upstream error: http request failed: upstream call timeout`, `duration: 10001ms`가 남는다. "읽기" 표로는 "그 밖의 `reason`: 허용, 실패"다.
- 설정, 설정 검사, 시험은 `services/gateway/`(기본 담당 `backend-dev`)에 있지만 한 PR이어야 해서 값과 순서를 정하는 `architect`가 함께 맡는다. `contracts/common.md`와 `contracts/gateway/README.md`의 글만 먼저 병합하는 것은 막지 않는다.
- 원장의 조회 제한이 듣지 않는다는 것은 추론이다. `TEST_DELAY_*`의 지연은 그 제한 밖에서 돌아 이 지연으로는 시험할 수 없다.
- `evals/demo/delay.yaml`의 9초는 지금의 10초에 맞춘 값이다. 제한을 10초보다 줄이지 않으면 고칠 것이 없다. 줄여야 하면 `inbox/`에 제안한다.
- M1의 도구는 0.1초 안에 끝나 지금 막히는 작업은 없다. 쓰기 도구는 실행됐는데 실패로 전해질 수 있으므로, **쓰기 도구를 여는 작업보다 앞서야 한다.**
- T-021의 제안(`inbox/T-021-gateway-upstream-timeout.md`)을 옮긴 것이다.

## 결과

게이트웨이가 MCP 서버를 기다리는 시간은 설정으로 바꿀 수 있다. 세 제한을 도구 15초 < 게이트웨이 25초씩 두 구간(합쳐 50초까지) < 하네스 60초로 정하고 계약, 기준 설정, 두 설정, 설정 검사, 시험에 넣었다. 결정과 버린 대안은 `docs/decisions/ADR-T027-01-tool-timeout-order.md`에 있다.

### 실제 agentgateway 1.8.1로 확인한 것

- 설정 `mcp.policies.timeout`의 `backendRequestTimeout`이 응답 헤더까지의 제한이다. 값이 없으면 10초다. 4초와 15초로 두면 그때 끊긴다. 대상의 `policies.http.requestTimeout`도 같은 일을 한다. `timeout.requestTimeout`만으로는 10초를 늘리지 못한다.
- 헤더를 받은 뒤에는 `responseIdleTimeout`만 듣는다. 값이 없으면 끝없이 기다린다. 이 값은 헤더부터 첫 MCP 메시지까지와 메시지 사이를 잰다. SSE의 핑은 세지 않고, 알림 같은 MCP 메시지는 센다.
- 호출 전체에 거는 값은 없다. 그래서 게이트웨이의 제한은 두 구간이고, 구간이 바뀌는 때는 서버가 헤더를 보내는 때다.
- 파이썬 `mcp` SDK 2.4.1의 서버는 하네스가 쓰는 연결 방식(프로토콜 `2026-07-28`)에서 첫 핑(15초)이나 결과와 함께 헤더를 보낸다. 옛 방식에서는 바로 보낸다. T-021이 본 10초는 첫 핑보다 먼저 헤더의 제한에 걸린 것이다. 옛 방식이었다면 10초에 끊기지 않고 60초까지 갔다.
- 게이트웨이가 끊으면 SDK의 서버는 돌던 도구를 취소한다.

### 전체를 띄워 확인한 것

가짜 모델로 `make up`을 띄우고 실제 원장, 게이트웨이, 하네스로 질문 하나를 돌렸다.

| 한 것 | 결과 |
|---|---|
| `list_expenses`를 35초 미룸 | 35.0초에 성공. 고치기 전에는 10초에 실패했다 |
| `list_expenses`를 45초 미룸 | 40.0초에 `call_failed`. 감사 기록은 `error: response body failed: response idle timeout`, `http.status: 200`, `duration: 40003ms`. 에이전트의 실행은 그 도구를 실패로 받고 답까지 갔다 |
| `ledger.expenses`를 20초 잠금 (지연 없음) | 원장이 15.0초에 `isError`로 "지출 원장을 조회하지 못했다"를 돌려줬다. 감사 기록은 `audit.is_error: true`. 원장의 조회 제한이 이제 듣는다 |

### 시험

- `services/gateway/tests/test_gateway.py`의 `test_upstream_wait_is_limited`: 운영 설정 그대로 띄운 게이트웨이에 여덟 호출을 함께 보낸다. 헤더 전의 지연과 헤더 뒤의 지연이 22초면 성공하고 28초면 25초에 끊긴다. SDK의 서버는 새 방식에서 37초면 성공하고 43초면 40초에 끊기며, 옛 방식에서 22초면 성공하고 28초면 25초에 끊긴다. 끊긴 호출의 감사 기록을 "읽기" 표로 읽는다. 40초쯤 걸린다.
- `services/gateway/tests/test_check_config.py`: 두 값이 `25s`가 아니거나 없으면 실패한다. `timeout`에 다른 키를 더하거나 대상에 `policies`를 두어도 실패한다. 기준 설정까지 함께 바꿔도 잡는다.
- `make check` 322개, `make check-integration` 151개 통과. `make e2e`의 결과는 PR의 댓글에 있다.

### 작업 파일과 달라진 것

- 작업 파일은 "게이트웨이가 MCP 서버를 기다리는 시간"을 값 하나로 봤다. 실제로는 구간이 둘이고, 지금의 서버에서는 오래 걸리는 도구가 25초가 아니라 40초에 끊긴다. 계약에 그렇게 적었다.
- 제한을 넘긴 호출의 감사 기록은 "읽기" 표대로 읽힌다. 다만 지금의 서버에서는 T-021이 본 `reason: MCP`(허용, 실패)가 아니라 `reason` 없이 `error`만 있는 줄(허용, 알 수 없음)로 남는다. "읽기" 표는 고치지 않았다.
- `owns` 밖에서 세 줄을 고쳤다. `evals/demo/delay.yaml`과 원장의 `server.py`에 옛 10초와 60초를 까닭으로 적은 주석 두 줄, 그리고 `contracts/tools/README.md`의 "공통 규칙"에 15초 규칙을 가리키는 한 줄이다. 값과 동작은 그대로다. `evals/demo/delay.yaml`의 9초는 바꿀 필요가 없다.

### 확인하지 못한 것

- 연결을 여는 요청에도 제한이 요청마다 걸린다는 것은 agentgateway의 소스에서 읽었고 시험하지 않았다.
- MCP 메시지가 둘째 구간을 다시 시작시키는 것, 끊긴 도구가 취소되는 것은 값을 4초로 낮춘 사본에서만 봤다. 저장소의 시험에는 없다.
- 하네스의 MCP 클라이언트(fastmcp)가 HTTP 200 뒤에 본문이 끊겼을 때 다시 보내지 않는다는 것. 전체를 띄운 확인에서 원장의 `tool.received`를 세지 않았다. 저장소의 시험은 `mcp`의 클라이언트로 한 번만 닿는 것을 본다.
- Linux 클라우드 세션 밖의 환경.

### 새로 생긴 일

`docs/backlog/inbox/T-027-m2-proposal-timeout-facts.md`: `docs/prd/m2-proposal.md`의 낡은 두 줄을 고치고, 쓰기 도구의 멱등 키 항목에 이번에 확인한 것을 더하자는 제안이다.
