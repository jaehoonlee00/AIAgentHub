# AIAgentHub

엔터프라이즈 Agentic AI 플랫폼의 사내 PoC·레퍼런스 구현이다. 모델사·클라우드의 관리형 서비스 없이 오픈소스로 하네스, 런타임, 도구 경계, 통제 계층을 직접 세우고, 같은 구조가 폐쇄망(금융·공공)에서도 도는지 확인한다.

이 저장소의 일은 대부분 Claude 에이전트가 한다. 사람(프로젝트 소유자)은 최상위 결정만 내린다. 아래 규칙은 여러 에이전트가 사람에게 묻지 않고도 서로 어긋나지 않게 일하기 위한 것이다.

## 먼저 읽을 것

| 문서 | 언제 읽나 |
|---|---|
| `docs/00-charter.md` | 항상. 목적, 범위, 확정된 최상위 결정 |
| `docs/01-architecture-baseline.md` | 설계나 기술 선택에 닿는 작업을 할 때 |
| `docs/02-decision-policy.md` | 누가 정할 일인지, 사람에게 물을 일인지 판단할 때 |
| `docs/03-workflow.md` | 작업을 시작하거나 다른 역할에 넘길 때 |
| `docs/04-module-map.md` | 어느 경로를 고쳐도 되는지 확인할 때 |
| `docs/decisions/` | 이미 내려진 결정(ADR). 새로 정하기 전에 훑어본다 |
| `docs/backlog/` | 작업 목록. 작업 하나가 파일 하나다 |

## 작업 하나의 흐름

1. 작업 파일 `docs/backlog/T-xxx-*.md`를 읽는다. `role`에 적힌 역할 파일 `.claude/agents/<role>.md`도 읽고 그 역할로 일한다.
2. `main`에서 브랜치 `t-xxx-짧은-설명`을 만든다.
3. 작업 파일의 `owns` 경로 안에서만 고친다. 밖을 고쳐야 하면 `docs/03-workflow.md`의 "남의 경로를 바꿔야 할 때"를 따른다.
4. `make check`를 통과시킨다.
5. 같은 브랜치에서 작업 파일의 `status`를 `done`으로 바꾸고 결과 요약을 적는다. 검토를 청하기 전에 한다.
6. PR을 열고, 아래 병합 조건을 채운 뒤 squash 병합한다.

오래 걸리는 작업은 중간에 커밋하고 푸시한다. 클라우드 세션은 중단 뒤 새로 복제된 상태에서 이어질 수 있어서, 푸시하지 않은 변경은 사라질 수 있다.

## 병합 조건 (ADR-0002, ADR-T029-01, ADR-T070-01)

사람의 승인 없이 `main`에 병합해도 된다. 대신 아래를 모두 채운다.

- `make check`가 통과하고, 병합하는 커밋에서 CI가 통과했다. CI는 커밋마다 돌지 않으므로 병합 직전에 직접 시작하고, 통과했는지는 `python3 scripts/ci.py verify`로만 판단한다(ADR-T070-01). 결과가 없거나 건너뛰었거나 취소된 것은 통과가 아니다. 브랜치가 최신 `main`을 담지 않으면 GitHub가 병합을 거절한다.
- `code-reviewer` 서브에이전트가 diff를 검토했고 막는 지적(blocking)이 남아 있지 않다. 검토 결과는 PR에 남긴다.
- 인증, 권한, 비밀, 샌드박스, 도구 경계에 닿는 변경이면 `security-reviewer` 검토도 받는다.
- `contracts/`나 DB 스키마를 바꾸면 `architect` 검토도 받는다.
- 병합하는 커밋이 검토받은 커밋이다. 검토 뒤에 커밋을 더했으면 무엇을 고쳤든 그 변경을 다시 검토받는다. `code-reviewer`는 언제나 다시 본다. 지적을 반영한 변경은 그 지적을 낸 역할도, 위 두 조건에 닿는 변경은 그 역할도 다시 본다. 다시 받지 않아도 되는 커밋은 없다.
- 검토 결과마다 리뷰어가 본 커밋을 적어 PR에 남긴다.
- 이 변경에 걸린 사람 결정(L0)이 열려 있지 않다.

검토를 청하고, 다시 받고, 병합 직전에 확인하는 방법은 `docs/03-workflow.md`의 "검토와 재검토"에 있다.

리뷰어는 반드시 별도 서브에이전트로 띄운다. 작성한 대화의 맥락 없이 diff와 문서만 보게 하려는 것이다. `main`에 직접 푸시하거나 강제 푸시하지 않는다. 잘못 병합한 것은 되돌리는 PR로 고친다.

## 사람에게 묻는 일

기준은 `docs/02-decision-policy.md`에 있다. 요약하면 목적과 범위, 기준 구조에서 벗어나는 기술 교체, 허용 목록 밖 라이선스, 비용이 드는 외부 서비스, 데이터·보안 정책, 되돌리기 어려운 일만 묻는다. 그 밖의 것은 스스로 정하고, 다른 역할이 알아야 하면 ADR로 남긴다.

물을 때는 질문 하나에 결정 하나를 담고, 선택지와 권장안을 함께 낸다. 답을 기다리는 동안 그 결정에 걸리지 않는 일은 계속한다.

## 병렬 작업에서 지킬 것

- 여럿이 같은 파일을 고치지 않는다. 그래서 작업, 결정은 모두 건당 파일 하나로 둔다. 목록 파일 하나에 줄을 추가하는 방식은 쓰지 않는다.
- 모듈 사이의 약속(API, 스키마, 이벤트)은 `contracts/`에 먼저 적고 그다음 구현한다. 약속이 없으면 병렬로 만든 것들이 맞물리지 않는다.
- 다른 에이전트에게 전할 말은 저장소에 남긴다(작업 파일, ADR, PR 설명). 새 세션은 이전 대화를 보지 못하고 저장소만 본다.
- 없는 것(접근 권한, 비밀, 외부 API)이 있으면 무엇이 없는지 정확히 말하고 그 작업을 멈춘다. 흉내 내거나 추측으로 메우지 않는다.

## 명령

- `make check`: 키트 구조 검사와 코드 검사를 돌린다. 코드 검사 명령은 `scripts/code-checks.sh`에 둔다.
- `make check-integration`: 진짜 DB나 게이트웨이가 필요한 시험(pytest 표시 `integration`)을 돌린다. Docker가 필요하다.

클라우드 세션에서는 `gh pr create`, `gh pr list`, `gh pr merge`처럼 GraphQL을 쓰는 `gh` 명령이 막혀 있다. REST API를 쓴다. `{owner}`와 `{repo}`는 `gh`가 현재 저장소 값으로 채운다.

- PR 열기: `gh api repos/{owner}/{repo}/pulls -f title='제목' -f head='브랜치' -f base='main' -f body='설명'`
- CI 시작: `python3 scripts/ci.py run PR번호 검토받은커밋` (라벨 `ci`를 붙인다. 검토가 끝난 뒤 한 번 부른다)
- CI 통과 확인: `python3 scripts/ci.py verify PR번호 검토받은커밋` (0으로 끝나야 병합한다)
- CI 결과 자세히 보기: `gh api repos/{owner}/{repo}/commits/커밋/check-runs --jq '.check_runs[] | {name, status, conclusion}'`
- 검토 결과 남기기: `gh api repos/{owner}/{repo}/issues/PR번호/comments -f body='내용'`
- PR의 마지막 커밋: `gh api repos/{owner}/{repo}/pulls/PR번호 --jq .head.sha`
- 검토 뒤의 변경: `git diff 검토한커밋..HEAD` (PR만 볼 때는 `gh api repos/{owner}/{repo}/compare/검토한커밋...마지막커밋 --jq '.files[].filename'`)
- squash 병합: `gh api -X PUT repos/{owner}/{repo}/pulls/PR번호/merge -f merge_method=squash -f sha=검토받은커밋`

`sha`에는 `code-reviewer`가 마지막으로 "병합 가능"을 낸 커밋의 전체 해시를 넣는다. PR의 마지막 커밋이 그것과 다르면 GitHub가 병합을 거절한다. `sha`를 빼고 병합하지 않는다.

## 보안

- 비밀은 저장소에 넣지 않는다. `.env`는 커밋하지 않고 `.env.example`만 둔다.
- 실제 고객 데이터나 사내 데이터를 쓰지 않는다. 합성 데이터만 쓴다.
- 모델 호출은 설정으로 바꿀 수 있는 OpenAI 호환 엔드포인트 하나를 거친다(ADR-0003). 그 밖의 외부 호출을 새로 넣으려면 사람에게 묻는다.

## 글

문서, 커밋 메시지, PR 설명은 한국어로 쓴다. 코드 식별자는 영어로 쓴다.
