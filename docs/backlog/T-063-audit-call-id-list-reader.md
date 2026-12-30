---
id: T-063
title: 호출 id가 목록인 감사 기록을 읽는 코드와 시험
role: qa-engineer
status: todo
phase: 5
milestone: M2
depends_on: [T-062, T-065, T-067]
owns: [evals/src/aiagenthub_evals/audit.py, evals/tests/test_helpers.py, services/gateway/tests/test_gateway.py, contracts/gateway/README.md]
---

## 목표

`X-Tool-Call-Id` 헤더를 둘 이상 보낸 호출의 감사 기록은 `audit.call_id`가 글자열의 목록이다. T-062가 스키마(`contracts/gateway/audit-record.schema.json`)를 실제 기록에 맞춰, 실행되지 않은 호출의 기록에서만 목록을 받게 했다. 스키마를 지난 목록이 `read_audit`의 `call_id: str | None`에 그대로 들어가므로 읽는 코드를 계약에 맞춘다.

## 산출물

- `read_audit`: `audit.call_id`가 글자열이 아니면 `call_id`를 `None`으로 둔다. 원문은 `raw`에 남는다.
- `services/gateway/tests/test_gateway.py`의 `test_two_call_id_headers_are_denied`: 진짜 agentgateway가 남긴 그 기록이 스키마에 맞는지도 본다.
- `contracts/gateway/README.md`의 "감사 기록"에서 "`evals/`의 코드는 T-063이 따라온다."를 지운다. 같은 파일의 "허용"에서 `config.dns.maxTtl` 항목에 두 번 나오는 "MCP 서버와 검사 서비스"도 한 번으로 줄인다(PR 73의 검토).

## 완료 기준

- 단위 시험: 목록인 거부 기록은 읽히고 `call_id`가 `None`이다. 목록인 **허용된** 기록과, 계약 위반(`contract_violation`)인데 목록인 기록은 지금처럼 `ValueError`다.
- `make check`가 통과하고, 고친 `integration` 시험이 통과한다. `code-reviewer`, `architect`(`contracts/`를 고친다), `security-reviewer`(감사 기록을 읽는 법) 검토를 받았다.

## 참고

- T-053의 결과가 필요하지 않다. T-053이 `evals/` 전체를 `owns`로 가져 겹치므로 순서만 정한 것이고, T-053이 실제 모델을 쓰는 T-068을 기다리는 동안 할 수 있게 앞으로 옮겼다(T-071). T-067과는 `evals/src/`, `evals/tests/`가 겹쳐 그 뒤에 돈다. 하네스는 이런 호출을 만들지 않고 수용 기준이 기대지 않는다.

## 결과

(끝낼 때 채운다)
