# 도구 호출의 시간 제한을 게이트웨이까지 맞추기

- 제안한 작업: T-021
- 필요한 역할: architect (계약), backend-dev (게이트웨이 설정)
- 고칠 경로: contracts/gateway/, contracts/common.md, services/gateway/

## 무엇이 왜 필요한가

agentgateway 1.8.1은 MCP 서버의 응답을 10초까지만 기다린다. 원장의 `list_expenses`를 45초 미루고 부르면 10.0초에 실패하고, 감사 기록에 `reason: MCP`, `error: mcp: failed to send message: http upstream error: http request failed: upstream call timeout`, `duration: 10001ms`가 남는다.

우리 설정에는 이 값이 없다. 그래서 하네스의 `TOOL_TIMEOUT_SECONDS`(기본 60초)가 듣지 않는다. 원장의 `READ_SECONDS`(15초)도 10초보다 길어, 조회가 그만큼 걸리면 원장이 돌려주는 조회 실패 문구가 모델에게 닿지 않을 것이다. 이것은 추론이다. `TEST_DELAY_*`의 지연은 `READ_SECONDS`의 제한 밖에서 돌아 이 지연으로는 시험할 수 없다.

- 게이트웨이의 제한을 설정으로 정할 수 있는지 확인하고, 세 값의 크기 순서(도구 < 게이트웨이 < 하네스)를 계약에 적는다. 설정하는 방법은 T-021에서 확인하지 않았다.
- 정한 제한 바로 아래의 지연은 성공하고 위의 지연은 실패하는 시험을 더한다.
- `evals/demo/delay.yaml`의 9초는 이 10초에 맞춘 것이다. 바뀌면 함께 본다.

## 이것이 없으면

M1의 도구는 0.1초 안에 끝나 막히는 작업이 없다. 10초 넘게 걸리는 도구를 붙이는 순간 실패한다. 쓰기 도구라면 실행됐는데 실패로 전해질 수 있으므로, 쓰기 도구를 여는 작업보다 앞서야 한다.
