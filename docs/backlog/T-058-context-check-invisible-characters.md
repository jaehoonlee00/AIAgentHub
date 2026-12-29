---
id: T-058
title: 패키지 검사가 막는 보이지 않는 글자를 계약대로 넓히기
role: backend-dev
status: done
phase: 4
milestone: M2
depends_on: [T-041, T-057]
owns: [libs/context/, contracts/context/README.md]
---

## 목표

T-057이 `contracts/context/README.md`의 검사 규칙 1에 "보이지 않는 글자"의 표를 두고 범위를 넓혔는데(ADR-T057-02) `aiagenthub_context`는 옛 범위(범주 Cc, Cf, Zl, Zp, Cs)만 막는다. 계약이 코드보다 넓다. `영업1팀`과 `영업1팀ㅤ`(한글 채움 글자 U+3164)처럼 눈으로 가릴 수 없는 두 값을 가진 패키지가 검사를 통과하고 검사 서비스는 둘을 다른 부서로 본다. 코드를 계약에 맞춘다.

제안의 원본은 `docs/backlog/inbox/T-057-context-check-invisible-characters.md`였다. 이 작업 파일로 옮기고 지웠다.

## 산출물

- `libs/context/`의 글자 검사를 계약의 표와 같게 한다. 범주 Co와 Cn, U+0020이 아닌 Zs, 한글 채움 글자, 변형 선택자, 그리지 않는 결합 글자, 빈 꼴로 그려지는 글자를 더한다. 목록의 원본은 계약의 표다.
- 시험은 표의 줄마다 글자 하나씩으로 본다. 부서의 값에 U+3164를 붙인 패키지가 틀린 패키지로 나오고 `finance-budget`의 판이 그대로다.
- `libs/context/README.md`의 "계약에 없는데 이 코드가 정한 것"에서 계약으로 옮겨진 줄을 빼고 계약을 가리킨다.
- 계약의 규칙 1 아래 "코드가 따라올 때까지는 … 위 두 줄만 막는다"는 줄을 지운다. `contracts/`에서 고치는 것은 이 한 줄뿐이다.
- T-041(PR 51)의 재검토에서 반영하지 않은 막지 않는 제안 일곱 가지 가운데 `libs/context/` 안에서 할 만한 것을 하고, 하지 않는 것은 이유를 적는다.

## 완료 기준

- 위 시험이 `make check`에 들어가 통과한다.
- 공개된 함수의 이름과 꼴이 바뀌지 않는다. `services/harness/`(T-043), `services/gateway/contract-check/`(T-044), `uv.lock`을 고치지 않는다.
- `code-reviewer`, `security-reviewer`(검사는 통제다), `architect`(계약의 한 줄) 검토를 받았다.

## 참고

- M2 검증(T-053)이 이 작업에 기댄다. 이 PR에서 T-053의 `depends_on`에 T-058을 더한다. 그러지 않으면 검증이 집행되지 않는 규칙을 통제로 센다.

## 결과

- `yamlio.py`의 글자 검사를 계약의 표와 같게 했다. 범주 Co와 Cn, U+0020이 아닌 Zs, 한글 채움 글자, 변형 선택자, 그리지 않는 결합 글자, 빈 꼴로 그려지는 글자를 더 막는다. `bad_characters`의 이름과 꼴은 그대로이고, 결과의 순서만 코드 포인트의 순이 됐다.
- 계약의 규칙 1 아래 "코드가 따라올 때까지는 … 위 두 줄만 막는다"는 줄을 지웠다. `contracts/`에서 바뀐 것은 이 한 줄이다.
- `libs/context/README.md`에서 계약으로 옮겨진 줄(괄호 깊이, 정수, Cs, 규칙 6과 8의 읽는 법, 형식에서 멈추기, 심볼릭 링크)을 빼고 계약을 가리키게 했다.
- T-053의 `depends_on`에 T-058을 더했다.
- PR 56.

### T-041(PR 51) 재검토의 막지 않는 제안 일곱 가지

- 한 것 여섯.
  - 도구의 계약이 겹쳐 틀린 패키지도 자기의 다른 도구를 차지한다. 뒤의 패키지와 겹치는 것이 한 번에 나온다(`loader.py`).
  - 키가 틀린 때의 글을 값의 글과 맞췄다. 어느 글자인지와 줄을 알리고 키의 글은 싣지 않는다(`yamlio.py`).
  - `_too_deep`의 docstring을 계약의 글과 맞췄다.
  - `0o17`이 글로 읽히는 것을 README에 적었다.
  - 맨 위의 값이 객체가 아니면 이유에 값을 싣지 않는다. `package.yaml`이 `KEY=VALUE` 꼴의 다른 파일을 가리키는 링크여도 그 글이 CI의 로그에 나오지 않는다(`validate.py`). 객체로 읽히는 파일을 가리키면 형식 오류의 글에 키와 값이 300자까지 나올 수 있다. 계약의 "파일"이 적은 그대로다.
  - 보통 파일인지를 연 뒤에 연 것으로 본다. 보고 나서 여는 사이에 FIFO로 바뀌어도 멈추지 않는다(`yamlio.py`).
- 하지 않은 것 하나. 마지막 막이 코드 버그도 "틀린 패키지"로 바꾸므로 운영자가 예외의 종류를 볼 길이 있어야 한다는 제안이다. 서비스의 로그에 무엇을 넣을지의 일이고 `services/harness/`(T-043)와 `services/gateway/contract-check/`(T-044)가 진행 중이라 손대지 않았다. `docs/backlog/inbox/T-058-context-internal-error-kind-in-service-logs.md`에 제안했다.
- 더한 것 하나. 읽은 값을 직접 받는 `validate_document`도 키의 글자와 NFC를 본다(PR 51의 첫 검토가 낸 제안).

### 검증

- `make check` 통과. pytest 692 통과, 1 건너뜀, 205 제외. `libs/context`의 시험은 234개에서 295개가 됐다.
- 표의 줄마다 글자 하나씩 44개를 값과 키에서 본다. 범주로 적은 줄은 모든 코드 포인트를 훑는다. 코드의 목록이 계약의 표와 같은지는 시험이 계약 파일을 읽어 견준다(`test_listed_code_points_are_the_ones_in_the_contract`).
- 부서의 값에 U+3164를 붙인 패키지는 검사 명령이 `dimensions.department.values[5]`의 한 줄을 내고 1로 끝나며 `load_packages`는 `InvalidPackagesError`를 낸다.
- `finance-budget`의 판은 앞과 같다(`c0cc995e3f04`).
- 고치기 전의 코드에서는 새 시험이 실패한다. FIFO로 바뀌는 경우의 시험은 옛 코드에서 끝나지 않는다.

### 가정한 것과 확인하지 못한 것

- 틀린 곳의 글이 바뀌었다("쓸 수 없는 글자가 있다(제어, 서식, 줄 나눔, 대리)"에서 "보이지 않는 글자가 있다(contracts/context/README.md의 검사 규칙 1)"로). 이 글에 기대는 코드는 저장소의 `main`에 없다. 진행 중인 T-043과 T-044의 브랜치는 보지 않았다.
- 범주는 파이썬 3.13의 유니코드 15.1로 가린다. 판이 계약에 적힌 것과 같은지를 시험이 본다. 파이썬을 올리면 그 시험이 실패하고 표를 다시 보게 된다.
- 세 서비스에 붙여 돌려 보지 않았다. 지금의 패키지에는 막는 글자가 없어 서비스가 읽는 값은 같다.
- `docs/backlog/T-057-*.md`와 ADR-T057-02가 지운 제안 파일의 경로를 적고 있다. 지난 작업의 기록이라 고치지 않았다.
