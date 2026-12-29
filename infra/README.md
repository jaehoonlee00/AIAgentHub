# 로컬 실행 구성

`compose.yaml` 하나로 컨테이너와 네트워크를 띄운다. 명령은 모두 저장소 루트에서 실행한다. Docker와 uv가 필요하다. Langfuse는 `infra/langfuse/`에 따로 있다.

## 띄우고 내리기

```
make up
make down
```

`make up`은 비밀이 없으면 만들고, 이미지를 모두 만들고, `postgres`와 `gateway`를 띄운 뒤 `migrate`를 한 번 돌려 DB를 준비한다. `expense-ledger`와 `runtime`은 Compose 프로필 `app`으로 나눠 두었고 아직 띄우지 않는다(T-017이 합친다). `make down`은 볼륨을 남긴다.

다른 Compose 명령은 `docker compose` 대신 `infra/tools/compose.sh`로 부른다. `.env`, `scripts/agentgateway.env`, 만들어 둔 비밀을 읽어 준다.

```
infra/tools/compose.sh logs gateway
infra/tools/compose.sh exec gateway tail -f /var/log/agentgateway/audit.log
```

설정은 `.env.example`을 `.env`로 복사해 바꾼다.

## 비밀

`tools/make_secrets.py`가 `infra/.local/`에 만든다. 커밋하지 않는다. 이미 있는 파일은 덮어쓰지 않는다.

| 파일 | 내용 |
|---|---|
| `secrets.env` | DB 비밀번호 셋(서로 달라야 한다. 같으면 `migrate`가 멈춘다), `SESSION_KEY`, `TOOL_TOKEN_KEY_ID`, `RUNTIME_UID` |
| `keys/tool-token.pem` | 도구 토큰의 개인 키. `runtime`에만 붙는다 |
| `keys/jwks.json` | 공개 키. `gateway`에만 붙는다 |

- 다른 디렉터리에 만들려면 인자로 준다. 시험 키는 `uv run python infra/tools/make_secrets.py infra/.local/test-keys`로 만든다. 그 값으로 띄우려면 `LOCAL_DIR=infra/.local/test-keys infra/tools/compose.sh -p 다른이름 ...`처럼 준다. `-p`로 프로젝트 이름을 나누지 않으면 개발용 컨테이너와 감사 기록, DB 볼륨을 함께 쓰게 된다.
- `.env`에 같은 이름의 값을 적어도 만들어 둔 값이 앞선다. 값을 바꾸려면 `secrets.env`를 고친다.
- 개인 키는 `runtime`을 돌리는 사용자만 읽는다. 그래서 `runtime`은 키를 만든 사용자의 번호(`RUNTIME_UID`)로 돈다. root가 만들면 키의 주인을 10001로 바꾸고 10001로 돈다. 컨테이너의 사용자 번호를 바꿔 붙이는 rootless Docker에서는 이 방식이 맞지 않을 수 있다(확인하지 않았다).

## 예전 볼륨이 있을 때

DB의 관리 비밀번호는 볼륨을 처음 만들 때 정해진다. 예전 구성(`local-only`)으로 만든 볼륨이 있거나 `infra/.local/`을 지우고 다시 만들었으면, `postgres`는 뜨지만 `make up`이 `migrate` 단계에서 접속하지 못하고 실패한다. 데이터를 버려도 되면 볼륨을 지우고 다시 띄운다. 이 컴퓨터의 플랫폼 DB가 모두 사라진다.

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
| `tools` | `gateway`, `expense-ledger` | 없음 |
| `db-runtime` | `runtime`, `postgres` | 없음 |
| `db-ledger` | `expense-ledger`, `postgres`, `migrate` | 없음 |
| `observe` | `runtime`, Langfuse의 웹 | 없음 |
| `postgres-port` | `postgres` | 루프백 포트만 |

- `internal` 네트워크에만 붙은 컨테이너는 포트를 열 수 없어 `postgres-port`를 따로 두었다. 주소 변환을 꺼서 바깥과 연결을 맺지 못하지만 완전한 차단은 아니다. 응답이 필요 없는 패킷과 이 컴퓨터로 가는 연결은 막지 않는다.
- `internal`은 컨테이너에서 이 컴퓨터로 가는 연결까지 막지는 않는다. 모든 주소(`0.0.0.0`)에 연 이 컴퓨터의 서비스에는 닿을 수 있다.
- `~/.docker/config.json`에 `proxies`가 있으면 Docker가 `HTTP_PROXY`, `HTTPS_PROXY`를 모든 컨테이너에 넣는다. `compose config`에는 보이지 않는다. 이 구성을 띄울 때는 그 설정을 쓰지 않는다.
- 밖에 여는 포트는 진입 API(`API_PORT`, 8000)와 PostgreSQL(`POSTGRES_PORT`, 5432)이고 둘 다 `127.0.0.1`에만 연다.

## 이미지

| 이미지 | 쓰는 곳 | 파일 |
|---|---|---|
| `aiagenthub-python:local` | `runtime`, `expense-ledger`, `migrate` | `images/python.Dockerfile` |
| `aiagenthub-gateway:local` | `gateway` | `images/gateway.Dockerfile` |

내려받는 일은 이미지를 만들 때 끝나고 띄운 뒤에는 없다. 파이썬 패키지는 `uv.lock`의 해시로, agentgateway는 `scripts/agentgateway.env`의 SHA-256으로 확인한다. 바탕 이미지(파이썬, 데비안, PostgreSQL)는 태그만, 이미지를 만들 때 쓰는 `uv`는 버전만 고정했다. 같은 태그의 내용이 바뀌면 알아채지 못한다. PoC라서 생략한 것이다.

폐쇄망에서는 `.env`의 `PYTHON_IMAGE`, `GATEWAY_BASE_IMAGE`, `POSTGRES_IMAGE`, `PACKAGE_INDEX_URL`, `AGENTGATEWAY_DOWNLOAD_BASE`를 내부 주소로 바꾼다. 내부 저장소가 사설 인증서를 쓰면 `BUILD_CA_FILE`에 인증서 묶음의 경로를 준다. 패키지를 받을 때만 쓰고 이미지에 남지 않는다. Docker가 저장소 밖의 파일이라 읽기를 거부하면(`additional privileges requested`) `infra/.local/`에 복사해 그 경로를 준다. 이미지와 agentgateway는 Docker 데몬이 받으므로 데몬이 그 인증서를 믿어야 한다.

클라우드 세션에서는 root로 `dockerd`를 먼저 띄우고 `BUILD_CA_FILE=/root/.ccr/ca-bundle.crt`를 준다. `make check-integration`에도 필요하다.

## 시험

`infra/tests/test_make_secrets.py`는 `make check`에서, `infra/tests/test_compose.py`는 `make check-integration`에서 돈다. 뒤의 것은 프로젝트 이름, 비밀, 포트를 따로 써서 띄워 둔 개발용 구성을 건드리지 않는다. 이미지 이름은 함께 쓴다.
