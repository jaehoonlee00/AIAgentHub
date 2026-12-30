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

비밀은 받지 않는다. DB의 접속 주소, 서명 키, 모델 키를 주지 않는다. 단계 1의 신원은 요청에 적힌 이름(`X-User-Id`)이므로 호스트의 루프백에만 연다. `runtime`과 게이트웨이가 닿는 네트워크에 두지 않는다.

아래에서는 로그 한 줄을 남기고 1로 끝난다.

| 때 | 로그 |
|---|---|
| 필수 변수가 없다. 두 주소가 `http`나 `https` 주소가 아니거나, 사용자 이름이나 질의 인자(`?`)나 `#`이 들어 있다 | 변수마다 `config.invalid` |
| 기록 파일을 이어 쓰게 열 수 없다. 그 자리에 심볼릭 링크나 디렉터리가 있다 | `APPROVAL_LOG_PATH`의 `config.invalid` |
| 그 밖(포트를 이미 쓰고 있다 등) | `startup.failed` |

OPA나 실행 서비스에 닿지 못하는 것은 시작 실패가 아니다. 그동안의 요청은 503이다. 끝내라는 신호를 받으면 받아 둔 결정을 20초까지 기다려 마치고 끝난다.

## 명령

승인권자는 이 명령으로 보고 결정한다. `evals/`의 시험도 이것을 부른다(AC-M3-16).

```
python -m aiagenthub_approvals.cli --user lead-park list [--status pending]
python -m aiagenthub_approvals.cli --user lead-park show TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --user lead-park approve TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --user lead-park reject TRQ-7K2M9QXA --reason "다음 분기에 다시"
```

`--url`(기본 `http://127.0.0.1:8010`)과 `--json`은 하위 명령의 앞에 둔다. 받아들여지면 0, 거부되거나 답을 받지 못하면 1로 끝난다. 자세한 것은 `contracts/approvals/README.md`의 "승인권자의 명령"에 있다.

## 코드의 자리

| 파일 | 하는 일 |
|---|---|
| `identity.py` | 요청한 사람을 얻는 단 하나의 자리. 단계 2는 이 파일을 바꾼다. 명령 쪽은 `cli.py`의 `identity_headers`다 |
| `app.py` | 경로와 요청 하나의 순서(인증, 형식, 신청 읽기, 정책, 기록, 실행 서비스, 기록) |
| `policy.py` | OPA에 묻고 판정을 읽는다. `allow`가 `true`이고 형식에 맞을 때만 허용이다 |
| `ledger.py` | 실행 서비스를 부르고 답의 형식을 본다 |
| `record.py` | 기록 한 줄을 쓰고 디스크까지 내린다 |
| `text.py` | 거절 사유와 화면에 찍는 글의 규칙 |

## 계약이 정하지 않아 이 코드가 정한 것

- 연결은 2초를 기다린다. 연결하지 못한 것은 보낸 것이 없는 것이라 `execution_unknown`이 아니라 `ledger_unavailable`이다.
- OPA와 실행 서비스가 다른 곳으로 돌리는 답(3xx)은 따라가지 않는다. 프록시 환경 변수도 따르지 않는다.
- 요청의 `status`가 둘 이상이면 400이다. 모르는 질의 인자는 읽지 않는다.
- 승인 창구 안에서 예상하지 못한 오류가 나면 500 `internal_error`다. 실행 서비스를 부른 뒤라면 반영됐는지는 신청을 다시 읽어 안다.

## 로그

`contracts/common.md`의 형식이고 `service`는 `approvals`다. 거절 사유의 글, 금액, 부서의 이름, 예외의 글을 넣지 않는다.

| `event` | 때 | 붙는 것 |
|---|---|---|
| `service.started`, `service.stopped` | 뜨고 끝날 때 | `host`, `port` |
| `approval.attempt` (`info`) | `attempt` 줄을 쓴 뒤 | `request_id`, `user`, `decision_id`, `action`, `outcome`, `reason`, `data_version` |
| `approval.result` (`info`) | 실행 서비스를 부른 뒤 | 위의 넷과 `status`, `applied`, `conflict` |
| `approval.record_failed` (`error`) | 기록을 쓰지 못했다 | 위의 넷과 `kind`(`attempt`면 요청이 503으로 끝났다. `result`면 답은 그대로 나갔다) |
| `approval.self_approval_reached_ledger` (`error`) | 정책이 허용한 결정을 실행 서비스가 자기 승인으로 거절했다. 정책의 자료와 저장된 신청이 어긋났다 | 위의 넷 |
| `policy.unchecked` (`warning`) | 판정을 받지 못했다 | `rule`, `reason`, 있으면 `status_code`, `error_type` |
| `ledger.unavailable` (`warning`) | 신청을 읽지 못했다 | `error_type` |

## 시험

```
uv run pytest services/approvals                 # 가짜 OPA와 가짜 실행 서비스(HTTP). tests/fakes.py
uv run pytest -m integration services/approvals  # 받은 OPA와 진짜 정책. OPA_BIN이 있어야 한다
```

진짜 실행 서비스와 붙여 보는 것은 종단 시험(`evals/e2e/`)이다.
