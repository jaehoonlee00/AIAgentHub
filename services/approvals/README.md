# 승인 창구 (approvals)

예산 책임자가 기다리는 전용 신청을 보고 승인하거나 거절하는 서비스다. 약속은 `contracts/approvals/`, 설계는 `docs/architecture/m3.md`와 ADR-T083-04, ADR-T083-07에 있다. 이 문서는 띄우는 법과, 계약이 정하지 않아 이 코드가 정한 것만 적는다.

정책(OPA)에 묻고, 기록을 남기고, 실행 서비스를 부른다. DB에 닿지 않는다. 누가 결정해도 되는지는 정책이 정하고, 이 코드에는 사용자, 부서, 한도의 값이 없다.

## 띄우기

```
python -m aiagenthub_approvals [--host 127.0.0.1] [--port 8010]
```

| 변수 | 내용 |
|---|---|
| `POLICY_URL` | OPA의 주소. 예: `http://opa:8181` |
| `LEDGER_WRITER_URL` | 실행 서비스의 주소. 예: `http://expense-ledger-writer:9104` |
| `APPROVAL_LOG_PATH` | 승인 창구의 기록 파일. 디렉터리가 있어야 하고 쓸 수 있어야 한다 |
| `TRAIL_AUDIT_LOG_PATH` | 처리 기록의 조회가 읽을 게이트웨이의 감사 기록. 없어도 된다 |
| `TRAIL_DECISION_LOG_PATH` | 처리 기록의 조회가 읽을 검사 서비스의 판정 기록. 없어도 된다 |
| `IDENTITY_MODE` | 사람을 얻는 방식. `header`나 `oidc`. **기본값이 없다** |
| `OIDC_ISSUER` | `oidc`일 때만 읽고, 그때는 필수다. 로그인 토큰의 `iss`와 글자까지 견줄 값. 끝에 `/`를 붙이지 않는다 |
| `OIDC_JWKS_URL` | `oidc`일 때만 읽고, 그때는 필수다. Keycloak의 공개 키를 읽는 주소 |

비밀은 받지 않는다. DB의 접속 주소, 서명 키, 모델 키, Keycloak의 비밀을 주지 않는다. 호스트의 루프백에만 연다. `runtime`과 게이트웨이가 닿는 네트워크에 두지 않는다.

## 신원

약속은 `contracts/identity/README.md`다. 한 프로세스는 한 방식만 받는다.

| 방식 | 사람 | 거부 |
|---|---|---|
| `header` (단계 1) | `X-User-Id`에 적힌 이름. 시험용 신원이고 인증이 아니다 | 401 `missing_identity`. `Authorization`이 실린 요청도 그렇다 |
| `oidc` (단계 2) | `Authorization: Bearer`의 로그인 토큰의 `preferred_username`. `X-User-Id`는 읽지 않는다 | 401 `invalid_token`. 공개 키가 하나도 없고 읽지도 못하면 503 `identity_unavailable` |

`oidc`에서는 토큰의 역할과 부서를 정책의 물음에 싣는다. 비었어도 싣는다. OPA에는 `packages/policy/data-token/`을 붙여야 한다. 단계 1의 자료(`data/`)가 붙어 있으면 판정이 허용이든 거부든 쓰지 않고 503 `policy_unavailable`로 닫는다(ADR-T120-01).

공개 키는 시작할 때가 아니라 처음 필요할 때 읽는다. Keycloak이 늦게 떠도 다시 띄우지 않는다.

아래에서는 로그 한 줄을 남기고 1로 끝난다.

| 때 | 로그 |
|---|---|
| 필수 변수가 없다. 두 주소가 `http`나 `https` 주소가 아니거나, 사용자 이름이나 질의 인자(`?`)나 `#`이 들어 있다. `IDENTITY_MODE`가 둘 가운데 하나가 아니다(대소문자를 가린다). `oidc`인데 `OIDC_ISSUER`나 `OIDC_JWKS_URL`이 없거나 위와 같은 주소가 아니다 | 변수마다 `config.invalid` |
| 기록 파일을 이어 쓰게 열 수 없다. 그 자리에 심볼릭 링크나 디렉터리가 있다 | `APPROVAL_LOG_PATH`의 `config.invalid` |
| 그 밖(포트를 이미 쓰고 있다 등) | `startup.failed` |

OPA나 실행 서비스, Keycloak에 닿지 못하는 것은 시작 실패가 아니다. 그동안의 요청은 503이다. 끝내라는 신호를 받으면 받아 둔 결정을 20초까지 기다려 마치고 끝난다.

## 처리 기록

`GET /v1/transfer-requests/{번호}/trail`이 신청 한 건의 기록 넷을 다섯 단계로 잇는다. 차례, 잇는 규칙, 볼 수 있는 사람은 `contracts/approvals/README.md`의 "처리 기록의 조회"에 있다. 읽기만 한다.

- 기록 파일마다 스레드 하나가 읽고, 프로세스 전체에서 한꺼번에 둘까지만 돈다. 승인과 거절은 이 스레드를 쓰지 않는다.
- `TRAIL_*` 변수를 주지 않은 기록은 로그 없이 `not_found`다. 주었는데 읽지 못하면 `trail.unreadable`을 남긴다.
- 기록은 보통 파일만 읽는다. 심볼릭 링크, 디렉터리, FIFO는 읽지 못한 것이다.
- 읽는 도중에 시한을 넘기면 그때까지 읽은 줄도 쓰지 않는다. 반만 읽고 "하나뿐이다"라고 할 수 없기 때문이다.
- 판정 기록의 조항이 50개를 넘는 줄은 형식에 맞지 않는 줄로 본다. 답의 상한이 50이고, 잘라서 보이지 않는다.
- 같은 `decision_id`의 시도가 두 줄이면 먼저 적힌 것만 쓴다.
- 한 신청에 결정의 시도가 수만 건 쌓이면 5초 안에 읽지 못해 `decision`이 `not_found`가 될 수 있다. 로그인한 사람이면 누구나 거부되는 시도를 남길 수 있으므로, 시도를 세어 막는 일은 운영에 쓸 때 채운다.

## 명령

승인권자는 이 명령으로 보고 결정한다. `evals/`의 시험도 이것을 부른다(AC-M3-16).

```
python -m aiagenthub_approvals.cli --token-file desk.token list [--status pending]
python -m aiagenthub_approvals.cli --token-file desk.token show TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --token-file desk.token approve TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --token-file desk.token reject TRQ-7K2M9QXA --reason "다음 분기에 다시"
```

`--token-file`은 로그인 토큰 하나가 든 파일이다(`oidc`). `header`인 승인 창구에는 그 자리에 `--user lead-park`를 쓴다. 둘 가운데 정확히 하나를 준다. **토큰을 인자로 받지 않는다.** 인자는 다른 프로세스의 목록과 셸의 기록에 남는다. 토큰이 아닌 글이 든 파일은 보내지 않고, 파일의 내용을 화면에 적지 않는다.

`--url`(기본 `http://127.0.0.1:8010`)과 `--json`은 하위 명령의 앞에 둔다. 받아들여지면 0, 거부되거나 답을 받지 못하면 1, 인자나 토큰 파일이 틀려 요청을 보내지 않았으면 2로 끝난다. `--json`은 ASCII로만 적는다. 저장된 글의 보이지 않는 글자가 화면을 바꾸지 못하게 하려는 것이고 값은 받은 것과 같다. 자세한 것은 `contracts/approvals/README.md`의 "승인권자의 명령"에 있다.

## 코드의 자리

| 파일 | 하는 일 |
|---|---|
| `identity.py` | 요청한 사람을 얻는 단 하나의 자리. 두 방식이 여기 있다. 명령 쪽은 `cli.py`의 `identity_headers`다 |
| `jwks.py` | 로그인 토큰의 공개 키를 읽어 담아 둔다 |
| `app.py` | 경로와 요청 하나의 순서(인증, 형식, 신청 읽기, 정책, 기록, 실행 서비스, 기록) |
| `policy.py` | OPA에 묻고 판정을 읽는다. `allow`가 `true`이고 형식에 맞을 때만 허용이다 |
| `ledger.py` | 실행 서비스를 부르고 답의 형식을 본다 |
| `record.py` | 기록 한 줄을 쓰고 디스크까지 내린다 |
| `trail.py` | 기록 파일 셋을 시한 안에 읽어 신청 줄과 잇는다 |
| `evidence.py` | 기록 한 줄의 형식. 계약의 스키마를 pydantic으로 옮긴 것이고, 같은지는 `tests/test_evidence.py`가 본다 |
| `text.py` | 거절 사유와 화면에 찍는 글의 규칙 |

## 계약이 정하지 않아 이 코드가 정한 것

- 연결은 2초를 기다린다. 연결하지 못한 것은 보낸 것이 없는 것이라 `execution_unknown`이 아니라 `ledger_unavailable`이다.
- OPA와 실행 서비스, Keycloak이 다른 곳으로 돌리는 답(3xx)은 따라가지 않는다. 프록시 환경 변수도 따르지 않는다.
- 요청의 `status`가 둘 이상이면 400이다. 모르는 질의 인자는 읽지 않는다.
- 승인 창구 안에서 예상하지 못한 오류가 나면 500 `internal_error`다. 실행 서비스를 부른 뒤라면 반영됐는지는 신청을 다시 읽어 안다.

- 공개 키의 답에 쓸 수 있는 키(`use: sig`, `kty: RSA`)가 하나도 없으면 읽지 못한 것으로 본다. 담아 둔 키를 지우지 않는다. 하나라도 있으면 담아 둔 키를 모두 그 답으로 바꾼다.
- 담아 둔 키가 없을 때의 읽기(5초에 한 번)와 모르는 `kid` 때문에 다시 읽기(60초에 한 번)는 따로 센다. 처음 읽은 직후에 온 모르는 `kid`에도 한 번은 다시 읽는다.
- `Bearer`는 대소문자를 가린다.

## 하지 않은 것

PoC에서 생략했다. 운영에 쓰려면 채운다.

- 요청의 본문을 받는 시간에 제한이 없다. 크기의 상한만 있다.
- OPA, 실행 서비스, 공개 키의 답에 크기의 상한이 없다. 시간의 제한만 있다.
- 기록을 디스크에 내리는 일(`fsync`)이 이벤트 루프에서 돈다. 느린 디스크에서는 다른 요청이 함께 기다린다.
- 거절 본문에 같은 키가 두 번 있으면 뒤의 값을 읽는다.
- 경로의 `%2F`는 `/`로 풀려 없는 경로(404)가 된다.
- 실행 서비스의 답에 짝 없는 서러게이트가 들어 있으면 503이 아니라 500이 될 수 있다.

## 로그

처리 기록의 조회가 404로 끝난 것은 로그에 남지 않는다. 없는 번호였는지 볼 수 없는 번호였는지를 로그로도 가리지 못하게 한다.

`contracts/common.md`의 형식이고 `service`는 `approvals`다. 거절 사유의 글, 금액, 부서의 이름, 예외의 글, 로그인 토큰과 그 클레임을 넣지 않는다.

| `event` | 때 | 붙는 것 |
|---|---|---|
| `service.started`, `service.stopped` | 뜨고 끝날 때 | `host`, `port` |
| `identity.rejected` (`warning`) | 로그인 토큰을 받지 않았다. 답은 401이고 어느 확인에서 걸렸는지는 여기에만 있다 | `reason`(`missing`, `malformed`, `algorithm`, `signature`, `issuer`, `expired`, `claims`, `audience`, `client`, `username`, `attributes`) |
| `identity.unavailable` (`error`) | 공개 키가 하나도 없고 읽지도 못했다. 답은 503 | 없다 |
| `approval.attempt` (`info`) | `attempt` 줄을 쓴 뒤 | `request_id`, `user`, `decision_id`, `action`, `outcome`, `reason`, `data_version` |
| `approval.result` (`info`) | 실행 서비스를 부른 뒤 | 위의 넷과 `status`, `applied`, `conflict` |
| `approval.record_failed` (`error`) | 기록을 쓰지 못했다 | 위의 넷과 `kind`(`attempt`면 요청이 503으로 끝났다. `result`면 답은 그대로 나갔다) |
| `approval.self_approval_reached_ledger` (`error`) | 정책이 허용한 결정을 실행 서비스가 자기 승인으로 거절했다. 정책의 자료와 저장된 신청이 어긋났다 | 위의 넷 |
| `policy.unchecked` (`warning`) | 판정을 받지 못했다 | `rule`, `reason`, 있으면 `status_code`, `error_type`, `detail`. `detail`이 `identity_source`면 신원의 방식과 OPA에 붙은 자료의 짝이 어긋났다 |
| `ledger.unavailable` (`warning`) | 신청을 읽지 못했다 | `error_type` |
| `trail.unreadable` (`warning`) | 처리 기록의 조회가 기록 하나를 읽지 못했거나 시한을 넘겼다 | `source`(`decisions`, `audit`, `approvals`), `error_type` |
| `trail.ambiguous` (`warning`) | 한 도구 호출에 맞는 줄이 둘 이상이다 | `request_id`, `source`(`decisions`, `audit`) |

## 시험

```
uv run pytest services/approvals                 # 가짜 OPA, 실행 서비스, Keycloak(HTTP). tests/fakes.py
uv run pytest -m integration services/approvals  # 받은 OPA와 진짜 정책. OPA_BIN이 있어야 한다
```

진짜 실행 서비스와 붙여 보는 것은 종단 시험(`evals/e2e/`)이다.
