---
id: T-120
title: 단계 2의 구현 앞에 계약 다듬기 (정책의 답에 자료의 방식, 감사 기록의 스키마, 남은 글)
role: architect
status: todo
phase: 2
milestone: M3
depends_on: [T-103, T-104]
owns: [contracts/policy/, contracts/pending/README.md, contracts/pending/policy/, contracts/identity/README.md, contracts/gateway/README.md, contracts/gateway/audit-record.schema.json, contracts/gateway/token.schema.json, contracts/approvals/README.md, contracts/approvals/openapi.yaml, contracts/harness/README.md, contracts/context/README.md, docs/architecture/m3.md, docs/decisions/, docs/backlog/T-105-api-login-identity.md, docs/backlog/T-106-approvals-and-policy-token-identity.md]
---

## 목표

T-105와 T-106이 코드를 쓰기 전에 정해야 고치는 양이 적은 것 하나와, 계약이 지금의 동작과 다른 곳을 한 PR에서 닫는다. 계약과 문서만 고치고 코드는 고치지 않는다. 앞의 둘이 본론이고 나머지는 글 몇 줄이다.

## 산출물

1. **신원의 방식의 짝을 실행 때도 닫히는 쪽으로 지킨다.** `oidc`인 구성에 `identity_source: policy_data`의 자료가 붙으면 역할을 뺀 사람과 운영자가 재개한 실행의 신청이 정책을 지난다(`contracts/identity/README.md`의 "방식"). 지금 계획으로는 구성 시험과 종단 시험만 이 짝을 지킨다.
   - 정책의 답에 자료의 `identity_source`를 함께 돌려주고, `oidc`인 승인 창구와 검사 서비스가 `token`이 아니면 `policy_unavailable`, `policy_unchecked`로 닫는 길을 계약으로 적는다.
   - 풀 것: 검사 서비스에는 방식의 설정이 없다. `roles`가 실렸을 때만 확인하면 운영자가 재개한 실행(역할 없이 나간다. ADR-0017)과 역할을 모두 뺀 사람이 확인을 건너뛴다. 닫아야 할 바로 그 경우다. 실행 도중 로그인 토큰의 `exp`가 지난 뒤에 내는 도구 토큰도 역할 없이 나간다(`contracts/gateway/README.md`의 "진입 API가 싣는 때" 4번). `oidc`에서는 도구 토큰에 두 클레임을 빈 목록이라도 언제나 싣게 하는 길이 있다. 이 길을 고르면 T-105의 산출물과 `contracts/gateway/README.md`의 "진입 API가 싣는 때"가 바뀐다. 운영자가 재개한 실행의 신청이 거부된다는 결과(ADR-0017)는 바뀌지 않아야 한다.
   - 승인 창구와 검사 서비스는 정책의 답에 모르는 키가 있으면 받지 않는다. 제자리의 `contracts/policy/result.schema.json`만 먼저 고치면 코드와 어긋난다. 바뀔 판은 `contracts/pending/policy/`에 두고 T-106이 옮긴다. `contracts/pending/README.md`의 표에 줄을 더한다.
   - 정한 것과 이유를 ADR로 남긴다.
2. **신원이 빠진 전용 신청의 감사 기록을 스키마가 받게 한다.** `sub`나 `act`가 빠진 토큰으로 `request_budget_transfer`를 부르면 `"error":"mcp: mcpGuardrails rejected: control_denied identity"`, `"reason":"MCP"`이고 `audit.user`나 `audit.agent`가 없는 줄이 남는다. `audit-record.schema.json`이 이 줄을 받지 않아 `read_audit`가 `ValueError`를 낸다. `X-Tool-Call-Id`가 둘이라 `audit.call_id`가 목록인 `control_denied identity` 줄도 같다. 두 꼴을 받게 하고 스키마의 설명과 `contracts/gateway/README.md`를 맞춘다. 다른 줄에서 신원이 빠진 것까지 받게 넓히지 않는다.
3. **조회의 404.** 책임지는 부서가 있는 사람은 승인 창구의 조회에서 남의 부서의 신청 번호(403)와 없는 번호(404)를 구별한다. 번호가 난수(32^8)라 훑기는 현실적이지 않다. 권장은 그대로 두고 `docs/architecture/m3.md` 6절의 "남는 위험"에 한 줄 적는 것이다. 404로 바꾸기로 하면 T-106의 산출물에 넣는다.
4. **글만 고치는 것.**
   - `contracts/gateway/README.md`: 수를 넘겨 막힌 줄에 도구와 입력이 없는 까닭은 짐작이 아니라 소스에서 확인했다(1.8.1. `localRateLimit`은 HTTP 요청의 정책 단계에서 걸리고, 도구의 이름과 입력은 그 뒤에 `crates/agentgateway/src/mcp/session.rs`가 싣는다. 돌려 보지는 않았다). 게이트웨이를 올릴 때 다시 볼 것에 이 순서를 더한다.
   - `contracts/harness/README.md`: "접수 도구의 `isError`는 접수되지 않은 것"은 정확하지 않다. 줄을 넣는 문장을 보낸 뒤 끊기면 원장 MCP 서버가 `isError`로 "알 수 없다"는 글을 준다(`server.py`의 `UNKNOWN`). "원장 MCP 서버의 `isError` 글은 표의 낱말을 쓰지 않는다"에만 기대게 고친다.
   - `contracts/approvals/`: `Problem.reason`의 설명에 조회의 `not_budget_owner`를, 거절 본문이 8KiB를 넘으면 400 `invalid_request`라는 것을 적는다.
   - `docs/architecture/m3.md` 4절의 "실행 서비스" 줄: 뜨지 않는 때에 "전용 신청 도구의 계약에 기준 지표의 조항이 하나가 아니다"를, 떠 있지만 못 하는 때에 "커밋의 성패를 모르면 500 `internal_error`"를 더한다.
   - `docs/architecture/m3.md` 2절의 "죽는 곳과 때" 표: 접수된 뒤 체크포인트 앞에서 하네스가 죽고 그사이 그 신청의 실행으로 잔액이 신청액보다 작아지면, 재개한 호출은 행동 계약에서 거부되고 모델은 "접수되지 않았다"를 받는다(T-099가 확인한 알려진 한계. 신청은 하나이고 상태를 물으면 보인다).
   - `docs/architecture/m3.md` 6절: 유니코드 범주 Cf와 Cs는 승인 창구만 거르고, 실행 서비스를 직접 부를 수 있는 쪽은 그런 글자가 든 사유를 저장할 수 있다. 실행 서비스도 `Host` 헤더를 보지 않고 본문을 읽는 시간에 제한이 없다(닿는 쪽이 승인 창구뿐이라 받아들였다).
   - `contracts/context/README.md`: 규칙 10의 괄호 둘의 자리가 어긋났다. 조건 6에 예산을 이르는 낱말 자체에는 끝의 문장 부호가 붙어도 가린다는 것을 적는다.

## 완료 기준

- 1번의 계약이 다섯 경우를 가른다: 역할이 있는 사람, 역할을 모두 뺀 사람, 운영자가 재개한 실행, 로그인 토큰의 `exp`가 지난 뒤의 도구 토큰, 단계 1의 `header`. `oidc`에 `policy_data`의 자료가 붙었을 때 앞의 넷이 모두 닫히고, `header`는 지금과 같다.
- 1번으로 T-105와 T-106의 산출물이나 완료 기준이 달라지면 그 내용을 결과에 적고 조정자에게 알린다. 두 작업 파일은 이 PR에서 함께 고친다(아직 시작하지 않은 작업이다).
- 2번의 두 꼴의 줄이 스키마를 지나고, `reason`이 `MCP`인 다른 줄에서 신원이 빠지면 여전히 떨어진다. 스키마의 `examples`나 결과에 적은 명령으로 확인한다.
- `make check`가 통과한다. `architect`(작성자와 다른 서브에이전트), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 단계 1의 판정(T-103) 뒤에 시작한다. 검증하는 동안 계약을 바꾸지 않으려는 것이다. T-115, T-116과 함께 돈다. 경로가 겹치지 않는다. `contracts/common.md`는 T-115의 것이다.
- 2번을 종단 시험에 넣는 것은 T-121이다.
- 옛 제안: `docs/backlog/inbox/`의 `T-093-approvals-desk-followups.md`, `T-097-rate-limit-record-reason.md`, `T-100-control-identity-audit-record.md`, `T-104-identity-source-checked-at-runtime.md`, `T-113-review-followups.md`(T-118이 지웠다. git 기록에 있다).

## 결과

(끝낼 때 채운다)
