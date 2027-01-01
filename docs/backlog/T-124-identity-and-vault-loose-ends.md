---
id: T-124
title: 신원과 금고를 읽는 코드의 남은 빈틈 메우기
role: backend-dev
status: todo
phase: 4
milestone: M4
depends_on: [T-122]
owns: [services/api/, services/approvals/, services/mcp-servers/expense-ledger/]
---

## 목표

단계 2의 검토가 막지 않는 제안으로 남긴 것 가운데 코드로 닫을 것을 한 번에 닫는다. 무엇을 막을지는 T-122가 계약에 정했다(`contracts/identity/README.md`, `contracts/vault/README.md`, ADR-T122-01, ADR-T122-02).

## 산출물

- 진입 API와 승인 창구: `iat`가 지금보다 60초 넘게 앞선 로그인 토큰을 거부한다. 사유는 `claims`이고 자리는 `exp - iat`를 보는 곳이다. 60초 앞선 것은 받고 61초는 거부하는 시험을 두 서비스에 둔다.
- 진입 API만(승인 창구는 이미 이렇다):
  - `OIDC_ISSUER`의 끝이 `/`이면 `config.invalid`. `OIDC_JWKS_URL`은 해당하지 않는다.
  - 모르는 `kid` 때문에 다시 읽기의 60초를 앞의 **다시 읽기**부터 센다. 담아 둔 키가 없어서 한 읽기(5초 간격)는 따로 센다. 승인 창구의 `jwks.py`(`_read_at`, `_reread_at`)와 같은 방식이다. 읽지 못한 다시 읽기도 센다.
- 원장의 두 서비스, `vault`일 때만(`contracts/vault/README.md`의 "설정"):
  - `LEDGER_DATABASE_TARGET`의 인자가 `host`, `port`, `dbname`, `sslmode`, `sslrootcert` 밖이거나 `host`가 없으면 `config.invalid`. `conninfo_to_dict`가 주소의 자리와 `?` 뒤의 인자를 한 사전으로 준다. `@`가 든 주소를 막는 지금의 확인은 남긴다(`postgresql://@postgres/x`는 사전에 드러나지 않는다).
  - 이름이 `PG`로 시작하는 빈 글이 아닌 환경 변수가 있으면 그 이름의 `config.invalid`. 원장의 접속 주소가 남았을 때와 같은 자리다. 서비스를 `vault`로 띄우는 시험이 부모의 환경을 물려주면 `PG…`를 빼고 넘긴다.
- 원장의 두 서비스: `read_limit`으로 끝날 때 `credentials.unavailable`(`error`)에 `role`과 `reason: read_limit`을 남긴다(같은 파일의 "읽는 상한에 닿은 때"). 답은 바꾸지 않는다. 지금은 금고가 멀쩡해도 드물게 로그 없이 503이 난다. `credentials.py`의 `_read`에서 남기지 않는 까닭을 적은 주석도 고친다. 설정을 지나고 읽을 때 `IDNAError`가 나는 주소(`http://%2fxn--a`)를 `vault_unreachable`로 묶는다.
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

(끝낼 때 채운다)
