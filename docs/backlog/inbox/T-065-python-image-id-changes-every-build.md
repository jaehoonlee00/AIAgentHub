# 파이썬 이미지의 ID가 만들 때마다 달라져 make up마다 서비스가 다시 만들어진다

- 제안한 작업: T-065
- 필요한 역할: platform-dev
- 고칠 경로: infra/compose.yaml, infra/images/, infra/tests/

## 무엇이 왜 필요한가

클라우드 세션(Docker 29.10.2, containerd 이미지 저장소, Compose 5.8.1)에서 아무것도 바꾸지 않고 `infra/tools/compose.sh build`를 거듭 부르면 `aiagenthub-python:local`의 이미지 ID가 매번 달라진다. 서비스 하나만 만들어도, `BUILDX_NO_DEFAULT_ATTESTATIONS=1`을 주어도 그랬다. 그래서 `make up`을 다시 부를 때마다 `runtime`, `expense-ledger`가 다시 만들어진다(`contract-check`와 `gateway`는 T-065 뒤로 늘 새로 만든다). 까닭은 보지 않았다. 다른 Docker(GitHub CI, 보통의 개발 컴퓨터)에서도 그런지 먼저 확인하고, 그렇다면 바뀐 것이 없을 때 이미지 ID가 그대로이게 한다.

## 이것이 없으면

막히는 작업은 없다. `make up`을 다시 부를 때마다 `runtime`이 몇 초 내려가고, "바뀐 것만 다시 만든다"는 `infra/README.md`의 글이 이 환경에서는 맞지 않는다.
