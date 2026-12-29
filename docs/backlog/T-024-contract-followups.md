---
id: T-024
title: 구현에서 정해진 것을 계약에 적기
role: architect
status: todo
phase: 4
milestone: M1
depends_on: [T-010, T-013]
owns: [contracts/common.md, contracts/README.md, contracts/db/README.md, contracts/harness/README.md, contracts/telemetry/span-attributes.schema.json, docs/03-workflow.md]
---

## 목표

T-010, T-013, T-015가 정하거나 찾아낸 것을 계약에 옮겨, 다른 모듈의 코드를 읽지 않고도 알 수 있게 한다. 동작은 바꾸지 않는다.

## 산출물

- `contracts/db/README.md`의 권한 표. `runtime`은 `app`을 읽고 추가하며, 고치는 것은 `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at`뿐이다. `app`과 `ledger`에 `DELETE`는 없다.
- `contracts/common.md`
  - 관리 역할, `runtime`, `ledger_reader`의 비밀번호는 서로 달라야 한다. 같으면 `migrate`가 `config.invalid`로 끝난다.
  - 로그의 `service`에 `migrate`를 더한다. `migrate`의 `config.invalid`에는 `reason`이 붙는다.
  - 설정 표에 `OTEL_SDK_DISABLED`. `true`면 하네스가 시작하지 않는다.
- `contracts/harness/README.md`의 오류 코드 표. 모델의 408은 `model_unavailable`, 길이 제한에 잘린 답과 빈 답은 `model_error`다.
- `contracts/telemetry/span-attributes.schema.json`. 맨 위 설명은 `*.result`를 JSON이라 하고 `gen_ai.tool.call.result`의 설명은 모델에게 돌려준 글이라 해서 어긋난다. T-015의 권장은 "모델에게 돌려준 글 그대로"다. 도구가 실패하면 그 글이 JSON이 아닌 고정 문구이기 때문이다. `docs/backlog/inbox/T-015-tool-result-attribute.md`가 있으면 지운다(T-015와 함께 병합된다).
- `docs/03-workflow.md`와 `contracts/README.md`의 "계약 먼저" 규칙에 DB 스키마의 예외. `db/`의 시험이 마이그레이션 결과를 `contracts/db/*.sql`과 비교하므로, 표 정의만 고친 계약 PR은 CI를 통과하지 못한다. 스키마는 계약과 마이그레이션을 한 PR에 담고 `architect` 검토를 받는다.

## 완료 기준

- 적은 내용마다 근거가 된 코드(`db/src/aiagenthub_db/`, `services/harness/src/`)와 대조했다. 다르면 코드를 고치지 않고 `inbox/`에 제안한다.
- `make check`가 통과한다.

## 참고

- 막는 작업은 없다. T-016이 `gen_ai.tool.call.result`를 채우고 있으므로 이 항목은 빨리 정할수록 좋다. T-016이 계약 PR로 먼저 정했으면 그대로 두고 결과에 적는다.
- `docs/architecture/m1.md`와 `contracts/telemetry/README.md`는 T-026이 고친다.

## 결과

(끝낼 때 채운다)
