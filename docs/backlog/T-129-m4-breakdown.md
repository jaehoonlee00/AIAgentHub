---
id: T-129
title: M4 작업 분해
role: product-planner
status: todo
phase: 3
milestone: M4
depends_on: [T-128]
owns: [docs/backlog/, docs/00-charter.md]
---

## 목표

M4의 아키텍처와 계약(T-128)을 PR 하나로 끝나는 크기의 작업으로 나눈다. 어디서 끊을지는 설계자의 판단(`docs/architecture/m4.md`의 "구현의 순서")을 따른다.

## 산출물

- 모듈별 작업 파일. `owns`는 `docs/04-module-map.md`를 따르고, 함께 진행될 작업끼리 겹치지 않는다. 화면의 작업은 `apps/console/` 안에서 화면마다 나눈다.
- 통합 검증, 실제 모델 확인, 회고와 다음 마일스톤 제안의 작업 파일.
- `docs/backlog/inbox/`에 쌓인 제안을 작업으로 옮기거나 닫는다. `docs/prd/m3-retro.md` 6절에서 미룬 것도 다시 보아, M4에서 볼 것은 작업에 넣는다.
- `docs/00-charter.md`의 결정 표에 아직 없는 L0 ADR(ADR-0019와 그 뒤의 것)을 한 줄씩 더한다.

## 완료 기준

- 수용 기준마다 그것을 채우는 작업과 확인하는 작업이 있다.
- 실제 모델을 부르는 작업에는 호출 수와 비용의 어림, 호출 상한이 적혀 있다(`docs/03-workflow.md`).
- 병합이 한 줄로 서는 것을 헤아려, 서로 기다리지 않는 작업이 동시에 셋을 넘지 않아도 가장 긴 줄이 막히지 않게 순서를 적었다.
- `make check`가 통과한다. `architect`와 `code-reviewer` 검토를 받았다.

## 결과

(끝낼 때 적는다)
