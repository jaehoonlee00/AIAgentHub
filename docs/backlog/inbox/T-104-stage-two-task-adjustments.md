# 단계 2의 작업 파일(T-105~T-111)을 굳힌 계약에 맞춘다. 앞에 설 작업 둘

- 제안한 작업: T-104
- 필요한 역할: product-planner(작업 파일), platform-dev, db-dev, backend-dev
- 고칠 경로: docs/backlog/T-105~T-111, infra/, .env.example, contracts/common.md, db/, contracts/db/, services/approvals/pyproject.toml, services/mcp-servers/expense-ledger/pyproject.toml, uv.lock

## 무엇이 왜 필요한가

T-104가 단계 2의 계약을 굳혔다(`contracts/identity/`, `contracts/vault/`, `contracts/gateway/README.md`의 "역할과 부서를 싣는 길", `contracts/common.md`의 "단계 2에서 더하는 것", ADR-T104-01~03, ADR-0017). 작업 파일은 방향(ADR-T083-08)만 보고 쓴 것이라 아래가 어긋난다. 경로와 순서가 달라지는 것부터 적는다.

### 앞에 설 작업 둘 (새 작업)

**가. 방식을 고르는 두 변수와 의존성 선언 (`platform-dev`. T-105~T-107 앞)**

- `IDENTITY_MODE`와 `LEDGER_CREDENTIALS_SOURCE`에는 기본값이 없다. 서비스가 읽기 시작하는 PR(T-105, T-106, T-107)은 `infra/`를 고치지 못하는데 `make e2e`를 통과해야 한다. 변수가 구성에 없으면 그 PR에서 서비스가 뜨지 않는다.
- 그래서 먼저 지금의 모든 구성(`infra/compose.yaml`, 종단 시험의 구성, 구성 시험이 띄우는 것)과 `.env.example`에 `IDENTITY_MODE=header`(진입 API, 승인 창구)와 `LEDGER_CREDENTIALS_SOURCE=env`(원장 MCP 서버, 실행 서비스)를 넣는다. 서비스가 아직 읽지 않는 변수라 해가 없다. `contracts/common.md`의 "단계 2에서 더하는 것"의 표에서 이 둘을 "M3에서 더하는 것"의 표로 옮긴다(구성과 `.env.example`을 보는 시험이 그 표를 읽는다).
- 통합 시험과 종단 시험이 서비스를 직접 띄우는 자리(`services/*/tests/`, `evals/`)에도 두 변수가 필요하다. 그것은 변수를 읽기 시작하는 작업(T-105~T-107)이 자기 경로에서 넣고, `evals/`가 띄우는 자리가 있으면 이 작업이 함께 넣는다. 어디서 띄우는지 이 작업이 먼저 센다.
- 의존성 선언 둘도 여기서 한다. 둘 다 잠금 파일에 이미 있는 판이라 라이선스를 새로 볼 것이 없다.
  - `services/approvals/`에 `pyjwt[crypto]==2.15.1`(로그인 토큰의 검증. T-106).
  - `services/mcp-servers/expense-ledger/`에 `httpx2==2.18.4`(금고 읽기. T-107). 표준 라이브러리로 읽겠다면 필요 없다. T-107을 맡는 쪽이 고른다.
  - 진입 API(T-105)는 공개 키를 HTTP로 읽는다. `pyjwt`는 이미 있다. HTTP 클라이언트는 표준 라이브러리로도 되고(리다이렉트와 프록시를 끄는 것만 지키면 된다), `httpx2`를 쓰려면 `services/api/`에 선언한다.
- `owns`: `infra/`, `.env.example`, `contracts/common.md`, `services/approvals/pyproject.toml`, `services/mcp-servers/expense-ledger/pyproject.toml`, `uv.lock`. T-096, T-114처럼 `infra/`나 `contracts/common.md`를 쥔 작업과 함께 돌리지 않는다.

**나. 금고가 DB에 붙는 역할 `ledger_rotator` (`db-dev`. T-108 앞, T-105~T-107과 함께 돌 수 있다)**

- `contracts/vault/README.md`의 "금고가 DB에 붙는 역할"대로 `python -m aiagenthub_db`가 `ledger_rotator`를 만든다. `LOGIN`, `CREATEROLE`, 세 접속 역할(`ledger_reader`, `ledger_intake`, `ledger_writer`)의 `ADMIN` 옵션만(`WITH ADMIN TRUE, INHERIT FALSE, SET FALSE`). 표의 권한은 주지 않는다.
- 비밀번호는 새 변수로 받는다(이름은 그 작업이 `contracts/common.md`에 정한다. 예: `LEDGER_ROTATOR_DB_PASSWORD`). 다섯 역할의 것과 달라야 한다는 규칙에 여섯째로 들어간다. 변수가 없으면 역할을 만들지 않는 길을 둘지(단계 1의 구성), 필수로 둘지도 그 작업이 정한다. 필수로 두면 "가"처럼 구성에 먼저 넣어야 한다.
- **`migrate`를 다시 돌렸을 때 세 접속 역할의 비밀번호를 처음 값으로 되돌리는지 정해야 한다.** 지금의 `migrate`는 돌 때마다 변수의 값으로 비밀번호를 정한다. `vault` 방식에서 그대로면 금고가 바꾼 값이 `migrate`를 다시 돌릴 때 되돌아가 금고의 값이 틀린 값이 된다(금고에서 `rotate-role`을 해야 다시 맞는다. 돌려 확인했다). `ledger_rotator`의 비밀번호도 `rotate-root` 뒤에는 금고만 안다. 금고(개발 모드)를 다시 띄우면 그 값을 잃으므로 관리 역할이 다시 정해 줄 길이 필요하다. 두 가지를 `db/`와 T-108이 함께 맞춘다.
- 시험: `ledger_rotator`로 세 역할의 비밀번호를 바꿀 수 있고, 관리 역할의 비밀번호 바꾸기, `SET ROLE ledger_writer`, 슈퍼유저 주기, 원장 표 읽기가 거절된다. PostgreSQL 18.7에서 손으로 보았다(`docs/spikes/stage-two-check.md`).
- `owns`: `db/`, `contracts/db/`(역할의 글이 거기 있으면), `contracts/common.md`의 변수 한 줄(위 "가"와 겹치므로 차례로 돌리거나 "가"에 변수 줄을 맡긴다).

### T-105 (진입 API)

- `depends_on`에 "가"를 더한다.
- 산출물에 더할 것. 계약의 자리는 `contracts/identity/README.md`와 `contracts/gateway/README.md`의 "역할과 부서를 싣는 길"이다.
  - 대상(`aiagenthub-api`)과 클라이언트(`aiagenthub-chat`)는 설정이 아니라 상수다. 설정은 `OIDC_ISSUER`, `OIDC_JWKS_URL` 둘이다. `azp`와 `typ`도 본다.
  - 확인의 열 가지와 로그의 `reason` 이름, 503 `identity_unavailable`, 403 `not_session_owner`, 볼 수 없는 세션의 404.
  - 역할과 부서는 메모리에만 두고, 도구 토큰을 낼 때마다 로그인 토큰의 `exp`를 본다. 지난 뒤에는 싣지 않는다.
- 완료 기준의 "다른 사용자의 후속 질문, 조회, 재개가 거부되고"는 404 `session_not_found`이고, 운영자의 후속 질문은 403 `not_session_owner`다.
- 시험에 더할 것: `azp`가 다른 토큰, 승인 창구의 대상으로 낸 토큰, `typ`이 `ID`인 토큰, 형식이 틀린 역할 클레임, 모르는 `kid`(다시 읽기가 60초에 한 번인 것), 키를 못 읽을 때의 503, 로그인 토큰의 `exp`가 지난 뒤의 도구 토큰에 역할이 없는 것, `header` 방식의 도구 토큰이 지금과 글자까지 같은 꼴인 것.
- 진입 API가 도구 토큰에 역할을 싣기 시작해도 단계 1의 구성(`header`)에서는 실리지 않는다. 그래서 T-107(원장 MCP 서버가 선택 클레임을 받기)을 기다리지 않는다.
- ADR-0017이 임시다. 사람이 "신청까지 이어 주기"를 고르면 재개의 규칙이 바뀐다. 권장안으로 구현하고, 싣는 때를 정하는 곳을 한 군데로 둔다.

### T-106 (승인 창구, 게이트웨이, 검사 서비스, 정책)

- **`owns`를 고친다.** `contracts/pending/gateway/`를 `contracts/pending/`(디렉터리 전체. `README.md`가 있다)으로 바꾸고 `contracts/README.md`를 더한다(`pending/`을 가리키는 문장을 되돌린다). 옮기는 방법은 `contracts/pending/README.md`에 있다. `pending/`에는 파일이 둘이고 다른 하나는 T-107이 옮긴다. 뒤에 병합되는 쪽이 디렉터리와 `contracts/README.md`의 문장을 정리한다. 두 작업이 `contracts/pending/README.md`와 `contracts/README.md`를 함께 쥐게 되므로 함께 돌리려면 조정자가 뒤에 병합될 쪽을 정해 준다. `contracts/gateway/README.md`의 "기준 설정의 바뀔 판은 …" 한 문장도 그때 고쳐야 하므로 `contracts/gateway/README.md`도 더한다.
- `depends_on`에 "가"를 더한다(`IDENTITY_MODE`, `pyjwt`).
- 산출물에 더할 것.
  - 승인 창구의 대상은 `aiagenthub-approvals`, 클라이언트는 `aiagenthub-desk`다. 진입 API에 낸 토큰을 받지 않는 시험을 넣는다.
  - 승인 창구가 실행 서비스의 503 `credentials_unavailable`을 알아본다(`ledger.py`의 `_REFUSALS`). 지금은 모르는 코드라 `execution_unknown`으로 읽는다. 실행 서비스가 그 코드를 내는 것(T-107)을 기다리지 않고 가짜 실행 서비스로 시험한다.
  - 승인권자의 명령에 `--token-file`(`contracts/approvals/README.md`). 토큰을 인자로 받지 않는다.
  - 검사 서비스가 넘겨받은 `roles`, `owns`의 형식을 보고, 틀리면 `control_denied identity`로 거부한다. 게이트웨이는 형을 그대로 넘긴다(확인했다).
  - 설정 검사(`check_config.py`)의 7번과 8번.
- 완료 기준의 "클레임이 없는 도구 토큰의 전용 신청은 거부다"는 정책 자료가 `token`일 때의 `policy_denied not_requester`다. `policy_data`에서는 지금처럼 자료로 판정한다.
- 기준 설정을 옮기면 `architect` 검토가 필요하다.

### T-107 (원장 MCP 서버, 실행 서비스)

- `depends_on`에 "가"를 더한다.
- **"시작할 때 읽는다"와 "금고가 내려가 있으면 서버가 뜨지 않거나"를 고친다.** 계약은 뜰 때 읽지 않는다(ADR-T104-02의 2번). 금고가 내려가 있어도 서버는 뜨고, 요청이 `credentials_unavailable`로 끝난다. "DB가 인증을 거부할 때 다시 읽는다"는 "새 접속을 맺지 못하면 다시 읽는다"다.
- 산출물에 더할 것.
  - 방식은 `LEDGER_CREDENTIALS_SOURCE`. `vault`에서 접속 주소의 변수 셋이 있으면 뜨지 않는다. 변수는 `VAULT_ADDR`, `VAULT_TOKEN_FILE`, `LEDGER_DATABASE_TARGET`.
  - 토큰은 읽을 때마다 파일에서 다시 읽는다. `data.username`이 기대한 역할인지 본다. 접속의 수명 300초.
  - 실행 서비스의 503 `credentials_unavailable`(바뀐 것이 없다는 보장). 명세의 바뀔 판이 `contracts/pending/approvals/writer.openapi.yaml`에 있다. 서비스의 시험(`test_error_codes_match_the_contract`)이 코드의 목록을 구현과 견주므로 구현과 한 PR에서 제자리로 옮긴다. **`owns`에 `contracts/approvals/writer.openapi.yaml`, `contracts/pending/`, `contracts/README.md`를 더한다.** 옮기는 PR은 `architect` 검토를 받는다.
  - **원장 MCP 서버가 선택 클레임(`roles`, `owns`)이 든 도구 토큰을 받는다.** 지금의 `identity.py`는 클레임의 이름이 정해진 것과 정확히 같아야 받는다. 그대로면 단계 2에서 접수와 상태 읽기가 모두 거부된다. `exp - iat ≤ 300`, `iat ≤ 지금 + 60`도 본다(ADR-T104-03).
- 연결 풀(`psycopg_pool`)이 새 접속마다 그때의 비밀번호를 쓰게 하는 방법은 T-104가 코드로 보지 않았다. 손으로는 접속을 하나씩 맺어 보았다.

### T-108 (구성)

- `depends_on`에 "나"를 더한다.
- 산출물에 더할 것. 지킬 것의 목록은 `contracts/identity/README.md`의 "Keycloak을 준비하는 쪽이 지킬 것"과 `contracts/vault/README.md`의 "금고를 준비하는 쪽이 지킬 것"에 있다.
  - 로그인하는 클라이언트 둘은 공개 클라이언트다. "클라이언트 비밀"은 생기지 않는다.
  - 네트워크는 묻는 쪽마다 따로다(`contracts/common.md`의 "단계 2에서 더하는 것"). 금고의 포트는 호스트에 열지 않는다. 준비와 교체는 컨테이너 안에서 한다.
  - 금고의 감사 기록은 설정 파일로 켠다(API는 400).
  - 금고를 새로 띄울 때마다 준비를 다시 한다(개발 모드는 다시 띄우면 모두 잃는다).
  - 정책의 자료는 `identity_source: token`의 것을 붙인다.
  - 도구 토큰의 키를 다시 만드는 명령(새 `kid`, 세 프로세스를 함께 다시 띄우기)과 그것을 돌려 본 것. `contracts/gateway/README.md`의 "도구 토큰의 키를 다시 만들 때".
- 확인하지 못한 것: `quay.io/keycloak/keycloak:26.8.4`가 클라우드 세션과 GitHub CI에서 받아지는지. T-104는 Docker Hub의 `keycloak/keycloak:26.8.4`를 받았다. 영역을 파일로 읽어 들이는 것(`--import-realm`)도 보지 않았다(관리 API로 만들었다).
- 접근 토큰의 수명을 300초 이하로 둔다. 서비스 토큰의 수명이 끝나는 때(손으로 만든 것은 768시간이었다)의 절차를 `infra/README.md`에 적는다.

### T-109, T-110, T-111 (종단 시험과 검증)

경로와 순서는 그대로다. 시험이 기댈 답을 계약에 맞춘다.

- T-109: 이름만 적은 요청과 토큰 없는 요청은 401 `invalid_token`이다(`missing_identity`가 아니다). 남의 세션은 404, 운영자의 후속 질문은 403. 진입 API에 낸 토큰으로 승인 창구를 부르면 401인 것을 한 번 본다. 운영자가 재개한 실행의 전용 신청은 `policy_denied not_requester`다(ADR-0017이 바뀌면 이 시험도 바뀐다).
- T-110: 금고가 내려가 있을 때 서비스는 떠 있고 승인이 503 `credentials_unavailable`로 끝나며 신청이 그대로다. `migrate`에 준 처음 비밀번호로 접속이 거절되는 것(AC-M3-28). 한 서비스의 토큰으로 다른 서비스의 경로가 403인 것. 금고의 감사 기록에서 읽은 서비스를 본다.
- T-111: 역할을 뺀 뒤 600초까지 옛 권한이 사는 것, 300초를 넘긴 실행의 신청이 거부되는 것은 받아들인 한계다(ADR-T104-01). 판정에서 한계로 적는다.

## 이것이 없으면

- "가"가 없으면 T-105, T-106, T-107의 PR이 `make e2e`에서 뜨지 않는다.
- T-106의 `owns`가 그대로면 `contracts/pending/README.md`를 지우지 못해 `pending/`이 남는다.
- T-107이 옛 글("시작할 때 읽는다")대로 만들면 계약과 어긋나고, 선택 클레임을 받게 하지 않으면 단계 2의 구성에서 접수가 모두 거부된다.
- "나"가 없으면 T-108이 금고를 관리 역할로 DB에 붙이게 된다.
