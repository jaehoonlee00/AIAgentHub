# "계약 먼저"의 예외 목록에 contracts/context/의 두 파일 더하기

- 제안한 작업: T-076 (T-075의 `architect` 검토에서 나온 것)
- 필요한 역할: architect
- 고칠 경로: docs/03-workflow.md

## 무엇이 왜 필요한가

`docs/03-workflow.md` "계약 먼저"는 구현 쪽의 사본을 시험이 견주는 계약 파일을 둘(`contracts/tools/expense-ledger.json`, `contracts/agent-def/agent.schema.json`)로 적는다. `contracts/context/package.schema.json`과 `contracts/context/bindings.json`도 `libs/context`의 사본과 같아야 한다(`libs/context/tests/test_copies.py`). 이 둘도 계약만 먼저 고친 PR은 `make check`를 통과하지 못한다. T-075는 작업 파일에 따로 적어 두어서 한 PR로 고쳤다. 목록에 둘을 더하고 "둘도"라는 수를 맞춘다.

## 이것이 없으면

막히는 작업은 없다. 다음에 이 파일을 고치는 작업이 계약만 먼저 병합하려다 CI에서 막힌다.
