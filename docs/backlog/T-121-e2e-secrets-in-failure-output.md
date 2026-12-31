---
id: T-121
title: 종단 시험이 실패할 때 토큰과 키가 출력에 남지 않게 하기, 경계의 단언 보강
role: qa-engineer
status: done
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

**비밀이 실패의 출력에 남지 않는다**

- `aiagenthub_evals.secret`의 `Secret`이 값을 감싼다. `repr`과 `str`은 `<비밀>`이고 `reveal()`로만 꺼낸다. `str`의 하위형으로 만들지 않았다. pytest가 견준 두 글의 차이를 `repr` 없이 그대로 찍기 때문이다. f-문자열에 넣거나 글과 견주면 `TypeError`다.
- `make_token()`, `Stack.model_key`, `Stack.environment()`, `FakeModel.requests()`의 `authorization`이 `Secret`이다. `call_tool`, `send_arguments`, `set_model`, `ApprovalDesk.call`의 헤더, `_run`의 `stdin`, `find_secrets`가 `Secret`을 받는다.
- `subprocess.run`이 시간 제한이나 실행 실패로 예외를 내면 그 안의 프레임이 환경 변수(모델 키)와 표준 입력을 인자로 갖고 있다. `_run`이 종류만 남긴 새 예외로 바꾸고 잇지 않는다.
- `bearer()`는 헤더에 실을 수 없는 토큰(끝에 줄바꿈이 남은 것)을 미리 막는다. HTTP 클라이언트는 그 값을 오류 글에 적는다.
- `evals/tests/test_secret.py`가 일부러 실패하는 시험 19개를 다른 pytest로 돌려 출력을 뒤진다. 마지막 프레임이 `_run`(네 가지), `call_tool`, `send_arguments`인 경우와 비밀을 찾는 단언이 실패한 경우가 들어 있다. 값의 12글자 조각까지 찾는다. `evals/e2e/`의 단언이 `find_secrets`나 `reveal`을 바로 부르지 않는지도 본다.
- 감싸는 것을 잊은 글을 `Secret`과 견주거나 `bearer()`에 넘기면 예외가 나고, 그 글은 찍히지 않는다. `dump_json()`은 감싸지 않은 `bytes`만 거부하고 보통 글은 받는다(T-109가 바로잡은 글이다). `call_tool`처럼 도우미에 바로 넘긴 글은 도우미의 인자로 찍혔는데, T-109가 `call_tool`과 `send_arguments`에서 찍지 않고 거부하게 했다. 첫 보안 검토가 이 자리에서 글이 찍히는 것을 찾아 고쳤다.
- 고치기 전의 코드(ad0b85e)에 이름만 맞춘 얇은 `secret` 모듈을 붙여 첫 판의 시험을 돌리자 27개 가운데 23개가 실패했다. `_run`, `call_tool`, `send_arguments`에서 토큰이, 시작하지 못한 `subprocess`에서 모델 키와 비밀번호가 찍혔다.

**단언**

- AC-15: 사용자나 에이전트가 빠진 신청과 `X-Tool-Call-Id`가 둘인 신청이 `control_denied identity`로 막히고, 세 기록이 스키마로 읽힌다. 온전한 신청은 접수되는 대조군이 있다. 헤더를 두 번 싣는 길로 `call_tool(..., repeated=...)`을 더했다.
- AC-16: DB가 멈춘 동안 부른 쪽과 승인권자가 받은 답을 뒤질 곳에 더했다.
- `check_did_not_answer()`의 `call.text`, 접수된 금액, 파일의 머리글, 502 시험의 감사 기록 둘(같은 `call_id`와 접수 키)을 더했다.
- AC-M3-08: 첫 승인의 `test_pause.waiting`을 본 뒤 둘째를 보내고, 보낸 때가 첫 답보다 앞인 것을 단언한다.

구현의 틀린 곳은 찾지 못했다.

**검증** `make check` 통과. 종단 시험 134개를 세 구성으로 나눠 함께 돌려 모두 통과했다(45, 45, 44개. 묶음마다 22~26분). 실제 모델은 부르지 않았다.

**경로 밖에서 고친 것** 토큰의 형이 바뀌어 `evals/e2e/`의 `main_path/test_ac04_model_swap.py`, `smoke/test_smoke.py`, `control/test_ac_m3_06_who_may_approve.py`, `base/test_m2_tools.py`, `base/test_m3_tools.py`를 몇 줄씩 맞췄다. `evals/README.md`에 쓰는 법을 적었고, `scripts/e2e.sh`의 주석(셋으로 나눈다)을 넷으로 고쳤다. T-109의 작업 파일에 넘길 것을 적었다. `libs/context/tests/test_scope.py`의 속도 시험 하나는 짧은 글과 긴 글의 시간을 한 번씩만 재다가 이 PR의 CI에서 두 번 떨어졌다(7.5ms와 350ms). 앞서 도는 시험이 늘면서 파이썬의 전체 쓰레기 수집이 긴 글을 재는 사이로 옮겨 온 것으로 본다. 다섯 번 재서 가장 빠른 것으로 견주게 고쳤다.

**알릴 것 (T-109)** 로그인 토큰과 비밀번호는 받은 자리에서 `Secret`으로 감싸고 `bearer()`와 `dump_json()`으로 보낸다. 새 도우미가 실패하는 경우를 `test_secret.py`의 `CASES`에 더한다. `ApiClient`는 아직 이름만 받는다.

**남는 한계** `--showlocals`나 `--full-trace`로 돌리면 꺼낸 값이 지역 변수에서 찍힐 수 있다. 저장소와 CI는 쓰지 않는다. 컨테이너 안에서 난 오류 글과 서비스 로그는 이 방법으로 가리지 않는다. 그것은 AC-16이 본다.
