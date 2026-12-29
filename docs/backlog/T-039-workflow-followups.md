---
id: T-039
title: 작업 흐름 문서 보완 (사본을 견주는 계약, 병합 직전의 main 확인)
role: architect
status: done
phase: 2
milestone: M2
depends_on: []
owns: [docs/03-workflow.md]
---

## 목표

`docs/03-workflow.md`만 읽은 에이전트가 M2에서 막히거나 기록 없이 판단하는 곳 셋을 고친다. 하나는 T-034가 제안함에 넣은 것이고, 둘은 PR 37의 재검토(커밋 6e0b660의 `code-reviewer` 댓글)가 남긴 제안이다.

## 산출물

- "계약 먼저"의 예외에 `contracts/tools/expense-ledger.json`과 `contracts/agent-def/agent.schema.json`을 더한다. 구현 쪽의 사본을 시험이 글자까지 견주므로 계약만 먼저 고치면 `make check`가 실패한다. 먼저 정해 둘 내용은 `contracts/pending/`에 둔다는 것도 적는다(ADR-T034-05, `contracts/pending/README.md`).
- "병합하기 직전에" 4번의 기준점을 "검토 뒤에"에서 "브랜치가 담고 있는 `main` 뒤에"로 넓힌다. 검토하는 중이나, 맞춘 뒤 검토를 청하기 전에 `main`이 움직인 경우도 같은 확인이 필요하다. 볼 명령(`git fetch origin main` 뒤 `git log --oneline 검토받은커밋..origin/main`, `git diff --name-only 검토받은커밋...origin/main`)을 적는다.
- 다시 맞추지 않고 병합할 때는 그때의 `main` 커밋과 맞추지 않은 이유를 PR 댓글에 한 줄 남긴다는 것을 더한다.

## 완료 기준

- 세 곳이 `CLAUDE.md`, ADR-T029-01, ADR-T034-05, `.claude/agents/`의 리뷰어 정의와 어긋나지 않는다. 어긋나는 곳이 나오면 고치지 않고 "결과"에 적는다.
- 병합 조건을 느슨하게 하는 변경이 없다. 그런 변경이 필요해 보이면 멈추고 사람에게 묻는다(ADR-0002).
- `make check`가 통과한다. `code-reviewer`와 `architect`(작성자와 다른 서브에이전트) 검토를 받았다.

## 참고

- `CLAUDE.md`와 `prompts/project-instructions.md`는 요약이라 고치지 않는 것으로 잡았다. 고쳐야 하면 사람이 Claude 프로젝트 지침을 다시 붙여 넣어야 하므로 "결과"에 분명히 적는다.

## 결과

**한 일.** `docs/03-workflow.md`의 세 곳을 고쳤다.

- "계약 먼저"에 예외 둘을 더했다. `contracts/tools/expense-ledger.json`과 `contracts/agent-def/agent.schema.json`은 구현 쪽의 사본과 시험이 글자까지 견주므로 계약, 사본, 구현을 한 PR에서 고친다. 먼저 정해 둘 내용은 `contracts/pending/`에 두고 구현 PR이 옮긴다는 것은 따로 한 줄로 적었다. DB의 표 정의와 게이트웨이의 기준 설정에도 같이 쓰이는 규칙이어서다(`contracts/pending/README.md`의 표 넷).
- "병합하기 직전에" 4번의 기준점을 "브랜치가 담고 있는 `main` 뒤에"로 넓히고 볼 명령 둘을 적었다. "자주 맞춘다"의 가리키는 문장도 같은 뜻으로 맞췄다.
- 4번에, 다시 맞추지 않고 병합할 때는 병합 명령 앞에 그때 본 `main`의 커밋과 맞추지 않은 이유를 PR 댓글 한 줄로 남긴다는 것을 더했다. "에이전트 사이의 소통" 표의 PR 댓글 줄에도 적었다.
- 함께 고친 곳 하나: "남의 경로를 바꿔야 할 때" 표의 계약 줄이 DB의 표 정의만 예외로 들고 있어, 게이트웨이의 기준 설정과 사본을 견주는 계약 파일도 "계약 먼저"의 예외를 따른다고 적었다.

- 첫 검토(커밋 66d2904)에서 `code-reviewer`와 `architect`가 같은 막는 지적을 냈다. 제안 파일이 `contract_unchecked internal_error`에 "조항과 판이 없다"고 적었는데, 계약의 스키마에서는 그 경우에도 판정 기록이 남고 판이 있다. 제안 파일을 네 경우로 나눠 고쳤다. 막지 않는 제안 가운데 넷을 반영했다(어느 작업인지 이름 적기, "위 세 예외", 옮기기만 해도 `architect` 검토, 옮겨지기 전에 읽는 파일).

**검증.** `make check` 통과(계약 검사 통과, pytest 368개 통과). 문서만 고쳤다. 사본 둘과 견주는 시험 둘, `contracts/pending/`의 파일 넷이 있는 것을 확인했다. 검토 결과는 PR에 있다.

**어긋나는 곳.** 막는 것은 없다. 고치지 않고 적어 둔다.

- ADR-T029-01의 "알려진 한계"는 "검토 뒤에 `main`이 나아갔으면"이라고 적는다. 4번의 새 기준점보다 좁지만 틀린 말은 아니다. 확정된 ADR이라 고치지 않았다.
- `CLAUDE.md`와 `prompts/project-instructions.md`는 4번과 "계약 먼저"의 예외를 따로 적지 않고 `docs/03-workflow.md`로 넘긴다. 고칠 것이 없다. 사람이 프로젝트 지침을 다시 붙여 넣을 일은 이 작업에서 생기지 않았다.

**가정한 것과 확인하지 못한 것.**

- 병합 조건을 느슨하게 하는 변경은 없다고 보았다. 4번은 확인하는 범위가 넓어졌고, 댓글 한 줄은 새로 생긴 의무다. 다시 검토받지 않아도 되는 커밋은 여전히 없다.
- 댓글은 `main`이 나아가지 않았을 때도 남기게 했다(이유에 "브랜치에 없는 커밋이 없다"). 작업 파일은 "다시 맞추지 않고 병합할 때"라고만 했고, 경우를 나누지 않는 쪽이 단순해서다.
- 댓글을 남기는 때는 병합 명령 앞으로 정했다. PR 37은 병합한 뒤에 남겼다. 댓글은 커밋을 더하지 않아 `sha` 확인에 걸리지 않는다.

**새로 생긴 일.** `docs/backlog/inbox/T-039-m2-arch-ac10-readings.md`. T-038의 PR 49 검토가 `docs/architecture/m2.md` 7절에서 찾은 두 곳(PRD의 옛 글과 지워진 제안을 가리키는 176~179줄, 계약보다 넓은 "검사 서비스가 답한 호출")이다. 조정자가 넘겼고 `docs/backlog/`는 기획자의 경로라 PR 설명 맨 위에 적었다.

**사람 결정이 필요한 것.** 없다.
