---
id: T-028
title: Langfuse 확인 명령과 문서를 계약의 메시지 형식에 맞추기
role: platform-dev
status: done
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

**한 일**

- `infra/langfuse/verify.py`의 메시지를 계약의 `[{"role", "parts"}]`로 바꾸고 출력에 `finish_reason`을 넣었다. 하네스가 보내는 형식과 같다. 메시지 넷의 형식을 보는 시험을 더했다.
- `infra/langfuse/README.md`에 화면에서 본 시험 스팬의 모습을 적었다.
- `contracts/telemetry/README.md`와 `docs/architecture/m1.md` 9절의 "T-021이 확인한다"를 T-021의 결과로 바꿨다. 9절의 표에서는 그 항목을 "확인했다"로 옮겼다.

**검증**

- `make check`가 통과한다(311 passed).
- 클라우드 세션에서 `make up-langfuse`(가짜 모델 설정, `BUILD_CA_FILE`)로 전체를 띄우고 `verify.py`를 돌려 통과했다. Langfuse만 따로 띄운 구성에서도 통과했다.
- 찍힌 세션 주소를 Playwright로 열어 메시지가 User와 Assistant로 나뉘어 글로 나오는 것, Raw에 `role`, `parts`, `finish_reason`이 그대로 있는 것을 보았다.
- PR #35. `code-reviewer`와 `architect`의 검토 결과는 PR 댓글에 있다.

**가정한 것, 확인하지 못한 것**

- 시험 스팬의 메시지는 글 조각(`text`) 하나씩이다. 도구 호출 조각(`tool_call`, `tool_call_response`)은 넣지 않았다. 그 모습은 T-021이 하네스의 트레이스로 보았다.
- 이전 형식(`role`, `content`)으로 보낸 스팬과 화면을 나란히 견주지는 않았다.

**눈에 띈 것**

- `docs/architecture/m1.md` 9절의 "확인하지 못했다"에 남은 "실제 모델로 도는지"와 "Compose의 네트워크 분리 (AC-15에서 확인)"도 그 뒤의 작업이 확인했을 수 있다. 이 작업의 범위가 아니라 고치지 않았다.
