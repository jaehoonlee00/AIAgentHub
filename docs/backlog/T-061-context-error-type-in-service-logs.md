---
id: T-061
title: 패키지를 읽다 난 예상 밖의 예외의 종류를 서비스의 로그에 남기기
role: backend-dev
status: done
phase: 4
milestone: M2
depends_on: [T-045, T-060]
owns: [libs/context/, services/harness/, services/gateway/contract-check/, services/mcp-servers/expense-ledger/, contracts/context/README.md]
---

## 목표

`aiagenthub_context`는 패키지 하나를 읽다 예상 밖의 예외가 나면 그 패키지의 틀린 곳 하나로 바꾼다. 서비스는 `context.invalid`에 틀린 곳의 수만 남겨, 틀린 패키지와 라이브러리의 버그를 서비스의 로그로 가릴 수 없다. T-059가 예외의 종류를 로그에 넣기로 정하고 계약에 적었다(`contracts/context/README.md`의 "읽는 때"의 `error_type`, ADR-T059-01). 코드가 따라오게 한다.

## 산출물

- `libs/context/`: 검사 결과가 패키지마다 예상 밖의 예외의 종류(클래스 이름)를 틀린 곳의 글과 따로 내준다.
- 세 서비스(하네스, 검사 서비스, 원장 MCP 서버): 그 패키지의 `context.invalid`에 `error_type`을 넣는다. 클래스 이름 하나다. 예상 밖의 예외가 없으면 항목을 넣지 않는다.
- 원장 MCP 서버의 시험에 짝 없는 대리 문자(`\ud800`)가 든 요청이 JSON-RPC의 Parse error로 끝나고 `tool.received`가 남지 않는 것을 보는 시험을 하나 더한다. 계약(`contracts/tools/README.md`의 "공통 규칙")에 적힌 동작인데 고정하는 시험이 없다.
- `contracts/context/README.md`의 "읽는 때"에서 "코드는 T-061이 넣는다. 그때까지는 이 항목이 없다. 그 작업이 이 두 문장을 지운다."를 지운다.

## 완료 기준

- 읽는 중에 예외를 내게 만든 패키지로 세 서비스가 각각 뜨지 않고, `context.invalid`에 `error_type`이 그 클래스 이름으로 남는다. 형식만 틀린 패키지에서는 `error_type`이 없다.
- `error_type`의 값이 파이썬 식별자의 꼴임을 시험이 본다. 예외의 글이나 `repr`이 섞여 들지 않게 하려는 것이다.
- 로그에 예외의 글, 경로, 패키지의 내용이 없다. 시험이 본다.
- 검사 명령의 출력과 끝나는 코드는 바뀌지 않는다.
- `make check`가 통과한다. `code-reviewer`, `security-reviewer`(로그에 남기는 것이 바뀐다), `architect`(`contracts/context/README.md`를 고친다) 검토를 받았다.

## 참고

- `services/gateway/contract-check/`는 T-045의 `owns`(`services/gateway/`) 아래라 T-045 뒤에 돈다. `services/harness/`는 T-060과 겹쳐 그 뒤에 돈다.
- M2 검증(T-053)은 이 작업을 기다리지 않는다. 수용 기준이 이 항목에 기대지 않는다.

## 결과

- 날짜: 2026-12-29
- 브랜치: `claude/project-thread-n319gd` (프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다)

**한 일**

- `libs/context/`: `CheckReport`에 `error_types`(패키지의 디렉터리 이름마다 예상 밖의 예외의 클래스 이름)와 `invalid_fields()`를 더했다. `invalid_fields()`는 틀린 패키지마다 `context.invalid`에 넣을 항목(`package`, `problems`, 있으면 `error_type`)을 내준다. 세 서비스가 같은 것을 남기게 하려고 한 곳에 뒀다. `problem_counts()`와 틀린 곳의 글, 검사 명령의 출력과 끝나는 코드는 그대로다.
- 하네스(`context.py`), 검사 서비스(`__main__.py`), 원장 MCP 서버(`context.py`): `context.invalid`를 `invalid_fields()`로 남긴다. 원장 MCP 서버가 자기 패키지를 더 보고 남기는 `context.invalid`(`unusable`)에는 예외가 없으므로 `error_type`이 없다.
- `contracts/context/README.md`의 "읽는 때"에서 T-061을 기다리던 두 문장(세 번째 문장까지)을 지웠다. `libs/context/README.md`와 `services/gateway/contract-check/README.md`의 로그 설명을 맞췄다.
- 시험: 라이브러리(종류가 글과 따로 나온다, 클래스 이름 하나다, 형식만 틀리면 없다), 하네스와 원장 MCP 서버(DB 없이 도는 시험), 검사 서비스와 원장 MCP 서버를 실제로 띄운 시험. 띄우는 시험은 시험이 만든 `sitecustomize.py`로 그 프로세스에서만 라이브러리가 예외를 내게 한다. 모두 `error_type`이 파이썬 식별자의 꼴이고, 로그에 예외의 글, 경로, 패키지의 내용이 없고, 형식만 틀린 옆의 패키지에는 `error_type`이 없음을 본다.
- 원장 MCP 서버의 시험에 `test_unpaired_surrogate_is_a_parse_error_and_not_a_call`을 더했다. `\ud800`이 든 `tools/call`이 JSON-RPC 오류 -32700으로 끝나고 `tool.received`가 남지 않으며, 그 글자만 뺀 같은 요청은 `tool.received`를 남긴다.

**검증**

- `make check` 통과(1097 passed, 1 skipped).
- `integration` 표시가 붙은 원장 MCP 서버의 새 시험 둘과 `test_does_not_start_without_a_valid_package`를 따로 돌려 통과했다. 셋 다 DB에 닿지 않는다. `make check-integration` 전체는 이 세션에서 돌리지 않았고 CI의 결과를 본다.

**가정한 것**

- 실제 파일만으로 라이브러리가 예상 밖의 예외를 내게 하는 입력은 알려진 것이 없다(있으면 라이브러리의 버그다). 그래서 시험은 `validate_document`를 예외를 내는 것으로 바꿔 그 길을 만든다. 가짜는 시험 코드 안에만 있다.
- `docs/decisions/ADR-T059-01`의 "코드는 T-061이 넣는다"는 그 결정을 내린 때의 글이고 `owns` 밖이라 고치지 않았다.
