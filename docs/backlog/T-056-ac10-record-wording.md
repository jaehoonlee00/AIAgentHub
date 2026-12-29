---
id: T-056
title: AC-M2-10의 "조항과 판이 남는 호출"을 계약에 맞추기
role: architect
status: done
phase: 2
milestone: M2
depends_on: []
owns: [docs/architecture/m2.md, docs/prd/prd-m2.md, contracts/gateway/README.md, contracts/gateway/contract-decision.schema.json]
---

## 목표

`docs/architecture/m2.md` 7절과 `docs/prd/prd-m2.md`가 "조항의 id와 판이 남는 호출"을 계약보다 넓게("검사 서비스가 답한 호출") 적었다. T-044(검사 서비스), T-049, T-053이 이 글로 계약과 다른 시험을 쓰지 않게 문구를 계약에 맞춘다. T-039가 제안함에 넣은 것이다(`docs/backlog/inbox/T-039-m2-arch-ac10-readings.md`). 조정자가 번호를 붙여 이 작업으로 맡겼다.

## 산출물

- `docs/architecture/m2.md` 7절: PRD의 옛 글과 지워진 제안을 가리키는 네 항목을 PRD의 지금 글에 맞추고, "조항과 판이 남는다"를 계약의 경우대로 나눠 적는다.
- `docs/prd/prd-m2.md`: AC-M2-10의 기대 결과와 "AC-M2-10을 읽는 법"의 같은 말 두 곳.
- `contracts/gateway/README.md`: `internal_error`일 때 판정 기록을 언제 쓰고 `clauses`에 무엇이 드는지 한 줄로 정한다(T-039의 재검토).

## 완료 기준

- 수용 기준의 뜻, 수(19), 범위가 바뀌지 않는다. 바꿔야 하면 멈추고 사람에게 묻는다.
- `make check`가 통과한다. `code-reviewer`, `architect`(작성자와 다른 서브에이전트), `security-reviewer` 검토를 받았다.

## 참고

- `docs/prd/prd-m2.md`는 기획자의 경로다. 수용 기준을 바꾸지 않고 계약의 말로 좁혀 적는 것만 한다.
- T-040(`db/`, `contracts/db/`)과 T-041(`libs/context/`, `scripts/code-checks.sh`)의 경로는 건드리지 않는다.

## 결과

**한 일.**

- `docs/architecture/m2.md` 7절의 AC-M2-10 항목 다섯을 고쳤다. 경우 둘은 (아), (자)로 부르고, 따옴표 안의 말은 PRD의 지금 글("원장의 PostgreSQL을 멈춰", "틀린 패키지로 검사 서비스를 다시 띄우려 해 뜨지 않게 하고")로 바꿨다. 지워진 제안을 가리키던 문장은 뺐다. "조항과 판이 남는다"는 "조항을 보고 판정 기록을 쓴 호출"로 적고, 나머지 호출에 무엇이 남는지를 표 하나로 두었다. 3절의 "도는 동안의 실패" 표에 `internal_error` 줄을 더했다.
- `docs/prd/prd-m2.md`의 두 곳에서 "검사 서비스가 답한 호출"을 "검사 서비스가 계약의 조항을 보고 판정 기록을 쓴 호출"로 바꿨다. 수용 기준의 경우, 값, 수는 그대로다. AC-M2-10의 (가)~(자)와 PostgreSQL을 멈춘 (가)는 모두 이 호출에 든다. 같은 기준의 "시연 에이전트의 신원으로 보낸 같은 호출"은 검사 서비스가 계약을 보지 않고 넘기는 호출이라, 옛 글대로 읽으면 계약과 어긋났다.
- `contracts/gateway/README.md`의 "판정 기록"에 한 줄을 더했다(ADR-T056-01). `internal_error`는 "판정의 순서" 4번에서 난 예상 밖 오류의 답이고, 판정 기록을 쓴다(`clauses`는 빈 목록, `lookups`는 실제로 물은 수). 1~3번에서 난 오류는 gRPC 오류로 답하고 기록이 없다. "거부의 글" 표의 "조항을 보기 전의 오류"는 "조항을 가리키지 않는 오류"로 고쳤다. `record_failed`는 조항을 본 뒤에 나기 때문이다.
- `contracts/gateway/contract-decision.schema.json`에 조건 하나를 더했다. `reason`이 있으면 `outcome`은 `unchecked`이고 `clauses`는 빈 목록이어야 한다(첫 검토의 제안). 항목과 형은 그대로다. `reason`과 `clauses`의 설명을 고치고 `internal_error`의 예시를 더했다.
- 제안 파일 `docs/backlog/inbox/T-039-m2-arch-ac10-readings.md`를 지웠다.

**가정한 것.** `internal_error`의 내용은 계약에 없던 것을 새로 정한 것이다. 스키마가 이미 허용하는 꼴 안에서 정했고, 이 계약을 구현한 코드는 아직 없다(T-044가 `todo`다).

**새로 생긴 일.** T-044의 완료 기준에 오류 경로의 단위 시험 둘을 더하자는 제안을 `docs/backlog/inbox/T-056-contract-check-internal-error-tests.md`에 넣었다. 첫 검토(커밋 27a96e0)에서 `architect`가 막는 지적으로 낸 것이다. T-044의 작업 파일은 기획자의 경로라 직접 고치지 않았다.

**확인하지 못한 것.** 검사 서비스의 구현이 없어 새 규칙은 글과 스키마로만 확인했다. 두 오류에 남길 로그와, 판정 기록을 쓴 뒤 답을 만들다 난 오류의 처리는 정하지 않고 T-044에 넘겼다.
