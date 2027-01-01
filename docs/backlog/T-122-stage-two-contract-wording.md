---
id: T-122
title: 단계 2의 계약의 글을 도는 것에 맞추기
role: architect
status: done
phase: 4
milestone: M4
depends_on: [T-112]
owns: [contracts/identity/, contracts/vault/, contracts/common.md, docs/architecture/m3.md, docs/decisions/, docs/backlog/T-124-identity-and-vault-loose-ends.md]
---

## 목표

단계 2를 진짜 Keycloak과 금고에 붙이며 드러난 계약의 빈칸을 채우고, 지난 일이 된 글을 고친다. 계약만 보고 다른 곳에 띄우는 사람이 같은 함정에 빠지지 않게 하는 것이다. 코드를 고치는 것은 T-124다.

## 산출물

- **접근 토큰의 수명** (`contracts/identity/README.md`, `contracts/common.md`의 시간 제한 표). "300초보다 몇 초 짧게 둔다(저장소는 290초)"로 고친다. Keycloak은 `iat`와 `exp`의 시각을 따로 읽어 수명이 설정보다 1초 길 수 있고, 받는 쪽은 `exp - iat`가 300을 넘으면 거부한다(T-109).
- **`iat`가 미래인 로그인 토큰.** 지금은 진입 API와 승인 창구가 모두 받는다. Keycloak의 서명 키가 있어야 만들 수 있다. 도구 토큰처럼 상한을 둘지(ADR-T104-03) 두지 않을지 정하고 까닭을 적는다. 모르는 `kid`의 첫 다시 읽기가 두 서비스에서 다른 것(진입 API는 처음 읽은 때부터 60초, 승인 창구는 바로 한 번 더)을 하나로 정할지도 함께 본다.
- **끝에 `/`가 붙은 `OIDC_ISSUER`.** 지금은 뜨고 모든 토큰이 거부된다. `config.invalid`로 막게 할지 정한다.
- **`LEDGER_DATABASE_TARGET`에 둘 수 없는 인자** (`contracts/vault/README.md`). `sslpassword`, `passfile`, `service`를 막을지, 두면 왜 두는지 적는다. 셋은 비밀이나 다른 접속 설정을 금고 밖에서 들여올 수 있다.
- **금고를 읽는 상한** (같은 파일의 "읽는 때"). 상한에 닿은 요청은 더 읽지 않고 DB의 실패로 끝나고 다음 요청이 다시 읽는다는 것, 가진 값도 없이 상한에 닿은 드문 경우(`read_limit`)의 답과 남길 로그.
- `contracts/common.md` M1 표의 `LEDGER_DATABASE_URL`을 "`env`에서 필수"로.
- **지난 일이 된 글.** `contracts/identity/README.md`의 머리말("그 전까지 두 서비스는 `header` 방식만 안다"), `docs/architecture/m3.md`의 "옮기기 전의 판은 `pending/…`" 둘. 10절의 표에서 지운 제안 파일(`inbox/T-103-two-requests-in-one-message.md`)을 가리키는 곳은 T-123으로.

## 완료 기준

- 위의 항목마다 정한 것이 계약에 있고, 구현이 바뀌어야 하는 것은 T-124의 작업 파일에 옮겨 적었다.
- `make check`가 통과한다. 작성자와 다른 `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 온 곳: 지운 제안 파일 셋(T-107, T-108, T-109가 낸 것), PR 125, 126, 127, 129의 댓글.
- `contracts/gateway/README.md`의 `DownstreamDisconnect`는 이미 적혀 있다.

## 결과

계약의 빈칸을 채우고 지난 일이 된 글을 고쳤다. 코드는 바꾸지 않았다. 정한 것과 까닭은 ADR-T122-01(로그인 토큰)과 ADR-T122-02(접속 인자)에 있다.

| 항목 | 정한 것 | 구현 |
|---|---|---|
| 접근 토큰의 수명 | 300초보다 몇 초 짧게(저장소는 290초) | 이미 그렇다(T-109) |
| 미래의 `iat` | 지금보다 60초 넘게 앞서면 거부한다. 도구 토큰과 같다 | T-124. 두 서비스 |
| 모르는 `kid`의 첫 다시 읽기 | 바로 한다. 60초는 앞의 다시 읽기부터 센다 | T-124. 진입 API만. 승인 창구는 이미 그렇다 |
| 끝이 `/`인 `OIDC_ISSUER` | `config.invalid` | T-124. 진입 API만. 승인 창구는 이미 막고 있었다 |
| `LEDGER_DATABASE_TARGET`의 인자 | 둘 수 있는 다섯을 적고 그 밖을 막는다. 호스트는 필수다. `PG…` 환경 변수도 막는다 | T-124 |
| 금고를 읽는 상한 | 더 읽지 않고 끝나고 다음 요청이 다시 읽는다. 가진 값이 없으면 `credentials_unavailable`과 `reason: read_limit`의 로그 | 답은 이미 그렇다. 로그는 T-124 |

- `sslpassword`, `passfile`, `service` 셋만 막지 않은 까닭: libpq 18의 인자 목록을 뽑아 보니 `sslkey`, `scram_client_key`, `oauth_client_secret`도 같은 일을 한다. `PGSERVICE` 환경 변수로도 같은 것이 들어오는 것을 돌려 확인했다.
- `docs/architecture/m3.md`에서 지운 제안 파일을 가리키던 곳을 마저 고쳤다(T-103의 것은 T-123으로, T-083의 셋은 결과나 지난 일로).
- `docs/decisions/`를 `owns`에 더했다. 결정을 ADR로 남기는 자리이고 함께 도는 작업과 겹치지 않는다.
