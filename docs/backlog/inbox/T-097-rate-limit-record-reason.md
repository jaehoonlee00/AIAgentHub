# 수를 넘겨 막힌 줄에 도구와 입력이 없는 까닭을 계약에 맞춰 적기

- 제안한 작업: T-097 (종단 시험의 기반. "참고"의 "까닭을 확인하면 주석을 맞춘다"를 하다 나왔다)
- 필요한 역할: architect
- 고칠 경로: contracts/gateway/README.md

## 무엇이 왜 필요한가

`contracts/gateway/README.md`의 "수를 넘겨 막힌 줄에는 `audit.method`, `audit.tool`, `audit.arguments`가 없다" 줄은 까닭을 "확인하지 않았다. 게이트웨이가 이 필드를 채우기 전에 세기 때문이라고 짐작한다"고 적고 있다. T-097이 agentgateway 1.8.1의 소스를 읽어 그 짐작이 맞는 것을 보았다. 돌려 보지는 않았다. 읽은 것만이다.

- `localRateLimit`은 HTTP 요청의 정책 단계에서 걸린다. 넘으면 `ProxyError::RateLimitExceeded`가 나고, `crates/agentgateway/src/mcp/mod.rs`가 그것을 MCP의 오류(`Error::RateLimited`)로 바꾼다. 이때 본문에서 읽는 것은 요청의 id와 `tools/call`인지뿐이다.
- 도구의 이름과 입력은 그 뒤에 MCP 세션이 `tools/call`을 다루면서 기록에 싣는다(`crates/agentgateway/src/mcp/session.rs`의 `set_tool`, `capture_call_arguments`). 수를 넘긴 요청은 거기까지 가지 않는다.

`evals/tests/test_helpers.py`의 `RATE_LIMITED` 주석은 T-097이 이렇게 고쳤다. 계약의 줄도 "짐작한다"를 "소스에서 확인했다(1.8.1)"로 맞추면 된다. 게이트웨이를 올릴 때 다시 볼 것에 이 순서를 더한다.

## 이것이 없으면

막히는 작업은 없다. 계약의 글과 시험의 주석이 서로 다른 말을 한다.
