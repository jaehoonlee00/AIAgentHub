---
id: T-047
title: M2 종단 시험의 기반
role: qa-engineer
status: done
phase: 5
milestone: M2
depends_on: [T-043, T-045]
owns: [evals/src/, evals/tests/, evals/e2e/conftest.py, evals/e2e/base/, evals/README.md, infra/compose.e2e.yaml, scripts/e2e.sh]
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

도구의 쓰는 법은 `evals/README.md`의 "도구"와 "띄워 둔 전체 구성"에 있다.

**만든 것**

- 고친 패키지로 다시 띄우기: `stack.edit_package(change)`. 사본은 `infra/.local/e2e-context-packages`에 두고 `CONTEXT_PACKAGES_DIR`로 붙인다. 세 서비스가 읽은 판이 파일의 판과 같은지까지 본다. 서비스를 골라 띄우면 판이 어긋난 상태가 된다.
- 되돌리기: 시험이 끝나면 `postgres`, `expense-ledger`, `contract-check`, `gateway`, `runtime`을 모두 띄우고, 원본이 아닌 판을 읽은 서비스를 다시 띄운다.
- 가짜 모델의 대본: `scenarios.py`의 Q1~Q8(`conversation`)과 엉뚱한 id와 판을 적는 `misled`.
- 기록 읽기: `read_audit`이 행동 계약의 거부를 "거부, 실행 안 됨"으로 읽고 까닭(`refusal`)을 준다. `read_decisions`, `decisions_of`(`call_id`로 잇기), `expected_received`(호출 수의 셈).
- 직접 보내기: `stack.request_transfer()`, 입력을 글 그대로 보내는 `stack.send_arguments()`.
- 읽기: 모델이 받은 정의(`injected`), 스팬의 근거(`span_context`. 약속과 다른 점은 `span_problems`가 함께 본다), `stack.context_packages()`, `stack.recall_package(판)`.
- 기준과 파일의 대응: `evals/README.md`의 M2 표. 작업의 `status`가 `done`인데 표의 자리에 파일이 없으면 `make check`가 실패한다. 뒤의 작업은 표를 고치지 않는다.

**확인한 것** (전체를 띄운 시험 `evals/e2e/base/`)

- 고친 패키지로 다시 띄우면 세 서비스, 모델이 받은 요청, 도구 결과, 스팬의 판이 같다. 하네스에서 진짜 게이트웨이를 거친 `query_budget_metric`이 바뀐 값(22,750,000)을 준다.
- 전용 신청의 감사 기록과 판정 기록이 `call_id`로 이어진다. 통과, 계약 위반, 허용 목록의 거부가 서로 구별된다.
- 검사 서비스가 내려간 동안 하네스를 거친 질문은 도구가 `call_failed`로 끝나고 실행은 끝까지 간다.
- 판으로 내용을 되찾는 명령이 `runtime` 컨테이너에서 돈다(`docs/architecture/m2.md` 10절이 여기로 넘긴 것).
- 부서가 두 번 든 조회를 원장이 뒤의 값으로 실행했다. 감사 기록의 입력도 그 값이다.

**검토에서 고친 것.** 커밋 64cde94에서 `security-reviewer`는 "병합 가능", `code-reviewer`는 "수정 필요"였다. DB를 멈춘 시험 뒤에 원장의 연결 풀이 늦게 다시 이어져 다음 시험이 가끔 실패했다. DB를 다시 띄울 때 `expense-ledger`와 `runtime`도 다시 띄우게 했다. 멈춘 시간을 0초에서 25초까지 바꿔 여덟 번 돌렸고 되돌린 직후의 신청이 모두 통과했다. 그 밖의 제안도 반영했다.

**알릴 것**

- `docs/backlog/inbox/T-045-gateway-wiring-followups.md`를 지웠다. 남아 있던 세 항목(감사 기록 읽기, `contract-check` 되돌리기, 판정 기록 읽기)이 이 작업에서 끝났다.
- PostgreSQL을 멈추면 사유가 `lookup_failed`가 아니라 `lookup_timeout`이다. `docs/backlog/inbox/T-047-stopped-database-is-a-timeout.md`에 적었다. T-049의 기대값에 닿는다.
- `evals/e2e/base/`를 `owns`에 더했다. 연기 시험을 둘 자리가 원래 목록에 없었고, `smoke/`는 T-050의 것이다.
- `infra/compose.e2e.yaml`과 `scripts/e2e.sh`는 고칠 것이 없었다. 게이트웨이의 설정을 바꾸는 도구는 쓰는 작업이 없어 만들지 않았다.
- 하네스를 거친 조회의 시험은 `expense-agent` 정의의 사본에 `context`와 도구를 더해서 본다. T-046이 병합되면 더할 것이 없어질 뿐 시험은 그대로 돈다.
