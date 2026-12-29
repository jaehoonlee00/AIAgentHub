---
id: T-057
title: 판의 자리 선점을 막을 곳 정하기, 컨텍스트 계약에 남은 제안 셋 처리
role: architect
status: done
phase: 2
milestone: M2
depends_on: []
owns: [contracts/context/README.md, contracts/harness/README.md, contracts/db/README.md, contracts/common.md, docs/architecture/m2.md]
---

## 목표

제안함의 architect용 제안 셋을 처리한다. 조정자가 번호를 붙여 맡겼다. 하네스(T-043)가 시작하기 전에 판의 자리 선점을 어디서 막을지가 정해져 있어야 한다.

- `docs/backlog/inbox/T-040-context-package-slot-squatting.md`
- `docs/backlog/inbox/T-040-stale-pending-db-references.md`
- `docs/backlog/inbox/T-041-context-contract-notes.md`

## 산출물

- 틀린 내용이 판의 자리를 먼저 차지하는 것을 M2에서 막을지, 어디서 막을지를 정해 계약과 T-043의 작업 파일에 적는다. DB 마이그레이션이 필요하면 구현은 `db-dev`의 작업으로 제안한다.
- 옮긴 표를 아직 `contracts/pending/`에 있다고 적은 문서를 고치고, 되찾는 명령을 어디서 돌리는지 적는다.
- T-041이 코드로 정한 것을 계약에 옮기거나, 틀린 것은 코드를 고칠 작업으로 제안한다.

## 완료 기준

- 수용 기준과 범위를 바꾸지 않는다. 인증·권한 모델과 비밀 취급의 원칙을 바꾸지 않는다. 바꿔야 하면 멈추고 사람에게 묻는다.
- `make check`가 통과한다. `code-reviewer`, `architect`(작성자와 다른 서브에이전트), `security-reviewer` 검토를 받았다.

## 참고

- `contracts/tools/`와 `contracts/pending/tools/`는 T-042가, `services/gateway/contract-check/`는 T-044가 쓰고 있다. 건드리지 않는다.
- `contracts/pending/README.md`는 T-045가 정리한다.

## 결과

**정한 것.**

- 판의 자리 선점은 **M2에서 하네스가 막는다**(ADR-T057-01). 하네스는 판을 넣은 뒤 그 줄을 다시 읽어 `package_id`와 `content`가 자기 것과 같은지 보고, 다르면 `context.record_mismatch`를 남기고 뜨지 않는다. 표의 `CHECK`는 하지 않는다. 마이그레이션이 없어 `db-dev`의 작업은 생기지 않았다.
- 규칙 1의 보이지 않는 글자를 넓혔다(ADR-T057-02). 사용자 정의 영역과 배정되지 않은 자리, 보통 공백이 아닌 공백, 한글 채움 글자, 변형 선택자, 그리지 않는 결합 글자, 빈 꼴로 그려지는 글자를 더했다. 코드는 아직 좁다. 이 표가 보이지 않는 글자를 다 막지는 않는다. 축의 값이나 이름을 바꾸는 PR의 검토가 바뀐 줄을 바이트로 본다고 계약에 적었다. 첫 검토(커밋 4f199bb)에서 `security-reviewer`가 표에 빠진 글자를 막는 지적으로 냈다.
- T-041이 코드로 정한 나머지는 코드대로 계약에 옮겼다.

**한 일.**

- `contracts/context/README.md`: "판을 남기고 되찾기"에 다시 읽어 견주는 규칙을 더하고 없는 파일을 가리키던 줄을 고쳤다. "파일"에 정수의 꼴, 괄호의 깊이, 심볼릭 링크를 적었다. "검사"의 규칙 1에 보이지 않는 글자의 표를 두고, 규칙 6과 8의 읽는 법, 형식이 틀리면 멈춘다는 것을 적었다. "식"에 글자로 적힌 0으로 나누기를 검사가 막지 않는다고 적었다.
- `contracts/harness/README.md`: "컨텍스트 패키지" 1에 다시 읽어 견주는 것을 적었다.
- `contracts/db/README.md`: "막지 않는 것"을 "판의 자리를 먼저 차지하는 것"으로 바꿔 하네스가 알아챈다고 적었다. 되찾는 명령을 `runtime` 컨테이너에서 돌린다고 적었다.
- `contracts/common.md`: `DATABASE_URL`을 쓰는 곳에 되찾는 명령을 더했다.
- `docs/architecture/m2.md`: 4절의 시작 표, 5절의 "판의 보관", 10절의 "확인하지 못한 것"을 고쳤다.
- 남의 경로 둘을 한 줄씩 고쳤다. `docs/backlog/T-043-harness-context.md`의 완료 기준에 자리를 빼앗긴 때의 시험 한 줄을 더했다(T-043은 `todo`다). `db/tests/test_prepare.py`의 주석 한 줄이 "막지 않는 것으로 계약에 적혀 있다"고 해서 바뀐 절의 이름으로 고쳤다. 시험의 동작은 그대로다.
- 제안 파일 셋을 지웠다.

**확인하지 못한 것.**

- 되찾는 명령을 로컬 구성의 `runtime` 컨테이너에서 돌려 보지 않았다. 이미지와 구성 파일을 읽고 적은 것이다. T-047이 확인한다.
- 하네스의 다시 읽기는 구현이 없어 글로만 정했다. T-043의 시험이 본다.
- 표의 `CHECK`가 PostgreSQL 18에서 받아들여지는지는 여전히 돌려 보지 않았다. 하지 않기로 해서 볼 일이 없었다.

**새로 생긴 일.**

- `docs/backlog/inbox/T-057-context-check-invisible-characters.md`: `libs/context/`가 계약의 넓힌 글자 범위를 따라오게 하는 작업(`backend-dev`). M2 검증(T-053)이 이 작업에 기대야 한다.

**정하지 않은 것.** 계약 문서의 예시 값을 계약 검사가 패키지와 견주게 하는 것은 두었다(ADR-T057-02).
