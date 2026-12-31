---
id: T-107
title: 원장 MCP 서버와 실행 서비스가 DB 자격증명을 금고에서 읽기
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-103, T-104, T-115]
owns: [services/mcp-servers/expense-ledger/, contracts/approvals/writer.openapi.yaml, contracts/pending/approvals/]
---

## 목표

원장의 세 접속 역할의 비밀번호를 환경 변수가 아니라 금고(OpenBao)에서 읽는다. 받지 못하면 그 요청을 실행하지 않고, 비밀번호가 바뀌면 다시 띄우지 않고 다시 읽는다. 계약은 T-104가 굳힌 것이다. OpenBao 없이, 같은 API로 답하는 가짜 금고(HTTP)로 시험한다.

## 산출물

- 접속 주소를 얻는 한 곳을 금고에서 읽는 것으로 바꾼다. `contracts/vault/README.md`의 "읽는 때"의 다섯을 그대로 따른다. **뜰 때는 읽지 않는다.** 새 접속을 맺을 때 값이 없으면 읽고, 새 접속을 맺지 못하면 까닭을 가리지 않고 값을 버리고 한 번 다시 읽는다. 접속 하나를 300초 넘게 쓰지 않는다. `data.username`이 기대한 역할인지 본다.
- 받지 못하면 기본 비밀번호로 물러서지 않는다. 사유는 `credentials_unavailable`이고 계약 위반, 권한 없음과 구별된다. 실행 서비스는 503 `credentials_unavailable`로 답한다(바뀐 것이 없다는 보장). 명세의 바뀔 판 `contracts/pending/approvals/writer.openapi.yaml`을 제자리로 통째로 옮기고 `contracts/pending/approvals/`를 지운다(서비스의 시험이 코드의 목록을 구현과 견줘서 한 PR에서 바꾼다. `contracts/pending/README.md`와 `contracts/README.md`는 고치지 않는다). 원장 MCP 서버의 도구는 DB에 닿지 못한 때와 같은 글의 `isError`이고 `tool.failed`의 `reason`이 `credentials_unavailable`이다.
- 서비스마다 다른 금고 토큰을 파일에서 읽는다. 읽을 때마다 파일에서 다시 읽는다. 방식은 `LEDGER_CREDENTIALS_SOURCE`(`env`나 `vault`. 없거나 모르는 값이면 뜨지 않는다)로 정하고, `vault`에서 접속 주소의 변수 셋이 있으면 뜨지 않는다. 변수는 `VAULT_ADDR`, `VAULT_TOKEN_FILE`, `LEDGER_DATABASE_TARGET`이다.
- **원장 MCP 서버가 선택 클레임(`roles`, `owns`)이 든 도구 토큰을 받는다**(ADR-T104-03). 지금의 `identity.py`는 클레임의 이름이 정해진 것과 정확히 같아야 받아서, 그대로면 단계 2의 구성에서 접수와 상태 읽기가 모두 거부된다. 읽지는 않는다. 그 밖의 모르는 클레임은 지금처럼 거부한다. `exp - iat`가 300 이하이고 `iat`가 지금보다 60초 넘게 앞서지 않은지도 본다(`contracts/tools/README.md`의 "신원을 읽는 방법").
- 이 작업이 고치는 파일에 남아 있던 것 둘(PR 105의 검토).
  - `writer.resume_failed`가 `logger.exception`이라 예외의 글까지 남는다. 접속 실패의 글이 실리는 자리이므로 `error_type`만 남긴다.
  - `writer/store.py`의 `_record`는 커밋의 성패를 모를 때 다시 읽은 신청의 `decision_id`만 본다. `status`가 그 단계의 것인지도 함께 본다.

## 완료 기준

- 가짜 금고와 진짜 PostgreSQL(`integration`): 금고가 내려가 있어도 서버는 뜨고, 실행이 `credentials_unavailable`로 끝나며 원장이 그대로다(AC-M3-29). 사유 넷(`token_unreadable`, `vault_unreachable`, `vault_denied`, `vault_invalid`)이 로그에서 갈린다. 금고와 DB의 비밀번호를 함께 바꾸면 다시 띄우지 않고 다음 전용이 실행된다(AC-M3-30).
- 원장 MCP 서버의 시험: `roles`와 `owns`가 든 도구 토큰을 받는다. 둘 다 빈 목록이어도 받고, 하나만 든 토큰은 거부한다(`token.schema.json`. ADR-T120-01). 그 밖의 모르는 클레임, `exp - iat`가 300을 넘는 토큰, `iat`가 60초 넘게 앞선 토큰은 거부한다.
- 상태 확인(`/healthz`)은 `vault`에서도 같은 규칙으로 DB에 닿아 본다(`contracts/vault/README.md`의 "상태 확인"). 금고가 없으면 503이고 프로세스는 떠 있다.
- `writer.resume_failed` 로그에 예외의 글이 없고 `error_type`이 있다. 커밋의 성패를 모를 때 같은 `decision_id`라도 다시 읽은 `status`가 그 단계의 것이 아니면 이 호출이 적은 것으로 치지 않는다. 시험이 하나씩 있다.
- 금고의 토큰과 받은 비밀번호가 로그, 오류의 글, 도구 결과에 남지 않는다.
- 단계 1의 시험이 그대로 통과한다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 채우는 수용 기준: AC-M3-28, 29, 30의 서비스 쪽.
- T-115(두 변수를 구성에 먼저 넣기, `httpx2` 선언) 뒤에 시작한다. 통합 시험이 두 서비스를 직접 띄우는 자리에 `LEDGER_CREDENTIALS_SOURCE=env`를 넣는다.
- 계약은 `contracts/vault/README.md`, `contracts/tools/README.md`, `contracts/gateway/README.md`의 "도구 토큰의 수명을 받는 쪽에서도 본다"이고 이유는 ADR-T104-02, ADR-T104-03이다.
- 명세를 옮기므로 `architect` 검토도 받는다.
- 연결 풀(`psycopg_pool`)이 새 접속마다 그때의 비밀번호를 쓰게 하는 방법은 T-104가 코드로 보지 않았다. 손으로는 접속을 하나씩 맺어 보았다. psycopg는 틀린 비밀번호의 접속 실패에 `sqlstate`를 주지 않는다.
- T-105, T-106, T-116과 함께 돈다.

## 결과

**한 일.**

- `LEDGER_CREDENTIALS_SOURCE`로 자격증명이 오는 곳을 고른다. `env`는 단계 1 그대로(연결 풀)이고, `vault`에서는 두 서비스가 금고에서 읽은 비밀번호로 접속한다. 금고를 읽는 코드는 `expense_ledger/credentials.py` 하나다.
- 금고에서 받지 못하면 실행 서비스는 503 `credentials_unavailable`, 원장 MCP 서버의 도구는 DB에 닿지 못한 때와 같은 글의 `isError`다. 승인을 적은 뒤에 받지 못하면 200과 `approved`이고 재실행이 마친다.
- 원장 MCP 서버가 `roles`와 `owns`가 둘 다 든 도구 토큰을 받고, 수명(300초 이하)과 앞선 `iat`(60초 이하)를 본다. 어긴 것의 로그 사유는 `token_lifetime`이다.
- `writer.resume_failed`는 두 자리 모두 `error_type`만 남긴다. `_record`는 다시 읽은 신청의 `status`도 본다(승인이면 `approved`, `executed`, `failed`. 그사이 재실행이 마쳤을 수 있다. 거절이면 `rejected`).
- `contracts/pending/approvals/writer.openapi.yaml`을 내용 그대로 제자리로 옮겼다.

**스스로 정한 것.**

- **`vault`에서는 연결 풀을 쓰지 않고 요청마다 접속을 새로 맺는다.** `psycopg_pool`은 접속을 뒤에서 맺어서 뜰 때와 요청이 없을 때도 금고를 읽고, 받지 못한 까닭을 부른 쪽에 주지 않으며(`PoolTimeout`), 수명이 지난 접속도 한 번은 내준다. 계약의 "읽는 때"의 다섯과 하나씩 어긋난다. 접속의 수명이 요청 하나라 300초를 넘지 않고, 교체 뒤에 옛 비밀번호로 맺은 접속이 남는 시간도 그만큼이다. 접속 한 번은 이 세션의 컨테이너에서 가운데 값 17ms였다(다른 시험이 함께 돌 때, 50번).
- 접속 하나를 맺는 데 3초를 준다. 한 번 더 맺어 보므로 풀의 5초보다 짧게 두었다.
- `vault`에서 있으면 안 되는 접속 주소는 셋의 이름을 적지 않고 `LEDGER_…DATABASE_URL`의 꼴로 찾는다. 원장 MCP 서버의 코드에 쓰기 역할의 변수 이름을 두지 않는 단계 1의 시험을 지키려는 것이다.
- `VAULT_ADDR`이 `/`로 끝나거나 사용자, 질의가 들어 있어도, `httpx2`가 주소로 읽지 못해도 `config.invalid`다.
- 승인 하나는 접속을 네 번까지 맺는다(읽기, 승인, 실행, 다시 읽기). 계약의 "요청 하나에 역할마다 많아야 두 번"을 지키려고 요청 안에서 금고를 읽은 횟수를 센다(`credentials.one_request`). 두 번 읽은 뒤에 접속을 맺지 못하면 더 읽지 않고 DB의 실패로 끝낸다. 다음 요청은 다시 읽는다.
- 새 접속을 맺지 못해 다시 읽을 때 `credentials.connect_failed`(`warning`)에 `role`과 `error_type`을 남긴다. 계약의 두 사건에 더한 것이다.

**검증.**

- `make check`: `3175 passed, 2 skipped`, `== 결과: 통과`(T-105, T-106이 든 main을 합치고 첫 검토의 지적을 반영한 뒤).
- 통합 시험: 598개 통과(원장 124, `infra/`와 `scripts/` 76, 나머지 398. 묶음마다 PostgreSQL을 따로 띄워 돌렸다). main을 합치기 전의 수이고, 합친 뒤에는 원장 124개를 다시 돌려 통과했다.
- 종단 시험: 133개 통과(61 + 30 + 42. 사본 셋을 함께 돌렸다). 구성 시험까지 함께 돌려 부하가 25를 넘은 동안 `test_ac_m3_13_approval_is_cut_by_the_time_limit[before_commit-45]` 하나가 실패했고 혼자 돌리자 통과했다. 실행을 45초 멈춰 둔 사이에 확인을 마쳐야 하는 시험이라 느려진 탓으로 본다. 이것도 main을 합치기 전이다. 합친 뒤의 전체는 CI가 본다.
- 새 시험은 `test_credentials.py`(DB 없음)와 `test_vault.py`(가짜 금고와 진짜 PostgreSQL)이고, 가짜 금고는 `tests/conftest.py`에 있다. 단계 1의 시험은 변수 하나를 더 주는 것 말고는 그대로다. "모르는 클레임"의 예였던 `roles`만 `groups`로 바꿨다.

**확인하지 못한 것.**

- 진짜 OpenBao에 붙여 보지 않았다. 구성에 넣는 T-108과 종단 시험 T-109가 본다.

**새로 생긴 일.** `docs/backlog/inbox/T-107-connect-failed-event-in-contract.md`(계약의 글).

**사람 결정이 필요한 것.** 없다.
