---
id: T-146
title: M4의 통합 검증과 시연 절차
role: qa-engineer
status: todo
phase: 5
milestone: M4
depends_on: [T-143, T-144, T-145]
owns: [docs/prd/m4-verification.md, docs/prd/m4-demo.md, evals/]
---

## 목표

자동 기준과 브라우저 기준이 채워졌는지 확인해 보고로 남기고, 사람이 브라우저로 따라 할 시연 절차를 쓴다.

## 산출물

- `docs/prd/m4-verification.md`: AC-M4-01~22의 판정과 근거(시험 파일, 돌린 명령). `docs/architecture/m4.md` 10절의 "확인하지 못한 것"을 줄마다 다시 본다. 받아들인 한계.
- AC-M4-24: 콘솔을 붙인 구성에서 M1~M3의 자동 기준을 모두 다시 돌린다. `E2E_STAGE=1`과 `E2E_STAGE=2`를 모두 돌린다. 뒤의 것은 CI에 없다.
- AC-M4-25: `docs/prd/m4-demo.md`에 `docs/prd/prd-m4.md` 4.1절의 열 단계를 적고 처음의 원장에서 끝까지 따라 한다. 단계마다의 화면을 `evals/demo/images/`에 남긴다. 화면에 비밀이 없어야 한다.

## 완료 기준

- 한 커밋에서 돌린 결과로 판정했다. 실패는 실패로 적고 판정을 고쳐 통과시키지 않는다. 구현의 문제는 `docs/backlog/inbox/`에 제안하고 조정자에게 알린다.
- 실제 모델은 부르지 않는다. AC-M4-23은 T-147의 자리로 비워 둔다.
- M4의 작업 가운데 모델에 가는 글을 바꾼 것이 없는지 diff로 확인했다.
- `make check`, `make check-integration`이 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 시연 절차는 프로젝트 소유자가 저장소의 세부를 모른다고 보고 쓴다. 콘솔은 `localhost`, 나머지는 `127.0.0.1`로 적는다.
- 단계 2의 종단 시험 전체는 47분쯤 든다(M3). 브라우저 시험이 더해져 더 길다.

## 결과

(끝낼 때 적는다)
