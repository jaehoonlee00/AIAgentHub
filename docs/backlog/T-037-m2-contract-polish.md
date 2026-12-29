---
id: T-037
title: M2 계약 다듬기 (재검토의 제안과 패키지의 답 규칙 문장)
role: architect
status: todo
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

(끝낼 때 채운다)
