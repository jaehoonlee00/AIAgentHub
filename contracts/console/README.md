# 콘솔 (M4부터)

브라우저와 플랫폼 사이의 약속이다. 콘솔의 서버가 사람을 로그인시키고, 정해진 요청만 진입 API와 승인 창구로 넘긴다. 전체 그림은 `docs/architecture/m4.md`에, 까닭은 `docs/decisions/ADR-T128-01-console-server-holds-tokens.md`와 `ADR-T128-02-browser-requests-and-origin.md`에, 돌려 본 것은 `docs/spikes/console-check.md`에 있다.

| 파일 | 내용 |
|---|---|
| `openapi.yaml` | 콘솔의 서버가 브라우저에 여는 경로 |

```
브라우저 ──> 콘솔의 서버 ──> api-hop ──> 진입 API(runtime)
                       ├──> 승인 창구
                       └──> Keycloak(토큰 받기, 갱신, 로그아웃)
브라우저 ──> Keycloak(로그인 화면)
```

**콘솔은 로그인이 있는 구성(단계 2)에만 붙는다.** `header` 방식으로 도는 서비스 앞에 두지 않는다. 콘솔의 서버는 `X-User-Id`를 보내지 않으므로 잘못 붙이면 모든 요청이 401이다.

## 무엇이 어디에 있나

| 것 | 자리 | 없는 자리 |
|---|---|---|
| 접근 토큰 둘, 갱신 토큰 둘 | 콘솔의 서버의 메모리 | 브라우저, 파일, DB, 로그, 답 |
| 인가 코드 | 로그인이 이어지는 동안의 브라우저의 주소와 콘솔의 서버. 곧바로 쓰고 버린다 | 로그인이 끝난 뒤의 주소, 기록, 로그 |
| PKCE의 verifier, `state` | 콘솔의 서버의 메모리(10분) | `state`만 주소에 나온다 |
| `console_session`(쿠키) | 브라우저. `HttpOnly`라 스크립트가 읽지 못한다 | 로그, 주소 |
| `console_login`(쿠키) | 로그인이 이어지는 동안의 브라우저. `HttpOnly`, `SameSite=Lax`, `Path=/callback`, 10분 | 로그, 주소 |
| 확인값(`page_key`) | 페이지의 메모리와 콘솔의 서버의 메모리 | `localStorage`, `sessionStorage`, 쿠키, 주소 |

- 콘솔의 서버는 비밀을 설정으로 받지 않는다. 두 클라이언트가 공개 클라이언트라 클라이언트 비밀이 없다.
- 서버를 다시 띄우면 세션이 모두 사라진다. 사람은 Keycloak의 로그인이 살아 있으면 비밀번호 없이 다시 들어온다. 프로세스는 하나다.
- 화면은 대화, 신청, 기록의 내용을 브라우저의 저장소에 두지 않는다. 모든 답에 `Cache-Control: no-store`를 붙인다(`/assets`만 예외다. 아래 "화면의 파일").

## 로그인

1. `GET /login`은 `console_login` 값, `state`, PKCE의 verifier를 새로 만들고 `aiagenthub-chat`의 인가 주소로 보낸다. 지금의 세션은 아직 건드리지 않는다.
2. `GET /callback`은 `state`를 한 번만 쓴다. 모르는 값, 10분이 지난 값, `console_login` 쿠키와 짝이 아닌 값이면 400이고 토큰을 받으러 가지 않는다. 남의 로그인으로 들어가게 하는 것을 이 짝이 막는다.
3. 첫째 토큰을 받으면 **요청에 실려 온 앞 세션을 먼저 끊고**(아래 "끊는다". `console_session`이 둘 이상이면 아는 것을 모두 끊는다), 같은 `console_login`으로 `aiagenthub-desk`의 로그인을 `prompt=none`으로 잇는다. 사람에게 다시 묻지 않는다.
4. **두 접근 토큰의 `preferred_username`과 `sid`가 모두 같아야 한다.** 다르거나 없으면 401이다. `azp`와 `aud`도 `contracts/identity/README.md`의 표와 같은지 본다. 이 확인은 잘못 이은 것을 찾으려는 것이고, 권한의 확인은 두 서비스가 한다.
5. **세션 값과 확인값을 새로 만들어** `console_session`을 심는다. 로그인 앞에 있던 값을 이어 쓰지 않는다. 같은 `sid`의 다른 세션을 끊는다.
6. 303으로 `next`의 화면으로 보낸다. 인가 코드가 든 주소는 브라우저의 기록에 남지 않는다.

- **첫째 토큰을 받은 뒤 어디서든 실패하면**(둘째가 거절됨, 이름이나 `sid`가 다름, Keycloak이 답하지 않음) 받은 토큰을 모두 Keycloak에서 로그아웃하고 버린다. 로그아웃이 실패해도 세션은 만들지 않는다. 앞 세션은 3번에서 이미 끊겼으므로, 새 사람이 비밀번호를 넣은 뒤 `/`를 열어도 앞사람의 화면이 나오지 않는다.
- **로그아웃하지 않고 버리기만 하는 것이 둘 있다.** 둘째 차례에서 2번에 걸려 400이 된 것과, 둘째 차례로 돌아오지 않고 10분이 지난 것이다. 이때는 같은 브라우저가 다른 탭에서 새로 로그인했을 수 있고, 그 로그인은 Keycloak에서 같은 로그인이라 로그아웃하면 함께 끊긴다. 버린 토큰은 서버의 메모리에만 있던 것이라 아무도 갖고 있지 않다.
- `/login`은 다른 페이지가 열게 할 수 있다. Keycloak의 로그인이 살아 있으면 묻지 않고 세션이 새로 나고, 열린 탭은 `page_outdated`가 된다. 사람은 바뀌지 않고 승인도 나가지 않아 불편으로 받아들인다.
- 화면의 이름은 `/me`의 `user`이고 진입 API에 낸 토큰의 `preferred_username`이다. 4번 때문에 대화의 사람, 승인의 사람과 같다.
- `next`는 아래 "화면의 주소"의 꼴에 값 전체가 맞을 때만 쓴다. `//`나 `\`, 다른 출처는 맞지 않는다.
- 로그인을 시작한 것(1번)은 1,000개, 세션은 500개까지 둔다. 넘으면 가장 오래된 것을 버린다.

## 요청을 받아들이는 규칙

차례로 본다. 걸리면 아무것도 넘기지 않는다. **로그인 없이 답하는 것은 `/healthz`, `/login`, `/callback`, 화면의 주소 다섯, `/assets`뿐이다**(`openapi.yaml`의 `security: []`).

| 순서 | 거는 경로 | 보는 것 | 걸리면 |
|---|---|---|---|
| 1 | `/healthz`를 뺀 모두 | `Host`가 `CONSOLE_ORIGIN`의 호스트와 포트와 글자까지 같다 | 400 `invalid_request` |
| 2 | 모두 | 경로와 메서드가 `openapi.yaml`에 있고 번호의 형식이 맞다 | 경로 404, 메서드 405, `/api`와 `/desk`의 번호 400, 화면의 주소의 번호 404 |
| 3 | 바꾸는 요청(`POST`) | `Origin`이 하나이고 `CONSOLE_ORIGIN`과 글자까지 같다. `null`도 거부한다 | 403 `not_from_console` |
| 4 | `/api`, `/desk`, `/me`, `/logout` | `Sec-Fetch-Site`가 있으면 `same-origin`이다 | 403 `not_from_console` |
| 5 | `/api`, `/desk`, `/me`, `/logout` | `console_session`이 정확히 하나이고 아는 세션이다. 같은 이름이 둘 이상이면 고르지 않는다 | 401 `login_required` |
| 6 | `/api`, `/desk`, `/logout` | `X-Console`이 그 세션의 확인값과 같다. 비교는 시간이 일정한 것으로 한다 | 403 `page_outdated` |
| 7 | `/api`, `/desk`, `/me` | 접근 토큰이 살아 있다(아래 "갱신") | 401 `login_required`, 503 `identity_unavailable` |

- **6번을 조회에도 건다.** 다른 탭에서 사람이 바뀌면 쿠키는 새 사람의 것이 되지만 앞 탭의 확인값은 그대로다. 앞 탭은 승인도 조회도 하지 못하고 `page_outdated`를 받아 내용을 지운다.
- `GET`으로 바뀌는 것은 없다. `/login`과 `/callback`은 로그인만 한다.
- 번호는 값 전체를 견준다. `session_id`는 소문자와 하이픈의 꼴(`[0-9a-f]{8}-[0-9a-f]{4}-…`)의 UUID, `request_id`는 `contracts/approvals/openapi.yaml`의 `RequestId`다. 라이브러리의 UUID 해석(`urn:uuid:`와 중괄호도 받는다)이나 끝의 줄바꿈을 받는 `$`에 기대지 않는다(파이썬이면 `fullmatch`).
- **7번에서 기다린 뒤, 넘기기 직전에 세션이 아직 살아 있는지 다시 본다.** 기다리는 사이 로그아웃되거나 사람이 바뀌었으면 401 `login_required`이고 넘기지 않는다. 끝난 세션의 갱신 결과는 버린다. 갱신하는 사이에 로그아웃됐으면 새로 받은 갱신 토큰도 Keycloak에서 로그아웃한다.
- CORS 헤더를 내지 않는다. `OPTIONS`는 405다.

### 화면의 파일

- 화면의 빌드(`apps/console/web/`)는 디렉터리 하나를 낸다. `index.html`과 `assets/`뿐이고 `assets/`는 한 층이다. `assets/`의 파일은 이름에 내용의 해시가 들어 있고 `[A-Za-z0-9._-]+`에 맞는다. `index.html`에는 인라인 스크립트와 모양이 없고 `/assets/…`만 부른다.
- 서버는 뜰 때 `CONSOLE_WEB_DIR`의 그 파일들을 메모리에 읽고 그 목록에서만 준다. 요청의 경로로 파일을 찾지 않는다. 디렉터리나 `index.html`이 없으면 `config.invalid`로 뜨지 않는다.
- 화면의 주소 다섯은 모두 `index.html`(200, `text/html; charset=utf-8`, `no-store`)이다. 번호의 꼴이 틀린 주소는 404이고 `/callback`의 실패와 같은 꼴의 고정 화면이다. 그 번호의 대화나 신청이 있는지는 보지 않는다.
- `/assets/{이름}`은 `Cache-Control: public, max-age=31536000, immutable`이다. 목록에 없으면 404 `not_found`다.

모든 답에 붙인다.

| 헤더 | 값 |
|---|---|
| `Content-Security-Policy` | `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`. 인라인 스크립트와 `eval`을 열지 않는다 |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |
| `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy` | `same-origin` |

## 넘기기

- 넘기는 요청의 헤더는 새로 만든다. 브라우저의 것에서 옮기는 것은 `Content-Type`, `Accept`, `Last-Event-ID`뿐이다. 쿠키, `Authorization`, `X-User-Id`, `X-Console`, `X-Forwarded-*`는 옮기지 않는다. `Authorization`은 세션의 토큰으로 콘솔의 서버가 적는다. `/api`에는 `aiagenthub-chat`의 것, `/desk`에는 `aiagenthub-desk`의 것만 쓴다.
- **사람의 이름을 더하거나 바꾸지 않는다.** 서비스가 아는 사람은 토큰의 사람뿐이다.
- 본문은 그대로 넘긴다. 64KiB까지 받고 넘으면 400이다. 질의 인자는 승인 창구의 목록의 `status`만 넘긴다.
- 이벤트 스트림이 아닌 답은 끝까지 받은 뒤에 준다. 받다가 끊긴 답이 온전한 것처럼 나가지 않는다.
- 답에서 옮기는 것은 상태, 본문, `Content-Type`뿐이다. 리다이렉트를 따라가지 않는다. 프록시 환경 변수를 쓰지 않는다.
- 이벤트 스트림은 조각을 받는 대로 넘긴다. 브라우저가 끊으면 위쪽도 끊고, 위쪽이 끊기면 브라우저의 것도 닫는다.
- **다시 보내지 않는다.** 서비스가 401 `invalid_token`을 주면 한 번도 다시 보내지 않고 그대로 준다.

| 기다리는 것 | 시간 | 넘기면 |
|---|---|---|
| 서비스에 연결하기 | 3초 | 503 `service_unreachable`. 넘긴 것이 없다 |
| `/api`의 답(스트림은 첫 헤더까지) | 30초 | 바꾸는 요청이면 504 `result_unknown`, 조회면 503 `service_unreachable` |
| `/desk`의 답 | 30초. 승인 창구를 부르는 쪽은 25초 이상 기다린다(`contracts/common.md`) | 위와 같다 |
| 스트림의 조각 사이 | 45초(진입 API는 15초마다 보낸다) | 닫는다. 화면이 이어 읽는다 |
| Keycloak의 토큰(코드, 갱신) | 5초 | 503 `identity_unavailable`. 로그인 중이면 503의 고정 화면. 갱신이면 아래 "갱신"의 예외가 있다 |
| Keycloak의 로그아웃 | 5초 | **오류가 아니다.** `POST /logout`은 200과 `keycloak: unknown`이다. 콘솔의 세션은 이미 끝났다 |

연결한 뒤 답을 받지 못한 바꾸는 요청은 실패라고 하지 않는다. 승인 창구의 `execution_unknown`과 같은 뜻이다. `/api`의 앞에는 `api-hop`이 있어 `runtime`이 내려가 있어도 연결은 된다. 그때의 질문은 503이 아니라 504 `result_unknown`이고, 이어서 대화를 읽으면 503 `service_unreachable`이다.

## 갱신

- 토큰의 `exp`까지 30초가 안 남았으면 넘기기 전에 갱신한다.
- **실행을 시작하는 요청(`createSession`, `sendMessage`, `resumeSession`)은 240초가 안 남았으면 갱신한다.** 진입 API는 그 요청의 토큰이 끝나면 역할을 싣지 않고, 그 뒤의 전용 신청은 정책이 거부한다(`contracts/gateway/README.md`). 새 토큰으로 시작하면 그 한계까지의 시간이 가장 길다.
- **갱신의 답을 받지 못했으면 그 요청에 쓸 쪽의 지금 토큰을 본다.** `exp`까지 5초 넘게 남았으면 어느 요청이든 그것으로 넘긴다. 5초가 안 남았거나 이미 끝났으면 넘기지 않고 503 `identity_unavailable`이다. 세션은 둔다. 5초는 서비스에 연결하는 3초보다 길게 잡은 것이다. 서비스에 닿기 전에 끝난 토큰은 401 `invalid_token`이 되어, 로그인이 살아 있는데도 화면이 내용을 지우고 다시 로그인하라고 한다.
- **어느 쪽을 갱신하든 두 클라이언트의 토큰을 함께 갱신한다.** 갱신 토큰은 클라이언트마다 따로 늙는다. 쓰는 쪽만 갱신하면 30분 넘게 대화만 한 사람이 승인함을 여는 순간 그쪽의 갱신이 거절된다(Keycloak 26.8.4로 확인했다).
- 세션마다 한 번에 하나만 갱신한다. 함께 온 요청은 그 결과를 쓴다.
- 이 요청에 쓸 쪽은 갱신됐는데 다른 쪽이 답을 받지 못했으면 이 요청은 그대로 넘기고, 다른 쪽은 옛 토큰을 두고 다음 요청에서 다시 갱신한다(30초에 한 번까지).
- Keycloak이 어느 쪽의 갱신이든 거절하면(`invalid_grant`) 그 로그인은 끝난 것이다. 세션을 끊고 401 `login_required`다. 요청은 넘기지 않는다. `invalid_grant`가 아닌 거절(클라이언트의 설정이 틀렸을 때 등)은 로그인이 끝났다는 뜻이 아니라서 답을 받지 못한 것과 같이 다룬다.
- 새로 받은 토큰의 사람과 `sid`가 앞의 것과 다르면 세션을 끊는다.
- 화면이 열린 채 아무 요청이 없으면 갱신하지 않는다. 그래서 마지막 갱신에서 30분이 지나면 다시 로그인한다. 갱신은 접근 토큰이 끝날 때쯤에야 하므로 사람이 쉰 시간으로는 25분에서 30분이다. 길어야 10시간이다(`contracts/identity/README.md`의 "화면의 로그인"). 콘솔의 세션도 10시간이 지나면 끊는다.

## 로그아웃

`POST /logout`은 위의 규칙을 모두 거친다(7번만 예외다. 토큰이 끝났어도 로그아웃은 된다).

1. 같은 `sid`의 세션을 모두 **끊는다**. 세션을 메모리에서 지우고, 그 세션의 이름으로 열려 있는 이벤트 스트림과 넘기고 있는 조회를 닫는다. 이미 넘긴 바꾸는 요청은 끊지 않는다. 결과를 남의 화면에 주지 않을 뿐이다. 끊긴 조회의 답은 401 `login_required`, 넘긴 바꾸는 요청의 답은 504 `result_unknown`이다(반영됐을 수 있어 401이라고 하지 않는다).
2. Keycloak의 로그아웃 주소에 두 클라이언트의 갱신 토큰을 보낸다. 실패해도 1번은 되돌리지 않는다.
3. `console_session`을 지우고 200이다.

- Keycloak 쪽에서 끊은 로그인(관리자가 끊기)은 콘솔이 바로 알지 못한다. 다음 갱신에서 안다. 길어야 접근 토큰의 남은 수명(290초)이다. Keycloak이 알려 주는 길(back-channel logout)은 쓰지 않는다. Keycloak에서 콘솔로 들어오는 길을 새로 내야 한다.
- 로그아웃한 접근 토큰은 수명까지 맞는 토큰이지만 콘솔의 메모리에서 지워져 아무도 갖고 있지 않다. 그 앞에 시작한 실행은 계속 돈다.

## 화면이 지킬 것

### 화면의 주소

| 경로 | 화면 |
|---|---|
| `/` | 대화 목록과 새 대화 |
| `/sessions/{세션 id}` | 대화 하나 |
| `/approvals` | 승인함 |
| `/approvals/{신청 번호}` | 승인할 신청 하나 |
| `/transfers/{신청 번호}` | 처리 기록 |

- 이 주소들은 로그인하지 않아도 같은 빈 문서(스크립트와 모양만)를 준다. 내용은 모두 스크립트가 `/me`를 지난 뒤에 부른다. 그래서 로그인 전의 답에 내용이 없다.
- `/me`가 401이면 `/login?next=지금의 주소`로 간다.

### 사람이 바뀌거나 로그아웃했을 때

- `login_required`나 `page_outdated`를 받으면 그 자리에서 화면의 내용과 메모리의 것을 모두 지우고 로그인이 필요하다는 글을 보인다. 보내려던 글은 보낸 것처럼 보이지 않는다.
- 로그아웃하면 `BroadcastChannel`로 같은 출처의 탭에 알리고, 받은 탭도 같은 일을 한다.
- 탭이 다시 보이게 되거나(`visibilitychange`) 뒤로 가기로 되살아나면(`pageshow`의 `persisted`) `/me`를 다시 부른다. 사람이나 확인값이 다르면 지우고 새로 시작한다.

### 글을 그리는 규칙

- 질문, 모델의 답, 도구의 입력과 결과, 대화의 이름, 거절 사유, 기록에서 온 값은 모두 믿지 않는 글이다. **글로만 그린다**(React의 글 노드). `dangerouslySetInnerHTML`, `innerHTML`, 마크다운, 주소를 링크로 바꾸기, 그림 불러오기를 쓰지 않는다. 글 안의 주소는 글자 그대로 보인다.
- 줄바꿈은 살린다. 유니코드 일반 범주 Cc(줄바꿈과 탭은 빼고), Cf, Zl, Zp의 글자는 `\u202e`의 꼴로 풀어 보인다. 방향을 바꾸는 글자가 금액이나 부서를 다르게 보이게 하지 못한다.
- 화면의 글꼴, 그림, 스크립트는 모두 콘솔의 서버가 준다.
- 승인함과 승인할 신청의 값은 승인 창구의 답에서만 온다. 모델의 글을 그 화면에 싣지 않는다.

### 이벤트를 읽는 방법

- `fetch`로 읽는다(`EventSource`는 `X-Console`을 싣지 못한다). `id`를 기억하고, 끊기면 `Last-Event-ID`로 이어 읽는다. 같은 `seq`는 한 번만 그린다.
- 스트림은 도는 실행이 없으면 닫힌다. 닫히면 세션을 한 번 조회해 `running`이면 1초, 2초, 4초로 늘려 가며(길게 15초) 이어 읽고, 아니면 멈춘다.

## 상태와 글

`docs/prd/prd-m4.md` 4.2절을 값마다 옮긴 것이다. 화면은 왼쪽의 값만 보고 정한다. 모델의 답에서 미루지 않는다. 글의 말투는 화면이 다듬어도 되고 뜻은 바꾸지 않는다. **모르는 값이 오면 아는 상태로 미루지 않고** "알 수 없는 상태"와 그 값을 보인다.

### 실행과 도구 호출

| 값 | 상태 | 알려 줄 것 |
|---|---|---|
| 세션 `running` | 답하는 중 | 아직 끝나지 않았다 |
| 세션 `completed` | 완료 | |
| 세션 `interrupted` | 중단됨 | 멈췄고 이어서 할 수 있다. 재개 단추. 세션의 사람이 내가 아니면 "재개하면 조회만 이어지고 전용 신청은 접수되지 않는다" |
| 세션 `failed` | 오류 | `error_code`마다 아래. 재개 단추와 위와 같은 글 |
| `tool.started`만 있다 | 도구 호출 중 | 실행이 `interrupted`나 `failed`로 끝났으면 조회는 "결과를 받지 못함", 전용 신청은 "결과를 모름" |
| `tool.completed`, `ok` | 도구 호출 끝남 | 입력과 결과 |
| `ok`이고 도구가 `request_budget_transfer` | 승인 대기 카드 | 결과 JSON의 번호, 두 칸, 비목, 분기, 금액. "접수한 때의 상태다. 아직 실행되지 않았다". 처리 기록으로 가는 길 |

| `error_code` | 글 |
|---|---|
| `model_auth_failed` | 모델에 들어가지 못했다. 운영자가 설정을 고쳐야 한다. 다시 해도 같다 |
| `model_unavailable` | 모델에 닿지 못했다. 잠시 뒤 재개할 수 있다 |
| `model_error` | 모델이 오류를 냈다. 재개할 수 있다 |
| `step_limit` | 정해진 횟수 안에 답하지 못했다. 재개하거나 나눠 물을 수 있다 |
| `agent_definition_invalid` | 에이전트의 정의가 틀렸다. 운영자가 고쳐야 한다 |
| `internal_error` | 플랫폼의 오류다. 재개할 수 있다 |

| `error_kind` | 상태 | 글 |
|---|---|---|
| `not_available` | 보내지 않음 | 이 에이전트에 없는 도구다 |
| `not_asked` | 보내지 않음 | 묻지 않은 지표를 조회하려 했다 |
| `not_provided` | 보내지 않음 | 물은 지표를 주지 않는 도구다 |
| `too_many_calls` | 보내지 않음 | 한 번에 부를 수 있는 도구의 수를 넘었다 |
| `one_write_per_response` | 보내지 않음 | 전용 신청을 한 번에 둘 이상 내려 했다. 접수된 것이 없다 |
| `write_after_human_text` | 보내지 않음 | 신청의 상태를 읽은 답에서는 새로 신청하지 않는다. 다시 요청하면 신청한다. 접수된 것이 없다 |
| `context_mismatch` | 결과를 쓰지 않음 | 계산에 쓴 정의의 판이 달라 결과를 버렸다. 전용 신청이면 "결과를 모름" |
| `call_failed`, 조회 도구 | 오류 | 도구에 닿지 못했거나 도구가 오류를 냈다. 바뀐 것은 없다. 다시 물어도 된다 |
| `call_failed`, 전용 신청 | 결과를 모름 | 접수됐는지 아직 모른다. 다시 신청하지 말고 "내 신청이 접수됐는지" 먼저 물어 확인한다 |
| `boundary_denied` | 신청이 거부됨(조회 도구면 "호출이 거부됨") | 접수되지 않았다. 까닭은 아래 |

| `denial` | 까닭 |
|---|---|
| `not_requester` | 전용을 신청할 권한이 없다. 실행을 시작한 사람(`requested_by`)이 대화의 사람(`subject`)과 다르면 "운영자가 재개한 대화라 신청은 접수되지 않는다"로 적는다. 사람이 같고 이벤트의 `at`이 실행의 `started_at`보다 200초 넘게 뒤면 "답이 길어져 로그인 확인이 끝났을 수도 있다. 권한이 있다면 다시 요청하면 된다"를 덧붙인다 |
| `over_limit` | 건당 한도를 넘었다 |
| `policy_denied` | 권한이 없다 |
| `contract_violation` | 업무 규칙에 맞지 않는다(없는 부서나 비목, 같은 부서, 보내는 쪽의 잔액 부족 가운데 하나) |
| `unchecked` | 지금은 확인할 수 없어 접수되지 않았다. 권한의 문제가 아니다. 잠시 뒤 다시 요청할 수 있다 |
| `not_allowed` | 이 에이전트가 쓸 수 없는 도구다 |
| `rate_limited` | 한 답에서 낼 수 있는 신청의 수를 넘었다 |
| 없다(M3의 이벤트) | 까닭을 가르지 않고 "도구 경계가 막았다" |

덧붙이는 글(200초)은 짐작이라 그렇다고 적는다. 진입 API는 토큰이 끝나 역할을 뺀 것과 처음부터 없는 것을 이벤트에 가려 적지 않는다.

### 신청과 결정

| 값 | 상태 | 알려 줄 것 |
|---|---|---|
| 신청 `pending` | 승인 대기 | 아직 실행되지 않았다 |
| `approved` | 승인됨, 실행을 기다림 | 승인은 받아들여졌다. 다시 승인하지 않아도 된다 |
| `executed` | 실행됨 | 원장에 반영됐다 |
| `rejected` | 거절됨 | 승인권자가 거절했다. 사유 |
| `failed` | 실행 실패 | 승인됐지만 잔액이 모자라 실행되지 않았다 |
| `status`와 `applied`가 어긋난다(`executed`인데 거짓, 그 밖인데 참) | 기록이 어긋남 | 실행됐다고도 안 됐다고도 적지 않고 두 값을 보인다 |
| 목록의 403 `not_budget_owner` | 책임지는 부서가 없음 | 빈 목록으로 보이지 않는다 |
| 결정의 403 `not_budget_owner` | 결정이 거부됨 | 보내는 부서의 책임자가 아니다. 이 요청으로 신청이 바뀌지 않았다 |
| 결정의 403 `self_approval` | 결정이 거부됨 | 자기가 낸 신청이다. 위와 같다 |
| 결정의 403, 그 밖 | 결정이 거부됨 | 결정할 권한이 없다. 위와 같다 |
| 409 `already_decided` | 이미 결정됨 | 먼저 받아들여진 결정이 있다. 신청을 다시 읽어 지금의 상태를 함께 보인다 |
| 500 `internal_error`(결정) | 결과를 모름 | 아래 `execution_unknown`과 같다 |
| 400(거절 사유) | 고칠 것 | 사유는 1자 이상 200자 이하의 한 줄이다. 보내기 전에 화면도 같은 것을 본다 |
| 503 `record_failed`, `policy_unavailable`, `ledger_unavailable`, `credentials_unavailable`, `identity_unavailable`, `service_unreachable` | 오류 | 되지 않았고 바뀐 것이 없다. 잠시 뒤 다시 할 수 있다 |
| 503 `execution_unknown`, 504 `result_unknown`, 브라우저에서 끊긴 `POST` | 결과를 모름 | 반영됐을 수 있다. 다시 보내지 말고 지금의 상태를 읽는다. 읽는 단추를 준다 |
| 404(신청, 처리 기록) | 없음 | "그런 신청이 없거나 볼 수 없다" |
| 404(세션) | 없음 | "그런 대화가 없거나 볼 수 없다" |

- 승인과 거절의 단추는 누르면 답이 올 때까지 잠근다. 두 번 나가도 서비스가 한 번만 실행하므로 이것은 통제가 아니라 편의다.
- **서비스가 준 401(`invalid_token` 등)은 어느 화면에서든 `login_required`와 같이 다룬다.** 내용을 지우고 다시 로그인하라고 한다. 바꾸는 요청이었으면 받아들여지지 않았다.
- 질문의 `result_unknown`은 대화를 다시 읽어 실행이 생겼는지로 푼다. 새 대화면 목록을 다시 읽는다.

### 질문과 재개

| 값 | 글 |
|---|---|
| 409 `run_in_progress` | 이 대화는 이미 답하는 중이다. 보낸 질문은 받아들여지지 않았다. 대화를 다시 읽어 지금의 상태를 보인다 |
| 409 `resume_required` | 먼저 재개해야 한다. 질문은 받아들여지지 않았다. 재개 단추를 보인다 |
| 409 `nothing_to_resume` | 이어서 할 것이 없다. 대화를 다시 읽는다 |
| 400 | 질문은 1자 이상 8,000자 이하다. 보내기 전에 화면도 같은 것을 본다 |
| 403 | 이 대화에 할 수 없는 일이다. 받아들여지지 않았다 |
| 503 | 되지 않았고 시작된 실행이 없다. 잠시 뒤 다시 할 수 있다 |
| 500 `internal_error` | 시작됐는지 모른다. 대화를 다시 읽는다 |

세션의 `created_by`가 `/me`의 `user`와 다르면 질문 칸을 두지 않는다. 서비스도 403으로 막는다.

### 처리 기록

| 단계의 값 | 글 |
|---|---|
| `not_found` | 찾지 못함. 나머지 단계는 그대로 보인다 |
| `decision`의 `not_yet` | 아직 결정되지 않음. `attempts`에 거부된 시도가 있으면 함께 보인다 |
| `decision`의 `not_found`이고 신청 줄에 결정이 있다 | 신청 줄의 결정을 보이고 "승인 창구의 기록에서는 찾지 못함"을 적는다 |
| `execution`의 `never` | 실행되지 않음 |
| `execution`의 `not_yet`, `waiting` | 아직 실행되지 않음 / 승인됐고 실행을 기다림 |
| `execution`이 끝났는데 `at`이 null | 결과를 보이고 시각은 "찾지 못함" |
| 503 | 아무 단계도 보이지 않고 "지금은 확인할 수 없다" |

시각이 없는 자리에 다른 단계의 시각을 적지 않는다.

## 설정

구성에 콘솔을 넣는 작업이 이 표를 `contracts/common.md`의 변수 표로 옮긴다. 그 표는 구성 시험이 읽어서, 아직 없는 프로세스의 변수를 미리 넣을 수 없다.

| 이름 | 받는 프로세스 | 기본값 | 내용 |
|---|---|---|---|
| `CONSOLE_ORIGIN` | 콘솔의 서버 | 필수 | 브라우저가 여는 출처. 예: `http://localhost:8020`. 브라우저가 `Origin`에 적는 꼴이어야 한다. 경로나 끝의 `/`, 대문자, 기본 포트(`:80`, `:443`)가 있으면 `config.invalid` |
| `OIDC_ISSUER` | 콘솔의 서버 | 필수 | 브라우저를 보낼 Keycloak의 주소. 두 서비스의 것과 같은 값 |
| `OIDC_BACKCHANNEL_URL` | 콘솔의 서버 | 필수 | 콘솔의 서버가 부르는 Keycloak의 주소. 예: `http://keycloak:8080/realms/aiagenthub` |
| `CONSOLE_API_URL` | 콘솔의 서버 | 필수 | `api-hop`의 주소. 예: `http://api-hop:8000` |
| `CONSOLE_APPROVALS_URL` | 콘솔의 서버 | 필수 | 승인 창구의 주소. 예: `http://approvals:8010` |
| `CONSOLE_WEB_DIR` | 콘솔의 서버 | `/app/console-web` | 화면의 빌드가 든 디렉터리. 이미지가 그 자리에 둔다 |
| `TRAIL_AUDIT_LOG_PATH`, `TRAIL_DECISION_LOG_PATH` | 승인 창구 | 없음 | 처리 기록이 읽을 파일(`contracts/approvals/README.md`) |

- 설정에는 비밀이 없다. 필수인 것이 없거나 형식이 틀리면 `config.invalid`로 뜨지 않는다. Keycloak이나 두 서비스에 닿지 못하는 것은 시작 실패가 아니다.
- 로그의 `service`는 `console`이다. 사건은 `login.completed`(`info`), `login.refused`(`warning`, `reason`), `session.ended`(`info`, `reason`), `relay.refused`(`warning`, `reason`), `relay.failed`(`warning`, `upstream`, `error_type`), `keycloak.failed`(`warning`, `step`), `request.crashed`(`error`, 예외의 종류와 위치)와 `service.started`, `service.stopped`다. **토큰, 코드, `state`, 쿠키, 확인값, 주소의 질의 인자, 본문, 사람의 이름을 넣지 않는다.** 접근 로그를 켜면 `/callback`의 코드가 남으므로 서버의 접근 로그(uvicorn의 `access_log`)를 끈다.

## `api-hop`

정해진 한 곳(`runtime:8000`)으로만 잇는 TCP 중계다. 콘솔과 `runtime`이 네트워크를 함께 쓰지 않게 하려고 둔다. 내용을 읽지 않고, 설정은 인자뿐이고, 비밀이 없고, 로그에 지나간 내용을 남기지 않는다. 한쪽이 보내기를 마치면 그쪽만 닫고, 어느 쪽이 끊겨도 다른 쪽을 닫는다. 한꺼번에 256개까지 잇는다.

`python -m aiagenthub_console.hop [--host 127.0.0.1] [--port 8000] [--target runtime:8000]`로 띄운다. 로그의 `service`는 `api-hop`이고 사건은 `service.started`, `service.stopped`, `hop.unreachable`(`warning`, `error_type`. 3초 안에 잇지 못했다), `hop.full`(`warning`)뿐이다.
