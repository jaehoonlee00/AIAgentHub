# ADR-T034-06: 컨텍스트 패키지를 다루는 코드는 libs/context/에, 검사 서비스는 services/gateway/ 아래에 둔다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: architect
- 수준: L1

## 맥락

모듈 지도는 ADR과 함께만 바꾼다(`docs/04-module-map.md`). M2에서 자리가 정해지지 않은 코드가 둘 생긴다. 패키지를 읽고, 검사하고, 판을 계산하고, 정의를 고르고, 식을 계산하는 코드는 하네스, 원장 MCP 서버, 검사 서비스, 검사 명령이 함께 쓴다. 도구 경계의 검사 서비스는 새 프로세스다.

## 결정

- 함께 쓰는 코드는 파이썬 패키지 `aiagenthub_context`로 만들어 **`libs/context/`**에 둔다. 담당은 `backend-dev`다. 서비스가 아니고 띄우지 않는다. DB나 네트워크에 닿는 코드를 넣지 않는다. 원장을 읽는 SQL은 MCP 서버에, 값을 묻는 호출은 검사 서비스에, 판을 표에 남기는 일은 하네스에 둔다.
- 검사 서비스는 파이썬 패키지 `aiagenthub_contract_check`로 만들어 **`services/gateway/contract-check/`**에 둔다. 도구 경계의 일부이고 게이트웨이의 설정과 함께 바뀐다. 컨테이너는 `contract-check`다.
- `packages/context/`에는 패키지의 YAML만 둔다. 담당은 `architect` 그대로다. M2의 패키지는 `packages/context/finance-budget/`이다.

## 버린 대안

- 함께 쓰는 코드를 `services/harness/`에 두기: 모듈 지도는 컨텍스트 컴파일러를 하네스에 적었다. 그러면 원장 MCP 서버와 검사 서비스가 하네스 패키지에 기대게 되고, 그 컨테이너들에 Deep Agents까지 들어간다.
- 세 서비스가 각자 만들기: 이름을 푸는 규칙과 판의 계산이 세 벌이 된다. 판이 서로 다르게 계산되면 늘 어긋난 것으로 읽힌다.
- `packages/context/` 옆에 코드 두기: `packages/`는 플랫폼 위에서 도는 정의의 자리다.

## 따를 것

- 루트의 `pyproject.toml`과 `uv.lock`에 워크스페이스 구성원 둘과 `grpcio`를 더하는 일은 `platform-dev`가 한 번에 한다. 의존성을 바꾸는 작업은 한 번에 하나만 돈다.
- `aiagenthub_context`는 `contracts/context/`의 스키마와 `bindings.json`의 사본을 갖고, 시험이 계약과 같은지 본다(하네스와 MCP 서버가 하는 방식 그대로).
- 고르기는 `aiagenthub_context`의 함수이고, 모델 호출에 끼우는 미들웨어는 `services/harness/`에 둔다.
