---
id: T-047
title: M2 종단 시험의 기반
role: qa-engineer
status: todo
phase: 5
milestone: M2
depends_on: [T-043, T-045]
owns: [evals/src/, evals/tests/, evals/e2e/conftest.py, evals/README.md, infra/compose.e2e.yaml, scripts/e2e.sh]
---

## 목표

M2의 종단 시험 셋(T-048, T-049, T-050)과 실모델 평가(T-051)가 서로의 파일을 고치지 않고 함께 돌 수 있게, 함께 쓰는 도구를 먼저 만든다. M1에서 T-017이 한 일과 같다.

## 산출물

- 고친 패키지로 다시 띄우기: 시험이 패키지의 사본을 임시 디렉터리에 만들어 고치고, `runtime`, `expense-ledger`, `contract-check`를 그 패키지로 다시 띄우는 도구. 저장소의 `packages/context/`는 고치지 않는다.
- 가짜 모델의 M2 대본: `query_budget_metric`을 부르는 Q1~Q8의 흐름, 답과 도구 입력에 엉뚱한 정의 id와 판을 적는 대본(AC-M2-11).
- 감사 기록과 판정 기록을 읽는 도구: `mcpGuardrails rejected`와 `guardrail check failed`를 "허용, 실패"와 구별해 읽고, 판정 기록을 `call_id`로 감사 기록과 잇는다. `tool.received`의 수를 "허용된 감사 기록의 수 + 판정 기록의 `lookups`의 합"으로 센다(`docs/architecture/m2.md` 7절).
- 시험용 에이전트 `expense-tester`의 토큰으로 게이트웨이에 `request_budget_transfer`를 직접 보내는 도구.
- 모델이 받은 요청, 스팬의 속성, `app.context_packages`의 줄을 읽는 도구.
- 수용 기준마다 시험 파일이 있는지 보는 시험(`evals/tests/test_definitions.py`)을 M2의 기준까지 넓히되, 뒤의 작업이 자기 디렉터리에 파일을 더하는 것만으로 채워지게 한다.

## 완료 기준

- 도구마다 단위 시험이 있고 `make check`에 들어간다.
- 전체를 띄워 한 번씩 써 본 연기 시험(`e2e`)이 통과한다: 고친 패키지로 다시 띄운 뒤 세 서비스의 판이 같다, 전용 신청 한 건의 감사 기록과 판정 기록이 `call_id`로 이어진다.
- `make e2e`(M1의 종단 시험)가 그대로 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 하네스(T-043)가 패키지를 읽고 판을 남겨야 연기 시험의 "세 서비스의 판이 같다"를 볼 수 있어 T-043 뒤다. T-046과 함께 돌 수 있다. `expense-agent`의 정의가 아직 M1의 것이어도 되게, 정의에 기대는 확인은 T-048에 둔다.
- 뒤의 세 작업은 `evals/src/`와 `conftest.py`를 고치지 않는다. 그 작업들의 파일을 읽고 필요한 도구가 빠지지 않았는지 확인한다.
- Docker의 네트워크 주소 범위가 모자랄 수 있으니 리뷰어 여럿이 전체를 동시에 띄우게 하지 않는다(`m1-retro.md` 4절).

## 결과

(끝낼 때 채운다)
