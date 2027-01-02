---
id: T-133
title: 정책의 view 규칙
role: architect
status: todo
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

(끝낼 때 적는다)
