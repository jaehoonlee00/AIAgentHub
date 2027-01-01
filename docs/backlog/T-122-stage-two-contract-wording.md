---
id: T-122
title: 단계 2의 계약의 글을 도는 것에 맞추기
role: architect
status: todo
phase: 4
milestone: M4
depends_on: [T-112]
owns: [contracts/identity/, contracts/vault/, contracts/common.md, docs/architecture/m3.md, docs/backlog/T-124-identity-and-vault-loose-ends.md]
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

(끝낼 때 채운다)
