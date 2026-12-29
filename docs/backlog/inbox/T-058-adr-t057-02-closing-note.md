# ADR-T057-02에 코드가 따라왔다는 한 줄 더하기, 검사 명령이 찍는 글자의 기준

- 제안한 작업: T-058
- 필요한 역할: architect (ADR), backend-dev (검사 명령)
- 고칠 경로: docs/decisions/ADR-T057-02-context-check-decided-by-code.md, libs/context/

## 무엇이 왜 필요한가

PR 56(T-058)의 검토가 낸 막지 않는 제안 둘이다.

- ADR-T057-02는 "코드가 따라올 때까지 계약이 코드보다 넓다"는 지난 상태와, T-058이 작업 파일로 옮기며 지운 제안 파일(`docs/backlog/inbox/T-057-context-check-invisible-characters.md`)의 경로를 적고 있다. 새 세션은 ADR을 지금의 규칙으로 읽는다. T-058로 코드가 계약의 표와 같아졌다는 한 줄을 더한다.
- 검사 명령의 `_printable`(`__main__.py`)은 `str.isprintable()`만 본다. U+3164처럼 찍을 수 있다고 나오지만 보이지 않는 글자는 그대로 찍는다. 지금은 파일에서 온 틀린 글이 출력에 실리지 않아 문제가 없다. 틀린 값을 출력에 싣는 변경이 생기면 `bad_characters`와 같은 기준으로 바꿔 찍어야 한다.

## 이것이 없으면

막히는 작업은 없다.
