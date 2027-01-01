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

단계 2의 검토가 막지 않는 제안으로 남긴 것 가운데 코드로 닫을 것을 한 번에 닫는다. 무엇을 막을지는 T-122가 계약에 정한다.

## 산출물

- 진입 API와 승인 창구: T-122가 정한 대로 `iat`가 미래인 토큰, 끝에 `/`가 붙은 `OIDC_ISSUER`, 모르는 `kid`의 첫 다시 읽기.
- 원장의 두 서비스: T-122가 정한 `LEDGER_DATABASE_TARGET`의 인자. `read_limit`으로 끝날 때 까닭을 로그 한 줄로 남긴다. 지금은 금고가 멀쩡해도 드물게 로그 없이 503이 난다. 설정을 지나고 읽을 때 `IDNAError`가 나는 주소(`http://%2fxn--a`)를 `vault_unreachable`로 묶는다.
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
