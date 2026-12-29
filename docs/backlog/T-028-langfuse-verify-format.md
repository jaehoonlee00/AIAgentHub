---
id: T-028
title: Langfuse 확인 명령과 문서를 계약의 메시지 형식에 맞추기
role: platform-dev
status: doing
phase: 6
milestone: M1
depends_on: [T-021]
owns: [infra/langfuse/, contracts/telemetry/README.md, docs/architecture/m1.md]
---

## 목표

`infra/langfuse/verify.py`는 메시지를 `[{"role", "content"}]`로 보낸다. 계약과 하네스는 `[{"role", "parts"}]`를 쓴다. 또 두 문서(`contracts/telemetry/README.md`, `docs/architecture/m1.md` 9절)는 `parts` 형식과 하네스의 트레이스를 "아직 Langfuse에서 보지 않았다"고 적는데, T-021이 보았다. 둘을 사실에 맞춘다.

## 산출물

- `verify.py`의 시험 스팬이 `contracts/telemetry/span-attributes.schema.json`의 설명대로 `parts` 형식을 쓰고 출력에 `finish_reason`을 넣는다. 시험도 맞춘다.
- 두 문서에서 "T-021이 확인한다"를 T-021의 결과(`docs/prd/m1-verification.md`의 "Langfuse에서 본 것")로 바꾼다. `docs/spikes/stack-check.md`에는 같은 말이 없어 고치지 않는다.

## 완료 기준

- `make up-langfuse` 뒤 `verify.py`가 통과하고, 화면에서 시험 스팬의 메시지가 읽을 수 있게 나오는 것을 보았다. 본 것을 `infra/langfuse/README.md`에 적는다.
- 문서에 적은 내용이 `docs/prd/m1-verification.md`와 어긋나지 않는다.
- `contracts/`의 문장을 고치므로 `architect` 검토를 받았다. `make check`가 통과한다.

## 참고

- 스키마는 메시지가 글인지만 보므로 `make check`는 지금의 형식을 잡지 못한다. 고치고 나면 `infra/langfuse/README.md`의 "`contracts/telemetry/`를 따르는 스팬 셋"이 맞는 말이 된다.
- 문서 둘은 문장 한두 줄씩이라 `docs/03-workflow.md`의 "다른 모듈에 한두 줄"로 이 작업에 함께 넣었다. 약속의 내용은 바꾸지 않는다.
- 막는 작업은 없다. T-027과 경로가 겹치지 않아 함께 진행해도 된다.
- T-021과 T-026의 제안(`inbox/T-021-telemetry-docs.md`, `inbox/T-026-verify-message-format.md`)을 옮긴 것이다.

## 결과

(끝낼 때 채운다)
