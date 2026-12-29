# 도구 결과 속성이 JSON인지 글인지 정하기

- 제안한 작업: T-015
- 필요한 역할: architect
- 고칠 경로: contracts/telemetry/span-attributes.schema.json

## 무엇이 왜 필요한가

스키마의 맨 위 설명은 `*.result`의 값이 JSON을 글로 바꾼 것이라고 하고, `gen_ai.tool.call.result`의 설명은 모델에게 돌려준 글이라고 한다. 도구가 실패하면 그 글은 JSON이 아닌 고정 문구라서 둘을 함께 지킬 수 없다. 권장은 "모델에게 돌려준 글 그대로"다. `evals/`의 `span_problems`는 정해질 때까지 이 속성이 JSON인지 보지 않는다.

## 이것이 없으면

막히는 작업은 없다. T-016이 어느 쪽인지 스스로 골라야 한다.
