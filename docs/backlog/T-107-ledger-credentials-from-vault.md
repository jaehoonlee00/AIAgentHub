---
id: T-107
title: 원장 MCP 서버와 실행 서비스가 DB 자격증명을 금고에서 읽기
role: backend-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-103, T-104]
owns: [services/mcp-servers/expense-ledger/]
---

## 목표

원장의 세 접속 역할의 비밀번호를 환경 변수가 아니라 금고(OpenBao)에서 읽는다. 받지 못하면 뜨지 않거나 실행하지 않고, 비밀번호가 바뀌면 다시 띄우지 않고 다시 읽는다. 계약은 T-104가 굳힌 것이다. OpenBao 없이, 같은 API로 답하는 가짜 금고(HTTP)로 시험한다.

## 산출물

- 접속 주소를 얻는 한 곳을 금고에서 읽는 것으로 바꾼다. 시작할 때와 DB가 인증을 거부할 때 다시 읽는다. 연결의 수명을 짧게 묶는다.
- 받지 못하면 기본 비밀번호로 물러서지 않는다. 사유는 `credentials_unavailable`이고 계약 위반, 권한 없음과 구별된다.
- 서비스마다 다른 금고 토큰을 파일에서 읽는다. 단계 1의 방식(환경 변수)은 단계 1의 구성과 시험을 위해 남기고, 둘 가운데 어느 것인지는 설정으로 정한다.

## 완료 기준

- 가짜 금고와 진짜 PostgreSQL(`integration`): 금고가 내려가 있으면 서버가 뜨지 않거나 실행이 `credentials_unavailable`로 끝나고 원장이 그대로다(AC-M3-29). 금고와 DB의 비밀번호를 함께 바꾸면 다시 띄우지 않고 다음 전용이 실행된다(AC-M3-30).
- 금고의 토큰과 받은 비밀번호가 로그, 오류의 글, 도구 결과에 남지 않는다.
- 단계 1의 시험이 그대로 통과한다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.
- 채우는 수용 기준: AC-M3-28, 29, 30의 서비스 쪽.
- T-105, T-106과 함께 돈다.

## 결과

(끝낼 때 채운다)
