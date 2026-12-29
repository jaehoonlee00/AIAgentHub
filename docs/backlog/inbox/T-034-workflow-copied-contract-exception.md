# 작업 흐름의 "계약 먼저"에 사본을 견주는 계약 파일을 예외로 더하기

- 제안한 작업: T-034
- 필요한 역할: architect
- 고칠 경로: docs/03-workflow.md

## 무엇이 왜 필요한가

`docs/03-workflow.md`의 "계약 먼저"는 DB의 표 정의와 게이트웨이의 기준 설정만 "구현과 한 PR에서 바꾼다"는 예외로 적었다. `contracts/tools/expense-ledger.json`(원장 MCP 서버의 사본과 `test_units.py`가 견준다)과 `contracts/agent-def/agent.schema.json`(하네스의 사본과 `test_settings.py`가 견준다)도 같은 사정이다. 계약만 먼저 고치면 `make check`가 실패한다. ADR-T034-05가 이 둘도 예외로 정하고, 먼저 정해 둘 내용은 `contracts/pending/`에 두기로 했다. 작업 흐름 문서에 그 두 줄과 `contracts/pending/`의 쓰임을 더한다.

## 이것이 없으면

막히는 작업은 없다. ADR과 `contracts/pending/README.md`에 규칙이 있다. 다만 작업 흐름 문서만 읽은 에이전트가 도구 파일을 계약만 고치는 PR로 먼저 바꾸려다 `make check`에서 막힌다.
