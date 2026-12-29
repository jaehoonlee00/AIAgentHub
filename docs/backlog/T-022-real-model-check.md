---
id: T-022
title: 실제 모델로 답 확인
role: qa-engineer
status: done
phase: 5
milestone: M1
depends_on: [T-021]
owns: [docs/prd/m1-verification.md, docs/prd/m1-demo.md, evals/real_model/]
---

## 목표

실제 모델로 AC-05, AC-11, AC-14를 확인해 M1의 마지막 세 기준을 채운다.

## 산출물

- T-020의 명령을 실제 모델로 돌린 결과 파일.
- `docs/prd/m1-verification.md`의 세 기준과 M1 완료 여부 갱신.

## 완료 기준

- AC-05 세 번, AC-11 한 번 이상, AC-14 한 번 이상을 돌렸고 실행 횟수와 통과 수를 적었다. 실패한 실행도 빼지 않는다.
- 실제 모델로 `docs/prd/m1-demo.md`의 시연 절차를 따라 했고, 남은 표시를 지우거나 고쳤다.
- 통과하지 못하면 원인을 지침, 도구, 모델로 나눠 적고 `docs/backlog/inbox/`에 제안한다. M1을 완료로 쓰지 않는다.
- 결과 파일과 보고에 키와 엔드포인트 주소가 없다. `make check`가 통과한다.

## 참고

- **사람이 준비할 것이 있다.** 실행 환경에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`가 있어야 하고, 환경의 네트워크 설정이 그 주소를 허용해야 한다. 하나라도 없으면 무엇이 없는지 적고 `blocked`로 둔다. 다른 모델이나 가짜 모델로 대신하지 않는다.
- 클라우드 세션에서는 컨테이너의 바깥 통신도 프록시와 그 인증서를 거쳐야 할 수 있다. `~/.ccr/README.md`를 보고 실행할 때만 주고, 저장소에 고정하지 않는다.
- 자동 기준 13개가 모두 통과한 상태일 때만 M1을 완료로 적는다.
- 이 작업이 막혀 있어도 T-023은 진행한다.

## 결과

**한 일**

- 상용 모델 `gpt-5.4-mini`로 `evals/real_model/`의 평가를 한 번 돌렸다. AC-05 3번 가운데 3번, AC-11 3번 가운데 3번, AC-14 3번 가운데 3번 통과했다. 실패하거나 빼거나 다시 돌린 실행은 없다. 결과 파일은 `evals/real_model/results/20261229T070938Z.json`이다.
- 아홉 답의 원문을 모두 읽었다. 금액이 엉뚱한 항목에 붙은 답은 없었다.
- 같은 모델로 `docs/prd/m1-demo.md`를 처음부터 끝까지 따라 했고(강제 종료와 재개는 세 번), **[실모델]** 표시를 본 것으로 고쳤다.
- `docs/prd/m1-verification.md`의 세 기준을 통과로 바꾸고 **M1을 완료로 적었다.**

**검증**

- `main`의 `12dd56c`에서 `make e2e` 26개 통과. 같은 커밋의 CI에서 `make check`, `make check-integration` 통과. 자동 기준 13개가 통과한 상태다.
- 실행 구성: `make up-langfuse`로 띄운 전체에서 `runtime`의 모델 설정만 바꿨다. 클라우드 세션이라 `runtime`이 세션의 프록시를 거치게 구성을 덧붙였다(`evals/real_model/README.md`의 "클라우드 세션에서"). 키는 프록시가 붙였고 저장소, 결과 파일, 보고에 키와 엔드포인트 주소가 없다.

**실제 모델에서 본 것**

- 모델은 첫 응답에서 도구 셋을 한꺼번에 부른다. 그래도 재개는 끊긴 `list_expenses`만 다시 불렀다(세 번 가운데 세 번).
- Langfuse에 모델 호출마다 토큰 수와 비용이 나온다. 시연 한 번이 0.01달러쯤이다.
- 첫 질문의 답 아홉 가운데 둘이 묻지 않은 제안으로 끝났다. 기준에는 걸리지 않는다.

**가정한 것, 확인하지 못한 것**

- 모델 하나, 기준마다 세 번이다. 다른 모델과 더 많은 실행은 확인하지 않았다.
- 키를 `.env`에 넣고 `make up`만으로 실제 모델에 닿는 길은 확인하지 않았다.
- 여러 도구가 도는 중에 다른 도구가 끝나기 전에 죽이는 경우는 만들어 보지 않았다.
- 문서의 Langfuse 그림은 가짜 모델의 것 그대로다. `evals/demo/images/`는 이 작업의 경로가 아니다.

**새로 생긴 일**

- `docs/backlog/inbox/T-022-cloud-real-model-run.md`
- `docs/backlog/inbox/T-022-unsolicited-offer.md`

**사람 결정이 필요한 것**: 없다.
