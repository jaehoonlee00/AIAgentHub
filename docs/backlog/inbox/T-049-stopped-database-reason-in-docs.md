# 원장의 DB를 멈춘 때의 사유를 적은 글 세 곳을 동작에 맞추기

- 제안한 작업: T-049
- 필요한 역할: architect (설계 문서), product-planner (PRD)
- 고칠 경로: docs/architecture/m2.md, docs/prd/prd-m2.md

## 무엇이 왜 필요한가

PostgreSQL을 멈춘 뒤의 전용 신청은 `contract_unchecked lookup_timeout`으로 남는다(T-047과 T-049가 전체를 띄워 관찰). 원장 MCP 서버의 연결 풀이 5초를 기다리고 검사 서비스는 조회를 4초에 그만두기 때문이다. `architect`가 T-049에서 판단했다. 계약(`contracts/gateway/README.md`의 "결과를 읽는 순서" ①, `contracts/common.md`의 "시간 제한")은 4초 안에 답이 없는 것을 `lookup_timeout`으로 정하므로 동작이 맞고, PRD의 수용 기준(AC-M2-10의 표)은 사유의 이름을 정하지 않는다. 틀린 것은 아래 글이다. 코드는 고치지 않는다. 풀의 기다림을 4초 아래로 줄이는 안은 원장을 검사 서비스의 타이머에 묶을 뿐이라 버렸다.

- `docs/architecture/m2.md` 4절의 표("원장(PostgreSQL)에 닿지 못함" 줄)와 7절의 "원장의 PostgreSQL을 멈춰": `lookup_failed`가 남는다고 적었다. "풀이 5초를 기다리고 검사는 4초에 그만두므로 `lookup_timeout`이 남는다. 둘 다 검사하지 못한 것이다"로 고친다.
- `docs/prd/prd-m2.md`의 "AC-M2-10을 읽는 법"의 "PostgreSQL을 멈춰": "조회가 오류로 끝난다"를 "검사의 조회가 값을 얻지 못한다(오류나 시간 초과)"로 고친다. 수용 기준의 표는 그대로다.
- `docs/backlog/T-049-e2e-action-contract.md`의 산출물에도 `lookup_failed`가 적혀 있다. 끝난 작업이라 "결과"에 다르게 한 까닭을 적어 두었다.

이 제안은 `docs/backlog/inbox/T-047-stopped-database-is-a-timeout.md`를 잇는다. 그 파일의 두 선택지 가운데 첫째(글을 고친다)로 정해져서 그 파일은 지웠다.

## 이것이 없으면

막히는 작업은 없다. T-049의 시험은 두 사유를 모두 받는다. T-053의 검증 보고가 설계 문서를 따라 `lookup_failed`를 기대하면 관찰과 어긋난다.
