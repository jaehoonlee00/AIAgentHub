---
id: T-108
title: Keycloak과 OpenBao를 구성에 넣기
role: platform-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-105, T-106, T-107]
owns: [infra/, .env.example, contracts/common.md, Makefile, scripts/tests/test_env_example.py]
---

## 목표

단계 2의 구성을 만든다. Keycloak에 합성 사용자 일곱과 운영자를 등록하고, OpenBao가 원장의 세 접속 역할의 비밀번호를 갖는다. 띄우면 로그인한 사람만 신청하고 승인하며, DB의 비밀번호가 금고 밖에 없다. Keycloak과 OpenBao의 이미지가 필요한 작업은 이것 하나다.

## 산출물

- `keycloak`과 `openbao` 컨테이너. **공식 이미지를 그대로 쓴다**(ADR-0016. `quay.io/keycloak/keycloak:26.8.4`, `openbao/openbao:2.7.4`. 다른 판이 필요하면 라이선스를 다시 보고 PR에 적는다).
- Keycloak: 영역과 클라이언트, 합성 사용자(`docs/prd/prd-m3.md` 4.3절)와 `ops-han`, 역할과 책임지는 부서를 토큰에 싣는 매퍼(이름은 T-104의 계약). 사용자가 자기 `preferred_username`을 고치지 못한다.
- OpenBao: database 비밀 엔진의 정해 둔 역할 셋, 서비스마다 자기 역할만 읽는 정책과 토큰. 금고의 기록(누가 읽었는지)을 켠다.
- 단계 2의 구성에서는 `IDENTITY_MODE`가 `oidc`다. 설정 검사가 단계 2의 운영 구성에 `header`가 없음을 본다. 원장의 접속 주소와 비밀번호가 환경 변수와 비밀 파일에서 사라진다.
- 관리자 비밀번호, 클라이언트 비밀, 합성 사용자의 비밀번호, 금고의 루트 토큰과 서비스 토큰은 로컬에서 만들고 커밋하지 않는다(`make_secrets.py`).
- 단계 1의 구성(`header`, 환경 변수의 비밀번호)은 시험 구성으로 남긴다.

## 완료 기준

- 구성 시험: Keycloak의 관리 포트와 금고의 포트를 루프백 밖에 열지 않는다. `runtime`에서 금고에 닿지 않는다. 띄우는 설정, 서비스의 환경 변수, 비밀 파일에 원장의 DB 비밀번호가 없다(AC-M3-28).
- 띄워서: Keycloak에서 받은 `fin-kim`의 토큰으로 T1을 신청하고 `lead-park`의 토큰으로 승인하면 실행된다. 이름만 적은 요청은 거부된다. 금고에서 쓰기 역할의 비밀번호를 바꾼 뒤 다음 전용이 실행된다.
- 클라우드 세션의 구성에서도 뜬다. 뜨지 않으면 무엇이 막는지 적는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(`contracts/common.md`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable. 영역, 매퍼, 금고의 정책을 처음 만든다.
- 채우는 수용 기준: AC-M3-26, 28, 29, 30의 구성 쪽.
- 운영 구성(고가용성, 봉인 해제, 백업)은 범위 밖이다(`docs/prd/prd-m3.md` 6절). 개발용 구성이다.

## 결과

(끝낼 때 채운다)
