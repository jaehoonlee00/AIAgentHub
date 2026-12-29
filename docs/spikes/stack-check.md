# 기준 스택 확인 (T-003)

- 확인한 날: 2026-12-29
- 확인한 곳: PyPI와 컨테이너 레지스트리의 배포 정보, 공개 저장소의 라이선스 파일, 공식 문서
- 표의 버전과 날짜는 배포 정보에서 직접 읽었다. "돌려 봄"은 이 저장소의 클라우드 세션에서 실행한 것이다.

## 요약

- 기준 스택은 그대로 쓸 수 있다. 기준 스택 밖으로 바꿔야 할 구성요소는 없다.
- 하네스와 상태 저장, 재개는 가짜 모델로 돌려 확인했다. **실제 모델로는 돌리지 못했다.** 환경에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`가 없다.
- 게이트웨이는 agentgateway로 정했다(ADR-T003-01).
- `langchain-mcp-adapters`는 쓰지 않는다. 유지가 끝났고 MCP SDK 2.x를 지원하지 않는다. 후속인 `langchain[mcp]`를 쓴다(ADR-T003-02).
- Langfuse의 기본 Compose 구성에는 허용 목록 밖의 구성요소(MinIO, Redis)가 있다. Valkey와 SeaweedFS로 바꿔 띄운다.

## M1에 필요한 구성요소

| 역할 | 구성요소 | 버전 (배포일) | 라이선스 | 확인 정도 | 공식 문서 |
|---|---|---|---|---|---|
| 하네스 | deepagents | 0.7.58 (2026-12-27) | MIT | 돌려 봄 | https://docs.langchain.com/oss/python/deepagents/ |
| 하네스 | langchain | 1.7.1 (2026-12-21) | MIT | 돌려 봄 | https://docs.langchain.com/ |
| 하네스 | langchain-openai | 1.8.11 (2026-12-17) | MIT | 돌려 봄 | 위와 같음 |
| 세션·상태 | langgraph | 1.3.6 (2026-12-22) | MIT | 돌려 봄 | https://docs.langchain.com/oss/python/langgraph/overview |
| 세션·상태 | langgraph-checkpoint-postgres | 3.3.0 (2026-12-10) | MIT | 돌려 봄 | 위와 같음 |
| 세션·상태 | psycopg, psycopg-binary / psycopg-pool | 3.3.11 (2026-12-23) / 3.3.4 (2026-12-08) | LGPL-3.0-only (ADR-0007) | 돌려 봄 | https://psycopg.org/ |
| 세션·상태 | PostgreSQL | 18.7 (이미지 2026-12-26) | PostgreSQL | 돌려 봄 | https://www.postgresql.org/docs/ |
| 진입 API | fastapi | 0.170.1 (2026-12-28) | MIT | 설치와 라이선스만 | https://fastapi.tiangolo.com/ |
| 진입 API | uvicorn | 0.58.0 (2026-12-16) | BSD-3-Clause | 설치와 라이선스만 | https://uvicorn.dev/ |
| 도구 경계 | agentgateway | 1.8.1 (커밋 2026-12-01) | Apache-2.0 | 돌려 봄 | https://agentgateway.dev/docs/standalone/latest/ |
| 도구 경계 후보 | mcp-contextforge-gateway | 1.1.4 (2026-12-22) | Apache-2.0 | 돌려 봄 | https://github.com/IBM/mcp-context-forge |
| MCP SDK | mcp | 2.4.1 (2026-12-23) | MIT | 돌려 봄 | https://py.sdk.modelcontextprotocol.io/ |
| MCP 클라이언트 | langchain[mcp] → fastmcp | 1.7.1 → 4.2.12 | MIT → Apache-2.0 | 돌려 봄 | `langchain.mcp`의 docstring |
| 관측 서버 | Langfuse | 4.106.0 (2026-12-27) | MIT. `ee/` 폴더는 별도 상용 라이선스 | 돌려 봄 (T-008) | https://langfuse.com/self-hosting |
| 관측 SDK | langfuse (Python) | 5.3.0 (2026-12-02) | MIT | 설치와 라이선스만 | https://langfuse.com/docs/observability/sdk/overview |
| 관측 | opentelemetry-sdk, exporter-otlp | 1.46.2 (2026-12-17) | Apache-2.0 | 돌려 봄 (T-008, T-016) | https://opentelemetry.io/docs/ |

deepagents와 FastAPI는 아직 0.x다. 버전을 정확히 고정하고 올릴 때 이 문서의 확인을 다시 돌린다.

## 설계에 영향을 주는 사실

### 하네스

- 모델에 기본으로 `ls`, `read_file`, `write_file`, `edit_file`, `delete`, `glob`, `grep`, `task`가 함께 나간다. 준 적 없는 도구가 모델에 보인다. 이 도구들은 게이트웨이를 거치지 않는다. 무엇을 뺄지는 T-004에서 정한다. 방법은 하네스 프로필의 `excluded_tools`(모델에 보이지 않게 함)와 `FilesystemMiddleware(tools=[...])`(아예 뺌)다. 두 방법은 코드의 설명만 읽었고 돌려 보지 않았다.
- `openai:` 문자열로 모델을 주면 OpenAI 전용 Responses API를 쓴다. OpenAI 호환 서버를 쓰려면 `ChatOpenAI(..., use_responses_api=False)` 객체를 만들어 준다. 이렇게 하면 `/v1/chat/completions`만 부르는 것을 확인했다.
- `deepagents`는 `langchain-anthropic`과 `langchain-google-genai`를 필수로 설치한다. 설치만 되고, 이번 확인에서 부른 모델 주소는 우리가 준 한 곳이다.
- `langsmith`도 함께 설치된다. 외부로 트레이스를 보내지 않도록 `LANGSMITH_TRACING=false`를 명시한다. 끈 상태의 네트워크 차단 시험은 하지 않았다.
- 재개의 내구성은 `durability`로 정한다. 확인은 `sync`(체크포인트를 쓴 뒤 다음 단계로 감)로 했다.
- `meteorjson`은 orjson의 임시 포크다. langgraph, langsmith, mcp 쪽이 쓴다. 만든 곳은 2027-05-31까지만 유지하겠다고 밝혔다. 그 전에 상위 패키지가 바꾸는지 본다.

### MCP

- MCP SDK 2.x에서 `FastMCP`가 `mcp.server.mcpserver.MCPServer`로 바뀌었다. 인터넷 예제 대부분은 1.x 기준이다.
- `langchain.mcp`는 베타이고, 돌려주는 도구는 비동기 전용이다. 하네스는 `ainvoke`와 비동기 체크포인터(`AsyncPostgresSaver`)를 쓰는 쪽으로 설계한다. 비동기 체크포인터는 돌려 보지 않았다.

### 관측

- Langfuse 서버에는 PostgreSQL, ClickHouse, Redis 또는 Valkey, S3 호환 저장소가 모두 필요하다. 공식 문서의 Compose 권장 사양은 4코어, 메모리 16GiB, 디스크 100GiB다.
- 기본 Compose의 MinIO는 AGPL-3.0, Redis는 8부터 RSALv2·SSPLv1·AGPLv3이고 Compose가 쓰는 `redis:7`은 버전에 따라 다르다. Valkey(BSD-3-Clause)와 SeaweedFS(Apache-2.0)로 바꾼다. 둘 다 Langfuse 문서가 지원한다고 적은 대안이다. T-008에서 이 조합을 띄워, 시험 스팬을 세션 ID로 화면과 API에서 보았다. 구성과 잰 자원은 `infra/langfuse/README.md`에 있다.
- Langfuse 서버는 기본으로 집계 정보를 외부(PostHog)로 보낸다. `TELEMETRY_ENABLED=false`로 끈다. SeaweedFS도 기본으로 집계 정보를 외부로 보낸다. `-master.telemetry=false`로 끈다.
- Langfuse 4.106.0을 빈 볼륨에서 띄우면 예전 조회 API(`/api/public/traces`, `/api/public/sessions`)가 404로 답한다. `/api/public/v2/observations`를 쓴다.
- OpenTelemetry 수신은 OTLP/HTTP만 된다(`/api/public/otel`). gRPC는 안 된다. agentgateway의 예제는 OTLP/gRPC(4317)를 쓰므로 사이에 OpenTelemetry Collector를 두거나 HTTP로 보내야 한다. 이 연결은 시험하지 않았다.

## M2 이후의 구성요소 (버전과 라이선스만)

| 구성요소 | 버전 | 라이선스 |
|---|---|---|
| OpenBao | 2.7.4 (2026-12-17) | MPL-2.0 |
| OPA | 1.23.3 (2026-12-16) | Apache-2.0 |
| Keycloak | 26.8.4 (2026-12-23) | Apache-2.0 |
| Kubernetes Agent Sandbox | 1.0.15 (Python SDK 2026-12-17) | Apache-2.0 |
| gVisor | release-20261229.0 | Apache-2.0 |
| Kata Containers | 4.5.0 (2026-12-18) | Apache-2.0 |
| vLLM | 0.36.0 (2026-12-25) | Apache-2.0 |
| SGLang | 1.0.1 (2026-12-19) | Apache-2.0 |
| ClickHouse | 26.12.10 (이미지 2026-12-28) | Apache-2.0 |
| Valkey | 9.2.2 (2026-12-22) | BSD-3-Clause |
| SeaweedFS | 4.59 (이미지 2026-12-21) | Apache-2.0 |

## 의존성 라이선스

간접 의존성까지 패키지 메타데이터의 라이선스 표기를 읽었다. 라이선스 본문을 하나씩 읽은 것은 아니다.

**우리 코드에 직접 넣는 것** (하네스, 상태 저장, 진입 API, MCP, 관측 SDK)

| 허용 목록 밖이던 것 | 패키지 | 처리 |
|---|---|---|
| LGPL-3.0-only | psycopg, psycopg-binary, psycopg-pool | psycopg만 허용 (ADR-0007) |
| MIT-0 | cffi | 허용 (ADR-0008) |
| CNRI-Python | regex | 허용 (ADR-0008) |
| Unlicense | email-validator (`langchain[mcp]`의 fastmcp가 요구) | 허용 (ADR-0010) |

**따로 띄우는 서비스** (판단 기준은 ADR-0009)

| 서비스 | 훑은 범위 | 허용 목록 밖의 내부 구성품 |
|---|---|---|
| agentgateway 1.8.1 | Rust 패키지 723개 | Unicode-3.0, Zlib, CC0-1.0, BSL-1.0(Boost), CDLA-Permissive-2.0, LLVM 예외가 붙은 Apache-2.0. 소스 공개 의무가 있는 것은 없음 |
| ContextForge 1.1.4 | 파이썬 패키지 94개 | PyGithub(LGPL), Unlicense, 0BSD |
| Langfuse 4.106.0 | npm 패키지 2,356개 (개발용 포함) | LGPL-3.0-or-later(sharp의 libvips), EPL-2.0, FSL-1.1(sentry 명령줄 도구), CC-BY-4.0, CC0-1.0, BlueOak-1.0.0, 0BSD, Python-2.0, Unlicense, WTFPL |
| vLLM, SGLang | 파이썬 패키지 메타데이터 (설치하지 않음) | NVIDIA CUDA 구성품(독점), pycountry(LGPL-2.1), 그 밖의 관대한 라이선스 |

vLLM과 SGLang의 NVIDIA 구성품은 독점 라이선스다. 자체 모델 서빙을 시작하는 작업에서 사람에게 묻는다. 컨테이너 이미지의 운영체제 패키지는 훑지 않았다.

## 기준 문서 6절에 대한 답

**버전, 라이선스, 유지 상태.** 위 표와 같다. 기준 스택은 모두 2026년 12월에 배포가 있었다.

**LangGraph의 서버 제품.** 조사 내용이 맞다. `langgraph-api` 0.20.7의 라이선스는 Elastic-2.0이고, 독립 서버 배포 문서는 라이선스 키(`LANGGRAPH_CLOUD_LICENSE_KEY`)를 요구한다. 진입 API를 FastAPI로 직접 만드는 결정을 유지한다.

**Aegra.** Apache-2.0이다. 패키지는 `aegra-api` 0.14.1(2026-12-27)이고 저장소는 `aegra/aegra`다. 쓰는 것은 여전히 대안으로만 둔다. 돌려 보지 않았다.

**Kubernetes Agent Sandbox를 하네스에 붙이는 방법과 성숙도.** Deep Agents의 샌드박스 백엔드(`BaseSandbox`)를 구현한 연결 모듈을 `create_deep_agent(backend=...)`에 준다. 본체는 1.0(2026-08)부터 API가 `v1beta1` 하나다. 연결 모듈은 셋을 찾았다.

| 연결 모듈 | 상태 |
|---|---|
| `deepagents-k8s-agent-sandbox` | 본체 저장소 안의 모듈. PyPI에는 없다. 가장 먼저 볼 후보 |
| `langchain-k8s` 0.7.2 (2026-12-17) | MIT, 알파. SDK 1.0.4 이상을 요구한다 |
| `langchain-kubernetes` 0.4.0 (2026-04-01) | MIT, 알파. 문서가 1.0에서 없어진 `v1alpha1` 기준이라 쓰지 않는다 |

정리하면 본체는 1.0을 넘겼고 연결 모듈은 이르다. 어느 것도 돌려 보지 않았다.

**게이트웨이.** agentgateway로 정했다. 비교는 ADR-T003-01에 있다.

**오픈웨이트 모델로 Deep Agents 루프가 쓸 만한지.** 아직 답할 수 없다. 찾은 근거는 여전히 LangChain이 스스로 돌린 것뿐이다.

- 2026-04 글: 자체 평가 138개에서 정답률이 GLM-5 0.64, MiniMax M2.7 0.57이고, 같은 표의 상용 모델은 0.61~0.68이다. 모두 호스팅된 모델이고 vLLM 자체 서빙이 아니다. https://www.langchain.com/blog/open-models-have-crossed-a-threshold
- 2026-12 문서: Kimi K3.1 Pro를 네 하네스에서 비교했다. 하네스끼리의 비교라 모델이 쓸 만한지는 알려 주지 않는다. https://docs.langchain.com/oss/python/deepagents/benchmarks
- 설치된 deepagents에는 Kimi K3.1 Pro(Fireworks)와 Nemotron 3 Ultra용 프로필이 들어 있다. 다른 오픈웨이트 모델은 프로필을 직접 맞춰야 할 수 있다.

우리 시나리오로 확인하려면 모델 엔드포인트가 필요하다. ADR-0003에 따라 확인 전에는 "폐쇄망에서 돈다"고 쓰지 않는다.

## 최소 동작 확인

### 하네스 (`docs/spikes/harness-min/`)

```
make up
cd docs/spikes/harness-min
uv run --locked python verify.py
```

```
[통과] 모델 → 도구 → 모델: {"pid": 16502, "messages": ["human", "ai", "tool", "ai"], "last": "조회 결과입니다. 기획팀 남은 예산: 1200만원", "next": [], "interrupted": false}
[통과] 모델에 보낸 도구 목록: ["ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "task", "lookup_budget"]
[통과] SIGKILL 뒤 재개: {"pid": 16582, "messages": ["human", "ai", "tool", "ai"], "last": "조회 결과입니다. 기획팀 남은 예산: 1200만원", "next": [], "interrupted": false, "tool_runs": 1, "model_calls": 3}
[통과] 승인 대기: {"pid": 16608, "messages": ["human", "ai"], "last": "", "next": ["HumanInTheLoopMiddleware.after_model"], "interrupted": true}
[통과] 승인 뒤 재개: {"pid": 16638, "messages": ["human", "ai", "tool", "ai"], "last": "조회 결과입니다. 기획팀 남은 예산: 1200만원", "next": [], "interrupted": false}
[통과] PostgreSQL에 남은 체크포인트 수: {"approval": 9, "killed": 7, "normal": 7}
```

| 확인한 것 (가짜 엔드포인트) | 확인하지 못한 것 |
|---|---|
| Chat Completions로 모델 호출, 도구 호출, 답 | 실제 모델이 도구를 올바로 고르는지, 답의 품질 |
| 도구 실행 뒤 SIGKILL, 새 프로세스에서 재개. 도구는 다시 실행되지 않고 끝난 모델 호출도 되풀이되지 않음 | 도구가 도는 도중에 죽은 경우 |
| 도구 실행 전 승인 대기, 새 프로세스에서 승인 뒤 실행 | 거절과 수정 |
| 스레드별 체크포인트가 PostgreSQL에 남음 | 스트리밍 응답, 비동기 체크포인터 |

도구가 도는 도중에 죽으면 그 도구는 재개할 때 다시 불릴 수 있다고 보고 설계한다. 쓰기 도구를 넣는 마일스톤에서는 멱등 처리가 필요하다.

### 게이트웨이 (`docs/spikes/gateway-min/`)

agentgateway 실행 파일은 [공식 배포](https://github.com/agentgateway/agentgateway/releases/tag/v1.8.1)에서 받고 함께 올라온 SHA-256과 맞춰 봤다.

```
cd docs/spikes/gateway-min
AGENTGATEWAY=/경로/agentgateway uv run --locked python verify.py
```

```
[통과] 허용된 도구만 보이고 호출된다: ['lookup_budget']
[통과] 허용되지 않은 도구를 직접 불러도 막힌다: MCPError: unknown resource
[통과] other-agent: 도구가 보이지 않고 호출도 막힌다: MCPError: unknown resource
[통과] no-agent: 도구가 보이지 않고 호출도 막힌다: MCPError: unknown resource
[통과] no-user: 도구가 보이지 않고 호출도 막힌다: MCPError: unknown resource
[통과] blank-user: 도구가 보이지 않고 호출도 막힌다: MCPError: unknown resource
[통과] 토큰이 없으면 연결되지 않는다: MCPError: Server returned an error response
[통과] MCP 서버에서 실제로 실행된 도구: ['lookup_budget']
[통과] 관리 포트로 설정을 바꾸려 하면 막힌다: HTTP 403
[통과] 도구가 낸 오류와 성공이 기록에서 구분된다
[통과] 거부 기록에 사용자, 에이전트, 도구, 입력, 이유, 트레이스 ID가 남는다:
2026-12-29T02:18:19.261317Z	error	request gateway=default/default listener=mcp route=internal/default src.addr=127.0.0.1:41640 http.method=POST http.host=127.0.0.1 http.path=/mcp http.version=HTTP/1.1 http.status=400 trace.id=0af7651916cd43dd8448eb211c80319c span.id=c2c057fc1aacd6a2 jwt.sub=user-1 protocol=mcp mcp.method.name=tools/call mcp.target=budget mcp.resource.type=tool gen_ai.tool.name=transfer_budget error="mcp: authorization denied for tool: transfer_budget" reason=Authorization duration=0ms agentgateway.user="user-1" agent="budget-agent" tool.args={"department": "기획팀", "amount": 1}
```

클라우드 세션에는 IPv6가 없어 `IPV6_ENABLED=false`로 띄웠다. 이 설정이 없으면 시작하다가 끝난다. ContextForge는 PyPI 패키지를 SQLite로 띄워(`mcpgateway --host 127.0.0.1 --port 9103`) 같은 MCP 서버를 `POST /gateways`로 등록하고, 조회 도구만 묶은 가상 서버를 `POST /servers`로 만들어 같은 클라이언트로 불렀다. 관리자 토큰만 썼다. 한 번 한 비교라 스크립트는 남기지 않았다.

이 세션의 네트워크 설정에서는 ghcr.io의 이미지 본문을 내려받지 못해(`pkg-containers.githubusercontent.com` 차단) 컨테이너로는 띄워 보지 못했다.
