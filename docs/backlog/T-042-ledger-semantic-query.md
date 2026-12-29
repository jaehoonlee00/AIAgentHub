---
id: T-042
title: 원장 MCP 서버의 시맨틱 조회
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-036, T-040, T-041]
owns: [services/mcp-servers/expense-ledger/, contracts/tools/, contracts/pending/tools/]
---

## 목표

원장 MCP 서버가 패키지의 정의로 이름을 풀고 패키지의 식으로 계산하게 한다. 도구 `query_budget_metric`이 생기고 `get_budget_status`가 같은 식으로 계산한다. 설계는 `docs/architecture/m2.md` 2절과 3절, 약속은 `contracts/tools/`와 `contracts/context/bindings.json`이다.

## 산출물

- `contracts/pending/tools/expense-ledger.json`을 `contracts/tools/expense-ledger.json`으로 옮기고(내용은 바꾸지 않는다), 서버의 사본 `tools.json`과 구현을 같은 PR에서 바꾼다. 옮긴 파일은 `contracts/pending/`에서 지운다.
- `query_budget_metric`: 지표, 조직, 비목, 기간의 이름을 패키지로 풀고, 코드의 SQL로 칸마다 기초 값을 읽어 더하고, 패키지의 식으로 계산한다. 값, 기초 값, 풀린 범위, 나눠 보기, 쓴 정의의 id와 해시, 패키지의 판을 돌려준다.
- `get_budget_status`를 패키지의 식으로 계산하고 출력에 `definitions`와 `context`를 넣는다. 값은 M1과 같다.
- 시작할 때 `CONTEXT_PACKAGES_DIR`의 패키지를 모두 읽어 검사하고 `CONTEXT_PACKAGE`의 것을 쓴다. 변수나 패키지가 없으면 `config.invalid`, 틀리면 `context.invalid`로 뜨지 않는다(`m2.md` 4절).

## 완료 기준

- MCP 클라이언트로 직접 불러 아래를 확인한다. 계산은 가짜 원장 값으로 단위 시험, SQL은 진짜 DB로 `integration` 시험을 한다.
  - AC-M2-05: 가용 잔액, 영업본부, 출장비, 2026년 하반기, 부서별 나눠 보기 한 번에 합계 19,150,000과 부서별 값 셋, 풀린 범위, 정의와 판이 온다. PRD 4.7절의 틀린 값은 나오지 않는다.
  - AC-M2-06: 집행률 63.0%와 82.7%.
  - AC-M2-07, 08: 임시 디렉터리의 고친 패키지로 띄우면 코드를 고치지 않고 값이 22,750,000과 7,600,000으로 바뀐다.
  - AC-M2-09: 정의에 없는 지표와 조직은 `status: undefined`와 무엇이 정의되지 않았는지, 자료가 없는 범위는 `not_found`, 일부만 있는 Q6은 5,950,000과 `scope.missing`. 0으로 나누면 `not_computable`.
  - `get_budget_status`의 값이 M1의 시험 그대로다(PRD의 Q8).
  - 모델이 보낸 이름이 SQL에 이어 붙지 않는다. 이름에 SQL 조각을 넣은 호출이 `undefined`로 끝난다.
  - 패키지 없이, 틀린 패키지로, 없는 `CONTEXT_PACKAGE`로 각각 뜨지 않고 계약의 로그가 남는다.
- `make check`와 `make check-integration`이 통과한다. `architect`(계약 파일), `security-reviewer`(도구 경계 안쪽의 새 도구), `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-05~09, AC-M2-04와 AC-M2-17의 `undefined`, AC-M2-10의 값, AC-M2-11의 `definitions`.
- 구성의 변수와 붙이기는 T-036이 먼저 넣어 둔다. `infra/`를 고칠 일이 남았으면 한두 줄만 자기 PR에 넣고 PR 설명 맨 위에 적는다. `infra/`를 `doing` 중인 작업이 있으면 넣지 않는다.
- PRD 4.7절의 정답 값은 손으로 따라 맞춘 것이다. 원장에서 계산한 값과 다르면 어느 쪽이 틀렸는지 가려 "결과"에 적고, PRD가 틀렸으면 `docs/backlog/inbox/`에 제안한다.
- 검사 서비스가 한 칸의 값을 이 도구로 묻는다. 같은 키가 두 번 든 JSON 입력을 어떤 값으로 읽는지 시험으로 고정하고 "결과"에 적는다. T-044도 같은 것을 적는다. 둘 가운데 나중에 끝나는 쪽이 앞의 "결과"와 맞춘다.
- 하네스(T-043)와 검사 서비스(T-044)의 시험이 `contracts/pending/tools/`를 읽고 있을 수 있다. 병합 전에 `git grep contracts/pending/tools`로 남은 참조를 보고, 경로를 박아 읽는 곳이 있으면 그 작업에 알린다.

## 결과

(끝낼 때 채운다)
