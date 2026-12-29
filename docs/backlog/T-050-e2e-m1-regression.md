---
id: T-050
title: M2 구성에서 M1의 종단 시험 다시 맞추기
role: qa-engineer
status: todo
phase: 5
milestone: M2
depends_on: [T-046, T-047]
owns: [evals/e2e/main_path/, evals/e2e/failure_boundary/, evals/e2e/smoke/]
---

## 목표

M2 구성(패키지, 검사 서비스, 바뀐 `expense-agent`)에서 M1의 자동 기준 13개가 계속 통과하는지 확인하고, 세는 법과 찾는 곳이 넓어진 둘을 고친다(AC-M2-19).

## 산출물

- AC-06: `tool.received`의 수를 T-047의 도구로 센다. 시연 에이전트의 대화에서는 M1과 같은 수다. 시험용 에이전트로 전용 신청을 보내는 두 시험(`smoke/test_controls.py`, `failure_boundary/test_ac08_denied_tool.py`)은 T-045가 기대값만 먼저 맞춰 두었다. 이 둘도 T-047의 도구로 다시 센다.
- AC-16: 문자열 찾기를 Q1 한 번과 AC-M2-10의 호출을 더해 돌리고, 찾는 곳에 판정 기록 파일, `app.context_packages`의 내용(판으로 되찾은 것 포함), `contract-check`의 로그와 환경을 더한다. 검사 서비스에 새 자격증명이 없다는 것도 본다.
- 지침에서 용어 절이 빠지고 도구가 하나 는 것 때문에 달라진 기대값(가짜 모델의 대본, 도구 목록의 수)을 맞춘다. 기준의 뜻을 무르게 하지 않는다.

## 완료 기준

- M1의 자동 기준 13개의 시험이 M2 구성에서 통과한다. 고친 시험마다 무엇을 왜 고쳤는지 "결과"에 적는다. 시험을 건너뛰거나 지우지 않는다.
- 넓힌 AC-16에서 시험용 문자열이 나오지 않는다.
- `make e2e`와 `make check`가 통과한다. `security-reviewer`(AC-15, AC-16의 시험)와 `code-reviewer` 검토를 받았다.

## 참고

- 실모델 기준 셋(AC-05, AC-11, AC-14)은 T-051과 T-054가 한다.
- 함께 쓰는 도구는 T-047의 것을 쓴다. `evals/src/`와 `conftest.py`는 고치지 않는다.

## 결과

(끝낼 때 채운다)
