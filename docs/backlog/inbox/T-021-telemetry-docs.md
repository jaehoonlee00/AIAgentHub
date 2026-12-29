# 하네스의 트레이스를 Langfuse에서 본 것을 계약 문서에 적기

- 제안한 작업: T-021
- 필요한 역할: architect
- 고칠 경로: contracts/telemetry/README.md, docs/architecture/m1.md, docs/spikes/stack-check.md

## 무엇이 왜 필요한가

`contracts/telemetry/README.md`는 `parts` 형식의 메시지와 하네스가 보낸 트레이스를 "아직 Langfuse에서 보지 않았다. T-021이 확인한다"고 적는다. T-021이 확인했다(`docs/prd/m1-verification.md`의 "Langfuse에서 본 것"). 둘 다 읽을 수 있게 나온다. 다른 두 문서에도 같은 말이 있으면 고친다.

`inbox/T-026-verify-message-format.md`(확인 명령의 형식 맞추기)와 함께 처리하면 된다. 화면 확인은 끝났으므로 그 제안에는 `verify.py`를 고치는 일만 남는다.

## 이것이 없으면

막히는 작업은 없다. 뒤의 작업이 이미 확인한 것을 다시 확인할 수 있다.
