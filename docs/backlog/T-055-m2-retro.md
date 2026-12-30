---
id: T-055
title: M2 회고와 다음 마일스톤 제안
role: product-planner
status: done
phase: 6
milestone: M2
depends_on: [T-039, T-052, T-053, T-054]
owns: [docs/prd/m2-retro.md, docs/prd/m3-proposal.md, docs/backlog/]
---

## 목표

M2가 답하려던 질문(`docs/prd/prd-m2.md` 1절)에 무엇이 답해졌는지 정리하고, 다음 마일스톤의 후보와 권장안을 낸다. 순서를 정하는 것은 사람이다.

## 산출물

- `docs/prd/m2-retro.md`: 질문마다의 답과 근거, 병렬 작업에서 부딪힌 것, 고칠 규칙. T-029의 재검토 규칙이 M2에서 든 비용(PR마다 재검토 횟수)을 PR 댓글에서 세어 적는다. 비용이 크면 면제를 둘지는 사람 결정이므로 묻는 형식으로 올린다(T-029의 "결과").
- `docs/prd/m3-proposal.md`: 통제 계층, 폐쇄망 검증, 운영 콘솔의 순서를 다시 제안한다(ADR-0012). 후보마다 시연 흐름, 필요한 것, 위험을 적는다.
- `docs/backlog/inbox/`에 쌓인 제안을 작업으로 옮기거나 닫는다. 다음 마일스톤의 첫 작업 파일.

## 완료 기준

- 다음 마일스톤을 묻는 질문이 `docs/02-decision-policy.md`의 형식(결정 하나, 선택지, 권장안과 이유)으로 준비돼 있고, 스레드 안에서 사람에게 물었다.
- `make check`가 통과한다. `architect`와 `code-reviewer` 검토를 받았다.

## 참고

다음 마일스톤 제안에 넣을 것으로 T-035가 넘기는 것이다.

- **쓰기 도구를 열 때 볼 것(T-027이 확인한 것).** M2에는 쓰기 도구가 없어 작업으로 만들지 않았다.
  - 게이트웨이가 연결을 끊으면 MCP 서버(파이썬 `mcp` SDK)는 돌던 도구를 취소한다. 쓰기가 중간까지만 반영될 수 있다.
  - 감사 기록의 "허용, 실패"(`reason: MCP`)는 하네스가 결과를 받지 못했다는 뜻이지 도구가 실행되지 않았다는 뜻이 아니다. 헤더를 받은 뒤 끊긴 호출은 "허용, 알 수 없음"으로 남는다(`contracts/gateway/README.md`의 "시간 제한").
  - 하네스의 MCP 클라이언트(fastmcp)가 끊긴 응답을 받고 같은 호출을 다시 보내지 않는지는 확인하지 않았다. 쓰기 도구 전에 원장의 `tool.received` 수로 확인한다.
  - 호출 하나가 연결을 잡는 시간이 40초(길게는 50초)다. 응답 하나의 도구 호출 수 상한을 정할 때 함께 본다.
- **두 번째 패키지나 MCP 서버를 들일 때 볼 것.** 검사 규칙 8이 `tool_outputs`의 지표 키를 우연히 하나만 가진 다른 영역의 패키지를 실패시킬 수 있다(PR 44의 `code-reviewer` 재검토, 확신 낮음). 도구 이름에 접두사가 붙을 때 검사 서비스가 받는 이름이 계약의 `tool`과 같은지, agentgateway를 올렸을 때 검사와 허용 판정의 순서가 그대로인지는 확인하지 않았다(`docs/architecture/m2.md` 10절).
- `docs/architecture/m2.md` 8절의 "생략한 것"과 T-053의 "확인하지 못한 것" 표.
- 형식 규칙 F1, F2의 기준값(T-054). 고치고 견주는 일은 M2의 범위 밖이었다(PRD 5.2절).

## 결과

**한 일.**

- **M3를 물었고 답을 받았다.** 2026-12-30에 이 작업의 스레드에서 통제 계층, 폐쇄망 검증, 운영 콘솔 가운데 하나를 고르게 물었고(권장안은 통제 계층), 프로젝트 소유자가 통제 계층을 골랐다. `docs/decisions/ADR-0014-m3-control-layer.md`(확정)로 남겼다. 후보의 비교는 `docs/prd/m3-proposal.md`다.
- **회고.** `docs/prd/m2-retro.md`. PRD 1절의 질문 다섯의 답과 근거, 부착 지점마다 더해진 줄 수, 계획과 달랐던 것, 병렬 작업에서 부딪힌 것, 고칠 규칙, 남은 것의 처리.
- **재검토 규칙의 비용을 세었다.** PR 38~86의 검토 댓글 219건 가운데 재검토가 114건이고, `code-reviewer`는 PR마다 평균 2.1번 보았다. 49개 모두에서 PR의 마지막 커밋이 `code-reviewer`의 마지막 검토 댓글에 적힌 커밋이다. 면제는 묻지 않았다. 없앨 수 있는 것은 `main`을 받아 맞추기만 한 커밋의 재검토(적어도 12건)뿐이고, 겹칠 때마다 10분쯤이며, 병합 차례를 정해 겹침을 줄이는 쪽을 먼저 해 본다(회고 4절).
- **제안함의 여섯을 모두 처리했다.** 파일은 지웠다.

| 제안 | 처리 |
|---|---|
| `T-076-contract-first-exceptions-miss-context-files.md` | T-077 |
| `T-053-write-back-verified-items.md` | T-078 |
| `T-067-session-length-and-summarized-messages.md` | 고치지 않고 계약의 한계로 적는다(T-078). `try`로 감싸는 제안은 T-080이 함께 본다 |
| `T-053-balance-question-answered-by-m1-tool.md` | T-079(설계), T-080(구현) |
| `T-076-year-words-inside-other-words.md` | 미룬다. 한계로만 적는다(T-078). 까닭은 회고 6절 |
| `T-073-make-up-notices-remade-key.md` | 미룬다. 토큰의 발급자를 바꾸는 M3b에서 본다. 까닭은 회고 6절 |

- **작업 파일 여덟.** T-076까지 쓰여 있어 T-077부터 붙였다.

| 작업 | 역할 | depends_on | owns | 하는 일 |
|---|---|---|---|---|
| T-077 | architect | 없음 | `docs/03-workflow.md` | 실제 모델의 비용 규칙, 병합 차례, "계약 먼저"의 예외 둘 |
| T-078 | architect | 없음 | `docs/architecture/m2.md`, `contracts/telemetry/README.md`, `contracts/harness/README.md`, `contracts/context/README.md` | 확인된 것과 알려진 한계를 글에 반영 |
| T-079 | architect | T-078 | ADR-T079-01, `contracts/harness/`, `contracts/context/README.md`, `contracts/pending/`, `contracts/telemetry/README.md`, `contracts/gateway/README.md`, `docs/architecture/m2.md` | 옛 뜻으로 답하는 길을 막는 설계 |
| T-080 | backend-dev | T-079 | `services/harness/`, `libs/context/`, `contracts/context/`, `contracts/pending/`, `evals/e2e/context/`, `evals/tests/`, `evals/src/`, `evals/demo/`, `docs/prd/m2-demo.md` | 위 설계의 구현 |
| T-081 | product-planner | T-055 | `docs/prd/prd-m3.md`, ADR-0015 | M3의 PRD와 시연 시나리오. 시나리오와 범위를 사람에게 묻는다 |
| T-082 | architect | T-055 | `docs/spikes/`, `docs/01-architecture-baseline.md` | M3 기술 검증, 라이선스 훑기 |
| T-083 | architect | T-078, T-079, T-080, T-081, T-082 | `docs/architecture/`, `contracts/`, `docs/04-module-map.md`, `docs/decisions/` | M3 아키텍처와 계약 |
| T-084 | product-planner | T-083 | `docs/backlog/` | M3 작업 분해 |

바로 시작할 수 있는 것은 T-077, T-078, T-081, T-082다. 동시에 셋이면 T-078, T-081, T-082를 먼저 돌린다. T-078이 T-079, T-080, T-083의 줄을 막고 있다. T-077은 자리가 나는 대로 돌린다.

**검증.** `make check` 통과(요약 줄은 PR에 있다). 문서와 작업 파일만 바꿨다. 실제 모델은 부르지 않았다.

**`owns` 밖을 고친 것.** `docs/decisions/ADR-0014-m3-control-layer.md`를 더했다. 사람 결정의 기록이고 결정을 물은 역할이 남긴다(`docs/04-module-map.md`의 `docs/decisions/` 줄).

**가정한 것.**

- 드문 오답 "집행률의 근거 금액 빠뜨리기"는 작업으로 만들지 않고 M3의 평가 범위(T-081)로 넘겼다. 고치기 전후를 견줄 작은 회귀 묶음이 먼저라고 보았다.
- 실제 모델의 비용을 먼저 묻는 기준 1달러는 조정자가 사람에게 답한 값을 그대로 썼다. 사람이 정한 값은 아니다.
- T-079와 T-080은 실제 모델 없이 가짜 모델의 시험으로 확인되는 것으로 잡았다. 설계가 실제 모델로 재야 한다고 보면 멈추고 알리게 했다.

**확인하지 못한 것.**

- 회고의 줄 수는 `git diff --numstat`으로 PR 39 뒤에 더해진 줄을 센 것이다. 빈 줄을 포함해 M1 회고의 표(빈 줄 제외, 그때의 전체)와 세는 법이 다르다.
- "수정 필요" 판정의 수(45건쯤)와 `main`을 받아 맞춘 커밋의 재검토 수(적어도 12건)는 댓글의 앞 여섯 줄을 글로 찾은 어림이다. 댓글을 모두 읽지는 않았다.
- 실제 모델에 쓴 금액(11달러쯤)은 작업 파일들의 어림을 더한 것이고 청구된 금액이 아니다. 어림을 적지 않은 작업(T-051, T-053)의 것은 빠져 있다.

**사람 결정이 필요한 것.** 지금은 없다. M3의 시연 시나리오와 범위(M3a만 할지)는 T-081이 묻는다. 다음 후보가 폐쇄망 검증이면 사람이 준비할 것(GPU 환경이나 오픈 모델의 엔드포인트, NVIDIA 구성품의 라이선스 결정)을 `m3-proposal.md` 3절에 미리 적었다.
