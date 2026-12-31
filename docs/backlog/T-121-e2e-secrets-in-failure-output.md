---
id: T-121
title: 종단 시험이 실패할 때 토큰과 키가 출력에 남지 않게 하기, 경계의 단언 보강
role: qa-engineer
status: todo
phase: 5
milestone: M3
depends_on: [T-103, T-120]
owns: [evals/src/, evals/tests/, evals/e2e/conftest.py, evals/e2e/failure_boundary/, evals/e2e/contract/, evals/e2e/once/]
---

## 목표

T-109의 종단 시험은 Keycloak의 로그인 토큰과 비밀번호를 다룬다. 지금의 시험 기반은 실패할 때 pytest가 인자를 찍어 토큰의 일부가 공개 저장소의 CI 로그에 남을 수 있다. T-109보다 먼저 이 길을 닫고, 같은 파일들에 남은 경계의 단언을 함께 채운다.

## 산출물

1. **비밀이 실패의 출력에 남지 않는다.**
   - `Stack._run`이 예외로 끝나면 pytest가 `stdin`(`Authorization` 헤더가 들어 있다)을 찍는다. `call_tool`, `send_arguments` 안에서 예외가 나면 `token` 인자가 찍힌다. `stdin`만 감싸는 것으로는 모자란다. 토큰과 비밀번호의 값을 `repr`에 드러나지 않는 형으로 만들고 도우미의 인자까지 그 형으로 넘긴다. T-109가 로그인 토큰과 비밀번호에 그대로 쓸 수 있어야 한다.
   - `test_ac16_secrets.py`의 `assert find_secrets(...)`처럼 비교 없이 쓴 단언은 실패하면 인자(시험용 모델 키)를 찍는다. 결과를 변수로 받아 견준다.
2. **AC-15의 쓰기 도구 쪽.** 사용자나 에이전트가 빠진 토큰의 `request_budget_transfer`가 접수되지 않고, 그 감사 기록이 T-120이 고친 스키마로 읽힌다. 접수 키는 맞고 `X-Tool-Call-Id`가 둘인 경우도 본다.
3. **AC-16.** DB가 멈춘 동안 부른 쪽과 승인권자가 받은 답도 뒤진다.
4. **한 줄짜리 단언.**
   - `evals/e2e/contract/conftest.py`의 `check_did_not_answer()`에 부른 쪽이 받은 글(`call.text`)의 단언을 더한다. M2의 시험에 있던 것이다(PR 115).
   - `test_contract_check_edges.py`의 `test_amount_is_judged_as_the_gateway_passes_it_on`에 접수된 값의 단언(`sent.result["structuredContent"]["amount"] == PER_REQUEST_LIMIT`)을 더한다. 파일의 머리글이 AC-M3-07의 파일도 가리키게 한다.
5. **AC-M3-08의 두 승인이 반드시 겹치게 한다.** 지금은 앞의 실행이 커밋 앞에서 3초 멈출 뿐이라, 둘째가 3초 넘게 늦으면 차례로 보낸 것이 되고도 통과한다. 첫 승인의 `test_pause.waiting` 로그를 본 뒤 둘째를 보내고, 둘째를 보낸 때가 첫 승인의 답이 오기 전인 것을 단언한다(PR 116).
6. `evals/e2e/once/test_intake_answer_lost.py`의 502 시험에서 같은 `call_id`의 감사 기록이 둘인 것을 단언한다(PR 116).

## 완료 기준

- 일부러 실패시킨 pytest의 출력에 토큰, 비밀번호, 모델 키의 값이 없는지 보는 시험이 `make check`에서 돈다. 마지막 프레임이 `_run`인 경우, `call_tool`인 경우, `send_arguments`인 경우, 비밀을 찾는 단언이 실패한 경우를 본다. 고치기 전의 코드에서는 실패하는 것을 확인했다.
- 2~6의 단언이 종단 구성에서 통과한다. 구현의 틀린 곳을 찾았을 때는 T-098의 완료 기준과 같게 한다.
- `make check`, `make e2e`가 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- T-105~T-108과 함께 돌 수 있다. 경로가 겹치지 않는다. T-109만 이것을 기다린다.
- 지금의 토큰은 시험 키로 서명한 수명 5분의 것이고 앞부분이 잘려 찍혀 위험이 낮다. 단계 2의 신원이 들어오면 달라진다.
- 실제 모델은 부르지 않는다.

## 결과

(끝낼 때 채운다)
