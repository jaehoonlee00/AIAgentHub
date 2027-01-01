---
id: T-124
title: 신원과 금고를 읽는 코드의 남은 빈틈 메우기
role: backend-dev
status: done
phase: 4
milestone: M4
depends_on: [T-122]
owns: [services/api/, services/approvals/, services/mcp-servers/expense-ledger/, infra/README.md, infra/compose.stage2.yaml]
---

## 목표

단계 2의 검토가 막지 않는 제안으로 남긴 것 가운데 코드로 닫을 것을 한 번에 닫는다. 무엇을 막을지는 T-122가 계약에 정했다(`contracts/identity/README.md`, `contracts/vault/README.md`, ADR-T122-01, ADR-T122-02).

## 산출물

- 진입 API와 승인 창구: `iat`가 지금보다 60초 넘게 앞선 로그인 토큰을 거부한다. 사유는 `claims`이고 자리는 `exp - iat`를 보는 곳이다. 60초 앞선 것은 받고 61초는 거부하는 시험을 두 서비스에 둔다.
- 진입 API만(승인 창구는 이미 이렇다):
  - `OIDC_ISSUER`의 끝이 `/`이면 `config.invalid`. `OIDC_JWKS_URL`은 해당하지 않는다.
  - 모르는 `kid` 때문에 다시 읽기의 60초를 앞의 **다시 읽기**부터 센다. 담아 둔 키가 없어서 한 읽기(5초 간격)는 따로 센다. 승인 창구의 `jwks.py`(`_read_at`, `_reread_at`)와 같은 방식이다. 읽지 못한 다시 읽기도 센다.
- 원장의 두 서비스, `vault`일 때만(`contracts/vault/README.md`의 "설정"):
  - `LEDGER_DATABASE_TARGET`의 인자가 `host`, `port`, `dbname`, `sslmode`, `sslrootcert` 밖이거나 `host`가 없거나 비었으면 `config.invalid`. `conninfo_to_dict`가 주소의 자리와 `?` 뒤의 인자를 한 사전으로 준다. `postgresql://h/x?host=`는 `host`가 빈 글로 나오므로 열쇠가 있는지만 보지 않는다. `@`가 든 주소를 막는 지금의 확인은 남긴다(`postgresql://@postgres/x`는 사전에 드러나지 않는다).
  - 이름이 `PG`로 시작하는 빈 글이 아닌 환경 변수가 있으면 그 이름의 `config.invalid`. 원장의 접속 주소가 남았을 때와 같은 자리다. 서비스를 `vault`로 띄우는 시험이 부모의 환경을 물려주면 `PG…`를 빼고 넘긴다.
- 원장의 두 서비스: `read_limit`으로 끝날 때 `credentials.unavailable`(`error`)에 `role`과 `reason: read_limit`을 남긴다(같은 파일의 "읽는 상한에 닿은 때"). 답은 바꾸지 않는다(결정을 적은 뒤와 커밋의 성패를 모를 때의 답이 다른 것도 그대로 둔다). 지금은 금고가 멀쩡해도 드물게 로그 없이 503이 난다. `credentials.py`의 `_read`에서 남기지 않는 까닭을 적은 주석도 고친다. 설정을 지나고 읽을 때 `IDNAError`가 나는 주소(`http://%2fxn--a`)를 `vault_unreachable`로 묶는다.
- 원장의 두 서비스: `credentials.connect_failed`를 새 접속을 맺지 못할 때마다 남긴다(계약이 이미 그렇게 적었다). 지금은 `credentials.py`의 `_open`에서 다시 읽은 값으로 맺는 둘째 시도가 실패하면 남지 않는다.
- `infra/README.md`와 `infra/compose.stage2.yaml`의 `OIDC_ISSUER` 설명: "`/`를 붙이면 뜨지만 모든 토큰이 거부된다"를 "뜨지 않는다"로. 글만 고친다.
- 승인 창구의 명령: `--token 값`을 잘못 쓰면 argparse가 그 값을 표준 오류에 되풀이한다. 고정 문구로 바꾼다.
- 시험:
  - `services/approvals/`의 302 답에 진짜 키를 주는 `Location`을 달아 리다이렉트를 따라가지 않는 것을 본다.
  - 거절의 `one_request`와 읽은 횟수의 되돌림을 지키는 시험(지금은 빼도 통과한다).
  - 이벤트의 소유자 확인이 빠지면 멈추지 않고 실패하게(`test_session_belongs_to_the_one_who_made_it`).
  - `services/mcp-servers/expense-ledger/tests/test_writer_units.py`의 시작 실패 시험에 기준 지표의 조항이 둘인 경우(T-118이 미룬 것).

## 완료 기준

- 위의 것마다 시험이 있고, 고친 줄을 되돌리면 그 시험이 실패한다.
- 토큰, 비밀번호, 주소의 사용자 정보가 로그와 오류의 글에 나오지 않는다.
- `make check`, `make check-integration`이 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다. 종단 시험은 CI가 본다.

## 참고

- 온 곳: PR 125, 126, 127의 댓글. 재현하는 방법이 거기에 있다.
- 진입 API의 본문 크기 상한은 하지 않는다(`docs/prd/m3-retro.md` 6절).

## 결과

산출물의 항목을 모두 넣었다. 계약은 고치지 않았다.

| 항목 | 한 것 | 지키는 시험 |
|---|---|---|
| 미래의 `iat` | 두 서비스가 60초 넘게 앞선 토큰을 `claims`로 거부한다 | 시계를 세우고 60초와 61초를 본다(`test_issued_at_may_be_ahead_by_a_minute`, 두 서비스) |
| `/`로 끝나는 `OIDC_ISSUER` | 진입 API도 뜨지 않는다 | `test_the_issuer_does_not_end_with_a_slash` |
| 모르는 `kid`의 첫 다시 읽기 | 진입 API도 승인 창구처럼 두 읽기를 따로 센다 | `test_unknown_key_is_read_again_once_a_minute` 등 셋 |
| `LEDGER_DATABASE_TARGET` | 다섯 인자만 받고 호스트를 요구한다 | `test_invalid_vault_settings`, `test_the_target_takes_the_listed_arguments` |
| `PG…` 환경 변수 | `vault`이면 그 이름의 `config.invalid` | `test_vault_refuses_the_variables_libpq_reads` |
| 로그 둘 | `read_limit`과 둘째 `credentials.connect_failed`를 남긴다 | `test_one_request_reads_at_most_twice`, `test_reads_only_when_a_connection_needs_it` 등 |
| `IDNAError` | `vault_unreachable`로 묶는다 | `test_an_address_that_fails_only_when_read_is_unreachable` |
| 승인 창구의 명령 | argparse의 오류를 모두 고정 문구로 바꿨다. 쓰는 법(usage)은 그대로 나온다 | `test_the_command_sends_nothing_it_should_not` |

- 시험만 더한 넷(302의 `Location`, 거절의 `one_request`와 횟수의 되돌림, 이벤트의 소유자 확인, 기준 지표의 조항 둘)도 넣었다.
- 고친 줄을 하나씩 되돌리거나 약하게 한 20가지를 시험이 모두 잡았다. 이벤트의 소유자 확인을 빼면 이제 멈추지 않고 몇 초 안에 실패한다. 조항이 둘인 시험은 서비스가 뜨는 것이 실패의 모습이라 30초 제한으로 실패한다.
- 호스트를 쉼표로 여럿 적은 주소는 받되 하나라도 비면(`a,,b`) 막는다. 계약의 "빈 글은 없는 것이다"를 하나하나에 적용했다.
- `vault`로 띄우는 시험은 부모의 환경을 물려주지 않아 `PG…`를 뺄 것이 없었다.
- 종단 시험은 CI가 본다.
