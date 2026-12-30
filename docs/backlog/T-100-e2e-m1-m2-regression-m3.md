---
id: T-100
title: M3 구성에서 M1과 M2의 종단 시험 다시 맞추기 (AC-M3-22)
role: qa-engineer
status: todo
phase: 5
milestone: M3
depends_on: [T-097]
owns: [evals/e2e/main_path/, evals/e2e/failure_boundary/, evals/e2e/smoke/, evals/e2e/context/, evals/e2e/contract/]
---

## 목표

M1의 16개와 M2의 19개가 M3의 구성에서도 통과하는지 본다(`docs/prd/prd-m3.md` 5.1절). 33개는 그대로이고 둘(AC-08, AC-M2-10)은 뜻을 지켜 바뀌었다. 구현 작업(T-088, T-091, T-094)이 깨진 시험을 그때그때 고쳤으므로, 여기서는 그 고침이 기준의 뜻을 지켰는지 한 번에 보고 남은 것을 채운다.

## 산출물

- 5.1절의 표와 시험을 하나씩 견준 대응표(기준, 시험 파일, 바뀐 것)를 "결과"에 적는다. T-088, T-091, T-094의 PR이 고친 시험마다 기준의 뜻이 그대로인지 본다. 무르게 된 것이 있으면 되돌린다.
- AC-08: 시연 에이전트의 신원으로 `approve_transfer_request`를 부르면 `reason: Authorization`으로 거부되고 MCP 서버에 닿지 않는다.
- AC-15: 신원이 빠진 호출은 M1의 조회 도구로 본다. 전용 신청으로 보면 `control_denied identity`다.
- AC-16의 문자열 찾기: T1의 신청과 승인을 더해 돌리고, 신청의 저장소(`ledger`의 두 표), 승인 창구의 기록, 판정 기록, 새 컨테이너 셋의 로그를 찾는 곳에 넣는다. 찾는 문자열에 새 DB 역할 둘의 비밀번호를 더한다.
- AC-M2-10의 시험은 AC-M3-07(T-098)이 이으므로, 여기 남기는 것은 M2에서 그대로인 판정뿐이다. 겹치는 것은 지운다.

## 완료 기준

- `make e2e`에서 M1과 M2의 자동 기준이 모두 통과한다. 건너뛴 시험이 없다.
- 처음의 원장에서 본다. 시험이 신청이나 전용을 남기면 되돌린다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus.
- 실모델 셋(AC-05, AC-11, AC-14)과 M2의 실모델 기준은 T-103이 다시 돌린다.
- T-098, T-099와 함께 돈다.

## 결과

(끝낼 때 채운다)
