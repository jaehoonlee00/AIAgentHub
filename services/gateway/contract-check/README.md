# 검사 서비스 (contract-check)

게이트웨이가 도구 호출마다 묻는 행동 계약의 검사 서비스다. 약속은 `contracts/gateway/README.md`의 "행동 계약의 검사", 설계는 `docs/architecture/m2.md`에 있다.

지금은 뼈대와 gRPC 코드만 있다(T-036). 서비스의 내용은 T-044가 채우고, 게이트웨이에 붙이고 컨테이너를 구성에 넣는 것은 T-045다.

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
