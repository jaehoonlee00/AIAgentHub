---
id: T-078
title: M2에서 확인된 것과 알려진 한계를 설계와 계약의 글에 반영한다
role: architect
status: done
phase: 6
milestone: M2
depends_on: []
owns: [docs/architecture/m2.md, contracts/telemetry/README.md, contracts/harness/README.md, contracts/context/README.md, contracts/README.md, contracts/gateway/README.md]
---

## 목표

M3의 설계(T-083)는 M2의 설계 문서와 계약에서 출발한다. 이미 확인된 것이 "확인하지 못함"으로 남아 있거나, 검토에서 드러난 한계가 계약에 없으면 다음 작업이 다시 확인하거나 모르고 지나친다. 글만 고친다. 코드는 고치지 않는다.

## 산출물

- `docs/architecture/m2.md` 10절의 "확인하지 못한 것"을 `docs/prd/m2-verification.md`의 "설계가 확인하지 못했다고 적은 것" 표에 맞춘다. 결과로 바꾸거나 그 보고를 가리키게 한다. 남은 넷(실제 사용자의 말, agentgateway를 올렸을 때, MCP 서버가 둘 이상일 때, 설정을 되돌린 직후)은 남긴다.
- `contracts/telemetry/README.md`의 "Langfuse에서 찾기": 하네스가 보낸 스팬의 `context_version`과 `context_def_…`를 화면과 API에서 찾을 수 있음을 확인된 것으로 적는다(T-053).
- `contracts/harness/README.md`의 "알려진 한계"에 둘을 적는다(PR 77의 검토).
  - 하네스는 모델 호출과 도구 호출마다 그 세션의 사용자 메시지 전부에서 이름을 다시 찾는다. 세션의 메시지 수에 한도가 없고 이벤트 루프에서 동기로 돌아, 그동안 같은 프로세스의 다른 실행도 멈춘다. `security-reviewer`가 8,000자 메시지 200개인 세션에서 `conversation_scope` 2.7초, `asked_metrics` 0.7초, `select` 0.6초를 쟀다. PoC에서는 생략한다고 적고, 승인을 기다리는 긴 세션이 생기는 M3의 설계가 다시 보게 한다.
  - "그 세션의 사용자 메시지 전부"는 대화 요약이 꺼져 있다는 것에 기댄다(ADR-T013-01). 요약을 다시 넣으면 앞 질문의 지표의 말이 사라지거나, 요약이 사용자의 말로 읽힐 수 있다. 요약이 실제로 꺼져 있는지를 하네스의 코드에서 확인하고 적는다.
- `contracts/context/README.md`에 알고 둔 한계의 예를 적는다. 분기의 것은 "이 대화의 조회 조건"에, 상대 연도의 것은 "앞에 말한 해에서 셈하는 말"에 적는다.
  - `/`로 나열한 분기는 뒤쪽을 읽지 못한다. `1분기/4분기`는 1분기만 읽고 `2026/4분기`는 기간을 읽지 못한다(`2026/Q4`는 읽는다). `1 / 4분기`(공백)와 전각 `1／4분기`는 4분기로 읽는다.
  - 상대 연도의 말은 글의 일부로 찾는다. "국내년도"는 "내년"으로, "시작년도"는 "작년"으로 읽힌다. 고치지 않기로 한 까닭은 `docs/prd/m2-retro.md` 6절에 있다.

## 완료 기준

- 고친 문장마다 근거(보고의 절, PR, 시험 파일)를 가리킨다. 직접 확인한 것과 옮겨 적은 것을 가려 적는다.
- 계약의 뜻을 바꾸지 않는다. 동작을 바꿔야 맞는 곳이 나오면 고치지 않고 `docs/backlog/inbox/`에 제안으로 남긴다.
- `make check`가 통과한다. `contracts/`를 고치므로 `architect`(작성자와 다른 서브에이전트)와 `code-reviewer` 검토를 받았다.

## 참고

- 옮겨 온 제안: `inbox/T-053-write-back-verified-items.md`, `inbox/T-067-session-length-and-summarized-messages.md`, `inbox/T-076-year-words-inside-other-words.md`(한계로 적는 부분만). 파일은 T-055가 지웠다.

## 결과

글만 고쳤다. 계약의 뜻과 코드는 바꾸지 않았고, 동작을 바꿔야 맞는 곳은 찾지 못해 `inbox/`에 남긴 것은 없다.

- `docs/architecture/m2.md` 10절: 확인된 것 열을 근거와 함께 표로 옮기고 "확인하지 못한 것"에는 넷만 남겼다. 8절에 "세션 길이의 한도"를 한 줄 더했다. T-083의 완료 기준이 8절에서 "다시 볼 때"가 통제 계층인 줄을 모두 다루게 하므로 거기서 빠지지 않는다.
- `contracts/telemetry/README.md`, `contracts/harness/README.md`, `contracts/context/README.md`: "산출물"대로 적었다.

**`owns`에 더한 것 둘**

- `contracts/README.md`: PR 88의 검토에서 남은 제안이다. "계약 먼저"의 예외 목록에 `context/package.schema.json`과 `context/bindings.json`이 빠져 있었다. `docs/03-workflow.md`의 표와 맞추고 "글자까지 견주는"을 고쳤다. 바이트까지 견주는 것은 도구 파일 하나이고 나머지 셋의 시험은 읽은 값을 견준다.
- `contracts/gateway/README.md`: 한 줄. 검사 서비스가 내려간 동안의 호출에 "자동 시험은 아직 없다"가 남아 있었다. T-049가 넣은 시험의 이름으로 바꿨다. 10절의 같은 항목을 고치다 찾았다.

**직접 확인한 것** (실제 모델은 부르지 않았다)

- 요약이 꺼져 있다: 하네스의 `PROFILE`로 만든 에이전트의 미들웨어에 요약이 없다. `test_long_conversation_reaches_the_model_unchanged`는 그대로는 통과하고, `PROFILE`에서 그 줄을 지우면 실패한다(모델 호출 4번이 6번이 된다). 지운 것은 커밋하지 않았다.
- 요약을 켰을 때: 임시 에이전트에서 모델 호출 쪽은 요약을 `HumanMessage`로 보고 앞의 메시지를 잃었고, 도구 호출 쪽은 원래 메시지를 보았다. "산출물"은 앞 질문의 지표의 말이 사라질 수 있다고 적었는데, deepagents 0.7.58에서 사라지는 것은 모델 호출 쪽(고르기, 조회 조건)이고 물은 지표는 그대로다. 계약에는 본 대로 적었다.
- 분기와 상대 연도의 예: 지금의 패키지로 `conversation_scope`를 불러 계약에 적은 예가 모두 그대로 나왔다.
- 긴 세션의 시간: 8,000자 메시지 200개로 `conversation_scope` 0.33초와 0.70초, `asked_metrics` 0.00초와 0.11초, `select` 0.11초와 0.28초(글 둘, 한 번씩). `security-reviewer`의 값보다 짧다. 글과 기계가 달라 견줄 수는 없어 둘 다 적었다.

**옮겨 적은 것**: 10절의 표(시간, 라이선스, Langfuse, 실제 모델의 결과)와 `security-reviewer`의 세 시간. 다시 돌리지 않았다.

**검사**: `make check`가 통과했다(`1780 passed, 2 skipped, 359 deselected`, `== 결과: 통과`).
