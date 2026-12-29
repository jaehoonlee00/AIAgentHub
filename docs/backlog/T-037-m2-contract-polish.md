---
id: T-037
title: M2 계약 다듬기 (재검토의 제안과 패키지의 답 규칙 문장)
role: architect
status: done
phase: 2
milestone: M2
depends_on: []
owns: [contracts/context/, contracts/gateway/README.md, contracts/gateway/contract-decision.schema.json, contracts/README.md, packages/context/, docs/architecture/m2.md]
---

## 목표

PR 44의 재검토가 남긴 막지 않는 제안 가운데 계약의 글에 닿는 것을 구현이 시작되기 전에 정한다. 구현(T-041, T-044)이 계약의 예시 값과 판을 시험에 옮겨 적으므로, 판이 바뀌는 변경은 지금 하는 것이 가장 싸다.

## 산출물

- **패키지의 답 규칙 문장을 뺀다(T-035의 기획 결정).** `packages/context/finance-budget/package.yaml`의 뜻풀이 셋에 답의 규칙이 섞여 있다("답에 그 지표의 이름을 밝힌다", "규정 점검 도구의 결과로만 말한다" 둘). `contracts/context/README.md`는 답의 형식과 판단 규칙을 패키지에 넣지 않는다고 했다. 세 뜻풀이에 뜻만 남긴다. 뺀 규칙은 T-046이 `expense-agent`의 지침에 넣고, PRD 4.3절은 T-038이 고친다. 판과 정의의 해시가 바뀌므로 `contracts/context/README.md`와 `contracts/gateway/contract-decision.schema.json`의 예시 값을 모두 다시 계산해 고친다.
- 재검토의 제안을 계약에 반영하거나, 반영하지 않으면 이유를 "결과"에 적는다(원문은 PR 44의 재검토 댓글 셋).
  - `contracts/gateway/README.md`: 허용 판정에 넘긴 호출의 `contract.deferred`에 `call_id`를 어떻게 적는지(없거나 틀린 값일 수 있다. UUID 형식일 때만 적자는 제안), "1~50자"의 세는 단위.
  - 검사 규칙 7: `distinct`의 두 항목에도 앞선 `defined` 조항을 요구할지.
  - 조회 결과의 지표가 물은 지표의 키와 같은지도 검사 서비스가 견줄지(리뷰어의 확신은 낮았다).
  - 조회 결과의 판이 다르면서 `not_found`나 `undefined`일 때 `version_mismatch`와 `no_cell` 가운데 무엇이 먼저인지. 판을 먼저 본다는 제안이다.
  - 패키지가 하나도 없는 디렉터리에서 검사 명령이 어떻게 끝나는지.
  - `undefined_name`이 방어용 사유라는 것(시험이 기대값으로 삼지 않게).
  - `contracts/README.md`의 "`pending/` … 아직 약속이 아니다"를 고친 `contracts/pending/README.md`와 같은 말로.

- `docs/architecture/m2.md` 9절의 두 곳을 T-035의 분해에 맞춘다. 원장 MCP 서버의 PR이 구성을 "같은 PR에서" 고친다는 줄(구성의 변수와 붙이기는 T-036이 먼저 넣는다)과, 5번의 "4와 한 PR이어야 할 수 있다"(나눈다. T-035의 "결과").

## 완료 기준

- `make check`가 통과한다. 패키지가 스키마와 검사 규칙에 맞고, 예시의 판과 해시가 계약의 규칙으로 계산한 값과 같다(계산한 방법을 PR에 적는다).
- 저장소에 옛 판의 값이 남아 있지 않다(`git grep 504e80c3 -- contracts packages`가 비어 있다).
- PRD 4.7절의 정답 값과 AC-M2-10의 (가)~(사)가 바뀌지 않는다.
- `architect`(작성자와 다른 서브에이전트), `security-reviewer`, `code-reviewer` 검토를 받았다. 행동 계약의 글은 도구 경계다.

## 참고

- 다루지 않는 제안: 검사 규칙 8이 다른 영역의 패키지를 실패시킬 수 있다는 것은 두 번째 패키지를 들일 때 본다(T-055가 다음 마일스톤 제안에 넘긴다). 금액 입력의 경계값 시험은 T-044, `contract.loaded`의 도구 목록을 견주는 시험은 T-049가 한다.
- `contracts/pending/`의 파일은 건드리지 않는다. 옮기는 작업(T-040, T-042, T-043, T-045)과 겹친다. 고쳐야 할 것이 나오면 그 작업의 파일에 적을 수 있게 "결과"에 남긴다.

## 결과

**한 일.** 패키지의 뜻풀이 셋에서 답의 규칙을 빼고 예시의 판과 해시를 다시 계산했다. PR 44 재검토의 제안 여덟을 모두 계약에 반영했다. PR 46의 첫 검토가 낸 막는 지적 셋과 제안도 반영했다. `docs/architecture/m2.md` 9절을 T-035의 분해에 맞췄다. 정한 것은 `docs/decisions/ADR-T037-01-contract-polish.md`에 있다.

### 패키지

| 정의 | 뺀 문장 | 해시 |
|---|---|---|
| `term.balance` | "…이 말이 가리키는 지표로 답하고, 답에 그 지표의 이름을 밝힌다" | `d944facf34b2` → `dca3ebf11989` |
| `concept.policy_excess` | "규정 점검 도구의 결과로만 말한다" | `5bb2b16cf86a` → `dc1c559b436a` |
| `concept.lodging_limit` | "한도와 초과 여부는 규정 점검 도구의 결과로만 말한다" | `988519774748` → `6dcec5bd75cc` |

- `metric.overspent`의 "둘을 섞어 쓰지 않는다"는 "둘은 다른 금액이다"로 고쳤다(`c52f9627137e` → `cd30931b3367`). T-035가 정한 셋에는 없지만 뜻을 지시의 꼴로 적은 문장이고, 판이 바뀌는 김에 함께 고치는 것이 싸다(PR 46의 `architect` 제안). 지침으로 옮길 규칙은 아니다.
- 판: `504e80c3538c…` → `c0cc995e3f047006f88c2d0fdfc7078c6c1f78507d78fa6955e08779a2c23815`. 다른 정의 19개의 해시는 그대로다.

### 재검토의 제안

| 제안 | 처리 | 자리 |
|---|---|---|
| `contract.deferred`의 `call_id` | 반영. 게이트웨이의 `require`와 같은 정규식에 맞을 때만 적고, 아니면 키를 뺀다 | `contracts/gateway/README.md` "판정의 순서" |
| "1~50자"의 단위 | 반영. 유니코드 코드 포인트(도구 파일의 `maxLength`와 같다) | 같은 문서 "조항을 보는 방법" |
| `distinct`에도 앞선 `defined` | 반영. 검사 규칙 7(라). 두 `defined`의 축도 같아야 한다 | `contracts/context/README.md` "검사" |
| 조회 결과의 지표 견주기 | 반영. `metric.ref`가 다르면 `lookup_failed` | `contracts/gateway/README.md` |
| 판이 다를 때의 순서 | 반영. 판을 먼저 본다(`version_mismatch`). 읽는 순서 전체를 표로 적었다 | 같은 문서 "결과를 읽는 순서" |
| 패키지가 없는 디렉터리 | 반영. 검사 명령은 2로 끝난다. 끝나는 코드를 표로 적었다 | `contracts/context/README.md` "검사" |
| `undefined_name`은 방어용 | 반영. 종단·통합 시험의 기대값이 아니라고 적었다 | `contracts/gateway/README.md`, 판정 기록 스키마의 설명 |
| `contracts/README.md`의 `pending/` 줄 | 반영 | `contracts/README.md` |

### PR 46의 첫 검토에서 고친 것

| 지적 | 낸 역할 | 처리 |
|---|---|---|
| 검사 서비스가 식별자의 형식을 게이트웨이보다 좁게 보면 검사 없이 실행된다(막는 지적) | security-reviewer | 다섯 값의 정규식을 `require`와 글자까지 같게 계약에 적었다. `re.fullmatch`, 견주는 시험까지 |
| `m2.md` 9절의 "세 서비스"(막는 지적) | architect | "두 서비스"로. 검사 서비스의 것은 T-045 |
| 방어용 `lookup_failed`가 T-049의 완료 기준과 부딪친다(막는 지적) | architect | ADR의 "따를 것"에 적고 `docs/backlog/inbox/T-037-contract-check-task-files.md`로 제안 |
| 읽을 수 없는 결과, 겹치는 사유의 순서 | 셋 모두 | "결과를 읽는 순서"를 표로 |
| 7(라)의 글이 모호하다 | 셋 모두 | "같은 축 하나로 보는 `defined`가 항목마다 앞에" |
| `package.yaml`이 없는 디렉터리가 조용히 빠진다 | code-reviewer, security-reviewer | 틀린 패키지(1)로 본다 |
| `metric.overspent`의 지시 꼴 문장 | architect | 고쳤다(위 "패키지") |
| ADR의 T-041 줄 | architect | 고쳤다 |

반영하지 않은 것: 검사 서비스가 시작할 때 설정의 `require` 정규식을 자기 것과 견주기(`security-reviewer`). 시험이 견주는 것으로 두었다. 실행 중의 검사를 하나 더 두면 `require`의 모양을 읽는 코드가 늘고, 기준 설정은 `make check`가 이미 고정한다.

### 검증

- `make check` 통과(계약 검사 스키마 9, 예시 9, 도구 4, 에이전트 정의 1. pytest 362 passed, 180 deselected).
- 판과 해시는 `contracts/context/README.md`의 규칙으로 계산했다. `yaml.safe_load`로 읽어 `json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`의 UTF-8을 SHA-256으로. 정의의 해시는 `{"ref": id, "body": 내용}`에 같은 것을 해서 앞 12자다. 같은 스크립트가 고치기 전의 파일에서 옛 판 `504e80c3…`을 냈다. 두 파일의 예시 19곳(판 3, `id@해시` 16)이 계산값과 같다. 판은 검토 뒤에 한 번 더 바뀌어 다시 계산했다. 스크립트는 PR 설명에 있다.
- `git grep 504e80c3 -- contracts packages`가 비어 있다. 중간 판 `5ff17f1c`도 남아 있지 않다.
- 패키지가 `package.schema.json`에 맞고, 글에 Cc, Cf, Zl, Zp 글자가 없고 NFC다. 새 규칙 7(라)에도 맞는다(`different_departments` 앞에 `sender_defined`, `receiver_defined`가 있고 둘 다 `department`다). 검사 명령이 아직 없어(T-041) 손으로 보았다.
- 바뀐 것은 뜻풀이의 글 넷뿐이다. 식, 묶음, 조항은 그대로여서 PRD 4.7절의 값과 AC-M2-10의 (가)~(사)는 바뀌지 않는다.

### 가정한 것과 확인하지 못한 것

- 새 검사 규칙과 읽는 순서는 글로만 있다. 구현(T-041, T-044)이 시험으로 확인한다.
- 브랜치 이름은 `t-037-...` 대신 세션에 주어진 `claude/project-thread-a1kvyn`을 썼다. 클라우드 세션이 다른 브랜치로의 푸시를 막는다.

### 다른 작업에 넘기는 것

- T-041, T-044, T-046, T-049가 따를 것은 ADR-T037-01의 "따를 것"에 있다.
- T-044와 T-049의 작업 파일 세 곳이 고친 계약과 다르게 읽힌다. `docs/backlog/inbox/T-037-contract-check-task-files.md`에 제안했다.
- `contracts/pending/tools/expense-ledger.json`의 `query_budget_metric` 출력에서 `metric.label`의 설명이 "지표의 이름. 답에 이 이름을 밝힌다"다. 도구의 설명에 든 답의 규칙이다. 패키지가 아니라서 이 작업의 결정에 걸리지 않고, `pending/`은 건드리지 않았다. T-042가 옮길 때 그대로 둘지 T-046의 지침과 겹치는지 본다.
- `docs/prd/prd-m2.md` 4.3절은 T-038이 고친다.
