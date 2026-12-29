# Langfuse

하네스가 보낸 트레이스를 받아 저장하고 화면으로 보여 준다. 구성은 `compose.yaml` 하나다. 명령은 모두 저장소 루트에서 실행한다.

| 서비스 | 하는 일 | 이미지를 바꾸는 변수 |
|---|---|---|
| `langfuse-web` | 화면, API, 트레이스 수신 | `LANGFUSE_WEB_IMAGE` |
| `langfuse-worker` | 받은 트레이스를 ClickHouse에 쓴다 | `LANGFUSE_WORKER_IMAGE` |
| `langfuse-postgres` | 사용자, 프로젝트, 키 | `LANGFUSE_POSTGRES_IMAGE` |
| `langfuse-clickhouse` | 트레이스 본문 | `LANGFUSE_CLICKHOUSE_IMAGE` |
| `langfuse-valkey` | 큐와 캐시 (Redis 대신) | `LANGFUSE_VALKEY_IMAGE` |
| `langfuse-seaweedfs` | 받은 원본 (MinIO 대신) | `LANGFUSE_SEAWEEDFS_IMAGE` |

## 띄우기

```
python3 infra/langfuse/make_secrets.py
docker compose --project-directory . -f infra/langfuse/compose.yaml up --detach --wait
python3 infra/langfuse/verify.py
```

플랫폼과 함께 띄울 때는 `make up-langfuse`를 쓴다. 비밀을 만들고, `runtime`에 `otlp.env`의 두 값을 준다(`infra/README.md`). 두 파일은 Compose 프로젝트 이름이 `aiagenthub`로 같아서 어느 쪽으로 띄워도 같은 볼륨을 쓴다.

내릴 때는 `up --detach --wait` 대신 `down`을 쓴다. 데이터 볼륨은 남는다.

`verify.py`는 `contracts/telemetry/`를 따르는 스팬 셋을 보내고, 세션 ID로 다시 읽어 입력과 출력을 비교한다. 메시지는 하네스와 같이 계약의 `parts` 형식(`[{"role", "parts"}]`)으로 적고 출력에는 `finish_reason`을 넣는다. 성공하면 그 세션의 화면 주소를 찍는다.

## 화면 열기

`http://localhost:3000`을 연다. 이메일과 비밀번호는 `infra/langfuse/.local/web.env`의 `LANGFUSE_INIT_USER_EMAIL`과 `LANGFUSE_INIT_USER_PASSWORD`다. 왼쪽의 Sessions에서 세션 ID로 찾는다. 포트는 `LANGFUSE_PORT`로 바꾸고, 그때는 `verify.py`에도 같은 값을 준다.

## 시험 스팬이 화면에 나오는 모습

2026-12-29에 `make up-langfuse` 뒤 `verify.py`를 돌리고, 찍힌 주소를 열어 보았다(4.106.0).

- 세션에 트레이스 하나가 있고, 그 아래에 `invoke_agent langfuse-verify`, `chat verify-model`, `verify_tool`이 나무로 나온다. 도구 호출은 스팬 이름(`execute_tool verify_tool`)이 아니라 도구 이름으로 나온다.
- 실행이나 모델 호출을 고르면 메시지가 User와 Assistant로 나뉘어 글만 나온다. JSON이 그대로 나오지 않는다. Raw로 바꾸면 `role`, `parts`, `finish_reason`이 보낸 대로 있다.
- 도구 호출을 고르면 인자와 결과가 Input과 Output의 표로 나온다.
- Messages 탭에는 모델 호출의 질문과 답이 대화로 나온다.
- 모델 호출에 토큰 수(18)가 나오고 비용은 `no cost`다. 시험 모델의 이름에 단가가 없어서다.

하네스가 보낸 트레이스의 모습은 `docs/prd/m1-verification.md`의 "Langfuse에서 본 것"에 있다.

## 비밀

`make_secrets.py`가 `infra/langfuse/.local/`에 만든다. 커밋하지 않는다. 이미 있으면 덮어쓰지 않는다. 다른 디렉터리에 만들려면 인자로 주고, 띄울 때 `LANGFUSE_LOCAL_DIR`에 같은 경로를 준다.

| 파일 | 받는 곳 |
|---|---|
| `server.env` | `langfuse-web`, `langfuse-worker` |
| `web.env` | `langfuse-web` |
| `postgres.env`, `clickhouse.env`, `valkey.env`, `seaweedfs.env` | 이름이 같은 서비스 |
| `otlp.env` | 하네스. `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`와 `OTEL_EXPORTER_OTLP_TRACES_HEADERS` |

`otlp.env`의 주소는 Compose의 `observe` 네트워크 안에서만 쓸 수 있다.

DB의 비밀번호와 첫 사용자는 볼륨을 처음 만들 때 정해진다. `.local/`만 지우고 다시 만들면 접속하지 못한다. 처음부터 다시 하려면 볼륨도 지운다. 쌓인 트레이스가 모두 사라진다. `down --volumes`를 `infra/compose.yaml`과 합쳐서 부르면 플랫폼 DB까지 지우므로 이 파일만 준다.

```
docker compose --project-directory . -f infra/langfuse/compose.yaml down --volumes
rm -r infra/langfuse/.local
```

## 네트워크

| 네트워크 | 붙는 것 | 바깥 통신 |
|---|---|---|
| `observe` | `langfuse-web`, 트레이스를 보내는 `runtime` | 없음 (`internal`) |
| `langfuse-backend` | 여섯 서비스 모두 | 없음 (`internal`) |
| `langfuse-ui` | `langfuse-web` | 루프백 포트만. 주소 변환을 꺼서 바깥과 TCP 연결을 맺지 못한다 |

- `langfuse-ui`는 완전한 차단이 아니다. `langfuse-web`의 DNS 조회와 응답이 필요 없는 패킷은 막지 않는다. 폐쇄망에서는 호스트 방화벽으로도 막는다. Linux의 Docker에서만 확인했고 Docker Desktop에서는 확인하지 않았다.
- `otlp.env`의 키는 보내기 전용이 아니다. 같은 키로 프로젝트의 트레이스를 모두 읽을 수 있다. `runtime` 밖으로 넘기지 않는다.
- 바깥으로 보내는 집계는 설정으로도 끈다. Langfuse는 `TELEMETRY_ENABLED=false`, SeaweedFS는 `-master.telemetry=false`다. 둘 다 기본값은 켜짐이다.
- `LANGFUSE_EE_LICENSE_KEY`를 넣지 않는다. 넣으면 `TELEMETRY_ENABLED=false`가 무시되고 상용 기능이 켜진다.
- `langfuse-web`이 새 버전을 확인하려다 실패했다는 오류(`checkUpdate`)가 로그에 남는다. 바깥이 막혀 있어서이고 동작에는 영향이 없다.
- 화면을 보는 브라우저는 GitHub 별 배지를 받으러 `img.shields.io`에 접속하려 한다. 컨테이너가 아니라 브라우저가 하는 일이라 이 구성으로는 막지 못한다. 막혀 있어도 화면은 나온다.

## 필요한 자원

2026-12-29에 4코어, 메모리 16GiB인 클라우드 세션에서 쟀다.

| 항목 | 값 |
|---|---|
| 빈 볼륨에서 모두 준비될 때까지 | 약 41초 (이미지를 받는 시간 제외) |
| 볼륨이 있을 때 | 약 31초 |
| 메모리 | 띄운 직후 약 1.9GiB, 몇 분 뒤 약 1.5GiB |
| 이미지 | 받는 크기 약 1.2GB, 푼 크기 약 4.8GB |

트레이스 몇 개만 넣은 상태의 값이다. 공식 문서의 권장 사양은 4코어, 메모리 16GiB, 디스크 100GiB다.

## 알아 둘 것

- 이 버전(4.106.0)을 빈 볼륨에서 띄우면 예전 조회 API(`/api/public/traces`, `/api/public/sessions`)가 404로 답한다. `/api/public/v2/observations?sessionId=...`를 쓴다.
- 저장소의 S3 포트를 브라우저에 열지 않았다. 트레이스에 첨부한 이미지나 파일은 화면에서 볼 수 없다. M1의 트레이스는 글뿐이다.
