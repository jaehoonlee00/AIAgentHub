# Langfuse 확인 명령이 계약의 메시지 형식을 쓰게 하기

- 제안한 작업: T-026
- 필요한 역할: platform-dev
- 고칠 경로: infra/langfuse/

## 무엇이 왜 필요한가

`infra/langfuse/verify.py`는 메시지를 `[{"role", "content"}]`로 보낸다. 계약(`contracts/telemetry/span-attributes.schema.json`의 설명)과 하네스는 `[{"role", "parts"}]`를 쓰고, 출력에는 `finish_reason`도 있다. 스키마는 글인지만 보므로 검사는 통과한다. `parts` 형식으로 바꿔 띄워 보고 화면에 메시지가 읽을 수 있게 나오는지 적는다. `infra/langfuse/README.md`의 "`contracts/telemetry/`를 따르는 스팬 셋"도 그때 맞는 말이 된다.

## 이것이 없으면

막히는 작업은 없다. `parts` 형식의 표시는 T-021에서 처음 보게 된다.
