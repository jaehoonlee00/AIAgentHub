---
id: T-039
title: 작업 흐름 문서 보완 (사본을 견주는 계약, 병합 직전의 main 확인)
role: architect
status: todo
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

(끝낼 때 채운다)
