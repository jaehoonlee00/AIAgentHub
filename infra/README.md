# 로컬 실행 구성

`compose.yaml`이 플랫폼의 컨테이너와 네트워크를 띄운다. 로그인 서버와 금고를 붙인 단계 2의 구성은 `compose.stage2.yaml`에 있다(아래 "단계 2: 로그인과 금고"). 명령은 모두 저장소 루트에서 실행한다. Docker와 uv가 필요하다. Langfuse의 구성은 `infra/langfuse/`에, 종단 시험이 덧붙이는 구성은 `compose.e2e.yaml`에, 클라우드 세션에서 덧붙이는 구성은 `compose.cloud.yaml`에 있다.

실제 모델 평가(`evals.real_model.run`)는 띄워 둔 개발용 구성에 `evals/real_model/compose.eval.yaml`을 덧붙여 시험용 허용 규칙(`expense-tester` 등)과 에이전트 정의로 바꾸고, 끝나도 그대로 둔다. 띄울 때 쓴 명령을 다시 부르면 돌아온다(`evals/real_model/README.md`의 "세 구성").

## 띄우고 내리기

```
make up            # 플랫폼
make up-langfuse   # 플랫폼과 Langfuse
make down
make up-stage2     # 로그인과 금고를 붙인 구성(아래 "단계 2")
make down-stage2
make reset-ledger  # 띄워 둔 원장을 처음으로(신청과 전용을 모두 지운다)
```

- `make up`은 비밀이 없으면 만들고, 이미지를 만들고, 모든 서비스를 띄운다. 떠 있을 때 다시 부르면 이미지나 구성이 바뀐 서비스만 다시 만드는데, `gateway`, `contract-check`, `opa`는 부를 때마다 함께 새로 만든다(아래 "정책 엔진", "검사 서비스"). 그 몇 초 동안은 도구 호출이 닿지 않고 승인 창구의 요청은 503으로 끝난다. `contract-check`가 준비된 뒤에 `gateway`가 뜬다. `postgres`가 준비되면 `migrate`가 DB를 준비하고, 그것이 성공한 뒤에 `expense-ledger`와 `expense-ledger-writer`가, `gateway`까지 준비된 뒤에 `runtime`이 뜬다. `approvals`는 아무것도 기다리지 않는다. 끝나면 `http://127.0.0.1:8000/healthz`가 200이다.
- `.env`에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`가 있어야 한다. 없으면 `runtime`이 시작하지 않고, `make up`이 빠진 변수의 이름(`config.invalid`의 `variable`)이 적힌 로그를 보여 주고 실패한다. 다른 서비스는 떠 있다.
- `make up-langfuse`는 Langfuse의 비밀도 만들고 여섯 서비스를 함께 띄운다. `runtime`은 `infra/langfuse/.local/otlp.env`의 두 값으로 트레이스를 보낸다. 이 값은 `.env`와 셸의 것보다 앞서고 `runtime`에만 간다. 화면은 `http://localhost:3000`이다(`infra/langfuse/README.md`). 뒤에 `make up`을 부르면 Langfuse는 떠 있지만 `runtime`은 `.env`의 주소로 돌아간다.
- `make down`은 Langfuse까지 내린다. 볼륨은 남긴다.

다른 Compose 명령은 `docker compose` 대신 `infra/tools/compose.sh`로 부른다. `.env`, `scripts/agentgateway.env`, 만들어 둔 비밀을 읽어 준다.

```
infra/tools/compose.sh logs gateway
infra/tools/compose.sh exec gateway tail -f /var/log/agentgateway/audit.log
```

Langfuse의 서비스를 다룰 때는 `Makefile`의 `LANGFUSE`에 있는 옵션을 붙인다.

설정은 `.env.example`을 `.env`로 복사해 바꾼다.

신원과 DB 자격증명의 방식을 고르는 두 변수는 `compose.yaml`에 값으로 적혀 있고 `.env`로 바꾸지 않는다. `runtime`과 `approvals`는 `IDENTITY_MODE=header`(요청에 적힌 이름), `expense-ledger`와 `expense-ledger-writer`는 `LEDGER_CREDENTIALS_SOURCE=env`(환경 변수의 접속 주소)다. 두 변수에는 기본값이 없다(`contracts/common.md`). 단계 2의 구성에는 `oidc`와 `vault`가 적혀 있다.

## 컨텍스트 패키지

`packages/context`가 `runtime`, `expense-ledger`, `expense-ledger-writer`, `contract-check`의 `/app/packages/context`에 읽기 전용으로 붙는다. 네 컨테이너는 `CONTEXT_PACKAGES_DIR=/app/packages/context`를, `expense-ledger`와 `expense-ledger-writer`는 `CONTEXT_PACKAGE=finance-budget`도 받는다(`contracts/common.md`).

- 다른 디렉터리를 붙이려면 `.env`나 셸의 `CONTEXT_PACKAGES_DIR`에 경로를 준다. 저장소 루트에서 본 경로나 절대 경로다. 이 값은 붙일 원본을 고를 뿐이고 컨테이너 안의 경로는 그대로다. 없는 디렉터리를 주면 Docker가 만들지 않고 멈춘다.
- 서비스는 패키지를 시작할 때 한 번 읽는다. 파일을 고쳤으면(`git pull`로 바뀐 것도) 읽는 서비스를 모두 다시 띄운다(`docs/architecture/m2.md` 4절). 띄울 때 쓴 명령(`make up`)을 다시 부르면 된다. `tools/up.sh`가 새로 만든 `contract-check`와 다른 판을 읽은 `runtime`, `expense-ledger`, `expense-ledger-writer`를 다시 시작한다. 실행 서비스를 빠뜨리면 승인할 때 옛 식으로 잔액을 다시 본다. 판은 서비스가 시작할 때 적은 로그 `context.loaded`로 안다. 띄운 뒤 다시 시작하기까지의 몇 초 동안은 판이 섞여 있다. 명령이 실패로 끝났으면 섞인 채일 수 있으니 성공할 때까지 다시 부른다. `infra/tools/compose.sh up`은 이 일을 하지 않는다.
- **리뷰를 거친 `packages/context` 밖의 것을 운영에 붙이지 않는다.** 패키지의 행동 계약이 도구 호출을 막거나 통과시킨다. 셸에 `CONTEXT_PACKAGES_DIR`이 남은 채 `make up`을 하면 그 디렉터리의 계약으로 뜬다.
- 값이 가리키는 디렉터리는 통째로 붙는다. 패키지만 든 디렉터리를 준다. `infra/.local`처럼 비밀이 든 디렉터리를 주면 그 파일들이 네 컨테이너에 읽기 전용으로 붙는다.

## 정책 엔진

`opa`는 전용 신청을 누가 얼마까지 낼 수 있는지를 판정하는 정책 엔진(OPA 1.23.3, Apache-2.0)이다. 검사 서비스가 전용 신청마다, 승인 창구가 결정과 목록마다 묻는다(`contracts/policy/README.md`). M3에서 더했다.

- 이미지는 공식 이미지를 쓰지 않고, 공식 배포 파일(정적 링크판)을 받아 SHA-256을 확인한 뒤 게이트웨이와 같은 바탕(데비안 slim)에 얹어 만든다. 이미지에 든 것은 바탕과 실행 파일 하나다. 정책과 자료는 넣지 않고 띄울 때 붙인다.
- 붙는 것은 `packages/policy/`의 `transfer.rego`, `authz.rego`, `data/` 셋이고 모두 읽기 전용이다. 디렉터리 전체를 붙이지 않는다. 통제 선언(`controls.yaml`)까지 자료로 읽혀 모든 판정이 틀어진다. 통제 선언은 `contract-check`에만 붙는다.
- `policy`(검사 서비스와 만난다)와 `policy-approval`(승인 창구와 만난다) 네트워크에만 붙고 포트를 호스트에 열지 않는다. 부르는 쪽을 확인하지 않으므로 `runtime`, `gateway`, `expense-ledger`에서 닿지 않아야 한다. 환경 변수는 하나도 받지 않는다. 뜰 때 새 판이 있는지 바깥에 묻지 않는다(`--skip-version-check`).
- **정책과 자료는 시작할 때 한 번 읽는다.** 고쳤으면(`git pull`로 바뀐 것도) 띄울 때 쓴 명령(`make up`)을 다시 부른다. `tools/up.sh`가 부를 때마다 `opa`를 새로 만든다. `infra/tools/compose.sh up`은 붙인 파일의 내용이 바뀐 것을 변경으로 보지 않아 새로 만들지 않는다. 정책이나 자료가 틀려 `opa`가 뜨지 못하면 `contract-check`와 `gateway`도 뜨지 않아 도구 호출이 모두 막히고, 로그가 까닭을 보여 준다. 지금 어느 자료로 판정하는지는 판정 기록의 `policy.data_version`으로 안다. 정책의 글(`.rego`)만 고친 것은 이 값으로 드러나지 않는다.
- `opa`가 내려가 있으면 전용 신청만 `policy_unchecked policy_unavailable`로 거부되고 조회는 된다. 승인 창구의 요청은 503 `policy_unavailable`이다. `contract-check`는 `opa`가 준비된 뒤에 뜬다. 띄우는 명령이 정책 엔진의 실패를 알리게 하려는 것이고, 떠 있는 동안에는 기대지 않는다.
- 종단 시험의 구성(`compose.e2e.yaml`)에서는 `E2E_POLICY_DATA_DIR`로 자료의 자리를 바꿀 수 있다. 한도를 바꾼 사본으로 보는 시험이 쓴다. 개발용 구성에는 이 길이 없다.

## 검사 서비스

`contract-check`는 게이트웨이가 도구 호출마다 묻는 정책과 행동 계약의 검사 서비스다(`contracts/gateway/README.md`의 "행동 계약의 검사", "정책의 검사와 통제 선언"). 다른 파이썬 서비스와 같은 이미지(`aiagenthub-python:local`)로 띄운다. 통제 선언(`packages/policy/controls.yaml`)을 `/etc/contract-check/controls.yaml`에 읽기 전용으로 붙여 읽고, 선언된 도구(전용 신청)의 호출은 `POLICY_URL`의 정책 엔진에 먼저 묻는다. 통제 선언을 읽지 못하거나 패키지의 계약과 어긋나면 뜨지 않는다.

- 게이트웨이는 검사 서비스가 답하지 못하면 **모든** 도구 호출을 막는다(`failClosed`). 그래서 `gateway`는 `contract-check`가 준비된 뒤에 뜬다. `contract-check`가 뜨지 못하면 `make up`이 실패하고, 로그의 `config.invalid`나 `context.invalid`가 이유를 말한다.
- `contract-check`는 `tools`와 `policy` 네트워크에만 붙고 포트를 호스트에 열지 않는다. 부르는 쪽을 확인하지 않으므로 `runtime`에서 닿지 않아야 한다. 비밀은 하나도 받지 않는다.
- 게이트웨이와 **같은 설정 파일**(`services/gateway/config.yaml`, 종단 시험에서는 `config.test.yaml`)이 두 컨테이너의 `/etc/agentgateway/config.yaml`에 읽기 전용으로 붙는다. 검사 서비스는 거기서 `allow` 규칙을 시작할 때 한 번 읽는다. 설정을 고치면 둘을 함께 다시 만든다. 띄울 때 쓴 명령(`make up`, `make up-langfuse`, 클라우드 세션에서는 `infra/tools/cloud.sh up`)을 다시 부르면 된다.
- **떠 있는 동안 설정 파일을 그 자리에서 고치면 모든 도구 호출이 막힌다.** 게이트웨이는 파일이 바뀌면 다시 띄우지 않아도 새 규칙을 쓰는데 검사 서비스의 규칙은 시작할 때의 것이라, 검사 서비스가 파일이 달라진 것을 보고 답하지 않는다(로그 `config.changed`, 감사 기록 `guardrail check failed`). 주석만 고쳐도 그렇다. 띄울 때 쓴 명령을 다시 부르면 풀린다. 검사 서비스가 내려가 막힌 것과 감사 기록의 글이 같으므로, 어느 쪽인지는 `contract-check`의 로그로 가린다.
- **파일을 바꿔치기하는 도구(`git checkout`, `git pull`, 여러 편집기)로 고치면 막히지도, 새 규칙이 쓰이지도 않는다.** 두 컨테이너가 옛 파일을 계속 보므로 옛 규칙으로 계속 돌고, 알리는 로그도 없다. 어떤 에이전트의 `allow`를 지웠어도 둘을 다시 만들 때까지 그 권한이 살아 있다.
- **`make up`은 `gateway`와 `contract-check`를 부를 때마다 함께 새로 만든다**(`tools/up.sh`. `make up-langfuse`와 `tools/cloud.sh up`도 이것을 부른다). `docker compose up`은 붙인 파일의 내용이 바뀐 것을 변경으로 보지 않아, 그대로 두면 바꿔치기된 설정을 한쪽만 새로 보게 된다. 그래서 이미지를 만든 다음 `gateway`를 먼저 멈추고 둘을 지운 뒤에 띄운다. 옛 규칙의 `gateway`가 새 규칙의 `contract-check`에 묻는 순간이 없다. 띄우기가 끝나면(다른 서비스가 뜨지 못해 실패한 때에도) 두 컨테이너가 보는 설정 파일의 내용이 같은지 견주고, 다르거나 읽지 못하면(둘을 만드는 사이에 파일이 또 바꿔치기된 때다) `gateway`를 멈추고 실패한다. 같은 명령을 다시 부르면 된다. 멈춘 `gateway`만 손으로 띄우지 않는다.
- **둘 가운데 하나만 손으로 다시 만들거나 다시 시작하지 않는다**(`docker restart`, `infra/tools/compose.sh up gateway`, `restart contract-check` 같은 것). 설정이 바꿔치기된 뒤라면 다른 하나는 옛 파일을 계속 보고 있어 둘의 규칙이 갈리고, 검사 서비스는 이것을 잡지 못한다. 둘을 다시 띄울 일이 있으면 띄울 때 쓴 명령을 다시 부른다. 둘만 손으로 다시 만들어야 하면 `infra/tools/compose.sh up --detach --wait --force-recreate contract-check gateway`처럼 둘을 한 명령에 적는다(Compose 5.8.1은 옛 것 둘을 지운 뒤에 새 것을 띄운다. 띄울 때 쓴 `-f`, `--env-file`을 함께 준다).

- 패키지를 고쳤을 때는 `runtime`, `expense-ledger`, `expense-ledger-writer`, `contract-check`를 다시 띄운다(`docs/architecture/m2.md` 4절). 마지막으로 띄운 뒤 게이트웨이의 설정 파일이 바뀌지 않았으면(`git pull`로 바뀐 것도 바뀐 것이다) `gateway`는 다시 띄우지 않아도 된다. 다시 뜬 컨테이너의 주소가 바뀌어도 `gateway`가 요청마다 이름을 다시 풀어 따라간다(ADR-T069-01). 이때만 위의 "둘 가운데 하나만"의 예외다. 설정이 바뀌었는지 모르면 띄울 때 쓴 명령을 다시 부른다.
- 판정 기록은 볼륨 `contract-decisions`의 `/var/log/contract-check/decisions.jsonl`에 쌓인다. `make down`으로는 지워지지 않는다. 이 볼륨은 `contract-check`에만 붙는다.

```
infra/tools/compose.sh exec contract-check tail -f /var/log/contract-check/decisions.jsonl
```

## 승인 창구와 실행 서비스

`approvals`는 예산 책임자가 기다리는 전용 신청을 보고 승인하거나 거절하는 창구이고, `expense-ledger-writer`는 그 결정을 적고 전용을 원장에 반영하는 서비스다(`contracts/approvals/README.md`). M3에서 더했다. 둘 다 `aiagenthub-python:local`로 띄운다.

승인권자의 명령은 이 컴퓨터에서 부른다. 승인 창구의 포트를 바꿨으면(`APPROVALS_PORT`) `--url`로 준다.

```
uv run python -m aiagenthub_approvals.cli --user lead-park list
uv run python -m aiagenthub_approvals.cli --user lead-park approve TRQ-7K2M9QXA
```

- **단계 1의 신원은 요청에 적힌 이름이다. 진입 API와 승인 창구를 루프백 밖에 열지 않는다.** 두 포트에 닿는 사람은 누구의 이름으로든 신청하고 승인할 수 있다. 포트를 넘겨주는 도구나 프록시도 앞에 두지 않는다. 승인 창구는 `Authorization` 헤더가 있는 요청을 401로 거부하므로, 그 헤더를 붙이는 프록시를 거치면 모든 요청이 막힌다. 로그인은 단계 2의 구성에 있다.
- **`ledger_writer`의 접속 주소는 `expense-ledger-writer`에만 준다.** 실행 서비스는 부르는 쪽을 확인하지 않으므로 `approval`(승인 창구와 만난다)과 `ledger-write`(`postgres`와 만난다)에만 붙인다. `db-ledger`에 붙이지 않는다. 거기에는 모델의 호출을 받는 원장 MCP 서버가 있다. 포트를 호스트에 열지 않는다.
- 승인 창구는 비밀을 받지 않고 DB에 닿지 않는다.
- 띄우는 순서에 기대지 않는다. 정책 엔진이나 실행 서비스가 늦게 뜨거나 내려가 있으면 승인 창구의 요청이 503으로 끝나고 신청은 그대로다.
- 승인 창구에는 `/healthz`가 없어 포트로 준비됐는지를 본다. 실행 서비스는 `/healthz`로 보고, DB에 닿지 못하면 준비되지 않은 것이다.
- 둘 다 멈추라는 신호를 받으면 하던 결정을 20초까지 기다린다. 그래서 `stop_grace_period`가 30초다. `docker stop -t`나 `down --timeout`으로 더 짧게 주면 하던 실행이 끊긴다. 끊겨도 자료는 맞고, 승인까지 적힌 것은 실행 서비스가 다음에 뜰 때 마친다.
- 승인 창구의 기록은 볼륨 `approval-records`의 `/var/log/approvals/approvals.jsonl`에 쌓인다. 거부된 시도도 남는다. 이 볼륨은 `approvals`에만 붙고 `make down`으로는 지워지지 않는다. 쓰지 못하면 승인과 거절이 503 `record_failed`로 끝나고 원장은 그대로다.

```
infra/tools/compose.sh exec approvals tail -f /var/log/approvals/approvals.jsonl
```

### 원장을 처음으로 되돌리기

`make reset-ledger`가 신청과 전용을 모두 지운다(`python -m aiagenthub_db.reset_transfers`. `contracts/db/README.md`). 편성과 다른 표는 그대로다. `postgres`가 떠 있어야 한다. 감사 기록, 판정 기록, 승인 창구의 기록은 지우지 않으므로 거기에는 지운 신청의 번호가 남는다. 시험과 시연에만 쓴다. 지우기 전에 묻지 않는다.

## 단계 2: 로그인과 금고

`compose.stage2.yaml`이 `compose.yaml` 위에 Keycloak(로그인 서버)과 OpenBao(금고)를 더하고 방식을 바꾼다. 로그인한 사람만 묻고 신청하고 승인하며, 원장의 DB 비밀번호는 금고만 안다. 단계 1의 구성(`make up`)은 시험과 시연에 그대로 쓴다. 까닭은 ADR-T108-01에 있다.

```
make up-stage2      # 띄운다. 다시 부르면 Keycloak과 금고, 로그인을 확인하는 두 서비스, 콘솔을 새로 만들고 금고를 다시 준비한다
make down-stage2    # 내린다. 볼륨은 남는다
infra/tools/stage2.sh logs openbao    # 다른 Compose 명령. compose.sh와 쓰는 법이 같다
make reset-ledger COMPOSE=./infra/tools/stage2.sh
```

프로젝트 이름(`aiagenthub-stage2`), 볼륨, 비밀의 디렉터리(`infra/.local/stage2/`)가 단계 1과 다르다. 단계 1의 DB에는 확인하지 않은 이름의 세션과 신청이 있어서 이어 쓰지 않는다. 볼륨은 프로젝트 이름으로만 나뉘므로 `up.sh --stage2`는 `COMPOSE_PROJECT_NAME`이나 `-p`로 온 이름이 단계 1의 것(`aiagenthub`)이면 아무것도 건드리지 않고 멈춘다. `.env`에는 `COMPOSE_PROJECT_NAME`을 두지 않는다. 두 단계가 함께 읽어 이름이 같아지고, `aiagenthub`가 아닌 이름은 거절에도 걸리지 않는다. 다른 이름은 `-p`로 준다. `stage2.sh`로 다른 명령을 부를 때는 보지 않는다. 호스트의 포트는 같으므로 둘을 함께 띄우려면 한쪽의 포트를 바꾼다.

```mermaid
flowchart LR
  person["사람의 브라우저"] -->|"localhost:8020"| console
  person -->|"로그인 (127.0.0.1:18080)"| keycloak
  console -->|"질문, console-hop"| hop["api-hop"] -->|"console-api"| runtime
  console -->|"승인과 처리 기록, console-approval"| approvals
  console -->|"토큰 받기, identity-console"| keycloak
  runtime -->|"공개 키, identity-api"| keycloak
  approvals -->|"공개 키, identity-approval"| keycloak
  runtime -->|"도구 토큰(역할, 부서)"| gateway --> ledger["expense-ledger"]
  gateway --> check["contract-check"] --> opa["opa (data-token)"]
  approvals --> opa
  approvals --> writer["expense-ledger-writer"]
  ledger -->|"읽기, 접수 역할, vault-ledger"| openbao
  writer -->|"쓰기 역할, vault-writer"| openbao
  openbao -->|"비밀번호 교체, vault-db"| postgres
  ledger --> postgres
  writer --> postgres
```

바뀌는 것은 넷이다. `runtime`과 `approvals`가 `IDENTITY_MODE=oidc`, 원장의 두 서비스가 `LEDGER_CREDENTIALS_SOURCE=vault`, `opa`의 자료가 `packages/policy/data-token`, `migrate`가 `ledger_rotator`를 만든다. 신원의 방식 둘과 `opa`의 자료는 짝이 맞아야 한다. 어긋나면 신청, 승인, 목록이 닫힌다(`contracts/identity/README.md`).

| 네트워크 | 붙는 것 | 바깥 통신 |
|---|---|---|
| `identity-api` | `keycloak`, `runtime` | 없음 |
| `identity-approval` | `keycloak`, `approvals` | 없음 |
| `identity-port` | `keycloak` | 루프백 포트만(`KEYCLOAK_PORT`, 18080) |
| `identity-console` | `keycloak`, `console` | 없음 |
| `console-hop` | `console`, `api-hop` | 없음 |
| `console-api` | `api-hop`, `runtime` | 없음 |
| `console-approval` | `console`, `approvals` | 없음 |
| `console-port` | `console` | 루프백 포트만(`CONSOLE_PORT`, 8020) |
| `vault-ledger` | `openbao`, `expense-ledger` | 없음 |
| `vault-writer` | `openbao`, `expense-ledger-writer` | 없음 |
| `vault-db` | `openbao`, `postgres` | 없음 |

`runtime`과 `console`이 함께 붙는 네트워크는 없다. 콘솔은 승인 창구로 가는 길이라, 에이전트 쪽에서 닿지 않게 중계 `api-hop`을 사이에 둔다(`docs/architecture/m4.md` 1절).

### 콘솔에서 묻고 승인하기

`make up-stage2`가 끝나면 브라우저에서 `http://localhost:8020`을 연다. 처음 열면 로그인 화면(`http://127.0.0.1:18080`)으로 간다. 합성 사용자의 비밀번호는 `make up-stage2`가 만들어 `infra/.local/stage2/keycloak/user-passwords.json`에 둔다. 묻고 신청하는 사람은 `fin-kim`, 승인하는 사람은 `lead-park`다. 두 사람을 함께 보려면 브라우저의 프로필을 나눈다.

- **콘솔만 `localhost`로 열고 다른 것은 `127.0.0.1`로 연다.** 쿠키는 포트를 가리지 않아서, 콘솔을 `127.0.0.1`에 두면 그 주소의 다른 포트에 뜬 것에도 콘솔의 쿠키가 실린다(ADR-T128-02). `http://127.0.0.1:8020`으로 열면 400이다.
- 로그인은 콘솔의 메모리에만 있다. 콘솔을 다시 띄우면 모두 다시 로그인한다.
- 콘솔이 내려가도 나머지는 그대로 돈다. 아래의 명령으로 묻고 승인할 수 있다. 콘솔을 멈추면 넘긴 승인의 답을 35초까지 기다린 뒤에 끝난다.
- 콘솔과 `api-hop`에는 비밀도 볼륨도 없다. 이미지(`aiagenthub-console:local`)는 둘이 함께 쓰고, 화면을 만들 때만 Node를 쓴다.
- 처리 기록의 판정과 도구 호출은 `approvals`가 `gateway`와 `contract-check`의 기록 볼륨을 읽기 전용으로 붙여 읽는다. 읽지 못하면 그 단계만 "찾지 못함"이고 로그에 `trail.unreadable`이 남는다. 승인과 거절은 그대로 된다.

### 감사 기록의 볼륨을 옮기기

감사 기록의 디렉터리는 읽는 그룹(`10004`)에 열려 있고(`750`), 그 그룹은 단계 2의 `approvals`에만 있다. 이미지의 권한은 빈 볼륨을 처음 붙일 때만 볼륨으로 옮겨진다. T-141 전에 `make up-stage2`로 만든 볼륨은 주인만 읽게(`700`) 남아 있어 처리 기록의 도구 호출이 "찾지 못함"으로 나온다. 한 번만 부른다. 기록은 그대로 남고 아무것도 다시 띄우지 않는다.

```
infra/tools/stage2.sh run --rm --no-deps --user 10002:10004 --entrypoint sh gateway -c 'chgrp 10004 /var/log/agentgateway && chmod 750 /var/log/agentgateway'
```

단계 1의 볼륨은 옮기지 않아도 된다. 읽는 쪽이 없다. 새로 만든 볼륨에 불러도 달라지는 것이 없다.

### 명령으로 로그인해서 묻고 승인하기

콘솔 없이 명령으로도 된다. `login.py`는 Keycloak의 로그인 화면의 폼을 브라우저 없이 채우고 인가 코드로 토큰을 받는다. 비밀번호를 토큰 발급 주소에 바로 넣는 방식은 꺼져 있다(ADR-T128-06). 비밀번호는 위의 파일에서 읽는다.

```
python3 infra/tools/login.py chat fin-kim /tmp/fin-kim.token
printf 'Authorization: Bearer %s\n' "$(cat /tmp/fin-kim.token)" | curl --noproxy 127.0.0.1 -H @- -H 'Content-Type: application/json' \
  -d '{"message": "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?"}' http://127.0.0.1:8000/v1/sessions

python3 infra/tools/login.py desk lead-park /tmp/lead-park.token
uv run python -m aiagenthub_approvals.cli --token-file /tmp/lead-park.token list
```

- 토큰은 5분 산다. 끝나면 다시 로그인한다. `chat`의 토큰은 진입 API만, `desk`의 토큰은 승인 창구만 받는다. `X-User-Id`만 적은 요청은 401이다.
- 사용자, 역할, 부서는 `infra/keycloak/realm.json`에, 사용자 프로필은 `user-profile.json`에 있다. 고치고 `make up-stage2`를 다시 부르면 쓰인다. 영역의 파일에 적은 `${CONSOLE_PORT}`는 Keycloak이 뜰 때 컨테이너의 환경 변수로 바꿔 읽는다. **Keycloak의 자료는 컨테이너 안에만 있다.** 관리 화면에서 고친 것은 다음에 띄울 때 사라진다. 관리자는 `admin`이고 비밀번호는 `infra/.local/stage2/keycloak/admin-password`다.
- 틀린 비밀번호를 거듭 넣으면 그 계정이 잠시 잠긴다. 시간이 지나면 풀린다.
- Keycloak의 이벤트 기록(로그인 성공, 관리 화면의 변경)은 켜지 않았다. 로그에는 실패한 로그인만 남는다. PoC에서 생략한 것이다. 도구 호출과 승인의 기록은 단계 1과 같이 남는다.
- `KEYCLOAK_PORT`는 토큰의 발급자에 들어간다. 바꾸면 `make up-stage2`를 다시 부른다. `login.py`도 셸의 이 변수를 읽는다. `.env`에만 적었으면 `--url http://127.0.0.1:포트`를 준다. 발급자의 끝에 `/`를 붙이면 진입 API와 승인 창구가 뜨지 않는다.
- `CONSOLE_PORT`(8020)는 콘솔을 여는 포트이고 로그인한 뒤 돌아올 주소(`http://localhost:8020/callback`)의 포트다. 80은 쓸 수 없다. Keycloak은 글자까지 같은 주소만 받는다. 바꾸면 `make up-stage2`를 다시 부른다. `login.py`도 셸의 이 변수를 읽는다. `.env`에만 적었으면 `CONSOLE_PORT=포트 python3 infra/tools/login.py …`로 부른다. 명령은 그 주소를 열지 않으므로 콘솔이 내려가 있어도 로그인된다.

### 금고

금고는 메모리에만 두는 개발 모드다. 새로 뜰 때마다 비어 있고, 띄우는 명령이 `infra/tools/vault.sh prepare`로 채운다. 순서는 이렇다. `migrate`가 원장의 역할을 처음 비밀번호로 되돌린다. 금고가 `ledger_rotator`로 DB에 붙어 자기 비밀번호를 바꾸고(`rotate-root`) 세 역할의 비밀번호를 바꾼다. 서비스마다 토큰을 하나 만들어 파일에 적는다. 그 뒤에 원장의 두 서비스를 새로 만들어 띄운다. 끝나면 `secrets.env`의 원장 비밀번호 넷은 DB가 받지 않는 처음 값이다.

```
infra/tools/vault.sh rotate ledger-writer        # 비밀번호를 지금 바꾼다. 서비스는 다시 띄우지 않는다
infra/tools/vault.sh cut expense-ledger-writer   # 서비스 하나를 끊는다
infra/tools/stage2.sh exec openbao tail -f /openbao/logs/audit.log   # 누가 무엇을 읽었는지
```

- 비밀번호는 24시간마다 저절로 바뀐다. 바꾼 뒤 서비스의 로그에 `credentials.connect_failed` 다음에 `credentials.read`가 남는 것이 정상이다.
- **`expense-ledger`나 `expense-ledger-writer`를 손으로 띄울 때는 `--no-deps`를 준다.** 주지 않으면 `migrate`가 다시 돌아 DB의 비밀번호가 처음 값으로 돌아가고, 두 서비스는 금고의 값으로 붙지 못한다. `compose.sh start`도 `migrate`를 다시 돌리고 `--no-deps`를 받지 않으므로, 멈춘 서비스도 `up -d --no-deps`로 띄운다. `openbao`를 다시 시작해도 금고가 비어 같은 일이 생긴다. 어느 쪽이든 `make up-stage2`를 다시 부르면 풀린다. 부르는 동안(1분쯤) 원장의 요청은 실패할 수 있다.
- 금고의 포트는 호스트에 열지 않는다. 위의 명령은 모두 금고의 컨테이너 안에서 돈다.
- `openbao`의 표준 출력은 버린다. 개발 모드가 뜰 때 루트 토큰을 거기에 찍기 때문이다. 로그는 표준 오류로 나온다.

**토큰이 끝날 때.** 서비스의 금고 토큰은 768시간(32일) 산다. 서비스는 스스로 늘리지 못한다. 끝나면 새 접속을 맺을 때 `credentials.unavailable`(`vault_denied`)이 남고 원장의 요청이 실패한다. `make up-stage2`를 다시 부르면 새 토큰이 놓인다.

**서비스를 끊을 때.** `vault.sh cut`이 토큰을 거두고, 그 서비스가 읽던 역할의 비밀번호를 바꾼다. 토큰만 거두면 서비스가 이미 읽은 비밀번호로 계속 붙는다. 열려 있던 접속은 길어야 300초 더 산다. 바로 끊으려면 `infra/tools/stage2.sh stop <서비스>`도 부른다.

**`ledger_rotator`나 금고가 장악됐을 때.** 그 역할은 원장의 세 역할의 비밀번호를 바꿀 수 있고, 비밀번호를 바꾸는 것만으로는 그동안 DB에 남긴 것을 믿을 수 없다. DB의 볼륨과 비밀을 모두 새로 만든다. **이 구성의 신청, 세션, 기록이 사라진다.** 조사할 기록은 먼저 옮긴다.

```
infra/tools/stage2.sh cp openbao:/openbao/logs/audit.log ./vault-audit.log
make down-stage2
docker volume rm aiagenthub-stage2_postgres-data aiagenthub-stage2_vault-audit
rm -r infra/.local/stage2      # 비밀번호, 루트 토큰, 서비스 토큰, 도구 토큰의 키
make up-stage2
```

## 비밀

`tools/make_secrets.py`가 `infra/.local/`에 만든다. 커밋하지 않는다. 이미 있는 파일은 덮어쓰지 않는다. M3 전에 만든 `secrets.env`에는 새 역할 둘의 비밀번호가 없어서, 그 두 줄만 끝에 더한다. 있던 값은 그대로다.

| 파일 | 내용 |
|---|---|
| `secrets.env` | DB 비밀번호 다섯(관리 역할, `runtime`, `ledger_reader`, `ledger_intake`, `ledger_writer`. 서로 달라야 한다. 같으면 `migrate`가 멈춘다), `SESSION_KEY`, `TOOL_TOKEN_KEY_ID`, `RUNTIME_UID` |
| `keys/tool-token.pem` | 도구 토큰의 개인 키. `runtime`에만 붙는다 |
| `keys/jwks.json` | 공개 키. `gateway`와 `expense-ledger`에 읽기 전용으로 붙는다. 원장 MCP 서버는 게이트웨이가 넘긴 도구 토큰을 이 키로 스스로 다시 검증한다(ADR-T083-02). 키를 다시 만들면 `gateway`, `runtime`, **원장 MCP 서버(`expense-ledger`)**를 함께 다시 띄운다 |

`make up-stage2`는 같은 것을 `infra/.local/stage2/`에 따로 만들고 아래를 더한다.

| 파일 | 내용 |
|---|---|
| `secrets.env` | 위의 것에 `LEDGER_ROTATOR_DB_PASSWORD`(처음 값), `VAULT_GID`(루트 토큰의 파일을 읽을 그룹). 원장의 비밀번호 넷은 금고를 준비한 뒤로 DB가 받지 않는다 |
| `keycloak/admin-password`, `keycloak/realm.json` | 관리자의 비밀번호, 합성 사용자의 비밀번호를 더한 영역. `keycloak`에만 붙는다. 영역은 부를 때마다 다시 만든다 |
| `keycloak/user-passwords.json` | 합성 사용자의 비밀번호. 로그인하는 명령이 읽는다. 어디에도 붙지 않는다 |
| `vault/root-token` | 금고의 루트 토큰. `openbao`에만 붙는다 |
| `vault/expense-ledger.token`, `vault/expense-ledger-writer.token` | 서비스의 금고 토큰. 그 서비스에만 하나씩 붙는다. 같은 파일에 덮어쓴다. 바꿔치기하면 붙여 둔 컨테이너가 옛 파일을 본다 |

- 다른 디렉터리에 만들려면 인자로 준다. 종단 시험은 `infra/.local/test-keys`(단계 2는 `test-keys-stage2`)에 따로 만든 키와 프로젝트 이름 `aiagenthub-e2e`를 쓴다. 손으로 그렇게 띄우려면 `LOCAL_DIR=... infra/tools/compose.sh -p 다른이름 ...`처럼 준다. `-p`로 프로젝트 이름을 나누지 않으면 개발용 컨테이너와 감사 기록, DB 볼륨을 함께 쓰게 된다.
- `.env`에 같은 이름의 값을 적어도 만들어 둔 값이 앞선다. 값을 바꾸려면 `secrets.env`를 고친다.
- 도구 토큰의 키를 다시 만들려면 `infra/tools/new_tool_key.sh make up`을 부른다. 뒤에는 띄울 때 쓴 명령을 적는다(단계 2면 `infra/tools/new_tool_key.sh --stage2 make up-stage2`). 키를 읽는 셋(`runtime`, `gateway`, `expense-ledger`)을 지우고, 새 이름(`k1` 다음은 `k2`)의 키를 만든 뒤 띄운다. 돌던 실행은 중단되고, 재개하면 새 키의 토큰으로 이어진다. 파일을 손으로 지우고 다시 만들지 않는다. 이름이 같아 옛 키를 쥔 서비스가 어느 것인지 알 수 없다.
- 개인 키는 `runtime`을 돌리는 사용자만 읽는다. 그래서 `runtime`은 키를 만든 사용자의 번호(`RUNTIME_UID`)로 돈다. root가 만들면 키의 주인을 10001로 바꾸고 10001로 돈다. 컨테이너의 사용자 번호를 바꿔 붙이는 rootless Docker에서는 이 방식이 맞지 않을 수 있다(확인하지 않았다).

## 예전 볼륨이 있을 때

DB의 관리 비밀번호는 볼륨을 처음 만들 때 정해진다. 예전 구성(`local-only`)으로 만든 볼륨이 있거나 `infra/.local/`을 지우고 다시 만들었으면, `postgres`는 뜨지만 `migrate`가 접속하지 못해 `make up`이 실패한다(로그에 `migrate.failed`). 데이터를 버려도 되면 볼륨을 지우고 다시 띄운다. 이 컴퓨터의 플랫폼 DB가 모두 사라진다.

```
make down
docker volume rm aiagenthub_postgres-data
make up
```

## 네트워크

나눈 이유는 `docs/architecture/m1.md` 5절에 있다.

| 네트워크 | 붙는 것 | 바깥 통신 |
|---|---|---|
| `edge` | `runtime` | 있음 (모델 엔드포인트) |
| `boundary` | `runtime`, `gateway` | 없음 |
| `tools` | `gateway`, `expense-ledger`, `contract-check` | 없음 |
| `policy` | `opa`, `contract-check` | 없음 |
| `policy-approval` | `opa`, `approvals` | 없음 |
| `approval` | `approvals`, `expense-ledger-writer` | 없음 |
| `ledger-write` | `expense-ledger-writer`, `postgres` | 없음 |
| `db-runtime` | `runtime`, `postgres` | 없음 |
| `db-ledger` | `expense-ledger`, `postgres`, `migrate` | 없음 |
| `observe` | `runtime`, Langfuse의 웹 | 없음 |
| `postgres-port` | `postgres` | 루프백 포트만 |
| `approvals-port` | `approvals` | 루프백 포트만 |

단계 2의 구성이 더하는 열하나는 위 "단계 2: 로그인과 금고"에 있다. Langfuse를 합치면 `langfuse-backend`와 `langfuse-ui`가 더해진다(`infra/langfuse/README.md`).

- 정책 엔진으로 가는 네트워크는 둘이다. 하나로 두면 `contract-check`에서 `approvals`에 닿아, 검사 서비스를 장악한 쪽이 책임자의 이름을 적어 승인할 수 있다(ADR-T095-01).
- `internal` 네트워크에만 붙은 컨테이너는 포트를 열 수 없어 `postgres-port`와 `approvals-port`를 따로 두었다. 하나를 함께 쓰면 승인 창구가 PostgreSQL에 닿는다. 주소 변환을 꺼서 바깥과 연결을 맺지 못하지만 완전한 차단은 아니다. 응답이 필요 없는 패킷과 이 컴퓨터로 가는 연결은 막지 않는다. 이름 풀이도 남는다. 이런 네트워크의 컨테이너는 Docker의 DNS로 바깥 이름을 풀 수 있어, 승인 창구가 장악되면 이름 풀이에 실어 적은 양의 자료를 내보낼 수 있다. 승인 창구에 비밀이 없고 `postgres-port`도 같은 방식이라 막지 않았다. `console-port`도 같은 방식인데, 콘솔의 메모리에는 로그인한 사람들의 토큰이 있어 콘솔이 장악되면 그것도 이 길로 나갈 수 있다. 콘솔이 장악되는 위험은 ADR-T128-01이 받아들였다. 폐쇄망 검증에서 다시 본다.
- `internal`은 컨테이너에서 이 컴퓨터로 가는 연결까지 막지는 않는다. 모든 주소(`0.0.0.0`)에 연 이 컴퓨터의 서비스에는 닿을 수 있다.
- `~/.docker/config.json`에 `proxies`가 있으면 Docker가 `HTTP_PROXY`, `HTTPS_PROXY`를 모든 컨테이너에 넣는다. `compose config`에는 보이지 않는다. 이 구성을 띄울 때는 그 설정을 쓰지 않는다.
- 밖에 여는 포트는 진입 API(`API_PORT`, 8000), 승인 창구(`APPROVALS_PORT`, 8010), PostgreSQL(`POSTGRES_PORT`, 5432), Langfuse 화면(`LANGFUSE_PORT`, 3000), 단계 2의 Keycloak(`KEYCLOAK_PORT`, 18080)과 콘솔(`CONSOLE_PORT`, 8020)이고 모두 `127.0.0.1`에만 연다.
- Docker가 네트워크에 나눠 줄 주소 범위는 기본으로 서른 개쯤이다. 개발용 구성(열둘. Langfuse를 합치면 열넷), 단계 2의 구성(스물셋), 종단 시험(열셋. 단계 2는 스물넷), 구성 시험(스물여섯) 가운데 둘을 함께 띄우면 모자랄 수 있다. 구성 시험은 개발용 구성을 내리고 돌린다. 모자라면 `all predefined address pools have been fully subnetted`로 실패한다. 하나를 내리고 다시 한다.

## 이미지

| 이미지 | 쓰는 곳 | 파일 |
|---|---|---|
| `aiagenthub-python:local` | `runtime`, `expense-ledger`, `expense-ledger-writer`, `approvals`, `migrate`, `contract-check` | `images/python.Dockerfile` |
| `aiagenthub-gateway:local` | `gateway` | `images/gateway.Dockerfile` |
| `aiagenthub-opa:local` | `opa` | `images/opa.Dockerfile` |
| `keycloak/keycloak:26.8.4`, `openbao/openbao:2.7.4` | 단계 2의 `keycloak`, `openbao` | 공식 이미지 그대로(ADR-0016). Docker Hub에서 받는다 |
| `aiagenthub-console:local` | 단계 2의 `console`, `api-hop` | `images/console.Dockerfile`. 콘솔의 서버(파이썬)와, Node로 만든 화면의 파일. Node는 만들 때만 쓴다 |
| `aiagenthub-python-test:local` | 종단 시험의 가짜 서버 | `images/python.Dockerfile`의 단계 `test` |

시험용 이미지는 첫 이미지에 `evals` 패키지를 더한 것이다. `make up`은 만들지 않는다.

바뀐 것이 없으면 다시 만들어도 이미지 ID가 그대로고, `make up`을 다시 불러도 `runtime`, `expense-ledger`, `expense-ledger-writer`, `approvals`는 떠 있던 그대로 남는다. 둘이 이것을 지킨다.

- 파이썬 이미지를 만드는 서비스는 `runtime` 하나다. 이미지만 따로 만들려면 `infra/tools/compose.sh build runtime`을 부른다. Compose가 서비스의 이름을 이미지의 라벨로 넣으므로, 이미지를 함께 쓰는 서비스마다 `build`를 적으면 마지막에 태그를 쥔 것이 무엇이냐에 따라 ID가 달라지고 서비스가 다시 만들어진다.
- `tools/compose.sh`가 `BUILDX_NO_DEFAULT_ATTESTATIONS=1`로 출처 증명을 뺀다. 증명에는 만든 시각이 들어가 이미지 ID가 달라진다. Compose 5.1.3은 이것만으로도 서비스를 다시 만들었고 5.8.1은 그러지 않았다. `compose.yaml`의 `provenance: false`는 5.1.3이 듣지 않아 쓰지 않는다. 증명을 뺀 것은 이 컴퓨터에서만 쓰는 이미지라서 PoC에서 생략한 것이다. 이미지를 내부 저장소에 올리거나 폐쇄망으로 옮길 때는 다시 켠다.

라벨에는 프로젝트 이름도 들어간다. 종단 시험이나 구성 시험은 같은 태그에 라벨이 다른 이미지를 만들지만, 그 뒤에 `make up`을 부르면 빌드 캐시에서 앞의 것과 같은 ID로 돌아온다(캐시를 지웠으면 다시 만들어진다).

내려받는 일은 이미지를 만들 때 끝나고 띄운 뒤에는 없다. 파이썬 패키지는 `uv.lock`의 해시로, agentgateway는 `scripts/agentgateway.env`의 SHA-256으로, OPA는 `scripts/opa.env`의 SHA-256으로, 화면을 만드는 npm 꾸러미는 `apps/console/web/package-lock.json`의 해시로 확인한다(OPA의 값은 `compose.yaml`에 옮겨 적었고 같은지는 `tests/test_compose.py`가 본다). 바탕 이미지(파이썬, Node, 데비안, PostgreSQL)는 태그만, 이미지를 만들 때 쓰는 `uv`는 버전만 고정했다. 같은 태그의 내용이 바뀌면 알아채지 못한다. PoC라서 생략한 것이다.

폐쇄망에서는 `.env`의 `PYTHON_IMAGE`, `GATEWAY_BASE_IMAGE`, `OPA_BASE_IMAGE`, `POSTGRES_IMAGE`, `KEYCLOAK_IMAGE`, `OPENBAO_IMAGE`, `NODE_IMAGE`, `PACKAGE_INDEX_URL`, `NPM_REGISTRY_URL`, `AGENTGATEWAY_DOWNLOAD_BASE`, `OPA_DOWNLOAD_BASE`를 내부 주소로 바꾼다. `OPA_DOWNLOAD_BASE`에는 `v<버전>/opa_linux_<amd64|arm64>_static`을 주는 주소를 적는다(`scripts/fetch-opa.sh`가 읽는 것과 같은 변수다). 주소에 사용자 이름과 비밀번호를 적지 않는다. 이미지를 만든 기록에 남는다. 내부 저장소가 사설 인증서를 쓰면 `BUILD_CA_FILE`에 인증서 묶음의 경로를 준다. 패키지를 받을 때만 쓰고 이미지에 남지 않는다. Docker가 저장소 밖의 파일이라 읽기를 거부하면(`additional privileges requested`) `infra/.local/`에 복사해 그 경로를 준다. 이미지와 agentgateway는 Docker 데몬이 받으므로 데몬이 그 인증서를 믿어야 한다.

클라우드 세션에서는 root로 `dockerd`를 먼저 띄우고 `BUILD_CA_FILE=/root/.ccr/ca-bundle.crt`를 준다. `make check-integration`에도 필요하다. 띄울 때는 아래 "클라우드 세션에서"의 명령이 이 값을 대신 준다.

## 클라우드 세션에서

Claude Code의 클라우드 세션에서는 `make up`만으로 `runtime`이 실제 모델에 닿지 못한다. 바깥으로 나가는 길이 세션의 프록시(`$HTTPS_PROXY`, `127.0.0.1`) 하나이고 모델의 키도 그 프록시가 요청에 붙이는데, 컨테이너에서 `127.0.0.1`은 컨테이너 자신이다. 그래서 `make up`, `make up-langfuse`, `make down` 대신 아래를 쓴다. root로 `dockerd`를 먼저 띄운다.

```
infra/tools/cloud.sh up              # make up 자리. Langfuse까지 띄우려면 up --langfuse
infra/tools/cloud.sh sync            # 세션의 프록시 포트나 인증서가 바뀌었을 때
infra/tools/cloud.sh down            # make down 자리
infra/tools/cloud.sh --stage2 up     # make up-stage2 자리. sync와 down에도 --stage2를 준다
```

- `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`는 `make up`처럼 셸이나 `.env`에서 읽는다. 키는 프록시가 붙이므로 `MODEL_API_KEY`에는 가짜 값을 준다. 비우면 `runtime`이 시작하지 않는다.
- `up`은 `make up`이 하는 일에 더해 `compose.cloud.yaml`을 덧붙이고, 연결을 넘기는 프로그램(`tools/model_relay.py`)을 이 컴퓨터에서 띄운다. 프로그램은 이 컴퓨터의 `python3`로 돌고 파이썬 3.12 이상이 필요하다. `up`과 `sync`는 방금 띄운 프로그램이 포트를 잡고 `relay.log`에 "듣는 중" 줄을 적을 때까지 기다린다. 다른 것이 그 포트를 쥐고 있으면 띄웠다고 하지 않고 실패한다. `runtime`에만 `HTTPS_PROXY`, `NO_PROXY`, `SSL_CERT_FILE`이 더해지고, 세션의 인증서 묶음을 복사한 `infra/.local/cloud/ca-bundle.crt`가 읽기 전용으로 붙는다. 이미지를 만들 때의 `BUILD_CA_FILE`도 이 파일로 준다.
- 세션의 프록시 포트는 세션 중에도 바뀐다. 모델 호출이 `502`로 실패하거나 한동안 쉬었다가 다시 쓸 때는 `sync`를 부른다. 지금 셸의 `$HTTPS_PROXY`를 읽어 프로그램을 다시 띄우고 인증서 묶음을 다시 복사한다. 컨테이너는 건드리지 않는다.
- `up`을 다시 부를 때는 처음과 같은 옵션을 준다. `up --langfuse`로 띄운 뒤 `up`만 부르면 `runtime`이 Langfuse로 보내는 설정을 잃는다.
- `down`은 프로그램을 끝내고 `make down`을 부른 뒤 남아 있지 않은지 확인한다. 프로그램은 `relay.pid`의 번호로, 그리고 이 `runtime` 컨테이너의 ID로 띄운 것을 찾아 끝낸다. 그래서 번호 파일을 잃었거나 `up` 뒤에 `CLOUD_RELAY_PORT`를 바꿨어도 찾는다. 시험이나 다른 복제본이 띄운 것은 컨테이너가 달라 건드리지 않는다. `runtime` 컨테이너가 이미 없으면 번호 파일의 것만 끝내고, 남았는지는 확인하지 않았다고 알린다. `make down`만 불러도 프로그램은 `runtime` 컨테이너가 없어진 것을 보고 1~2초 안에 스스로 끝난다. `runtime`을 다시 만들었을 때(`compose.sh up runtime` 등)도 끝나므로 `sync`를 부른다.
- 클라우드 세션이 아닌 곳(`$HTTPS_PROXY`가 `http://127.0.0.1:포트`가 아닌 곳)에서는 아무것도 하지 않고 멈춘다.

### 넘기는 것과 막는 것

프로그램은 세션의 프록시로 가는 길이라서, 닿으면 모델 API로 가는 요청에 진짜 키가 붙는다. 그래서 셋으로 좁힌다.

| 좁히는 것 | 값 | 그 밖의 것 |
|---|---|---|
| 듣는 주소 | `runtime`이 `model-relay.host`로 보는 이 컴퓨터의 주소 하나(기본 브리지의 게이트웨이), 포트 `CLOUD_RELAY_PORT`(기본 18443) | 루프백과 다른 주소에서는 듣지 않는다. IP 주소가 아닌 값과 모든 주소(`0.0.0.0`, `::`)는 시작할 때 거절한다 |
| 출발지 | 그 `runtime` 컨테이너가 `edge`에서 받은 주소. 답을 받고 1초 뒤에 Docker에 다시 묻는다. Docker가 5초 안에 답하지 않으면 그때부터 아무 주소도 받지 않는다 | 요청을 읽지 않고 닫는다. 프록시에 연결하지 않는다 |
| 목적지 | `runtime`의 `MODEL_BASE_URL`에 있는 호스트와 포트로 가는 `CONNECT`(HTTP/1.0, 1.1). 그 값은 컨테이너 안에서 묻지 않고 Docker가 적어 둔 컨테이너의 설정(`docker inspect`)에서 이 컴퓨터가 읽으며, `https://호스트[:포트]` 꼴에서 나온 `호스트:포트` 글자(영문 소문자, 숫자, `.`, `-`)만 받는다. 받은 요청을 넘기지 않고 그 목적지의 `CONNECT`를 새로 써서 프록시에 보낸다. 프록시가 2xx로 답했을 때만 양쪽을 잇는다 | `403`으로 닫는다. 프록시에 연결하지 않는다. 프록시가 2xx가 아닌 답을 주면 `502`로 닫고 프록시 쪽 연결도 닫는다 |
| 넘기는 곳 | 루프백의, 띄울 때 읽은 세션 프록시의 포트 하나 | |

- 이 컴퓨터의 주소는 `internal`이 아닌 네트워크의 컨테이너라면 어느 네트워크에서든 닿는다. `postgres`, `langfuse-web`, 기본 브리지에 띄운 컨테이너에서 그 주소로 TCP 연결이 맺어지는 것을 확인했다(T-030). 네트워크를 나누는 것으로는 막히지 않으므로 출발지 검사가 막는다. 그 컨테이너들의 연결은 맺어지자마자 닫히고 한 바이트도 넘어가지 않는다. `internal` 네트워크에만 붙은 `gateway`와 `expense-ledger`는 주소에 닿지도 못한다(`Network is unreachable`).
- 목적지는 터널을 열 때만 본다. 열린 뒤의 터널 안은 프로그램이 보지 않는다. 그 안이 TLS인지도 확인하지 않는다. `runtime`이 터널 안에서 다른 호스트 이름(SNI, `Host`)을 내면 어디로 가는지는 TLS를 푸는 세션의 프록시가 정한다. 프록시가 터널을 `CONNECT`의 호스트에 묶는지는 확인하지 않았다.
- `runtime`은 `internal`이 아닌 네트워크 가운데 `edge`로 이 컴퓨터에 나온다고 전제한다. Langfuse를 합쳐 띄운 구성에서 그런 것을 확인했다. 네트워크를 바꿔 다른 주소로 나오게 되면 `runtime`의 연결도 거절된다(열리는 쪽이 아니라 닫히는 쪽으로 어긋난다).
- 출발지는 주소로 본다. `edge`에 다른 컨테이너를 붙이고 `runtime`이 멈춘 직후(Docker에 다시 물어 답을 받기 전. 보통 1초 안이고, Docker가 느리게 답하면 그 답을 기다리는 최대 5초가 더해진다) 그 주소를 받게 하거나, 같은 브리지에서 주소를 속일 권한(`NET_RAW`)이 있는 컨테이너는 막지 못한다. 개발용 구성에서 `edge`에 붙는 것은 `runtime`뿐이고, 가짜 모델을 `edge`에 띄우는 시연 구성(`evals/demo/fake-model.yaml`)은 이 명령과 함께 쓰지 않는다.
- `runtime` 안에서는 모델의 호스트로 가는 요청이면 어느 코드가 보내든 키가 붙는다. 지금 코드에서 `HTTPS_PROXY`를 읽는 것은 모델 호출뿐이다. 게이트웨이와 Langfuse로 가는 연결은 읽지 않고, 읽더라도 `NO_PROXY`에 있다.
- 키의 값은 프록시가 바깥에서 붙이므로 컨테이너와 이 프로그램에 들어오지 않는다. 세션의 프록시는 TLS를 풀어 모델에 보내는 요청과 응답을 본다. 합성 데이터일 때만 쓴다.
- 프로그램의 기록은 `infra/.local/cloud/relay.log`에 남는다. 거절한 출발지와 목적지가 적힌다. 번호는 `relay.pid`에 있다.

## 종단 시험

```
make e2e
scripts/e2e.sh evals/e2e/smoke -x    # 일부만. 인자는 pytest로 간다
E2E_PART=2/4 make e2e                # 넷으로 나눈 것 가운데 둘째 몫만
E2E_STAGE=2 make e2e                 # 거의 모든 시험을 단계 2의 구성에서
```

`evals/e2e/conftest.py`가 `compose.yaml`에 `compose.e2e.yaml`을 덧붙여 새 볼륨으로 띄우고, 끝나면 볼륨까지 지운다. 이어서 `compose.stage2.yaml`까지 더한 단계 2의 구성으로 한 번 더 띄워 로그인과 금고가 있어야 보이는 것을 돌린다(`evals/README.md`의 "두 구성에서 돌리기"). 개발용 구성과 프로젝트 이름(`aiagenthub-e2e`), 키, 포트가 달라 함께 떠 있어도 된다. `.env`는 읽지 않는다. 구성이 읽는 변수 가운데 셸에서 받는 것은 내려받는 곳을 바꾸는 변수(`BUILD_CA_FILE` 등)뿐이고, 나머지는 셸에 있어도 지우고 띄운다.

| 덧붙는 것 | 내용 |
|---|---|
| `fake-model`, `fake-model-2` | 가짜 모델. `edge`에 붙어 `runtime`처럼 바깥으로 나갈 수 있다 |
| `fake-otlp` | 트레이스를 받는 가짜 서버. `observe`에 붙는다 |
| `boundary-client` | `boundary`에서 게이트웨이를 직접 부르는 자리. 키는 없고 시험이 만든 토큰을 받는다 |
| `gateway`의 설정 | `services/gateway/config.test.yaml` (`expense-tester` 허용) |
| `runtime`의 정의 | `packages/agent-defs/`와 `evals/agent-defs/`를 `infra/.local/e2e-agent-defs/`에 모은 것 |
| `expense-ledger`의 지연 | `TEST_DELAY_TOOL`, `TEST_DELAY_SECONDS` |
| `expense-ledger-writer`의 멈춤 | `TEST_WRITER_PAUSE`, `TEST_WRITER_PAUSE_SECONDS` |
| 컨텍스트 패키지(바꿀 때만) | 시험이 `CONTEXT_PACKAGES_DIR`에 고친 패키지의 디렉터리를 주고 다시 띄우면 그것이 붙는다. 주지 않으면 `packages/context`다 |

- 가짜 서버의 포트(19201, 19211, 19202)와 진입 API(18000), 승인 창구(18010. `E2E_APPROVALS_PORT`로 바꾼다), PostgreSQL(15432), 단계 2의 Keycloak(18081)과 콘솔(18020)을 루프백에 연다. 가짜 서버에는 인증이 없다. 게이트웨이와 MCP 서버의 포트는 열지 않는다.
- 시험은 픽스처 `stack`으로 서비스를 죽이고, 멈추고, 설정을 바꾼다. 시험이 끝나면 처음 상태로 되돌아간다. 쓰는 법은 `evals/e2e/smoke/test_controls.py`에 있다.
- 실패하면 모든 서비스의 로그가 `infra/.local/e2e-logs/`에 남는다. CI는 그 끝부분을 보여 준다.
- CI는 넷으로 나눠 서로 다른 컴퓨터에서 함께 돌린다(`.github/workflows/check.yml`의 `e2e`). 시험은 모은 차례대로 돌아가며 나뉘므로 새 시험은 등록하지 않아도 든다. 시험이 늘거나 줄면 다른 몫으로 옮겨 갈 수 있고, 한 파일의 시험도 흩어진다. 그래서 앞의 시험이 남긴 것에 기대는 시험을 만들지 않는다. CI에서 실패한 몫은 같은 커밋에서 같은 `E2E_PART`로 다시 돌린다. 몫의 수는 워크플로의 `matrix`와 `scripts/ci.py`의 `HEAVY`를 함께 바꾼다.
- 도중에 끊겨 컨테이너가 남았으면 다음 `make e2e`가 지우고 시작한다.

## 시험

`infra/tests/test_make_secrets.py`와 `test_model_relay.py`는 `make check`에서, `infra/tests/test_compose.py`, `test_stage2.py`, `test_cloud.py`는 `make check-integration`에서 돈다. CI는 통합 시험을 셋으로 나누고 `infra/`의 것을 첫 몫에 모은다. 실패한 몫은 `INTEGRATION_PART=1/3 make check-integration`처럼 다시 돌린다. `test_model_relay.py`는 넘기는 프로그램에 더해 `cloud.sh`의 `sync`와 `down`도 본다. Docker 자리에 가짜 명령을 두고 부르며, 기록은 `CLOUD_STATE_DIR`로 준 임시 디렉터리에 남겨 띄워 둔 것을 건드리지 않는다. `test_cloud.py`는 `compose.cloud.yaml`이 `runtime`만 바꾸는지 보고, 넘기는 프로그램을 띄워 다른 네트워크와 기본 브리지의 컨테이너가 프록시 자리에 닿지 못하는지 본다. `test_compose.py`는 변수, 포트, 네트워크, 붙는 파일을 네 구성(플랫폼만, Langfuse를 합친 것, 종단 시험, 단계 2) 모두에서 보고, 네트워크 분리는 Langfuse를 합친 전체를 띄워 본다. `test_stage2.py`는 단계 2를 진짜 Keycloak과 OpenBao, 가짜 모델로 띄워 로그인한 토큰으로 신청하고 승인하고, 비밀번호 교체, 끊기, 키 다시 만들기를 본다(4분쯤). 프로젝트 이름, 비밀, 포트를 따로 써서 띄워 둔 개발용 구성을 건드리지 않는다. 이미지 이름은 함께 쓴다.
