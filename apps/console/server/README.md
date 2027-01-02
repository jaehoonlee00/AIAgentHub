# 콘솔의 서버 (console)

사람을 로그인시키고, 토큰을 쥐고, 정해진 요청만 진입 API와 승인 창구로 넘기는 서버다. 권한을 판정하지 않는다. 약속은 `contracts/console/`, 까닭은 ADR-T128-01과 ADR-T128-02에 있다. 이 문서는 띄우는 법과, 계약이 정하지 않아 이 코드가 정한 것만 적는다.

```
python -m aiagenthub_console [--host 127.0.0.1] [--port 8020]
python -m aiagenthub_console.hop [--host 127.0.0.1] [--port 8000] [--target runtime:8000]
```

뒤의 것은 `api-hop`이다. 콘솔과 `runtime`이 네트워크를 함께 쓰지 않게 하는 TCP 중계이고 설정은 인자뿐이다.

## 띄우기

변수는 `contracts/console/README.md`의 "설정"에 있다. 비밀은 받지 않는다. 필수인 것이 없거나 틀리면 변수마다 `config.invalid`를, 그 밖의 실패(포트를 이미 쓰고 있다 등)는 `startup.failed`를 남기고 1로 끝난다. 화면의 빌드에 `assets/`가 없거나, 그 안에 디렉터리나 이름이 `[A-Za-z0-9._-]+`에 맞지 않는 파일이 있어도 `CONSOLE_WEB_DIR`의 `config.invalid`다.

끝내라는 신호를 받으면 열린 이벤트 스트림을 닫고, 넘긴 요청의 답을 35초까지 기다린 뒤 끝난다. 그보다 먼저 죽이면 그때 넘긴 승인은 사람에게 "결과를 모름"이 된다.

## 코드의 자리

| 파일 | 하는 일 |
|---|---|
| `app.py` | 요청 하나의 순서(받아들이는 규칙 일곱), 쿠키, 모든 답의 헤더 |
| `routes.py` | 여는 경로의 표. `openapi.yaml`과 같은지 시험이 견준다 |
| `login.py` | 시작한 로그인과 두 코드의 잇기 |
| `sessions.py` | 세션, 끊기, 갱신 |
| `keycloak.py` | Keycloak을 부르고 클레임을 읽는다 |
| `relay.py` | 넘기기와 이벤트 스트림 |
| `web.py` | 화면의 파일 |
| `hop.py` | `api-hop` |

## 계약이 정하지 않아 이 코드가 정한 것

- 경로는 퍼센트로 적은 글자를 풀지 않고 견준다. 풀어야 맞는 번호는 400이다.
- 두 서비스와의 연결을 다시 쓰지 않는다. 서비스가 막 닫은 연결로 보낸 승인이 "결과를 모름"이 되는 것을 막는다.
- `CONSOLE_ORIGIN`이 `https`면 쿠키에 `Secure`를 붙인다.
- 형식이 `text/event-stream`이고 200인 답만 스트림으로 넘긴다. 이벤트의 경로라도 오류는 보통의 답이다.
- Keycloak의 로그아웃은 두 갱신 토큰 가운데 하나만 받아들여져도 `ended`다. 두 클라이언트의 로그인은 Keycloak에서 하나다.

## 로그

`contracts/console/README.md`의 "설정"에 사건의 목록이 있다. `reason`의 값은 아래다.

| `event` | `reason` |
|---|---|
| `relay.refused` | `host`, `origin`, `fetch_site`, `session`, `page_key`, `login_ended`, `identity_unavailable` |
| `login.refused` | `unknown_state`, `other_browser`, `denied`(코드가 오지 않았다), `code_refused`, `wrong_token`, `different_person`, `identity_unavailable` |
| `session.ended` | `logout`, `login`(새 로그인), `login_ended`(갱신이 거절됨), `different_person`, `expired`, `too_many` |

없는 경로, 메서드, 번호의 형식, 본문의 크기는 남기지 않는다. 쿠키 없이 온 `/me`의 401도 남기지 않는다. 로그인하지 않은 화면이 늘 하는 일이다.

## 하지 않은 것

PoC에서 생략했다.

- 본문을 받는 시간, 서비스의 답의 크기, 한 세션이 여는 스트림의 수에 상한이 없다. 앞의 둘은 로그인한 사람만, 뒤의 것은 `api-hop`의 256개 안에서다. 한 사람이 그것을 다 쓰면 다른 사람의 대화가 막힌다.
- `api-hop`은 조용한 연결을 끊지 않는다. 콘솔이 45초, 진입 API가 15초마다의 빈 줄로 안다.

## 시험

```
uv run pytest apps/console/server
```

가짜 Keycloak과 가짜 서비스 둘을 진짜 HTTP로 붙인다(`tests/fakes.py`). 진짜 구성은 T-141이 붙인다.
