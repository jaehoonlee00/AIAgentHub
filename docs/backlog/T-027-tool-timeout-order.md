---
id: T-027
title: 도구 호출의 시간 제한을 게이트웨이까지 맞추기
role: architect
status: todo
phase: 6
milestone: M1
depends_on: [T-021]
owns: [contracts/gateway/, contracts/common.md, services/gateway/]
---

## 목표

agentgateway 1.8.1은 MCP 서버의 응답을 10초까지만 기다린다. 우리 설정과 계약에는 이 값이 없어서, 하네스의 `TOOL_TIMEOUT_SECONDS`(기본 60초)가 듣지 않는다(`docs/prd/m1-verification.md`의 "찾은 것"). 원장의 조회 제한(15초)도 10초보다 길어 듣지 않을 것으로 본다. 세 제한의 크기 순서를 계약에 정하고 게이트웨이 설정을 거기에 맞춘다.

## 산출물

- 게이트웨이가 MCP 서버를 기다리는 시간을 설정으로 정할 수 있는지 실제 agentgateway로 확인한 결과. 방법은 T-021에서 확인하지 않았다.
- `contracts/common.md`와 `contracts/gateway/README.md`에 세 제한의 값과 순서(도구 < 게이트웨이 < 하네스), 게이트웨이가 끊었을 때 감사 기록과 하네스에 보이는 모습.
- `contracts/gateway/reference-config.yaml`과 `services/gateway/`의 두 설정에 그 값. 설정 검사가 이 값도 본다.
- 정한 제한 바로 아래의 지연은 성공하고 위의 지연은 실패하는 `integration` 시험.

## 완료 기준

- 위의 시험이 실제 agentgateway로 통과한다. 제한을 넘긴 호출의 감사 기록이 `contracts/gateway/README.md`의 "읽기" 표대로 읽힌다.
- 설정으로 바꿀 수 없으면 그렇게 적고, 10초를 계약의 값으로 삼아 `TOOL_TIMEOUT_SECONDS`와 원장의 조회 제한을 그 아래로 맞추는 제안을 `docs/backlog/inbox/`에 낸다. 게이트웨이를 고쳐 쓰거나 다른 것으로 바꾸지 않는다.
- `architect`(작성자와 다른 맥락)와 `security-reviewer`의 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- **계약과 설정을 한 PR에 담는다.** `services/gateway/check_config.py`가 두 설정을 기준 설정과 비교하므로, 기준 설정만 고친 PR은 `make check`를 통과하지 못한다. `docs/03-workflow.md`의 "계약 먼저"에서 DB의 표 정의를 예외로 둔 것과 같은 이유다.
- T-021이 본 것: `list_expenses`를 45초 미루고 부르면 10.0초에 실패하고, 감사 기록에 `reason: MCP`, `error: mcp: failed to send message: http upstream error: http request failed: upstream call timeout`, `duration: 10001ms`가 남는다. "읽기" 표로는 "그 밖의 `reason`: 허용, 실패"다.
- 설정, 설정 검사, 시험은 `services/gateway/`(기본 담당 `backend-dev`)에 있지만 한 PR이어야 해서 값과 순서를 정하는 `architect`가 함께 맡는다. `contracts/common.md`와 `contracts/gateway/README.md`의 글만 먼저 병합하는 것은 막지 않는다.
- 원장의 조회 제한이 듣지 않는다는 것은 추론이다. `TEST_DELAY_*`의 지연은 그 제한 밖에서 돌아 이 지연으로는 시험할 수 없다.
- `evals/demo/delay.yaml`의 9초는 지금의 10초에 맞춘 값이다. 제한을 10초보다 줄이지 않으면 고칠 것이 없다. 줄여야 하면 `inbox/`에 제안한다.
- M1의 도구는 0.1초 안에 끝나 지금 막히는 작업은 없다. 쓰기 도구는 실행됐는데 실패로 전해질 수 있으므로, **쓰기 도구를 여는 작업보다 앞서야 한다.**
- T-021의 제안(`inbox/T-021-gateway-upstream-timeout.md`)을 옮긴 것이다.

## 결과

(끝낼 때 채운다)
