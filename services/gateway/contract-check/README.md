# 검사 서비스 (contract-check)

게이트웨이가 도구 호출마다 묻는 정책과 행동 계약의 검사 서비스다. 약속은 `contracts/gateway/README.md`의 "행동 계약의 검사"와 "정책의 검사와 통제 선언"(M3), 설계는 `docs/architecture/m2.md`와 `docs/architecture/m3.md`에 있다. 이 문서는 띄우는 법과, 계약이 정하지 않아 이 코드가 정한 것만 적는다.

게이트웨이의 기준 설정(`mcpGuardrails`)이 이 서비스를 부르고, 컨테이너는 `infra/compose.yaml`의 `contract-check`다. 진짜 게이트웨이를 붙여 확인한 것은 `contracts/gateway/README.md`의 "게이트웨이를 붙여 확인한 것"에 있다.

## 띄우기

```
python -m aiagenthub_contract_check [--host 127.0.0.1] [--port 9103]
```

| 변수 | 내용 |
|---|---|
| `CONTEXT_PACKAGES_DIR` | 컨텍스트 패키지의 디렉터리. 없으면 `packages/context` |
| `CONTRACT_CHECK_GATEWAY_CONFIG` | 게이트웨이의 설정 파일. `allow` 규칙을 읽는다. 게이트웨이에 붙인 것과 같은 파일이어야 한다 |
| `CONTRACT_LOOKUP_URL` | 원장 MCP 서버의 주소. 예: `http://expense-ledger:9101/mcp` |
| `CONTRACT_DECISION_LOG_PATH` | 판정 기록 파일. 디렉터리가 있어야 하고 쓸 수 있어야 한다 |
| `POLICY_URL` | 정책 엔진(OPA)의 주소. 예: `http://opa:8181`. 통제 선언에 든 도구의 호출마다 묻는다 |
| `CONTROLS_FILE` | 통제 선언(`packages/policy/controls.yaml`). 통제를 거쳐야 하는 도구가 적혀 있다 |

비밀은 받지 않는다. DB의 접속 주소, 서명 키, 모델 키를 주지 않는다. 부르는 쪽을 확인하지 않고 gRPC는 평문이므로, `runtime`이 닿지 않는 네트워크에 두고 포트를 호스트에 열지 않는다.

시작할 때 한 번 패키지와 설정 파일을 읽는다. 아래에서는 로그 한 줄을 남기고 1로 끝난다.

| 때 | 로그 |
|---|---|
| 필수 변수가 없다. `CONTRACT_LOOKUP_URL`이 `http`나 `https` 주소가 아니거나 사용자 이름이 들어 있다 | 변수마다 `config.invalid` |
| 패키지의 디렉터리가 없거나 패키지가 하나도 없다 | `CONTEXT_PACKAGES_DIR`의 `config.invalid` |
| 틀린 패키지가 있다 | 패키지마다 `context.invalid`(틀린 곳의 수. 읽다 예상 밖의 예외가 났으면 그 종류 `error_type`도) |
| 설정 파일을 읽지 못한다. `$`가 있다(정규식의 끝 `$"`는 뺀다). 눈에 보이지 않는 글자(유니코드 범주 Cc, Cf, Zl, Zp, Cs. 줄 바꿈과 탭은 뺀다)가 있다. CRLF로 저장한 파일이다(`\r`도 그 글자다). `require`가 하나가 아니거나 그 식이 공백의 수만 빼고 기준 설정의 것과 글자까지 같지 않다. `mcp.targets[]`에 `policies`가 있다. `require`와 `allow` 말고 다른 규칙이 있다. `allow`가 계약의 모양이 아니다. `allow`가 하나도 없다. 한 에이전트의 `allow`가 둘이다 | `CONTRACT_CHECK_GATEWAY_CONFIG`의 `config.invalid` |
| 판정 기록 파일을 이어 쓰게 열 수 없다 | `CONTRACT_DECISION_LOG_PATH`의 `config.invalid` |
| `POLICY_URL`이 `http`나 `https` 주소가 아니거나 사용자 이름, 물음(`?`), 조각(`#`)이 들어 있다 | `POLICY_URL`의 `config.invalid` |
| 통제 선언을 읽지 못한다. 형식이 틀렸다(같은 키가 두 번, 모르는 항목, 64KB 초과, 눈에 보이지 않는 글자). 선언된 도구의 계약이 패키지에 없다. **패키지에 계약이 있는 도구가 선언에 없다** | `CONTROLS_FILE`의 `config.invalid` |
| 그 밖(포트를 이미 쓰고 있다 등) | `startup.failed` |

원장 MCP 서버에 닿지 못하는 것은 시작 실패가 아니다. 그동안 잔액을 보는 조항은 `lookup_failed`다. 정책 엔진에 닿지 못하는 것도 시작 실패가 아니다. 그동안 선언된 도구의 호출은 `policy_unchecked policy_unavailable`로 거부되고 조회는 된다.

## 로그

`contracts/common.md`의 형식이고 `service`는 `contract-check`다. 도구의 입력, 원장의 값, 조회한 주소, 예외의 글을 넣지 않는다.

| `event` | 때 | 붙는 것 |
|---|---|---|
| `context.loaded`, `contract.loaded`, `service.started`, `service.stopped` | 시작과 끝 | 패키지의 id와 판, 계약이 걸린 도구의 목록(`tools`), 통제 선언에 든 도구의 목록(`controlled`) |
| `control.denied` (`warning`) | 선언된 도구의 호출을 신원, 접수 키, 역할과 부서의 형식이 틀려서, 또는 허용 규칙에 없어서 스스로 거부했다. 판정 기록은 없다 | `tool`, `reason`(`identity`, `not_allowed`), 형식에 맞을 때만 `call_id` |
| `policy.unchecked` (`warning`) | 정책의 판정을 받지 못했다. 답은 `policy_unchecked` | `call_id`, `tool`, `session_id`, `run_id`, `reason`, 예외나 응답의 종류(`detail`) |
| `contract.checked` | 조항을 본 호출마다 | `call_id`, `tool`, `outcome`, `session_id`, `run_id` |
| `contract.deferred` | 계약이 있는 도구인데 신원이 빠졌거나 허용되지 않아 계산 없이 넘긴 호출. 계약이 있는 도구는 모두 통제 선언에 있어야 뜨므로 M3부터는 남지 않는다 | `tool`, 형식에 맞을 때만 `call_id` |
| `contract.lookup_failed` (`warning`) | 원장에 묻지 못했다(연결 실패, 도구의 오류). 답은 `lookup_failed` | 위의 넷에서 `outcome`을 뺀 것, `error_type` |
| `contract.failed` (`error`) | 조항을 보다 예상하지 못한 오류가 났다. 답은 `internal_error` | 위의 넷, `error_type`, `error_at` |
| `contract.record_failed` (`error`) | 판정 기록을 쓰지 못했다. 답은 `record_failed` | 위와 같다 |
| `config.changed` (`error`) | 게이트웨이의 설정 파일이 시작할 때 읽은 것과 다르거나 읽히지 않는다. 그 물음의 답은 gRPC 오류. 게이트웨이와 함께 다시 띄울 때까지 `tools/call`마다 남는다 | 형식에 맞을 때만 `call_id` |
| `check.failed` (`error`) | 판정의 순서 1~3번에서, 또는 판정 기록을 쓴 뒤에 오류가 났다. 답은 gRPC 오류 | 형식에 맞을 때만 `call_id`, `error_type`, `error_at` |

## 원장에 묻는 연결

잔액을 보는 조항은 원장 MCP 서버의 `query_budget_metric`을 MCP 클라이언트로 부른다. **물을 때마다 HTTP 연결과 MCP 세션을 새로 연다.** 열어 두지 않는다.

- 원장 MCP 서버는 세션 없이 돈다(`stateless_http`). 열어 둔 세션으로 아끼는 것은 연결을 여는 요청 하나뿐이다.
- 검사 서비스는 원장보다 먼저 뜰 수 있고 원장만 다시 뜰 수도 있다. 열어 둔 연결은 그때 끊긴 채 남고, 다음 조회가 한 번 실패해 실행될 호출 하나가 `lookup_failed`로 막힌다. 다시 잇는 코드와 그 시험이 든다.
- 계약이 걸린 도구는 전용 신청 하나이고, 게이트웨이가 실행 하나에 다섯으로 묶는다. 조회의 수가 적다.
- 잰 값: 조회를 흉내 내는 서버(같은 SDK의 서버, 같은 기계)에 100번 물어 한 번에 가운데 값 60ms, 가장 긴 것 64ms였다. 제한은 4초다. 진짜 원장은 여기에 DB 조회가 더해진다. 그 값은 전체를 띄우는 T-049가 본다.

환경 변수의 프록시(`HTTP_PROXY` 등)를 따르지 않는다. 4초는 바깥의 타이머 하나가 건다. HTTP와 MCP의 타이머는 2초 늦게 두고, 제한 시각이 지난 뒤에 올라온 것은 예외의 종류가 무엇이든 `lookup_timeout`이다.

**동시에 도는 조회의 수에는 한도가 없다.** PoC에서 생략했다. 허용된 에이전트가 느린 조회를 여럿 걸 수 있다. 받는 물음의 크기는 256KB로 줄였다. 넘는 물음은 gRPC 오류다.

## 정책에 묻는 연결

통제 선언에 든 도구의 호출은 `POLICY_URL`의 OPA에 `POST /v1/data/aiagenthub/transfer/request`로 묻는다(`contracts/policy/README.md`).

- **물을 때마다 HTTP 연결을 새로 연다.** 열어 둔 연결은 OPA만 다시 떴을 때 끊긴 채 남아 다음 신청 하나를 `policy_unavailable`로 막는다. 환경 변수의 프록시를 따르지 않고 리다이렉트를 따라가지 않는다.
- 1초는 바깥의 타이머 하나가 건다. 다시 묻지 않는다. 넘기면 `policy_timeout`, 연결하지 못했거나 끊겼으면 `policy_unavailable`, 답이 200이 아니거나 64KB를 넘거나 JSON이 아니거나 판정의 꼴이 아니면 `policy_invalid`다.
- 허용으로 읽는 것은 `result.allow`가 JSON의 `true`이고 `data_version`이 64자리 16진수이고 `identity_source`가 `policy_data`나 `token`이며 다른 키가 없을 때뿐이다. `"true"`, `1`, 빈 `result`, 모르는 키가 든 답은 모두 `policy_invalid`다. 거부의 사유는 계약의 셋만 받는다.
- **물음의 `arguments`는 받은 바이트가 아니라 한 번 읽은 값을 다시 적어 보낸다.** OPA는 같은 키가 두 번 든 JSON에서 뒤의 값을 읽는다. 이 서비스는 그런 입력을 읽지 않고 gRPC 오류로 답하므로(아래) 정책과 계약이 다른 값을 보는 일이 없다. 수는 적힌 그대로(`Decimal`) 다시 적는다. `3e6`은 `3E+6`으로 가고 OPA는 같은 수로 읽는다.
- **도구 토큰에 역할과 부서(`roles`, `owns`)가 실려 왔으면 물음의 `subject`에 그대로 넣고, 판정의 `identity_source`가 `token`이 아니면 쓰지 않는다**(ADR-T120-01). 답은 `policy_unchecked policy_invalid`이고 로그의 `detail`이 `identity_source`다. 값이 아니라 키가 있는지로 가른다. 빈 목록도 로그인 신원이다. 두 키가 모두 없으면(단계 1) 넣지도 견주지도 않는다.
- 정책이 거부했거나 판정을 받지 못한 호출에는 계약을 계산하지 않고 원장에 묻지 않는다.

## 계약에 없는데 이 코드가 정한 것

- 통제 선언은 `tools` 하나만 든 객체여야 하고, 도구마다 `policy: request`, `contract: required`, `intake_key: required` 셋이 모두 있어야 한다. 하나라도 빠지거나 다른 값이면 뜨지 않는다. 선언으로 통제를 끄는 길(`contract: optional` 같은 것)을 두지 않는다.
- 선언된 도구의 호출에서는 접수 키(`step_id`)도 다섯 값과 같은 UUID 정규식으로 본다. 헤더가 둘이라 목록으로 온 값은 형식이 틀린 것이다(`control_denied identity`).
- 선언된 도구의 호출에서 `roles`와 `owns`는 둘 다 없거나 둘 다 있어야 하고, 있으면 `contracts/policy/input.schema.json`의 형식이어야 한다(글자열의 목록, 역할 8개, 부서 32개, 부서의 이름 1~50자). 아니면 `control_denied identity`다. 맞는 것만 골라 쓰지 않는다. 이름은 값 전체를 견준다(`fullmatch`). 선언에 없는 도구의 호출에서는 보지 않는다. 역할과 부서는 판정 기록과 로그에 남기지 않는다.
- 선언된 도구의 판정 기록에는 `step_id`와 `policy`가 있고, 잔액을 본 조항에는 읽은 값(`observed`)이 있다. 읽지 못했거나 결과가 계약과 달랐으면 없다.

- **같은 키가 두 번 든 JSON 입력은 어느 값으로도 읽지 않는다.** `params`의 어느 깊이에 있든, 계약이 없는 도구의 호출이어도 gRPC 오류로 답한다. 게이트웨이가 `guardrail check failed`로 막는다. 판정 기록은 없다. 원장 MCP 서버는 같은 입력을 뒤의 값으로 읽는다(T-042). 게이트웨이를 거친 호출에서는 이 거부가 일어나지 않는다. agentgateway 1.8.1이 `params`를 읽어 다시 써서 넘기므로 검사 서비스와 원장에 뒤의 값 하나만 간다(T-045가 확인했다). 게이트웨이가 `params`를 그대로 넘기게 바뀌면 검사 서비스가 거부해 그런 입력은 원장에 닿지 않는다.
- **도구의 이름을 읽을 수 없는 `tools/call`도 gRPC 오류다.** `params`가 없다, 읽을 수 없다(JSON이 아니다, UTF-8이 아니다, `NaN`, `Infinity`, 4,300자리를 넘는 정수), 객체가 아니다, `name`이 없거나 글자열이 아니다. "계약이 없는 도구"로 읽지 않는다. 게이트웨이가 보내는 꼴이 달라졌을 때 검사가 조용히 사라지지 않게 하려는 것이다.
- 금액은 적힌 그대로 읽는다. `1000000.0`, `1e6`처럼 값이 정수인 수는 받는다(도구의 입력 스키마 `type: integer`도 받는다). `0.9999999999999999999`는 실수로 읽으면 1이 되지만 받지 않는다. **이것은 검사 서비스에 그 글이 그대로 왔을 때의 말이다.** 게이트웨이(agentgateway 1.8.1)는 수를 배정밀도로 읽은 뒤에 넘기므로, 게이트웨이를 거친 그런 금액은 이미 1이 되어 오고 1로 판정되고 1로 접수된다. 검사 서비스는 게이트웨이가 넘긴 뒤의 값으로 본다. 판정한 값과 접수된 값은 같다(`contracts/gateway/README.md`의 "감사 기록 읽기").
- 조회 결과는 `structuredContent`만 읽는다. 없으면 `lookup_failed`다. `value`는 JSON의 정수만 받는다. `100.0`과 `true`는 `lookup_failed`다. `scope`는 키 넷(`departments`, `expense_items`, `quarters`, `missing`)이 모두 목록이어야 한다. `missing`이 없는 결과를 빈 것으로 보지 않는다.
- `metadata_context`의 값이 글자열이 아니면(수, 참거짓, 목록) 형식이 틀린 것이다. 글자로 바꿔 견주지 않는다.
- `lookups`는 조회를 **시작한** 횟수다. 원장에 닿지 못한 조회와 4초에 그만둔 조회도 센다. 원장이 받았는지 알 수 없어서다. 그래서 원장에 닿지 못한 동안에는 `tool.received`의 수보다 클 수 있다. 반대로 조회를 시작한 뒤 게이트웨이가 물음을 끊으면(취소) 판정 기록 없이 원장에 `tool.received`만 남는다.
- 판정의 5초는 조회를 시작하기 전에 본다. 남은 시간이 4초보다 짧으면 조회의 제한을 그만큼 줄이고, 남지 않았으면 묻지 않고 `lookup_timeout`이다.
- 판정 기록의 경로가 심볼릭 링크면 따라가지 않고 실패한다(`O_NOFOLLOW`).
- 판정 기록은 쓸 때마다 파일을 열고, 한 줄을 쓰고, 디스크에 내린(`fsync`) 뒤에 답한다. 파일을 열어 두지 않는 것은 지워진 파일에 계속 쓰지 않으려는 것이다. 줄은 ASCII로만 쓴다.
- 판정 기록을 쓴 뒤에 오류가 나면 기록을 한 줄 더 쓰지 않고 gRPC 오류로 답한다. 이때 `pass` 줄이 남은 호출이 실행되지 않았을 수 있다. 실행됐는지는 감사 기록이 말한다.
- 거부의 답에 싣는 `code`는 언제나 `PERMISSION_DENIED`다. 위반과 검사하지 못함은 `reason`의 글로 가린다.
- `tools/call`이 아닌 물음에는 통과로 답한다. 게이트웨이의 기준 설정은 `tools/call`만 묻는다.
- 포트를 다른 프로세스와 나눠 쓰지 않는다(`grpc.so_reuseport`를 끈다). gRPC의 기본값이면 같은 포트에 둘이 떠서, 옛 규칙을 든 프로세스가 함께 답한다.
- `require`가 기준 설정과 같은지는 두 곳이 본다. 시작할 때 붙여 준 설정 파일의 `require`를 공백을 접어 이 코드가 든 식(`rules.py`의 `REQUIRE_EXPRESSION`)과 견주고, 다르면 뜨지 않는다. 정규식만이 아니라 식 전체다. 시험(`tests/test_rules.py`)은 기준 설정과 `services/gateway/`의 두 설정을 같은 식과 견주고, 값마다 걸린 정규식도 따로 뽑아 견준다.
- 규칙은 `mcp.policies.mcpAuthorization.rules`에서만 읽는다. `mcp.targets[]`에 `policies`가 있으면 뜨지 않는다. 대상마다 다른 규칙이 걸리면 여기서 읽은 규칙으로 게이트웨이의 판정을 따라 할 수 없다. 설정 검사(`make check`)도 같은 것을 본다.

## 시험

게이트웨이와 진짜 원장 없이 돈다(`make check`). `tests/conftest.py`의 `FakeLedger`가 조회 도구를 흉내 낸다. 입력은 `contracts/tools/expense-ledger.json`의 `inputSchema`로 보고, 정직한 결과가 `outputSchema`에 맞는지도 시험이 본다.

## gRPC 코드

프로토콜은 agentgateway의 `agentgateway.dev.ext_mcp.ExtMcp`다.

| 파일 | 내용 |
|---|---|
| `proto/aiagenthub_contract_check/ext_mcp.proto` | agentgateway v1.8.1의 `crates/protos/proto/ext_mcp.proto`를 고치지 않고 옮긴 사본. SHA-256은 `4ba750cca44e9ba68de2ad04e6d507b67f44b1728f09840b78d9e32f3f563584` |
| `proto/LICENSE` | agentgateway의 라이선스(Apache-2.0). 사본과 함께 둔다 |
| `src/aiagenthub_contract_check/ext_mcp_pb2.py`, `ext_mcp_pb2.pyi`, `ext_mcp_pb2_grpc.py` | 위 파일에서 만든 코드. 손으로 고치지 않는다. `ruff`와 `ty`는 이 셋을 보지 않는다(루트의 `pyproject.toml`) |

사본을 패키지 이름의 디렉터리 아래에 둔 것은 만든 코드가 서로를 `aiagenthub_contract_check.ext_mcp_pb2`로 불러오게 하려는 것이다. proto의 `package`는 그대로라서 게이트웨이와 주고받는 이름(`/agentgateway.dev.ext_mcp.ExtMcp/CheckRequest`)은 바뀌지 않는다.

쓰는 법:

```python
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc
```

### 다시 만들기

`./generate.sh`를 돌리고 바뀐 세 파일을 커밋한다. `grpcio-tools`는 저장소의 의존성이 아니다. 스크립트가 `uvx`로 그때만 내려받는다.

다시 만드는 때는 둘이다.

- **agentgateway의 버전을 올릴 때**(`scripts/agentgateway.env`). 새 버전의 `ext_mcp.proto`를 `codeload.github.com/agentgateway/agentgateway/tar.gz/refs/tags/v버전`에서 받아 사본을 바꾸고, 위 표의 SHA-256과 버전을 고친다.
- **`grpcio`나 `protobuf`의 버전을 바꿀 때.** 만든 코드는 불러올 때 버전을 견준다. 설치된 `protobuf`가 코드를 만든 판(지금 7.35.1)보다 낮거나 주 버전이 다르면, 또는 설치된 `grpcio`가 `generate.sh`의 `GRPCIO_TOOLS_VERSION`(지금 1.86.1)보다 낮으면 불러오지 못한다. `GRPCIO_TOOLS_VERSION`을 `uv.lock`의 `grpcio`와 같게 맞추고 다시 만든다.

`tests/test_ext_mcp.py`가 만든 코드를 불러와 서버와 클라이언트로 한 번 주고받아 본다. 버전이 어긋나면 `make check`에서 드러난다.
