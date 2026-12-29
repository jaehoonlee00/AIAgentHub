# ADR-0010: 소스 공개 의무가 없는 관대한 라이선스를 묶어서 허용한다

- 상태: 임시
- 날짜: 2026-12-29
- 결정자: 프로젝트 소유자 (답을 기다리는 중)
- 수준: L0

## 맥락

`langchain[mcp]`이 요구하는 `email-validator`의 라이선스(Unlicense)가 허용 목록에 없다. 기준 스택과 화면 개발 패키지에는 이런 관대한 라이선스가 흔해서, 하나씩 물으면 질문이 이어진다.

## 결정

Unlicense, 0BSD, Zlib, CC0-1.0, BSL-1.0(Boost), Unicode-3.0, BlueOak-1.0.0, MIT-CMU, Python-2.0, CC-BY-4.0을 허용 목록에 넣는다.

## 버린 대안

- Unlicense만 허용: 나머지가 나올 때마다 다시 물어야 한다.
- 허용하지 않음: 하네스와 도구를 잇는 코드를 직접 만들어야 한다.

## 따를 것

- BSL-1.0은 Boost 라이선스다. BUSL(Business Source License)과 다르며, BUSL은 계속 사람에게 묻는다.
