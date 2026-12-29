# 패키지를 읽다 난 예상 밖의 오류의 종류를 서비스의 운영자가 볼 길

- 제안한 작업: T-058
- 필요한 역할: architect (로그에 넣을 것), backend-dev (서비스)
- 고칠 경로: contracts/context/README.md, libs/context/, services/harness/, services/gateway/contract-check/, services/mcp-servers/expense-ledger/

## 무엇이 왜 필요한가

`aiagenthub_context`는 패키지 하나를 읽다 예상 밖의 예외가 나면 그 패키지의 틀린 곳 하나(`읽는 중에 오류가 났다 (예외의 종류)`)로 바꾼다. 서비스는 `context.invalid`에 틀린 곳의 수만 남기므로(틀린 곳의 내용은 파일에서 온 글이라 넣지 않는다), 라이브러리의 코드 버그와 틀린 패키지를 서비스의 로그만으로 가릴 수 없다. T-041(PR 51)의 `security-reviewer`가 낸 막지 않는 제안이다.

예외의 종류(클래스 이름)는 파일에서 온 글이 아니다. 라이브러리가 이것을 틀린 곳의 글과 따로 내주고(예: `CheckReport`에 패키지마다 예외의 종류), 서비스가 `context.invalid`에 넣을지를 정한다. 로그의 항목이 늘므로 계약의 "읽는 때"가 먼저다.

## 이것이 없으면

막히는 작업은 없다. 검사 명령(`make check`)의 출력에는 종류가 나온다. 서비스에서만 난 오류(컨테이너의 파일이 저장소와 다를 때)는 같은 디렉터리에 검사 명령을 돌려야 원인이 보인다.
