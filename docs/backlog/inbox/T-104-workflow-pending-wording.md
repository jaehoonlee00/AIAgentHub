# `docs/03-workflow.md`의 "계약 먼저"에서 `contracts/pending/`의 글을 지금에 맞춘다

- 제안한 작업: T-104 (`architect`와 `code-reviewer`의 검토, PR 111)
- 필요한 역할: architect
- 고칠 경로: docs/03-workflow.md

## 무엇이 왜 필요한가

"계약 먼저"의 마지막 항목이 두 곳에서 낡았다.

- "M2와 M3의 것은 모두 옮겨 지금은 디렉터리가 없고"가 T-104 뒤로는 맞지 않는다. 단계 2의 파일 둘이 `contracts/pending/`에 있다(T-106, T-107이 옮기고 T-108이 디렉터리를 정리한다).
- `pending/`에 둘 수 있는 것을 세 예외(DB의 표 정의, 게이트웨이의 기준 설정, 사본을 견주는 계약 파일 넷)로만 적었다. `contracts/approvals/writer.openapi.yaml`은 사본이 아니라 오류 코드의 목록을 서비스의 시험(`services/mcp-servers/expense-ledger/tests/test_writer_units.py`)이 구현과 견주는 넷째 꼴이다. 표에 한 줄을 더하거나 "구현과 시험이 견주는 계약 파일"로 넓혀 적는다.

`contracts/README.md`는 T-104가 고쳤다.

## 이것이 없으면

막히는 작업은 없다. 규칙의 글을 따라 읽는 쪽이 `pending/`이 없다고 알거나, 실행 서비스의 명세를 제자리에서 먼저 고쳐 `make check`가 실패한다.
