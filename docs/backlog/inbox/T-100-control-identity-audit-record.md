# 신원이 빠진 전용 신청의 감사 기록을 계약의 스키마가 받지 않는다

- 제안한 작업: T-100
- 필요한 역할: architect (계약), qa-engineer (종단 시험)
- 고칠 경로: contracts/gateway/audit-record.schema.json, evals/e2e/failure_boundary/

## 무엇이 왜 필요한가

사용자(`sub`)나 에이전트(`act`)가 빠진 토큰으로 `request_budget_transfer`를 부르면 검사 서비스가 `control_denied identity`로 막는다. 막는 것은 맞게 된다. 그런데 이 감사 기록에는 `audit.user`나 `audit.agent`가 없고, `audit-record.schema.json`은 빠진 신원을 `reason`이 `Authorization`인 줄과 `error`가 `guardrail check failed`인 줄에서만 받는다. `control_denied identity`의 줄은 `reason`이 `MCP`라 스키마에 맞지 않는다.

T-100이 종단 구성에서 확인했다. 게이트웨이의 줄은 `"error":"mcp: mcpGuardrails rejected: control_denied identity","reason":"MCP"`이고 `audit.user`(또는 `audit.agent`)가 없다. `read_audit`는 이 줄에서 `ValueError`를 낸다. 스키마의 조건에 `mcp: mcpGuardrails rejected: control_denied identity`를 더하면 된다.

## 이것이 없으면

감사 기록을 계약대로 읽는 쪽은 그런 호출이 한 번 온 뒤로 그 파일을 읽지 못한다. 종단 시험에서는 그 뒤의 모든 시험이 실패한다. 그래서 AC-15의 쓰기 도구 쪽(신원이 빠진 신청은 접수되지 않는다)을 종단 시험에 넣지 못했다. 스키마를 고친 뒤 `test_ac15_boundary.py`에 더한다. 단계 2의 AC-M3-23(T-109)이 로그인 신원으로 같은 것을 보므로 그 앞이 좋다.
