# 도구 토큰의 키를 다시 만들면 make up이 runtime도 다시 띄우게 하기

- 제안한 작업: T-073
- 필요한 역할: platform-dev
- 고칠 경로: infra/tools/make_secrets.py, infra/README.md

## 무엇이 왜 필요한가

떠 있는 동안 `infra/.local/keys`를 지우고 `make up`을 부르면 `gateway`는 새 공개 키로 뜨고 `runtime`은 시작할 때 읽은 옛 개인 키로 서명한다. 키의 이름(`TOOL_TOKEN_KEY_ID`)이 늘 `k1`이라 Compose가 구성이 바뀐 것을 모른다. 키마다 다른 이름을 붙이면 `runtime`의 환경 변수가 달라져 저절로 다시 만들어진다. PR 78의 `security-reviewer`가 코드로 보았고 돌려 보지는 않았다.

## 이것이 없으면

막히는 작업은 없다. 도구 호출이 모두 거부되고, `runtime`을 다시 시작하면 풀린다(`infra/README.md`의 "비밀").
