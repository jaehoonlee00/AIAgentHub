# ADR-T003-02: 하네스는 langchain[mcp]로 MCP 도구를 붙인다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: architect
- 수준: L1

## 맥락

널리 쓰이던 `langchain-mcp-adapters`는 저장소에 더는 유지하지 않는다고 적혀 있고 MCP SDK 2.x를 지원하지 않는다. 0.3.2는 `mcp<2`를 요구해 설치가 막힌다. MCP SDK 2.x를 요구하면서 어댑터의 버전을 고정하지 않으면 상한이 없는 0.3.1이 조용히 골라지고, 불러올 때 `ImportError`로 실패한다.

## 결정

LangChain 본체의 `langchain.mcp`(`langchain[mcp]`)를 쓰고, MCP SDK는 2.x로 맞춘다. MCP 서버도 SDK 2.x의 `MCPServer`로 만든다.

`langchain[mcp]`은 Unlicense 패키지(`email-validator`)를 요구한다. ADR-0010이 허용하지 않는 쪽으로 정해지면 이 결정을 다시 본다.

## 버린 대안

- `langchain-mcp-adapters`에 `mcp<2` 고정: 유지가 끝난 패키지에 묶인다.
- MCP SDK로 연결 코드를 직접 작성: 도구 변환과 오류 처리를 직접 유지해야 한다. `langchain.mcp`의 변경이 감당하기 어려우면 다시 본다.

## 따를 것

- `langchain.mcp`는 베타다. `langchain`과 `fastmcp`의 버전을 정확히 고정하고, 쓰는 코드를 하네스의 한 파일에 모은다.
- 도구는 비동기로만 부를 수 있다. 하네스는 비동기로 돈다.
- 서버 주소는 `http(s)` 주소로만 준다. 파일 경로를 주면 로컬 프로세스로 실행될 수 있다.
