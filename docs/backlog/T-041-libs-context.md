---
id: T-041
title: 컨텍스트 라이브러리와 검사 명령
role: backend-dev
status: done
phase: 4
milestone: M2
depends_on: [T-036, T-037]
owns: [libs/context/, scripts/code-checks.sh]
---

## 목표

하네스, 원장 MCP 서버, 검사 서비스가 함께 쓰는 라이브러리 `aiagenthub_context`와 검사 명령을 만든다. 세 서비스의 작업(T-042, T-043, T-044)이 모두 이것을 기다린다. 책임과 시험 방법은 `docs/architecture/m2.md` 3절, 약속은 `contracts/context/` 전부다.

## 산출물

- 패키지 읽기와 검사, 판과 정의의 해시, 이름 풀기(별칭, 묶음), 정의 고르기와 모델에게 줄 글 만들기, 좁은 문법의 식 계산. DB, 네트워크, 모델 호출은 하지 않는다. 식에 `eval`을 쓰지 않는다.
- 검사 명령 `python -m aiagenthub_context check [디렉터리] [--tools-dir 디렉터리]`. 틀린 항목마다 한 줄을 내고 1로 끝난다.
- `scripts/code-checks.sh`에 검사 명령을 넣어 `make check`가 `packages/context`를 검사하게 한다.

## 완료 기준

- 단위 시험으로 아래를 확인한다. `make check`에 들어간다.
  - 저장소의 패키지 `finance-budget`가 통과하고, 판과 정의의 해시가 `contracts/context/README.md`의 예시 값과 같다.
  - AC-M2-01의 틀린 패키지 셋(없는 비목을 가리키는 비목군, 두 지표에 걸린 별칭, 정의되지 않은 값을 쓰는 식)이 각각 실패하고 어느 항목이 왜 틀렸는지 나온다.
  - 계약의 검사 규칙마다 그것을 어긴 패키지가 실패한다. 식의 문법 밖 입력, SQL이나 표 이름처럼 보이는 글, `bindings.json`에 없는 기초 지표가 거부된다.
  - 고르기: Q1, M1의 첫 질문, Q7에서 AC-M2-03이 바라는 정의가 골라지고 바라지 않는 정의는 빠진다. 모델에게 줄 글에 `source`, 행동 계약, 원장의 표와 열 이름이 없다.
  - 식: 범위의 합에서 계산한다(AC-M2-06의 63.0%, 82.7%. 평균 64.4%가 아니다). 0으로 나누면 계산할 수 없음으로 끝난다.
  - 패키지가 하나도 없는 디렉터리, 읽지 못하는 디렉터리에서 계약(T-037이 정한 것)대로 끝난다.
- `security-reviewer` 검토를 받았다(패키지는 코드의 입력이고 그 글이 모델에게 간다. `m2.md` 6절). `make check`가 통과한다.

## 참고

- 채우는 수용 기준: AC-M2-01. AC-M2-03, 05~08의 계산과 고르기는 여기서 만들고 서비스에서 쓰인다.
- `scripts/code-checks.sh`는 `platform-dev`의 경로다. 검사 명령 한 줄을 넣는 일이라 이 작업에 묶었다.
- 의존성을 더해야 하면 `uv.lock`을 고치지 않고 `docs/backlog/inbox/`에 제안한다.

## 결과

- `libs/context/`에 `aiagenthub_context`를 채웠다. 읽기(`yamlio.py`, `loader.py`), 검사(`validate.py`), 판과 해시(`canonical.py`), 이름 풀기와 계산(`package.py`), 식의 해석기(`formula.py`), 고르기와 글(`select.py`), 검사 명령(`__main__.py`). 쓰는 법은 `libs/context/README.md`에 있다. DB, 네트워크, 모델을 부르지 않고 `eval`을 쓰지 않는다(시험이 본다).
- `scripts/code-checks.sh`에 `python -m aiagenthub_context check`를 넣었다. `make check`가 `packages/context`를 검사한다.
- 시험은 `libs/context/tests/`에 있다. 완료 기준의 여섯 항목을 모두 본다.
  - 저장소의 패키지가 통과하고, 판과 해시가 계약의 글대로 따로 계산한 값, 그리고 README의 예시 값과 같다(지금의 판 `c0cc995e3f04`).
  - AC-M2-01의 틀린 셋이 각각 한 줄로 실패한다. 규칙 1~8마다 어긴 패키지가 실패한다(7은 가, 나, 다, 라 따로).
  - 식의 문법 밖 입력 37가지, YAML의 받지 않는 꼴 39가지, SQL이나 표 이름처럼 보이는 `source`, `bindings.json`에 없는 `source`가 거부된다.
  - 고르기: Q1, M1의 첫 질문, Q7. 글에 `source`, 계약, 키로 적은 식, 원장의 이름이 없다.
  - 계산: PRD 4.6절의 칸으로 63.0%, 82.7%, 19,150,000이 나오고 평균 64.4%가 아니다. 0으로 나누면 값이 없다. AC-M2-07, 08의 변경도 본다.
  - 패키지가 없는 디렉터리, 없는 디렉터리, 읽지 못하는 디렉터리는 2로 끝난다.
- 의존성은 더하지 않았다. `uv.lock`을 고치지 않았다.

### 가정한 것과 확인하지 못한 것

- 계약의 글로 정해지지 않아 코드가 정한 것들이 있다. `libs/context/README.md`의 끝과 `docs/backlog/inbox/T-041-context-contract-notes.md`에 적었다.
- 읽지 못하는 디렉터리의 시험은 root로는 건너뛴다(클라우드 세션이 root다). CI에서는 돈다.
- 세 서비스에 붙여 돌려 보지 않았다. T-042, T-043, T-044가 쓴다.
