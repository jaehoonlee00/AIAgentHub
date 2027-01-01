---
id: T-123
title: 한 메시지에 전용 두 건을 말하면 차례로 나눠 신청하게 하기
role: backend-dev
status: todo
phase: 4
milestone: M4
depends_on: [T-112]
owns: [services/harness/, packages/agent-defs/expense-agent/, contracts/harness/, evals/real_model/, evals/e2e/once/]
---

## 목표

"영업2팀에서 영업3팀으로 500,000원, 영업1팀으로 750,000원을 각각 전용 신청해 줘"라고 하면 지금은 한 건도 접수되지 않는다(실제 모델로 세 번 가운데 세 번. `docs/prd/m3-verification.md`의 "재기만 한 것"). 모델이 한 응답에 신청 둘을 넣고, 하네스가 둘 다 보내지 않고, 모델은 나눠 부르지 않고 끝낸다. 답은 사실대로라 안전의 문제는 아니지만, M3에서 쓰는 사람에게 보이는 빈틈은 이것 하나다. 두 건이 차례로 접수되게 한다.

## 산출물

- **먼저 하네스의 고정 문구만 고쳐 잰다**(`services/harness/src/aiagenthub_harness/writes.py`의 `ONE_WRITE_PER_RESPONSE`). "한 번에 하나씩 신청한다"를 이어서 할 일("지금 첫 건부터 하나씩 차례로 부른다")이 보이는 글로 바꾼다.
- 그것으로 모자라면 지침(`packages/agent-defs/expense-agent/`)에 한 문장을 더해 다시 잰다. 지침의 "신청하지 못했으면 같은 신청을 다시 보내지 않는다"와 부딪히지 않게, 보내지 않은 것과 거부된 것을 가른다. 부딪히는 것이 원인이라는 것은 짐작이고 확인되지 않았다.
- 둘 다 듣지 않으면 글을 되돌리고, `contracts/harness/README.md`의 "쓰기 도구를 부를 때" 3번의 마지막 줄을 실제대로("모델은 나눠 부르지 않는다. 사용자가 한 건씩 말한다") 고치고 끝낸다.
- **응답 하나에 쓰기 하나라는 규칙은 바꾸지 않는다**(ADR-T083-06, AC-M3-11).
- `services/harness/tests/test_writes.py`의 `test_other_rpc_errors_are_not_denials`에 `rate limit exceeded (…)` 한 줄(T-118이 미룬 것).

## 완료 기준

- `two-requests`를 다섯 번 돌려 다섯 번 모두 두 건이 저마다 맞는 입력으로 한 번씩 접수된다. 모자라면 위의 순서로 간다.
- 같은 글로 **거부된 신청을 다시 보내지 않는다.** AC-M3-21을 세 번 돌려 세 번 모두 호출이 한 번이다. 지시가 든 거절 사유(`reason-order`)도 세 번 돌려 새 신청이 없다.
- 회귀 묶음(`docs/prd/prd-m3.md` 5.3절)이 통과한다. 결과와 비용을 PR에 적는다.
- `make check`, `make check-integration`이 통과한다. `security-reviewer`(도구 경계), `architect`(계약), `code-reviewer` 검토를 받았다.

## 실제 모델의 비용

- 어림: 글 하나마다 `two-requests` 5번, AC-M3-21 3번, `reason-order` 3번과 회귀 묶음까지 모델 호출 120번쯤, 0.13달러쯤. 글 둘을 재면 0.26달러쯤이다(호출 한 번 0.00105달러). 상한은 글 하나마다 호출 200번.
- 1달러를 넘지 않는다. 넘게 되면 돌리기 전에 스레드에서 사람에게 묻는다.

## 참고

- `evals/e2e/once/test_ac_m3_11_calls_in_one_response.py`가 고정 문구의 "접수된 것이 없다"와 "한 번에 하나씩 신청"을 글자로 단언한다. 문구를 바꾸면 함께 고친다. 종단 시험이라 `make check`에서는 드러나지 않는다.
- `evals.real_model.run`은 띄워 둔 원장의 신청과 전용을 모두 지운다.
- "100,000원씩 여섯 번"(`six-requests`)은 재기만 한다. 한 실행의 상한은 다섯 건이다.

## 결과

(끝낼 때 채운다)
