# CI에서 패키지를 읽는 서비스를 다시 띄운 뒤 게이트웨이가 원장에 닿지 못한다

- 제안한 작업: T-048
- 필요한 역할: platform-dev
- 고칠 경로: 게이트웨이의 설정. T-069가 고친다

## 무엇이 왜 필요한가

PR 70의 GitHub CI `e2e` 작업이 두 번 실패했다. 커밋 3cfaa44(실행 52626625943, `17 failed, 56 passed, 1 error`)와 b5b2f6a(실행 52632847349, `25 failed, 49 passed, 1 error`)다. 3cfaa44와 `evals/`가 똑같은 bb203cb는 통과했다.

**본 것**

- 3cfaa44의 로그: `edit_package`가 `expense-ledger`, `contract-check`, `runtime`을 함께 다시 띄운 뒤, 원장은 떠 있는데 게이트웨이의 연결이 약 5분 30초 동안 `Connection refused`로 실패했다. 그 사이의 시험이 함께 실패했다. b5b2f6a도 실패한 모습이 같다.
- 클라우드 세션에서 재현했다. `expense-ledger`와 `contract-check`를 멈췄다가 순서를 바꿔 띄워 두 컨테이너의 주소를 맞바꾸면, 게이트웨이를 거친 호출 다섯 번이 약 20초 동안 모두 `MCPError: failed to send message`로 실패했다. 게이트웨이를 다시 띄우면 바로 돌아왔다.

**확인하지 못한 것**

- CI에서 실제로 주소가 맞바뀌었는지는 로그에 컨테이너의 주소가 없어 보지 못했다.

T-069가 같은 원인을 따로 재현했고 게이트웨이의 설정에서 고친다. 시험 도구(`evals/e2e/conftest.py`)에서 게이트웨이를 다시 띄우는 방법은 쓰지 않는다. 결함이 시험에서 가려지고 운영 구성에는 남는다.

## 이것이 없으면

`edit_package`를 쓰는 종단 시험이 CI에서 가끔 실패한다. PR 70은 T-069가 병합된 뒤에 병합한다.
