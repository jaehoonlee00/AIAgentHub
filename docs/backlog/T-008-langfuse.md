---
id: T-008
title: Langfuse 구성
role: platform-dev
status: done
phase: 4
milestone: M1
depends_on: [T-005]
owns: [infra/langfuse/]
---

## 목표

트레이스를 받을 Langfuse를 허용된 구성요소만으로 띄운다. MinIO와 Redis를 SeaweedFS와 Valkey로 바꾼 조합은 아직 아무도 띄워 보지 않아서 먼저 확인한다.

## 산출물

- `infra/langfuse/compose.yaml`. 이미지 버전은 `docs/spikes/stack-check.md`의 것으로 고정하고, 이미지 주소를 변수로 바꿀 수 있게 한다.
  - 혼자서도 뜨고, `Makefile`처럼 `docker compose --project-directory . -f infra/compose.yaml -f infra/langfuse/compose.yaml`로 합쳐서도 뜬다. 상대 경로는 저장소 루트를 기준으로 쓴다.
  - 서비스와 볼륨의 이름은 `langfuse-`로 시작한다. 플랫폼의 `postgres`와 겹치지 않게 한다.
  - 웹은 내부 네트워크 `observe`(`internal: true`)에 붙는다. `runtime`이 이 네트워크로 트레이스를 보낸다. 화면은 루프백에만 열고, 그 포트를 위한 네트워크를 따로 둔다. 나머지 구성요소는 Langfuse끼리만 쓰는 네트워크에 둔다.
  - `TELEMETRY_ENABLED=false`. 저장소가 쓰는 DB는 플랫폼의 `postgres`와 나눈다.
- 비밀번호, 프로젝트 키, 첫 사용자를 만들어 커밋하지 않는 파일에 쓰는 명령. 화면을 누르지 않고 프로젝트와 키가 준비된다. 하네스가 쓸 `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`와 `OTEL_EXPORTER_OTLP_TRACES_HEADERS`의 값도 같은 자리에 만든다.
- 스팬 하나를 OTLP/HTTP로 보내고 Langfuse API로 다시 읽는 확인 명령.
- `infra/langfuse/README.md`: 띄우는 법, 필요한 자원, 화면 여는 법.

## 완료 기준

- 빈 볼륨에서 띄워 모든 컨테이너가 준비 상태가 된다. 걸린 시간과 메모리를 결과에 적는다.
- `contracts/telemetry/span-attributes.schema.json`을 따르는 시험 스팬을 보내면, 세션 ID로 찾은 트레이스에 입력과 출력이 보인다.
- 저장소에 비밀 값이 없다. 비밀 파일은 `infra/langfuse/.gitignore`로 뺐다.
- 쓴 이미지의 라이선스를 결과에 적었고 허용 목록 안이다(ADR-0009).
- `security-reviewer` 검토를 받았다.
- `make check`가 통과한다.

## 참고

- 채우는 수용 기준: 사람이 화면에서 트레이스를 보는 부분(AC-12, AC-13의 시연). 자동 시험은 가짜 OTLP 서버로 한다.
- 이 조합이 뜨지 않으면 다른 라이선스의 구성요소로 바꾸지 말고 막힌 점을 적어 `architect`에게 넘긴다.
- 전체 Compose와 합치는 일과 `Makefile`, `.env.example`은 T-017이 한다. 여기서는 고치지 않는다.
- 클라우드 세션은 Docker 데몬이 꺼진 채 시작한다. root로 `dockerd`를 백그라운드에서 띄운다. ghcr.io 이미지는 받지 못하므로 Docker Hub의 것을 쓴다.

## 결과

**한 일**

- `infra/langfuse/compose.yaml`: Langfuse 4.106.0을 Valkey와 SeaweedFS로 띄운다. 이 조합은 막히는 곳 없이 돈다.
- `make_secrets.py`(비밀, 첫 사용자, 프로젝트 키, 하네스의 전송 설정)와 `verify.py`(스팬을 보내고 다시 읽기), 두 명령의 시험.
- `infra/langfuse/README.md`

**검증**

- 빈 볼륨에서 여섯 컨테이너가 모두 준비될 때까지 약 41초, 띄운 직후 메모리 약 1.9GiB.
- `verify.py`: 스팬 셋의 입력과 출력을 세션 ID로 다시 읽었다. 하네스가 쓸 OpenTelemetry SDK 1.46.2(protobuf)로 보낸 것도 같았다. 시험 스팬은 JSON 스키마 검사를 통과했다.
- 만든 비밀번호로 화면에 로그인해 세션과 스팬 셋이 나오는 것을 보았다.
- `infra/compose.yaml`과 합쳐서도 뜬다. 내렸다 다시 띄워도 앞서 보낸 트레이스가 남아 있다.
- `langfuse-web`에서 바깥으로 TCP 연결이 맺어지지 않는다(DNS 조회는 남는다. README의 네트워크 절). `observe`에만 붙은 컨테이너는 `langfuse-web`에 닿고 저장소들에는 닿지 않는다.

**쓴 이미지의 라이선스**

| 이미지 | 라이선스 |
|---|---|
| `langfuse/langfuse`, `langfuse/langfuse-worker` 4.106.0 | MIT. 상용 코드(`ee/`)가 함께 들어 있다 (ADR-0011) |
| `clickhouse/clickhouse-server` 26.12.10 | Apache-2.0 |
| `valkey/valkey` 9.2.2 | BSD-3-Clause |
| `chrislusf/seaweedfs` 4.59 | Apache-2.0 |
| `postgres` 18.7 | PostgreSQL |

이미지의 운영체제 패키지는 훑지 않았다. Langfuse 이미지의 바탕은 Red Hat UBI 9다.

**T-017이 알아야 할 것**

- Compose가 비밀 파일을 읽으므로 띄우기 전에 `python3 infra/langfuse/make_secrets.py`를 부른다. 파일이 없으면 `config`와 `down`도 실패한다.
- `runtime`에는 `infra/langfuse/.local/otlp.env`의 두 변수만 준다. 헤더 값은 URL 인코딩되어 있고 OpenTelemetry SDK가 푼다.
- `otlp.env`의 키로 트레이스를 읽을 수도 있다. `runtime` 말고는 주지 않는다.
- 이미지를 다이제스트로 고정할지는 플랫폼의 이미지와 함께 정한다. 지금은 태그만 쓴다.
- 네트워크 `observe`는 두 Compose 파일에 똑같이 `internal: true`로 적는다.

**새로 생긴 일**

- 설계 문서의 "띄워 보지 않았다"를 고치는 제안: `docs/backlog/inbox/T-008-langfuse-docs.md`

**확인하지 못한 것**

- Docker Desktop(macOS, Windows)에서는 띄워 보지 않았다.
- 많은 트레이스가 쌓였을 때의 자원.
