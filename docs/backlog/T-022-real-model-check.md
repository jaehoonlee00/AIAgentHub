---
id: T-022
title: 실제 모델로 답 확인
role: qa-engineer
status: todo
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

(끝낼 때 채운다)
