# 단계 2(로그인과 금고)의 계약을 굳히기 전에 돌려 본 것 (T-104)

- 날짜: 2026-12-31
- 작성: architect (T-104)
- 환경: 클라우드 세션. Docker 29.10.2. Docker Hub의 `keycloak/keycloak:26.8.4`, `openbao/openbao:2.7.4`, `postgres:18.7`. agentgateway 1.8.1. 파이썬 의존성은 저장소의 `uv.lock` 그대로다.

ADR-T083-08(임시)이 "돌려 본 뒤에 계약으로 굳힌다"고 남긴 세 가지와, 검토에서 넘어온 것 가운데 돌려 보아야 알 수 있는 것을 확인했다. 세 이미지를 손으로 띄웠고 구성에 넣지 않았다. 임시 코드는 저장소에 넣지 않았다. T-082가 본 것(`control-check.md`의 "로그인", "금고")은 되풀이하지 않았다.

**진짜 서비스를 붙여 돌린 것이 아니다.** 진입 API, 승인 창구, 원장 MCP 서버, 실행 서비스의 코드는 아직 로그인 토큰도 금고도 모른다. 확인한 것은 Keycloak이 내는 토큰의 모양, 게이트웨이가 클레임을 넘기는 방식, OpenBao와 PostgreSQL 사이의 동작이다. 서비스가 계약대로 움직이는지는 T-105~T-110이 본다.

## 요약

- **대상은 클라이언트마다 다르게 낼 수 있다.** 로그인하는 클라이언트를 둘로 두고 대상 매퍼를 하나씩 달면, 진입 API에 낸 토큰은 승인 창구의 대상 확인을 지나지 못하고 거꾸로도 같다. Keycloak의 기본 대상 `account`는 이 설정에서 나오지 않는다.
- **역할은 영역 역할이 아니라 클라이언트 역할로 둔다.** 영역 역할에는 Keycloak이 넣는 기본 역할(`default-roles-…`)이 섞인다. 역할만 담는 클라이언트 하나에 역할을 두고 매퍼로 이름을 정한 클레임에 실으면 우리 역할만 온다.
- **범위를 열지 않으면 역할 클레임이 조용히 빈다.** 로그인하는 클라이언트의 `fullScopeAllowed`를 끄고 역할의 범위를 따로 열어 주지 않으면 토큰에 역할 클레임이 없다. 닫히는 쪽으로 틀린다. 재무 담당자의 신청이 모두 거부되는 것으로 드러난다.
- **역할도 부서도 없는 사용자의 토큰에는 두 클레임이 아예 없다.** 빈 목록이 아니다. 읽는 쪽은 없는 것을 빈 것으로 읽어야 한다.
- **사용자는 자기 이름과 책임지는 부서를 고치지 못한다.** 영역의 `editUsernameAllowed`가 꺼져 있고 부서 속성을 관리자만 고치게 선언하면, 계정 관리 권한이 있는 토큰으로 고치려 해도 400이다.
- **Keycloak은 사용자 이름을 소문자로 저장한다.** 대소문자만 다른 이름은 만들 수 없다. 신청한 사람과 승인하는 사람을 글자로 견주는 규칙(자기 승인)이 대소문자로 갈리지 않는다.
- **게이트웨이는 토큰의 클레임을 검사 서비스에 형까지 그대로 넘긴다.** 목록은 목록으로, 글자열은 글자열로, `null`은 `null`로 간다. 형식을 보지 않는다. 검사 서비스가 보아야 한다.
- **정해 둔 역할(static role)의 비밀번호를 금고가 바꾸면 옛 비밀번호의 새 접속은 거절되고, 다시 읽은 값으로 붙는다.** 열려 있던 접속은 산다. 서비스를 다시 띄울 일이 없다.
- **psycopg는 틀린 비밀번호의 접속 실패에 `sqlstate`를 주지 않는다.** 인증 거부만 골라내려면 오류의 글을 읽어야 한다. 그래서 계약은 "새 접속을 맺지 못하면 금고에서 다시 읽는다"로 적었다.
- **서비스마다 다른 금고 토큰이 자기 역할만 읽는다.** 남의 역할, 연결 설정, 교체, 정책은 403이다. 토큰 하나를 거두면 그 서비스의 금고 읽기만 403이 된다(서비스를 붙여 본 것이 아니다. 이미 읽은 비밀번호로는 계속 접속하므로 DB에서 끊으려면 그 역할을 교체한다).
- **OpenBao 2.7.4는 감사 기록을 API로 켜지 못한다.** 설정 파일에 선언해야 한다. 켜면 누가 어느 경로를 읽었는지 남고 비밀번호와 토큰은 HMAC으로 남는다.
- **개발 모드의 금고는 다시 띄우면 모두 잃는다.** DB의 역할은 내려가기 전의 비밀번호를 그대로 갖고, 금고는 그 값을 모른다. 띄우는 명령이 금고의 준비를 매번 다시 해야 한다.

## 돌린 방법

세 컨테이너를 같은 Docker 네트워크에 띄우고 호스트의 루프백에 포트를 하나씩 열었다. Keycloak은 `start-dev --hostname=http://127.0.0.1:<포트> --hostname-backchannel-dynamic=true`로, OpenBao는 `server -dev`에 감사 기록을 선언한 설정 파일(`-config`)을 더해 띄웠다. 확인용 스크립트 둘이 관리 API로 영역, 클라이언트, 사용자, 금고의 역할과 정책을 만들고 결과를 찍었다. 게이트웨이는 `services/gateway/tests/test_gateway.py`의 틀(가짜 검사 서비스와 가짜 원장)에 시험 설정의 사본을 걸었다.

확인에 쓴 비밀번호와 토큰은 그 자리에서 지어낸 값이고 컨테이너와 함께 지웠다. 이 글에 적지 않는다.

## 로그인 (Keycloak 26.8.4)

### 만든 것

| 무엇 | 설정 |
|---|---|
| 영역 `aiagenthub` | `editUsernameAllowed: false`, `registrationAllowed: false` |
| 사용자 프로필 | 속성 `owns`를 더했다. 여러 값, 값마다 1~50자, 보기와 고치기는 `admin`만 |
| 클라이언트 `aiagenthub` | 역할만 담는다(`bearerOnly`). 로그인에 쓰지 않는다. 클라이언트 역할 `finance_officer`, `session_operator` |
| 클라이언트 `aiagenthub-chat` | 공개 클라이언트. `fullScopeAllowed: false`. 대상 매퍼로 `aiagenthub-api` |
| 클라이언트 `aiagenthub-desk` | 공개 클라이언트. `fullScopeAllowed: false`. 대상 매퍼로 `aiagenthub-approvals` |
| 두 클라이언트의 매퍼 | 클라이언트 `aiagenthub`의 역할을 `aiagenthub_roles`에(여러 값), 속성 `owns`를 `aiagenthub_owns`에(여러 값). 접근 토큰에만 싣는다 |
| 두 클라이언트의 범위 | 클라이언트 `aiagenthub`의 역할 둘을 범위에 열었다(scope mappings) |
| 사용자 | `fin-kim`(재무), `lead-choi`(재무, 영업1팀), `lead-park`(영업2팀), `lead-yoon`(영업3팀, 개발1팀), `staff-jung`, `ops-han`(운영자) |

토큰은 비밀번호 방식(`grant_type=password`)으로 받았다. 시험용 길이다. 화면 로그인(인가 코드)은 돌리지 않았다.

### 본 것

| 확인한 것 | 결과 |
|---|---|
| 접근 토큰의 서명과 종류 | `alg`은 `RS256`, `typ`은 `Bearer`. 수명(`exp - iat`)은 300초(영역의 기본값) |
| `aiagenthub-chat`으로 받은 `fin-kim`의 토큰 | `aud`는 `["aiagenthub-api", "aiagenthub"]`, `azp`는 `aiagenthub-chat`, `preferred_username`은 `fin-kim`, `aiagenthub_roles`는 `["finance_officer"]`. `aiagenthub_owns`는 없다 |
| 같은 클라이언트로 받은 `lead-park`의 토큰 | `aud`는 글자열 `aiagenthub-api`, `aiagenthub_owns`는 `["영업2팀"]`. `aiagenthub_roles`는 없다 |
| `aud`의 모양 | 값이 하나면 글자열이고 둘 이상이면 목록이다. 역할이 있는 사용자의 토큰에는 역할을 담은 클라이언트의 이름(`aiagenthub`)이 대상에 더 붙는다. 읽는 쪽은 "들어 있는가"로 본다 |
| `aiagenthub-desk`로 받은 토큰 | `aud`에 `aiagenthub-approvals`, `azp`는 `aiagenthub-desk`. 나머지는 같다 |
| 대상을 바꿔 확인(PyJWT, `RS256` 고정, 발급자, 대상) | chat의 토큰은 `aiagenthub-api`로 받아지고 `aiagenthub-approvals`로는 `InvalidAudienceError`. desk의 토큰은 그 반대. 두 토큰 모두 `account`로는 거부 |
| 갱신 토큰 | `alg`이 `HS512`, `typ`이 `Refresh`다. `RS256`만 받는 확인을 지나지 못한다 |
| 공개 키 | `…/protocol/openid-connect/certs`에 키가 둘 온다. 서명용(`use: sig`, `RS256`)과 암호화용(`use: enc`, `RSA-OAEP`). 토큰 헤더의 `kid`로 고른다 |
| 발급자(`iss`) | `--hostname`을 준 값으로 고정된다(`http://127.0.0.1:<포트>/realms/aiagenthub`). 컨테이너 이름으로 발견 문서를 불러도 `issuer`는 그대로이고, `jwks_uri`와 `token_endpoint`만 부른 이름(`http://<컨테이너>:8080/…`)으로 온다 |
| 범위를 열지 않은 때 | 역할을 가진 사용자의 토큰에도 `aiagenthub_roles`가 없다. `aud`에 `aiagenthub`도 붙지 않는다 |
| 역할도 부서도 없는 `staff-jung` | 두 클레임이 모두 없다 |
| 영역 역할을 한 클레임에 싣는 매퍼 | 범위를 열지 않은 클라이언트에서는 클레임이 없었다. 범위를 모두 여는 쪽은 T-082가 보았다(`default-roles-aiagenthub`, `offline_access`, `uma_authorization`이 함께 온다). 쓰지 않는다 |
| `Mixed-Case`로 만든 사용자 | 저장된 이름이 `mixed-case`다. `FIN-KIM`을 더 만들면 409(같은 이름이 있다) |
| 사용자가 자기 이름을 고치기(계정 API. 계정 관리 권한이 있는 토큰) | 400 `readOnlyUsernameMessage`. 이름은 그대로다 |
| 사용자가 자기 `owns`를 고치기(같은 길) | 400 `error-user-attribute-read-only`. 속성도 새 토큰의 클레임도 그대로다 |
| 우리 두 클라이언트의 토큰으로 계정 API 부르기 | 401. 대상에 `account`가 없다 |
| 관리 API로 51자 부서 이름 넣기 | 400 `error-invalid-length` |
| `fin-kim`의 역할을 뺌 | 새로 받은 토큰에 `aiagenthub_roles`가 없다. **빼기 전에 받은 토큰은 만료까지 역할을 실은 채 서명 확인을 지난다** |
| `lead-yoon`의 `owns`를 영업2팀으로 바꿈 | 새로 받은 토큰의 `aiagenthub_owns`가 `["영업2팀"]`이다. 코드도 정책의 파일도 고치지 않았다(AC-M3-26의 바탕) |

### 계약에 옮긴 것

- 대상과 `azp`, 클레임의 이름, 없는 클레임을 빈 것으로 읽기, `typ`, `RS256` 고정: `contracts/identity/README.md`.
- 발급자와 공개 키의 주소를 따로 받는 것: 같은 파일의 "설정". 발급자는 사람이 로그인하는 주소에서 나오고 서비스는 컨테이너 이름으로 키를 읽기 때문이다.
- 역할을 뺀 뒤에도 옛 토큰이 사는 것: ADR-T104-01의 "받아들인 위험"과 진입 API가 역할을 싣는 때의 규칙.

## 게이트웨이가 클레임을 넘기는 것 (agentgateway 1.8.1)

시험 설정의 `mcpGuardrails`의 `metadata`에 `roles: jwt.roles`와 `owns: jwt.owns` 두 줄을 더한 사본을 걸고, 도구 토큰에 두 클레임을 여러 모양으로 넣어 전용 신청을 보냈다. 가짜 검사 서비스가 받은 `metadata_context`를 적었다.

| 토큰의 클레임 | 검사 서비스가 받은 것 | 호출 |
|---|---|---|
| `roles: ["finance_officer"]`, `owns: ["영업1팀", "개발 2팀"]` | 같은 목록 둘. 한글과 빈칸이 그대로다 | 간다 |
| 둘 다 없음 | 두 키가 없다. 다른 여섯 값은 그대로다 | 간다 |
| 빈 목록 둘 | 빈 목록 둘 | 간다 |
| `roles: "finance_officer"`(글자열) | 글자열 그대로 | 간다 |
| `roles: ["finance_officer", 3, null, {"a": 1}]`, `owns: [["영업1팀"]]` | 그대로. 수는 실수(`3.0`)가 된다 | 간다 |
| `roles` 40개, `owns`에 300자 하나 | 그대로 | 간다 |
| 둘 다 `null` | `null` 둘 | 간다 |

- 게이트웨이는 두 클레임의 형식을 보지 않는다. `require` 규칙에 넣지 않았으므로 당연하다. **형식은 검사 서비스가 본다**(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길").
- 기준 설정에 두 줄이 없으면 검사 서비스는 토큰에 클레임이 있어도 받지 못한다. 검사 서비스에는 `Authorization`이 가지 않는다. 그래서 기준 설정이 바뀌어야 하고, 바뀔 판을 `contracts/pending/gateway/reference-config.yaml`에 두었다.
- 기준 설정 전체에 두 줄을 넣어 띄운 것은 아니다. 시험 설정의 사본으로 보았다. 두 설정은 `allow` 규칙 말고 같다.

## 금고 (OpenBao 2.7.4, PostgreSQL 18.7)

### 만든 것

| 무엇 | 설정 |
|---|---|
| DB의 역할 | `ledger_reader`, `ledger_intake`, `ledger_writer`(접속 역할 셋. 표는 만들지 않았다)와 `ledger_rotator` |
| `ledger_rotator` | `LOGIN CREATEROLE`. 세 역할을 `WITH ADMIN TRUE, INHERIT FALSE, SET FALSE`로 받았다 |
| 금고의 연결 설정 `database/config/ledger` | `postgresql-database-plugin`, 접속은 `ledger_rotator`, `password_authentication: scram-sha-256`, `allowed_roles`는 아래 셋 |
| 정해 둔 역할 | `database/static-roles/ledger-reader`, `ledger-intake`, `ledger-writer`. `rotation_period`는 24시간 |
| 정책 `expense-ledger` | `database/static-creds/ledger-reader`와 `ledger-intake`의 `read` |
| 정책 `expense-ledger-writer` | `database/static-creds/ledger-writer`의 `read` |
| 서비스 토큰 둘 | 부모 없는 토큰(`create-orphan`), 정책 하나, 기본 정책 없음(`no_default_policy`), `period` 768시간 |
| 감사 기록 | 설정 파일의 `audit "file"` 선언 |

### 본 것

| 확인한 것 | 결과 |
|---|---|
| `ledger_rotator`가 할 수 있는 것 | 세 역할의 비밀번호 바꾸기는 된다. 관리 역할(`postgres`)의 비밀번호 바꾸기, `SET ROLE ledger_writer`, 세 역할에 `SUPERUSER` 주기는 42501로 거절된다. **새 접속 역할 만들기는 된다**(`CREATEROLE`) |
| `rotate-root` | 204. 그 뒤 `ledger_rotator`의 처음 비밀번호로는 접속이 거절된다. 금고만 지금 값을 안다. 연결 설정을 루트로 읽어도 답에 비밀번호는 없다 |
| 정해 둔 역할을 만든 직후 | 그 역할의 처음 비밀번호로 접속이 거절된다. 금고가 만들면서 바로 바꾼다 |
| `static-creds`의 답 | `username`, `password`(20자), `last_vault_rotation`, `rotation_period`, `ttl` |
| 원장 MCP 서버의 토큰 | `ledger-reader`와 `ledger-intake`는 200, `ledger-writer`는 403 |
| 실행 서비스의 토큰 | `ledger-writer`는 200, `ledger-reader`는 403. 연결 설정 읽기, 교체(`rotate-role`), 정해 둔 역할의 정의 읽기, 정책 읽기, 자기 토큰 보기와 늘리기(`lookup-self`, `renew-self`), 토큰 만들기는 모두 403 |
| 교체(`rotate-role/ledger-writer`) | 204. 바꾸기 전에 열린 접속은 그대로 질의에 답한다. 옛 비밀번호의 새 접속은 거절된다. 다시 읽은 비밀번호로 새 접속이 된다 |
| 옛 비밀번호의 접속 실패(psycopg 3.3.11) | `OperationalError`이고 `sqlstate`는 `None`이다. 글에 `password authentication failed`가 있다 |
| DB에서만 비밀번호를 바꿈(금고와 어긋남) | 금고의 값으로 접속이 거절된다. 다시 읽어도 같은 값이다. 금고에서 한 번 교체하면 맞춰진다 |
| 서비스 토큰을 거둠(`auth/token/revoke`) | 그 토큰의 읽기는 403. 다른 서비스의 토큰은 200 |
| 감사 기록을 API로 켜기(`PUT sys/audit/file`) | 400 `cannot enable audit device via API; use declarative, config-based audit device management instead` |
| 설정 파일로 켠 감사 기록 | `static-creds`를 읽을 때마다 요청과 응답이 한 줄씩 남는다. `auth.display_name`(`token-expense-ledger`), `auth.policies`, `request.path`, `request.remote_address`, 시각이 글자 그대로 있고, 토큰, 접근자, 답의 `password`와 `username`은 `hmac-sha256:…`으로 남는다. 403으로 거절된 읽기도 남는다 |
| 금고를 내림 | 읽기가 연결 오류로 바로 실패한다 |
| 개발 모드의 금고를 다시 띄움 | `database` 엔진, 역할, 정책, 서비스 토큰이 모두 없다(읽기는 403). DB의 역할은 내려가기 전의 비밀번호로 접속된다 |

### 계약에 옮긴 것

- 경로와 정책의 이름, 서비스가 읽는 때, 받지 못한 때의 답: `contracts/vault/README.md`.
- 감사 기록을 설정 파일로 켜는 것, 금고를 다시 띄운 뒤의 준비, `ledger_rotator`의 권한: 같은 파일의 "금고를 준비하는 쪽이 지킬 것". 구성에 넣는 작업(T-108)과 `db/`의 작업(T-116)이 따른다.

## 확인하지 못한 것

| 무엇 | 왜 | 누가 볼 수 있나 |
|---|---|---|
| 진입 API와 승인 창구가 계약대로 토큰을 거부하는지, 세션의 소유자 | 서비스의 코드가 아직 없다 | T-105, T-106, T-109 |
| 원장 MCP 서버와 실행 서비스가 접속 실패에서 금고를 다시 읽는지, 연결 풀의 접속 수명 | 위와 같다. `psycopg_pool`이 접속마다 새 비밀번호를 받게 하는 방법은 코드로 보지 않았다 | T-107, T-110 |
| 금고가 내려가 있을 때 실행 서비스의 답이 승인 창구까지 `credentials_unavailable`로 이어지는지 | 위와 같다 | T-107, T-106, T-110 |
| 기준 설정 전체에 두 줄을 넣어 띄운 것, 진짜 검사 서비스가 두 클레임을 정책의 물음에 넣는 것 | 시험 설정의 사본과 가짜 검사 서비스로 보았다 | T-106 |
| 화면 로그인(인가 코드와 PKCE), 로그아웃, 토큰 갱신 | 비밀번호 방식만 돌렸다 | 채팅 화면이나 운영 콘솔을 만드는 때 |
| Keycloak의 운영 모드(외부 DB, TLS), 영역을 파일에서 읽어 들이기(`--import-realm`) | 개발 모드에서 관리 API로 만들었다 | T-108 |
| Keycloak의 서명 키를 바꾼 뒤 서비스가 새 키를 읽는지 | 키를 바꾸지 않았다 | T-105, T-106의 시험(모르는 `kid`) |
| 접근 토큰의 수명을 영역에서 바꿨을 때 | 기본값(300초)만 보았다 | T-108 |
| 금고의 `rotation_period`가 지나 스스로 바꾸는 것 | 손으로 교체했다. 같은 길이라고 보았다 | T-110이 필요하면 짧은 값으로 본다 |
| 서비스 토큰의 수명이 끝난 뒤 | 768시간을 기다리지 않았다. 토큰은 스스로 늘리지 못한다(403) | 운영 절차를 정할 때 |
| 금고의 운영 모드(저장소, 봉인 풀기) | 범위 밖이다(`docs/prd/prd-m3.md` 6절) | 폐쇄망 검증 |
| `quay.io/keycloak/keycloak:26.8.4`가 클라우드 세션과 GitHub CI에서 받아지는지 | Docker Hub의 같은 판을 받았다 | T-108 |
| 게이트웨이가 `jwks.json`이 바뀐 것을 다시 띄우지 않고 읽는지 | 보지 않았다. 계약은 다시 띄우라고 적었다 | 도구 토큰의 키를 다시 만드는 절차를 돌려 보는 작업(T-108) |
