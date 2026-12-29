---
id: T-042
title: 원장 MCP 서버의 시맨틱 조회
role: backend-dev
status: done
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

- 날짜: 2026-12-29
- 브랜치: `claude/project-thread-wsc5e9` (프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다. `t-042-…`가 아니다)

### 한 일

- `contracts/pending/tools/expense-ledger.json`을 `contracts/tools/expense-ledger.json`으로 옮겼다. 내용은 바꾸지 않았다. 서버의 사본 `tools.json`도 같은 파일이다.
- `query_budget_metric`을 넣었다. 이름은 패키지로 풀고(`metrics.resolve`), 칸마다의 기초 값은 코드의 SQL로 읽고(`ledger.read_cells`), 범위의 합에서 패키지의 식으로 계산한다(`metrics.answer`).
- `get_budget_status`가 `bindings.json`의 `tool_outputs`가 가리키는 지표로, 패키지의 식으로 계산한다. 코드에 있던 식(`ledger.budget_status`)은 지웠다. 출력에 `definitions`와 `context`가 생겼고 값은 M1과 같다.
- 시작할 때 `CONTEXT_PACKAGES_DIR`의 패키지를 모두 읽어 검사하고 `CONTEXT_PACKAGE`의 것을 쓴다(`context.load`). 읽은 패키지마다 `context.loaded`를 남긴다.
- 서버의 코드에는 부서, 본부, 비목군, 지표의 이름과 식이 없다. 시험이 패키지의 이름을 소스에서 찾아 본다.

### 정한 것

- 원장에서 읽는 문장은 `bindings.json`의 `sources`마다 하나(`ledger.SOURCE_SQL`)이고 상수다. 조건은 `= ANY(%s)` 셋이고 부서, 비목, 분기의 목록이 값으로만 간다. 그 목록은 패키지의 `values`와 `members`에 적힌 글과 `연도-Q분기`다. 모델이 보낸 이름은 패키지의 이름과 글자를 견주는 데만 쓰고 원장에 값으로도 가지 않는다. 정의에 없는 이름이면 원장을 읽지 않는다(원장에 닿지 못하는 서버도 `undefined`로 답하는 것을 시험이 본다).
- 조회 하나의 문장들(칸의 목록, 자료마다 하나)은 M1처럼 `REPEATABLE READ` 읽기 전용 트랜잭션 하나에서 돈다.
- 계약의 글만으로 정해지지 않아 코드가 정한 것은 `docs/backlog/inbox/T-042-semantic-query-contract-notes.md`에 적었다. 서버가 뜨지 않는 경우 하나(`tool_outputs`의 지표가 `krw`가 아닌 패키지)와 `isError`로 끝나는 경우 둘(결과가 `outputSchema` 밖, `get_budget_status`의 0으로 나누기)이 든다.

### 같은 키가 두 번 든 JSON 입력

**뒤의 값으로 읽는다.** `{"organization": "영업1팀", "organization": "영업2팀"}`은 영업2팀이다. `params`의 `name`과 `arguments`가 두 번 들어도 뒤의 것이다. MCP SDK(`mcp` 2.4.1)가 요청을 읽는 방식이고 `test_duplicate_json_keys_take_the_last_value`가 진짜 서버에 HTTP로 보내 고정한다. T-044가 이 줄과 맞춘다. T-044가 먼저 끝나 다른 값을 적었으면 조항이 본 값과 실행되는 값이 달라지므로 그쪽 PR이 막아야 한다.

### PRD 4.7절의 값

원장(`db/`의 합성 데이터 33칸)에서 계산한 값이 PRD의 값과 모두 같았다. 틀린 쪽이 없어 `docs/backlog/inbox/`에 낼 것이 없다. 견준 값: Q1 19,150,000(편성 61,500,000, 집행 38,750,000, 약정 3,600,000), Q2의 부서별 값 셋, Q3 63.0%, Q4 82.7%(집행 9,100,000, 편성 11,000,000), Q5 -100,000, Q6 5,950,000과 빠진 칸 둘, 바꾼 판의 22,750,000과 부서별 값 셋, 2,100,000, 6,550,000, 비목군을 고친 7,600,000, 행동 계약에 쓰는 칸 3,900,000과 -400,000. "범위가 틀리면 나오는 값" 가운데 4분기만 더한 11,850,000과 한 해 전체 21,550,000은 범위를 그렇게 물었을 때만 나온다.

### 검증

- `make check`: 통과. 요약 줄은 `631 passed, 1 skipped, 205 deselected`.
- `make check-integration`: 첫 검토 전의 커밋에서 통과(`178 passed, 655 deselected`). 검토 뒤에 고친 커밋에서는 원장 MCP 서버의 통합 시험만 다시 돌렸다(`37 passed`).
- 완료 기준마다의 시험(`services/mcp-servers/expense-ledger/tests/`). 단위 시험(`test_metrics.py`)은 PRD 4.6절의 33칸을 옮긴 가짜 원장 값으로, `integration` 시험(`test_server.py`)은 서버 프로세스를 띄워 MCP 클라이언트로, `db/`의 시드 파일을 넣은 진짜 PostgreSQL로 본다.
  - AC-M2-05: `test_ac_m2_05_*`. 호출 한 번, `tool.received` 1건, 결과 전체를 글자까지 견준다.
  - AC-M2-06: `test_ac_m2_06_*`. 부서별 값의 평균이 64.4인 것도 함께 본다.
  - AC-M2-07, 08: `test_ac_m2_07_08_values_follow_the_package_without_code_changes`. 임시 디렉터리의 고친 패키지로 띄운다.
  - AC-M2-09: `test_ac_m2_09_*`. `undefined`(AC-M2-04, 17의 값), `not_found`, Q6과 `scope.missing`, `not_computable`.
  - Q8: `test_budget_status`(M1의 자료), `test_m1_budget_status_values_on_the_seed`(시드).
  - 이름이 SQL에 붙지 않는다: `test_names_never_reach_sql`, `test_sql_fragments_in_names_are_undefined`, `test_resolved_scope_holds_only_package_values`.
  - 뜨지 않는 경우: `test_does_not_start_without_a_valid_package`(변수 없음, 없는 id, 없는 디렉터리, 빈 디렉터리, 틀린 식, 없는 자료 이름, 도구의 지표가 없는 패키지, 옆의 패키지가 틀림). 로그에 패키지의 글이 없음도 본다.

### 검토에서 고친 것

- `code-reviewer`의 막는 지적: `year`를 글에 그대로 넣어, `inputSchema`가 받는 `2026.0`이 분기 `2026.0-Q3`이 되고 `isError`로 끝났다. 정수로 바꾼 뒤 쓴다. 시험 `test_integral_year_in_any_json_form_is_the_same_year`와 통합 시험의 한 경우를 넣었다.
- 제안을 반영한 것: `get_budget_status`의 0으로 나누기에 `tool.failed`(`error_type: NotComputable`) 남기기, `read_cells`의 전제를 적은 주석, 제안 파일에 넷(다른 서버의 자료, 연도의 꼴, 값의 크기, `undefined`의 `name`).

### 남의 경로에 넣은 것

- `contracts/pending/README.md`의 표에서 옮긴 파일의 줄에 "T-042가 옮겼다"를 적었다(한 줄). 그 문서의 "넷"과 "확인한 것"은 그대로 두었다.

### 확인한 것과 확인하지 못한 것

- `git grep contracts/pending/tools`: `main`에는 코드가 읽는 곳이 없다(문서뿐). 병합 전의 T-044 브랜치(`claude/project-thread-2cea27`)의 시험은 `contracts/tools/`를 먼저 보고 없으면 `pending/`을 보게 돼 있어 알릴 것이 없었다. T-043의 브랜치는 아직 없었다.
- `docs/architecture/m2.md`와 작업 파일들(T-043, T-044)에 `contracts/pending/tools/`를 가리키는 글이 남아 있다. 내 경로가 아니고 문구를 정리하는 PR이 돌고 있어 건드리지 않았다.
- 게이트웨이의 허용 규칙에 `query_budget_metric`이 아직 없다(T-045). 그때까지 하네스를 거친 호출은 게이트웨이가 거부한다. `make e2e`(가짜 모델, M1의 종단 시험)는 이 변경으로 통과한다(`26 passed`). 구성의 변수와 붙이기는 T-036이 넣어 둔 그대로다.
- 실제 모델이 이 도구를 맞게 부르는지는 보지 않았다(AC-M2-14).
- 검사 서비스가 이 도구를 부르는 데 걸리는 시간은 재지 않았다. 조회 하나는 문장 넷 이하다.

### 새로 생긴 일

- `docs/backlog/inbox/T-042-semantic-query-contract-notes.md`: 코드가 정한 것을 계약에 옮길지(architect).
