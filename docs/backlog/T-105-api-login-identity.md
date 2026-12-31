---
id: T-105
title: 진입 API가 Keycloak의 토큰을 확인한다, 세션의 소유자, 도구 토큰의 역할과 부서
role: backend-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-103, T-104, T-115, T-120]
owns: [services/api/]
---

## 목표

`IDENTITY_MODE`가 `oidc`이면 진입 API가 Keycloak이 낸 토큰만 받는다. 사용자는 로그인 토큰에서만 오고, 세션은 만든 사람과 운영자만 다룬다. 계약은 T-104가 굳힌 것이다. Keycloak 없이, 시험이 만든 키로 서명한 토큰으로 시험한다.

## 산출물

- 로그인 토큰의 검증. `contracts/identity/README.md`의 "토큰을 확인하는 방법"의 열 가지와 "공개 키"를 그대로 따른다. 대상(`aiagenthub-api`)과 클라이언트(`aiagenthub-chat`)는 설정이 아니라 상수이고, 설정은 `OIDC_ISSUER`와 `OIDC_JWKS_URL` 둘이다. `oidc`에서는 `X-User-Id`를 읽지 않는다. 거부는 401 `invalid_token`, 키를 읽지 못해 확인하지 못한 것은 503 `identity_unavailable`이다. 로그는 `identity.rejected`에 `reason`만 남긴다.
- 세션의 소유자(`app.sessions.created_by`)와 견주기(`contracts/identity/README.md`의 "세션의 소유자"). 후속 질문은 소유자만, 조회와 이벤트와 재개는 소유자와 운영자(`session_operator`)가 한다. 볼 수 없는 사람에게는 404 `session_not_found`, 운영자의 후속 질문은 403 `not_session_owner`다.
- 도구 토큰에 역할과 부서의 선택 클레임(`contracts/gateway/README.md`의 "진입 API가 싣는 때"의 다섯). **`oidc`에서는 `roles`와 `owns`를 비었어도 언제나 둘 다 싣는다**(ADR-T120-01). 값은 요청한 사람이 실행의 사용자일 때만 그 요청의 토큰에서 읽고, 메모리에만 두며, 도구 토큰을 낼 때마다 로그인 토큰의 `exp`를 보아 지난 뒤에는 둘 다 빈 목록을 싣는다. 운영자가 재개하면 둘 다 빈 목록이다(ADR-0017. 사람이 정했다). 로그인 토큰에 클레임이 없는 사람도 빈 목록이다. `header`에서는 두 클레임이 없고 도구 토큰이 지금과 글자까지 같은 꼴이다.
- `IDENTITY_MODE`가 없거나 모르는 값이면 뜨지 않는다.

## 완료 기준

- 시험: 토큰 없음, 만료, 틀린 서명, 다른 발급자, 틀린 대상, 이름만 적은 요청이 모두 거부되고 세션이 생기지 않는다(AC-M3-23). 더 볼 것: `azp`가 다른 토큰, 승인 창구의 대상으로 낸 토큰, `typ`이 `ID`인 토큰, 형식이 틀린 역할 클레임, 모르는 `kid`(다시 읽기가 60초에 한 번인 것), 키를 못 읽을 때의 503, `oidc`에서 낸 도구 토큰에 `roles`와 `owns`가 언제나 둘 다 있는 것(역할만 있는 사람, 부서만 있는 사람, 둘 다 없는 사람), 로그인 토큰의 `exp`가 지난 뒤에 낸 도구 토큰과 운영자가 재개한 실행의 도구 토큰에서 둘 다 **빈 목록인 것**(클레임이 빠진 것이 아니다. 운영자 자신의 역할도 실리지 않는다), `header`의 도구 토큰에는 두 클레임이 없는 것, `alg`가 `none`인 토큰, 공개 키를 비밀 삼아 `HS256`으로 서명한 토큰, `use`가 `enc`인 키의 `kid`를 가리키는 토큰, 형식에 맞지 않는 `preferred_username`(끝에 줄바꿈이 붙은 것 포함), `exp - iat`가 300을 넘는 토큰, `Authorization` 헤더가 둘인 요청, 담아 둔 키가 없을 때의 읽기가 5초에 한 번인 것. 본문과 헤더에 다른 이름을 적어도 사용자는 토큰의 값이다(AC-M3-24). 다른 사용자의 후속 질문, 조회, 재개가 거부되고 운영자는 조회와 재개만 된다(AC-M3-27).
- 로그인 토큰이 이벤트, 체크포인트, 로그, 스팬에 남지 않는다.
- `header` 방식의 M1, M2, 단계 1의 시험이 그대로 통과한다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 채우는 수용 기준: AC-M3-23, 24, 25(역할을 싣는 쪽), 27.
- 빈 목록을 빼면 안 되는 까닭: 검사 서비스는 두 클레임이 있는지로 로그인 신원의 토큰을 알아보고, 그때만 정책의 자료의 방식을 견준다. 빼면 역할을 뺀 사람과 운영자의 재개가 그 확인을 건너뛴다(`contracts/gateway/README.md`의 "진입 API가 싣는 때"의 표).
- T-106, T-107, T-116과 함께 돈다. 경로가 겹치지 않는다. T-115(두 변수를 구성에 먼저 넣기) 뒤에 시작한다. `IDENTITY_MODE`에 기본값이 없어서, 구성에 변수가 없으면 이 PR의 `make e2e`가 뜨지 않는다.
- 계약은 `contracts/identity/`, `contracts/gateway/README.md`의 "역할과 부서를 싣는 길", `contracts/api/openapi.yaml`이고 이유는 ADR-T104-01이다.
- 원장 MCP 서버가 선택 클레임이 든 도구 토큰을 받게 되는 것(T-107)을 기다리지 않는다. 단계 1의 구성(`header`)에서는 싣지 않는다.
- 공개 키를 읽는 HTTP 클라이언트는 표준 라이브러리로도 된다(리다이렉트를 따라가지 않고 프록시 설정을 쓰지 않는다). `httpx2`를 쓰려면 `services/api/pyproject.toml`에 선언한다. 잠금 파일에 이미 있는 판이다.
- 이름, 역할, 부서의 형식은 `re.fullmatch`로 본다. 스키마 검증기(`jsonschema`)는 `^…$`를 `re.search`로 보아 끝의 줄바꿈을 받는다.
- 통합 시험이 진입 API를 직접 띄우는 자리에 `IDENTITY_MODE=header`를 넣는다.
- 단계 1의 판정(T-103) 뒤에 시작한다. 검증하는 동안 그 대상을 바꾸지 않으려는 것이다.

## 결과

(끝낼 때 채운다)
