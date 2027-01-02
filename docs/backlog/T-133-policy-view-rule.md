---
id: T-133
title: 정책의 view 규칙
role: architect
status: done
phase: 4
milestone: M4
depends_on: [T-129]
owns: [packages/policy/, contracts/policy/README.md]
---

## 목표

처리 기록을 볼 사람(신청한 사람, 보내는 부서의 책임자, 운영자. ADR-0019)을 정책이 정하게 한다. 승인 창구의 조회(T-135)가 묻기 전에 있어야 한다.

## 산출물

- `transfer.rego`의 `view`, `authz.rego`에 `POST /v1/data/aiagenthub/transfer/view`. 규칙과 거부의 이름은 `contracts/policy/README.md`에 있다.
- `opa test`: 볼 수 있는 셋과 그 밖의 사람, `request`가 `null`, 빈 이름, 두 자료(`data`, `data-token`) 모두.
- 진짜 OPA 서버의 시험에 새 경로를 더한다. 열린 것은 네 경로와 `/health`뿐이고 그 밖은 여전히 401이다.
- `contracts/policy/README.md`에서 "아직 없다", "M4의 구현이 더한다"를 지금의 일로 고친다.

## 완료 기준

- `request`, `decide`, `list`의 결과가 바뀌지 않았다.
- `make check`, `make check-integration`이 통과한다. `security-reviewer`, `architect`, `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-09.
- 작은 작업이다. T-135가 기다린다.

## 결과

정책이 처리 기록을 볼 사람을 정한다. `POST /v1/data/aiagenthub/transfer/view`가 열렸고, 신청한 사람, 보내는 부서의 책임자, 운영자(`session_operator`)에게만 `allow: true`다.

- 없는 번호(`request`가 `null`)는 볼 수 없는 번호와 같은 `not_related`다. 운영자에게도 거부다.
- **계약의 글이 비워 둔 곳을 정했다.** `request`가 있는데 `requested_by`나 `from_department`가 빠졌거나, 글이 아니거나, 비어 있으면 다른 조건이 맞아도 `not_permitted`다. 전의 글은 `requested_by`만 "맞지 않는 것"으로 두어, 틀린 물음에도 운영자와 책임자가 허용될 수 있었다. `roles`나 `owns`가 목록이 아닐 때도 같다.
- 자료에 없는 이름은 단계 1에서 자기 신청이어도 `not_permitted`다(ADR-T087-01의 결정 1을 `view`에도 그대로 썼다).
- `request`, `decide`, `list`의 규칙은 한 줄도 고치지 않았다. 세 규칙의 시험도 그대로 통과한다.
- 시험: `opa test`와 진짜 OPA 서버의 시험. 단계 2의 자료로 AC-M4-09의 여섯 사람을 본다. `view`의 조건을 하나씩 뺀 사본 열하나가 모두 시험에서 떨어진다.
- `contracts/policy/input.schema.json`의 `examples`에는 `view`의 예가 없다. 이 작업의 경로 밖이라 더하지 않았고, 진짜 서버의 시험이 자기 물음을 그 형식과 견준다.
