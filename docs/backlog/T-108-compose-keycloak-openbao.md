---
id: T-108
title: Keycloak과 OpenBao를 구성에 넣기
role: platform-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-105, T-106, T-107, T-115, T-116]
owns: [infra/, .env.example, contracts/common.md, Makefile, scripts/tests/test_env_example.py, contracts/pending/README.md, contracts/README.md]
---

## 목표

단계 2의 구성을 만든다. Keycloak에 합성 사용자 일곱과 운영자를 등록하고, OpenBao가 원장의 세 접속 역할의 비밀번호를 갖는다. 띄우면 로그인한 사람만 신청하고 승인하며, DB의 비밀번호가 금고 밖에 없다. Keycloak과 OpenBao의 이미지가 필요한 작업은 이것 하나다.

## 산출물

- `keycloak`과 `openbao` 컨테이너. **공식 이미지를 그대로 쓴다**(ADR-0016. `quay.io/keycloak/keycloak:26.8.4`, `openbao/openbao:2.7.4`. 다른 판이 필요하면 라이선스를 다시 보고 PR에 적는다).
- Keycloak: 영역과 클라이언트, 합성 사용자(`docs/prd/prd-m3.md` 4.3절)와 `ops-han`, 역할과 책임지는 부서를 토큰에 싣는 매퍼. `contracts/identity/README.md`의 "Keycloak을 준비하는 쪽이 지킬 것"을 모두 따른다(로그인하는 클라이언트 둘은 공개 클라이언트이고 대상 매퍼를 하나씩 단다, 역할은 클라이언트 역할이고 범위를 열어 준다, 부서는 관리자만 고치는 속성, 접근 토큰의 수명 300초 이하). 사용자가 자기 `preferred_username`을 고치지 못한다.
- OpenBao: database 비밀 엔진의 정해 둔 역할 셋, 서비스마다 자기 역할만 읽는 정책과 토큰. 금고의 기록(누가 읽었는지)을 켠다. `contracts/vault/README.md`의 "금고를 준비하는 쪽이 지킬 것"을 모두 따른다(금고는 `ledger_rotator`로 DB에 붙고 `rotate-root`를 한다, 감사 기록은 설정 파일로 켠다, 금고가 새로 뜨거나 `migrate`가 돈 뒤마다 준비를 다시 한다). `migrate`에 `LEDGER_ROTATOR_DB_PASSWORD`를 넘긴다.
- 새 네트워크와 변수는 `contracts/common.md`의 "단계 2에서 더하는 것"대로다. Keycloak과 금고로 가는 길은 묻는 쪽마다 따로이고 금고의 포트는 호스트에 열지 않는다. 정책의 자료는 `identity_source: token`의 것을 붙인다. 변수가 구성에 들어가면 그 표의 줄을 시험이 읽는 표로 옮긴다.
- 도구 토큰의 키를 다시 만드는 명령(새 `kid`, 세 프로세스를 함께 다시 띄우기)과 돌려 본 결과(`contracts/gateway/README.md`의 "도구 토큰의 키를 다시 만들 때").
- `contracts/pending/`의 정리. T-106과 T-107이 파일을 옮긴 뒤 남은 `contracts/pending/README.md`를 지우고 `contracts/README.md`의 `pending/` 문장을 "지금은 없다"로 되돌린다.
- 단계 2의 구성에서는 `IDENTITY_MODE`가 `oidc`다. 설정 검사가 단계 2의 운영 구성에 `header`가 없음을 본다. 원장의 접속 주소와 비밀번호가 환경 변수와 비밀 파일에서 사라진다.
- 관리자 비밀번호, 합성 사용자의 비밀번호, `ledger_rotator`의 처음 비밀번호, 금고의 루트 토큰과 서비스 토큰은 로컬에서 만들고 커밋하지 않는다(`make_secrets.py`).
- 단계 1의 구성(`header`, 환경 변수의 비밀번호)은 시험 구성으로 남긴다.

## 완료 기준

- 구성 시험: **단계 2의 구성에서 OPA에 붙은 자료가 `data-token/`의 것이고 `identity_source`가 `token`이다.** `header`가 없음을 보는 시험과 같은 자리에 둔다. 어긋나면 T-106 뒤로는 신청, 승인, 목록이 모두 닫힌다(`contracts/identity/README.md`의 "방식"). 띄우기 전에 알려 주는 것은 이 시험이다. `contracts/common.md`의 "단계 2에서 더하는 것"에 옛 까닭("권한이 넓어지는 쪽으로 틀린다")만 남아 있으면 함께 고친다.
- 구성 시험(띄운 영역에서 읽는다): 이름 고치기와 가입이 꺼져 있다, 두 클라이언트의 `fullScopeAllowed`가 꺼져 있다, 서비스 계정을 켠 클라이언트가 없다, 접근 토큰의 수명이 300초 이하다, 추측 방어가 켜져 있다. 금고의 세 역할의 교체 주기가 24시간 이하다.
- 단계 2의 구성은 단계 1의 구성과 DB의 볼륨을 함께 쓰지 않고 처음의 DB에서 시작한다.
- 구성 시험: Keycloak의 포트를 루프백 밖에 열지 않고 금고의 포트는 호스트에 열지 않는다. 한 서비스의 금고 토큰으로 다른 서비스의 경로를 읽으면 403이다. `runtime`에서 금고에 닿지 않는다. 띄우는 설정, 서비스의 환경 변수, 비밀 파일에 원장의 DB 비밀번호가 없다(AC-M3-28).
- 띄워서: Keycloak에서 받은 `fin-kim`의 토큰으로 T1을 신청하고 `lead-park`의 토큰으로 승인하면 실행된다. 이름만 적은 요청은 거부된다. 금고에서 쓰기 역할의 비밀번호를 바꾼 뒤 다음 전용이 실행된다.
- 클라우드 세션의 구성에서도 뜬다. 뜨지 않으면 무엇이 막는지 적는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(`contracts/common.md`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간. 영역, 매퍼, 금고의 정책을 처음 만든다.
- 채우는 수용 기준: AC-M3-26, 28, 29, 30의 구성 쪽.
- 계약은 `contracts/identity/`, `contracts/vault/`, `contracts/common.md`의 "단계 2에서 더하는 것"이고 이유는 ADR-T104-01, ADR-T104-02다. T-104가 손으로 띄워 본 것은 `docs/spikes/stage-two-check.md`에 있다.
- T-104가 확인하지 못한 것: `quay.io/keycloak/keycloak:26.8.4`가 클라우드 세션과 GitHub CI에서 받아지는지(Docker Hub의 `keycloak/keycloak:26.8.4`는 받아졌다), 영역을 파일로 읽어 들이는 것(관리 API로 만들었다), 게이트웨이가 도는 동안 `jwks.json`을 다시 읽는지.
- 금고의 루트 토큰은 파일로 준다. 인자나 환경 변수로 주면 `docker inspect`에 보인다. 서비스를 끊는 절차(토큰 거두기와 역할 교체)를 `infra/README.md`에 적는다.
- 금고의 준비가 끝나기 전에는 실행 서비스의 상태 확인이 실패한다. 원장 MCP 서버의 확인은 포트만 보아 금고가 없어도 healthy다(`contracts/vault/README.md`의 "상태 확인"). 띄우는 순서를 그에 맞춘다.
- 띄우는 명령이 성공으로 끝나도 원장 MCP 서버의 토큰 파일이나 금고의 정책이 틀렸을 수 있다(그 서버의 확인은 포트만 본다). 이 서버가 금고에서 값을 받는지는 구성 시험이 도구 호출 한 번으로 본다.
- 추측 방어가 영구 잠금이 아닌 것(`permanentLockout`이 꺼져 있다)도 위의 구성 시험이 함께 본다.
- 추측 방어는 시간이 지나면 풀리는 잠금으로 둔다. 영구 잠금이면 틀린 비밀번호를 거듭 넣는 것만으로 승인권자의 계정을 막을 수 있다(ADR-T104-01의 "받아들인 위험").
- 단계 1과 단계 2의 구성이 DB 볼륨을 함께 쓰지 않는 것은 구성 시험으로 볼 수 있다(볼륨이나 프로젝트의 이름이 다르다).
- (T-104의 설계 검토의 추측) Keycloak의 `--hostname`과 `OIDC_ISSUER`에는 호스트 포트가 들어가는데 구성 시험은 포트를 빈 것으로 고른다. 포트를 먼저 정해야 할 수 있다.
- 손으로 만든 서비스 토큰의 수명은 768시간이었고 서비스는 스스로 늘리지 못한다. 끝나는 때의 절차를 `infra/README.md`에 적는다.
- 운영 구성(고가용성, 봉인 해제, 백업)은 범위 밖이다(`docs/prd/prd-m3.md` 6절). 개발용 구성이다.
- 위의 "도구 호출 한 번"은 접수 도구(`request_budget_transfer`)로 한다. 그래야 원장 MCP 서버가 금고의 두 역할을 모두 읽는다(T-104의 보고).

## 결과

(끝낼 때 채운다)
