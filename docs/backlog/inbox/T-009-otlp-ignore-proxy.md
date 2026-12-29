# 트레이스 전송이 환경의 프록시를 따르지 않게 하기

- 제안한 작업: T-009
- 필요한 역할: backend-dev (T-016에 넣는 것이 자연스럽다)
- 고칠 경로: services/harness/

## 무엇이 왜 필요한가

개발자의 `~/.docker/config.json`에 `proxies`가 있으면 Docker가 `HTTP_PROXY`, `HTTPS_PROXY`를 `runtime`에 넣는다. `docker compose config`에 보이지 않아 `infra/`의 시험이 잡지 못한다. 도구 호출은 이미 `trust_env=False`로 막혀 있다. OTLP 전송도 환경의 프록시를 쓰지 않게 하고 시험으로 확인한다.

## 이것이 없으면

그런 컴퓨터에서는 Langfuse의 인증 헤더와 트레이스 내용이 `observe` 네트워크 대신 프록시로 나갈 수 있다. 실제로 나가는지는 확인하지 않았다.
