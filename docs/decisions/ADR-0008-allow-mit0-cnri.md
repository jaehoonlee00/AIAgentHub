# ADR-0008: 라이선스 허용 목록에 MIT-0와 CNRI-Python을 추가한다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: 프로젝트 소유자
- 수준: L0

## 맥락

Deep Agents와 `langchain-openai`의 간접 의존성인 `cffi`(MIT-0)와 `regex`(Apache-2.0 AND CNRI-Python)의 라이선스가 허용 목록에 없었다(T-003에서 발견).

## 결정

MIT-0와 CNRI-Python을 허용 목록에 넣는다. 둘 다 소스 공개 의무가 없는 관대한 라이선스다.

## 버린 대안

- `cffi`와 `regex`만 예외로 허용: 같은 라이선스의 다른 패키지가 나올 때마다 다시 물어야 한다.
- 허용하지 않음: Deep Agents를 그대로 쓸 수 없어 하네스 기준을 다시 정해야 한다.

## 따를 것

- 두 라이선스의 의존성은 사람에게 묻지 않고 쓴다.
- 허용 목록의 원본은 `docs/02-decision-policy.md`다.
